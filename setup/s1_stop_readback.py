"""Read the S1 stop at the physical cell boundary from independent raw streams."""
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.materialflow import dry_io,wet_plc
from sim.materialflow.line_channels import thermal_line_spec


def read(p):
    return json.loads(Path(p).read_bytes())


def digest(p):
    with Path(p).open('rb') as source:
        return hashlib.file_digest(source,'sha256').hexdigest()


def check(ok,message):
    if not ok:raise ValueError(message)


def wet_balances(folder,tolerance):
    """Recompute conserved stocks and all external liquid transfers at each 100 ms sample."""
    _,hw=thermal_line_spec(2,cip=True,filling=True,steady_local='SLT-HFIX')
    utility=('hot','cold')
    heads=[f'line[{n}].fill{h}' for n in (1,2) for h in 'AB']
    with (folder/'line_res.csv').open(newline='') as f:
        rows=csv.reader(f)
        header=next(rows)
        ix={key:i for i,key in enumerate(header)}
        by=lambda names,attr:[ix[n+'.'+attr] for n in names]
        mass=by(hw['nodes'],'mass')+by(heads,'transferredMass')
        tracer=by(hw['nodes'],'tracerMass')+by(heads,'transferredTracer')
        energy=by(hw['nodes'],'energy')+by(utility,'storedEnergy')+by(heads,'transferredEnthalpy')
        exchange=by(hw['pumps'],'work')+by(set(hw['nodes'])-set(hw['pumps']),'mechanicalExchange')
        for x in ('sourceHeat','pumpWork','ambientHeat','mechanicalExchange'):exchange+=by(utility,x)
        water=by(utility,'waterMass')
        maxima=[0.]*4
        first=None
        for j,row in enumerate(rows):
            check(abs(float(row[0])-.1*j)<1e-6,'Native sample gap')
            total=lambda indices:math.fsum(float(row[i]) for i in indices)
            values=(total(mass),total(tracer),total(energy)-total(exchange),total(water))
            check(all(map(math.isfinite,values)),'Nonfinite physical balance')
            if first is None:first=values
            maxima=[max(a,abs(v-u)) for a,u,v in zip(maxima,first,values)]
        check(first is not None,'No native samples')
    return dict(samples=j+1,maximum_absolute=maxima,limits=tolerance,
                passed=all(v<=b for v,b in zip(maxima,tolerance)))


def inspect(attempt):
    attempt=Path(attempt)
    m=read(attempt/'manifest.json')
    plan=m['plan']
    cfg=plan['planned_stop']
    line=attempt/'native_line'
    join=read(line/'join.json')
    jt=join['join_tick']
    stop_tick=round(cfg['stop_at_s']*600)
    dwell=round(cfg['hold_s']*600)
    timeout=round(cfg['stop_timeout_s']*600)
    check(join['released']==[1,1] and join['join_rule']=='first_batch','Incorrect join')
    transition=[]
    previous=0
    c=0
    stopped=None
    resume=None
    complete=None
    wet_flags={0:2}
    release_counts=None
    with gzip.open(attempt/'dry_plc_trace.jsonl.gz','rt') as trace:
        for index,raw in enumerate(trace):
            r=json.loads(raw)
            check(r['seq']==index%65535+1,'Dry sequence')
            if r['block']!='C':continue
            t=r['tick']
            c+=1
            check(t==30*c,'Block C gap')
            o=dry_io.unpack_outputs(r['qw'],r['ql'])
            state=o['PStopState'][0]
            wet_flags[t]=state
            mask=o['PStopInFlight'][0]
            vector=(r['written'][dry_io.IN['PStopSeq'][2]],r['written'][dry_io.IN['PStopCmd'][2]])
            expected=(0,0) if t<stop_tick else ((2,2) if stopped is not None and t>=stopped+dwell else (1,1))
            check(vector==expected and o['PStopAck'][0]==expected[0] and o['PStopRefused'][0]==0,'Dry command/acknowledgement mismatch')
            if state!=previous:
                transition.append((t,state))
                if state==2:
                    stopped=t
                    check(o['PStopWet'][0]&1 and not mask,'STOPPED without consent')
                if state==3:resume=t
                if state==0:complete=t
            if state==2:check(mask==0,'Motion in STOPPED')
            previous=state
    check([state for t,state in transition]==[1,2,3,0],'Missing or extra stop transition')
    check(transition[0][0]==stop_tick and stopped-stop_tick<=timeout and resume==stopped+dwell and complete-resume<=timeout,'Invalid stop timing')
    restart=read(attempt/'planned_stop_restart.json')
    report=restart['restored']['redrive']
    before=restart['before']
    check(restart['state_before']==2 and stopped<=restart['tick']<resume and restart['tick']==5*restart['frame'],'Wrong restart state')
    check(restart['after']=={**before,'connected':True} and not before['connected'],'Clock changed at restart')
    check(not report['mismatches'] and report['re_driven']=={'dry':restart['frame']//12*5,'wet':jt+restart['frame']//12-1}
          and before['tick']==jt+restart['frame']//12,'Incomplete replay')
    wet_held=0
    quiet=0
    phase_changes=[]
    last_phases=None
    settings=wet_plc.config({'n_lines':2,'lines':plan['native_line']['lines'],'purge':False})
    with (line/'wet_plc_trace.jsonl').open() as fp,(line/'line_res.csv').open(newline='') as source:
        rows=csv.DictReader(source)
        next(rows)
        for nt,entry in enumerate(fp,1):
            r=json.loads(entry)
            row=next(rows)
            check(nt==r['tick'] and r['seq']==(nt-1)%65535+1 and abs(float(row['time'])-nt*.1)<1e-6,'Wet clock mismatch')
            words=r['qw']
            check(len(words)==122 and words[118]==1 and not r['diff'],'Wrong W5 readback')
            seen={key:float(row[key]) for key in wet_plc.input_names() if key in row}
            check(wet_plc.input_image(r['seq'],nt,settings,seen)==r['written'],'Wet inputs do not match native run')
            dry_time=(nt-jt+1)*60
            state=wet_flags[dry_time] if dry_time>0 else 0
            check(words[121]==int(state in (1,2)),'Hold not synchronized')
            phases=[words[48],words[72]]
            if phases!=last_phases:
                phase_changes.append([nt,*phases])
                last_phases=phases
            if state in (1,2):
                wet_held+=1
                if release_counts is None:release_counts=[words[50],words[74]]
                check(release_counts==[words[50],words[74]],'New release during stop')
            if state==2:
                quiet+=1
                for base,indicator,j in ((48,119,0),(72,120,1)):
                    check(words[indicator] in (1,8,10) and words[indicator]==phases[j]+1 and not words[base+5],'Unheld wet line')
                    check(words[base+18+j] not in (2,4),'Active dose at STOPPED')
    check(quiet>0 and wet_held>=quiet,'Empty stopped observation')
    native=read(line/'result.json')
    check(native['native_process_exit_code']==0 and native['last_tick']==nt+1,'Wet run incomplete')
    log=native['controller_log']
    for ev in log:
        t=(round(ev['time_s']*10)-jt+1)*60
        if stop_tick<=t<resume:
            check(ev.get('event')!='charge_plan' and ev.get('to')!='release' and
                not (ev.get('to')=='cip_fill' and ev.get('from')=='wait'),'New wet operation during hold')
    if m['order_count']==2:
        for i in (1,2):
            check(any(e['line']==i and e.get('event')=='charge_plan' and (round(e['time_s']*10)-jt+1)*60>=resume
                      for e in log),'Second charge absent after restart')
    frozen=0
    old=None
    from sim.materialflow.s1_delta import records
    for j,sample in enumerate(records(attempt/'trace.jsonl.gz'),1):
        t=sample['tick']
        check(t==j*60 and abs(sample['wet']['native_time_s']-.1*(jt+j))<1e-6,'Joint clock mismatch')
        if stopped<=t<resume:
            check(not sample['active_transfers'],'Unfinished transfer during stop')
            ids=tuple(sorted(sample['supported_exports']))
            if old is not None:check(old==ids,'New outbound delivery at stop')
            old=ids
            frozen+=1
    check(frozen==quiet and j==nt-jt+1,'Different stream coverage')
    result=read(attempt/'result.json')
    check(result['component_expectation_met'] and result['full_stability_s']>=1 and not result.get('failure_reason'),'No physical endpoint')
    check(result['planned_stop']['restart']==restart,'Run stop receipt')
    balances=wet_balances(line,[plan['mass_residual_tolerance_kg'],plan['tracer_residual_tolerance_kg'],plan['energy_residual_tolerance_J'],1e-5])
    check(balances['passed'],'Balance failure '+str(balances))
    return dict(passed=True,development_only=True,whole_testbed_qualified=False,
                dry_state_ticks=transition,wet_held_ticks=wet_held,stopped_observations=quiet,
                restart=report,observed_phase_changes=phase_changes,balances=balances,join=join)
