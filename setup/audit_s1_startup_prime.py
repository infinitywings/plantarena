"""Read-only paired S1 wet startup analysis from native CSV and command receipts.

The public hardware channel catalogue supplies names only. No producer,
valve controller, simulated PLC, producer grades or prior discharge outcomes
are imported here. A verified comparison can have negative product outcomes.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
from itertools import product
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.materialflow.line_channels import thermal_line_spec

CFG = ROOT/'configs/design/s1_wet_startup_prime_v1.json'
CONFIG_DIGEST = '4a99ae26a066077c40a72ee1c30d1cae2e184d39bed260b40364b64dd05f7059'
PLANT = ROOT/'configs/design/robot_packaging_native_line_hfix_s1_v2.json'
QA = ROOT/'outputs/s1_release_20261221/trial01/short/run01/attempt_1/native_line/wet_plc_trace.jsonl'
SPEC, HW = thermal_line_spec(2,cip=True,filling=True,steady_local='SLT-HFIX')
COMMANDS = tuple(SPEC['payload'])
ARMS = ('reference','prime')
LANES = ('A','B')
HEADS = ('line[1].fillA','line[2].fillB')
INACTIVE = ('line[1].fillB','line[2].fillA')
PACKAGES = ('A000','A001','B000','B001')
RECIPIENTS = (*PACKAGES,'cup','unassigned')
Q = ('mass','tracerMass','energy')
TOTAL = ('transferredMass','transferredTracer','transferredEnthalpy')
METER_TOL = (1e-10,1e-14,1e-7)
STOCK_TOL = (1e-8,1e-12,.01)
TINY = (1e-9,1e-14,1e-5)
EMPTY = (0.,0.,0.)
LOG_KEYS = {'tick','phase','present','high','reported_kg','requests','states','recipients','delta'}


def check(value,reason):
    if not value:
        raise ValueError(reason)


def sha(path):
    with path.open('rb') as fp:
        return hashlib.file_digest(fp,'sha256').hexdigest()


def decode(text):
    def obj(pairs):
        d=dict(pairs)
        check(len(d)==len(pairs),'duplicate JSON field')
        return d
    return json.loads(text,object_pairs_hook=obj,parse_constant=lambda _:check(False,'nonfinite JSON'))


def read(path):
    return decode(path.read_bytes())


def lines(path):
    with path.open('rb') as fp:
        for line in fp:
            check(line.endswith(b'\n'),'unterminated evidence')
            yield decode(line)


def finite(x):
    return type(x) in (int,float) and math.isfinite(x)


def near(lhs,rhs,eps,reason):
    check(len(lhs)==len(rhs)==len(eps) and all(finite(a) and finite(b) and abs(a-b)<=c
          for a,b,c in zip(lhs,rhs,eps)),reason)


def change(final,initial):
    return tuple(a-b for a,b in zip(final,initial,strict=True))


def accumulate(items):
    return tuple(math.fsum(col) for col in zip(EMPTY,*items,strict=True))


def within(value,bounds):
    return finite(value) and bounds[0]<=value<=bounds[1]


def package_request(cfg,lane,t):
    return int(any(start<=t<end for start,end in cfg['windows'][lane]))


def inputs(root):
    protocol=read(root/'protocol.json')
    cfg=read(CFG)
    check(sha(CFG)==CONFIG_DIGEST and cfg==protocol['config'],'unrecognized commissioning protocol')
    expected={'setup/run_s1_wet_prime.py','setup/launch_s1_wet_prime.ps1','configs/design/s1_wet_startup_prime_v1.json',
              'sim/processnet/native_io.py'}|{f'sim/materialflow/{name}.py' for name in
              ('release_hold','dose_grant','recipe_plc','native_line_worker','line_channels')}
    check(set(protocol['sources'])==expected,'incomplete source set')
    for name,digest in (protocol['sources']|cfg['inputs']).items():
        check(sha(ROOT/name)==digest,'changed source or input '+name)
    physical=read(PLANT)['native_line']
    check(physical['lane_heads']=={'A':[1,'A'],'B':[2,'B']} and physical['join_rule']=='first_batch'
          and physical['steady_local']=='SLT-HFIX','incorrect plant variant')
    runtime={}
    for kind in ('build','input_bridge'):
        folder=ROOT/physical[kind]
        manifest=read(folder/'manifest.json')
        check(manifest['passed'] and sha(folder/manifest['artifact'])==manifest['artifact_sha256'],
              'changed runtime '+kind)
        runtime[kind]=manifest['artifact_sha256']
        if kind=='build':
            check(manifest['model']==SPEC['model'] and manifest['runtime_members'],'wrong dual model')
            for member in manifest['runtime_members']:
                path=folder/'runtime'/member['path']
                check(path.stat().st_size==member['bytes'] and sha(path)==member['sha256'],'runtime member changed')
            runtime['members']=len(manifest['runtime_members'])
    # Original QA head enable windows must come from the independent PLC trace.
    seen=cfg['join_tick']
    for row in lines(QA):
        t=row['tick']
        if t<cfg['join_tick']:
            continue
        if t>=cfg['stop_tick']:
            break
        requested=[package_request(cfg,l,t) for l in LANES]
        check(t==row['seq']==seen and not row['diff'] and row['req']==requested and
              [row['qw'][i] for i in (25,42)]==[v*1000 for v in requested],'mismatched original QA window')
        seen+=1
    check(seen==cfg['stop_tick'],'missing original request samples')
    return cfg,dict(protocol_sha256=sha(root/'protocol.json'),config_sha256=CONFIG_DIGEST,
                    sources=protocol['sources'],inputs=cfg['inputs'],runtime=runtime)


class Balance:
    """Compile the material, species and declared energy inventory independently."""
    def __init__(self,header,limits):
        self.indices={name:i for i,name in enumerate(header)}
        check(len(header)==len(self.indices) and set(header)==set(SPEC['read_channels']),'wrong native channel set')
        def fields(names,attr):
            return [self.indices[x+'.'+attr] for x in names]
        heads=HEADS+INACTIVE
        stores=[fields(HW['nodes'],attr)+fields(heads,total) for attr,total in zip(Q,TOTAL)]
        utility=('hot','cold')
        stores[2]+=fields(utility,'storedEnergy')
        external=fields(HW['pumps'],'work')+fields(sorted(set(HW['nodes'])-set(HW['pumps'])),'mechanicalExchange')
        for attr in ('sourceHeat','pumpWork','ambientHeat','mechanicalExchange'):
            external+=fields(utility,attr)
        self.global_terms=[(indices,external if i==2 else []) for i,indices in enumerate(stores)]
        self.global_terms.append((fields(utility,'waterMass'),[]))
        self.local_terms={}
        for i,lane in enumerate(LANES,1):
            prefix=f'line[{i}].'
            local_heads=(prefix+'fillA',prefix+'fillB')
            local_stores=(prefix+'receiver',*local_heads)
            terms=[]
            for attr,transfer in zip(Q,TOTAL):
                incoming=fields([prefix+'toReceiver'],transfer)
                if attr=='energy':
                    incoming+=fields(local_stores,'mechanicalExchange')
                terms.append((fields(local_stores,attr)+fields(local_heads,transfer),incoming))
            self.local_terms[lane]=terms
        self.limits=[limits['mass_kg'],limits['tracer_kg'],limits['energy_J'],1e-5]
        self.starts={}
        self.peaks={}
        self.at={}

    def observe(self,row,t):
        for group,terms in [('global',self.global_terms),*self.local_terms.items()]:
            values=[math.fsum(row[k] for k in plus)-math.fsum(row[k] for k in minus) for plus,minus in terms]
            check(all(map(math.isfinite,values)),f'nonfinite balance at tick {t}')
            if group not in self.starts:
                check(t==0,'no opening inventory')
                self.starts[group]=values
                self.peaks[group]=[0.]*len(terms)
                self.at[group]=[0]*len(terms)
            for i,(now,initial) in enumerate(zip(values,self.starts[group])):
                err=abs(now-initial)
                check(err<=self.limits[i],f'{group} balance field {i} failed at tick {t}, residual {err}')
                if err>self.peaks[group][i]:
                    self.peaks[group][i]=err
                    self.at[group][i]=t


def validate_receipt(transactions,command,tick,epoch):
    """A command staged at tick t must be observed at t+1."""
    key=f'native-line-{tick}'
    check(key in transactions,'missing command '+key)
    tx=transactions[key]
    receipt=tx['receipt']
    check(tx['id']==key and tx['status']=='consumed' and tx['payload_matches'] is True and
          tx['epoch']==receipt['epoch']==epoch and tx['payload']==receipt['payload']==command,
          'unmatched native receipt '+key)
    near([tx['prepared_at_s'],tx['first_receipt_observation_s'],receipt['consumed_at_s'],receipt['observed_at_s']],
         [tick/10,(tick+1)/10,tick/10,(tick+1)/10],[1e-6]*4,'receipt timing '+key)


def check_headers(root,arm,cfg):
    folder=root/arm
    summary=read(folder/'summary.json')
    check(summary['arm']==arm and summary['status']=='complete' and summary['join']==cfg['join_tick']
          and not any(k in summary for k in ('failure','close_failure')) and
          all(summary[k] is False for k in ('customer_release','whole_testbed_qualified','assay'))
          and finite(summary['wall_s']) and 0<summary['wall_s']<=cfg['wall_limit_s'],'incomplete or out-of-scope run')
    check(sha(folder/'ledger.jsonl')==summary['ledger_sha256'],'ledger hash mismatch')
    base=folder/'native_line'
    result,join=read(base/'result.json'),read(base/'join.json')
    check(join['join_tick']==result['join_tick']==cfg['join_tick'] and
          abs(join['join_native_time_s']-cfg['join_tick']/10)<1e-6 and
          join['released']==[1,1] and join['join_rule']=='first_batch' and
          join['lane_heads']=={'A':[1,'A'],'B':[2,'B']},'different startup join')
    hold=result['release_hold']
    check(result['last_tick']==cfg['stop_tick'] and result['native_process_exit_code']==0 and
          result['whole_testbed_qualified'] is False and hold['python_grant'] is True and
          hold['join_rule']=='first_batch' and hold['key']==read(PLANT)['native_line']['release_hold']
          and 'wet_plc' not in result,'different wet source')
    check([(e['line'],e['released']) for e in hold['lines']]==[(1,1),(2,1)],'unexpected batch count')
    releases=[(e['line'],e['program_step']) for e in result['controller_log'] if e.get('to')=='release']
    check(releases==[(1,'R1'),(2,'R2')],'wrong recipe order')
    return summary,result,join


def owner_readback(folder,result):
    """Cross-check each exported row with raw solver returns, including internal events."""
    owner=folder/'native_line/owner'
    plan=read(PLANT)['native_line']
    native=read(ROOT/plan['build']/'manifest.json')
    bridge=read(ROOT/plan['input_bridge']/'manifest.json')
    for spec in (native,bridge):
        check(sha(owner/'runtime'/Path(spec['artifact']).name)==spec['artifact_sha256'],'different executable in arm')
    for member in native['runtime_members']:
        check(sha(owner/'runtime'/member['path'])==member['sha256'],'arm runtime drift')
    events=[]
    steps=0
    last=0.
    with (folder/'native_line/line_res.csv').open(newline='') as f:
        rows=csv.DictReader(f)
        first=next(rows)
        check(float(first['time'])==0,'owner time origin')
        for i,r in enumerate(lines(owner/'native_frames.jsonl'),1):
            tick=steps+1
            check(r['sequence']==i and r['phase']=='advance' and abs(r['target_s']-tick/10)<1e-6 and
                  last<=r['time']<=tick/10+1e-7,'raw owner clock')
            last=r['time']
            check(all(r[f'requested[{k}]']==r[f'applied[{k}]'] for k in range(1,29))
                  and r['requestedEpoch']==r['consumedEpoch'] and
                  r['commitRequest'] is bool(int(r['requestedEpoch'])%2),'raw native command disagreement')
            if abs(last-tick/10)>1e-7:
                events.append([i,last,tick])
                continue
            record=next(rows)
            check(all(str(r[k])==v for k,v in record.items()),'CSV differs from raw owner')
            steps=tick
        check(next(rows,None) is None and steps==result['last_tick'] and i==result['native_requests'],
              'incomplete native evidence')
    return dict(samples=steps,native_returns=i,intermediate_returns=events,
                owner_sha256=sha(owner/'native_frames.jsonl'))


def extract(row,head,fields):
    return tuple(row[head+'.'+k] for k in fields)


def inventoried(row,line):
    prefix=f'line[{line}].'
    return dict(receiver=extract(row,prefix+'receiver',Q),hose=extract(row,HEADS[line-1],Q),
                nozzle=extract(row,HEADS[line-1],TOTAL),
                receiver_measured_kg=row[prefix+'measuredReceiverMass'])


def parse_number(value):
    if value in ('True','False'):
        return float(value=='True')
    x=float(value)
    check(math.isfinite(x),'nonfinite CSV field')
    return x


def read_native(folder,cfg,result,join):
    """Read the complete native history. Retain only post-join rows and command edges."""
    with (folder/'native_line/line_res.csv').open('rb') as stream:
        header=next(stream).decode().rstrip('\r\n').split(',')
        balance=Balance(header,cfg['limits'])
        pointers=balance.indices
        p=lambda key:pointers[SPEC['receipt'][key]]
        mapped=[p(k) for k in COMMANDS]
        previous=[0.]*len(COMMANDS)
        epoch=0
        command_time=0.
        edges=[]
        rows={}
        prefix=hashlib.sha256()
        startup=cfg['join_tick']+cfg['b_cup']['absent_ticks']+cfg['b_cup']['high_ticks']
        for t,raw in enumerate(stream):
            check(raw.endswith(b'\n') and t<=cfg['stop_tick'],'partial or extra native record')
            if t<=startup:
                prefix.update(raw)
            fields=raw.decode().rstrip('\r\n').split(',')
            check(len(fields)==len(header),'ragged CSV')
            values=[parse_number(x) for x in fields]
            check(abs(values[pointers['time']]-t/10)<1e-6,'gap in native time')
            balance.observe(values,t)
            current=[values[ix] for ix in mapped]
            if current!=previous:
                epoch+=1
                command_time=(t-1)/10
                cmd=dict(zip(COMMANDS,current))
                validate_receipt(result['transactions'],cmd,t-1,epoch)
                edges.append([t-1,cmd])
            check(values[p('epoch')]==epoch and abs(values[p('time')]-command_time)<1e-6 and
                  values[p('reject_count')]==0,'wrong native latch or rejected command')
            for head in HEADS+INACTIVE:
                channel=head.replace('.fill','_fill_').replace('[','').replace(']','').lower()
                effective=values[pointers[head.replace('.fill','.effectiveFill')]]
                check(effective==values[p(channel)] and effective in (0.,1.),'effective and applied head differ')
                if t<=cfg['join_tick'] or head in INACTIVE:
                    check(effective==0,'unintended head opening')
                    near([values[pointers[head+'.'+name]] for name in TOTAL],EMPTY,STOCK_TOL,
                         'unexpected prior or inactive discharge')
            if t>=cfg['join_tick']:
                rows[t]=dict(zip(header,values))
            previous=current
        check(t==cfg['stop_tick'] and epoch==len(result['transactions']),'extra or missing native transactions')
    for i,line in enumerate(join['lines'],1):
        check(line['line']==i and abs(rows[cfg['join_tick']][f'line[{i}].receiver.mass']-line['receiver_kg'])<1e-8,
              'different join inventory')
    return rows,edges,dict(samples=t+1,global_limits_kg_kg_J_kg=balance.limits,
                           max_absolute=balance.peaks,peak_at_tick=balance.at,
                           order=['material_kg','marker_kg','energy_J','global_utility_water_kg'],
                           startup_physics_sha256=prefix.hexdigest(),before_first_possible_prime_tick=startup,
                           transactions=epoch)


def cup_schedule(cfg,rows):
    """Identify cutoff solely from the native B outlet and the published scale resolution."""
    c=cfg['b_cup']
    join=cfg['join_tick']
    begin=join+c['absent_ticks']+c['high_ticks']
    first_b=cfg['windows']['B'][0][0]
    scale=round(1/c['scale_resolution_kg'])
    anchor=rows[join][HEADS[1]+'.transferredMass']
    readings={t:round((rows[t][HEADS[1]+'.transferredMass']-anchor)*scale)/scale
              for t in range(join,first_b)}
    cutoff=next((t for t in range(begin,first_b) if readings[t]>=c['target_kg']),None)
    check(cutoff is not None and cutoff>begin and readings[begin]==0.,'missing or preloaded cup cutoff')
    clearance=cutoff+c['settle_ticks']
    ready=clearance+c['clearance_ticks']
    check(ready<=first_b,'clearance overlaps B production')
    return dict(begin=begin,cutoff=cutoff,clearance=clearance,ready=ready,
                final_reading_kg=readings[clearance],at_cutoff_kg=readings[cutoff]),readings


def expected(cfg,t,cup,readings):
    absent_end=cfg['join_tick']+cfg['b_cup']['absent_ticks']
    phase='bypass'
    present=high=False
    report=0.
    if cup is not None:
        high=absent_end<=t<cup['begin']
        present=absent_end<=t<cup['clearance']
        phase=('absent' if t<absent_end else 'high' if high else 'prime' if t<cup['cutoff']
               else 'settle' if t<cup['clearance'] else 'clearance' if t<cup['ready'] else 'ready')
        report=readings[min(t,cup['clearance'])]
        if phase in ('prime','settle'):
            check(0<=report<cfg['b_cup']['reserve_kg'],'excessive vessel reading')
    feed=[package_request(cfg,lane,t) for lane in LANES]
    recipients=[]
    for lane in LANES:
        wins=cfg['windows'][lane]
        uid=lane+'001' if t>=wins[1][0] else lane+'000' if t>=wins[0][0] else None
        recipients.append(uid)
    if phase in ('prime','settle'):
        check(not feed[1] and recipients[1] is None,'conflicting recipients')
        feed[1]=int(phase=='prime')
        recipients[1]='cup'
    return dict(tick=t,phase=phase,present=present,high=high,reported_kg=report,requests=feed,recipients=recipients)


def tail_state(tick,requested,prior,total,last_move):
    """Reconstruct idle/dosing/settling in the non-waiting v1 schedule."""
    if requested:
        check(prior in (1,2),'unexpected overlapping request')
        return 2,None
    if prior==2:
        return 4,(total,tick)
    if prior==4:
        saved,at=last_move
        if total>saved+1e-6:
            return 4,(total,tick)
        if tick*.1-at*.1<.5:
            return 4,(saved,at)
    return 1,None


def ledger_entry(observed,want,states,amounts):
    check(set(observed)==LOG_KEYS,'wrong ledger schema')
    check(type(observed['tick']) is int and type(observed['present']) is bool and type(observed['high']) is bool and
          all(type(v) is int for k in ('states','requests') for v in observed[k]) and finite(observed['reported_kg']),
          'invalid ledger types')
    check(all(observed[k]==v for k,v in want.items()),f'wrong command, cup state, mass indication or recipient at {want["tick"]}')
    check(observed['states']==states,'grant-state discrepancy')
    for raw,true in zip(observed['delta'],amounts,strict=True):
        near(raw,true,METER_TOL,'ledger does not match native head increments')


def validate_commands(row,requests,actual):
    for i,(lane,head) in enumerate(zip(LANES,HEADS),1):
        command=requests[i-1]
        check(actual[head.replace('.fill','.effectiveFill')]==command,'command schedule differs')
        if command:
            check(row[f'line[{i}].measuredReceiverMass']>=1.99775 and not row[f'line[{i}].receiverLow']
                  and not actual[f'line[{i}].effective[6]'],'withdrawal during release or insufficient inventory')
            check(actual[head+'.massFlow']>1e-6 and actual[head+'.transferredMass']>row[head+'.transferredMass'],
                  'requested feed without measured response')


def bound_cup(kg,cfg):
    check(-1e-9<=kg<=cfg['b_cup']['capacity_kg'],'cup capacity')
    check(kg<=cfg['b_cup']['reserve_kg'],'exceeded predeclared startup allowance')


def grade_and_stress(cfg,lane,dose,start):
    """Report sensor uncertainty and a separate fixed-flow displacement calculation."""
    mass,marker,energy=dose
    lim=cfg['limits']
    k=lim['marker_per_stock_kg']
    check(mass>0 and 0<marker<=mass*k and energy>0 and all(map(math.isfinite,dose)),'invalid measured dose')
    share=marker/mass/k
    lo,hi=lim['share'][lane]
    dm=cfg['sensitivity']['dose_kg']
    df=cfg['sensitivity']['share_pp']/100
    eps=cfg['sensitivity']['hose_inventory_fraction']
    hose=start['hose']
    supply=start['receiver']
    check(supply[0]>0 and 0<hose[0]<mass-dm,'missing initial source')
    feed=supply[1]/supply[0]/k
    retained=hose[1]/hose[0]/k
    hypothetical=[feed+(retained-feed)*hose[0]*(1+s*eps)/(mass+d*dm)
                  for s,d in product((-1,1),repeat=2)]
    in_mass=within(mass,lim['kg'])
    in_share=lo<=share<=hi
    return dict(mass_kg=mass,tracer_kg=marker,enthalpy_J=energy,share=share,weight_ok=in_mass,
                composition_ok=in_share,within_candidate_limits=bool(in_mass and in_share),
                margins_pp=[100*(share-lo),100*(hi-share)],initial_receiver_share=feed,
                initial_hose_kg=hose[0],initial_hose_share=retained,
                sensitivity=dict(dose_bounds_kg=[mass-dm,mass+dm],share_bounds=[share-df,share+df],
                    inside_for_all_sensor_corners=(within(mass-dm,lim['kg']) and within(mass+dm,lim['kg'])
                                                   and lo<=share-df and share+df<=hi),
                    displacement_share_range=[min(hypothetical),max(hypothetical)],
                    displacement_plus_share_error_range=[min(hypothetical)-df,max(hypothetical)+df]))


def assess_transfer(rows,line,head,begin,end,off,delivered):
    """Check dose duration including all post-command increments up to reassignment."""
    first,last=rows[begin],rows[end]
    meter_start=extract(first,head,TOTAL)
    amount=change(extract(last,head,TOTAL),meter_start)
    near(amount,delivered,STOCK_TOL,'metered recipient reconstruction')
    tail=change(extract(last,head,TOTAL),extract(rows[off],head,TOTAL))
    check(begin<off<end and amount[0]>tail[0]>0 and tail[1]>0 and tail[2]>0,'missing valve tail')
    check(abs(last[head+'.massFlow'])<1e-6 and abs(last[head+'.drive.position'])<1e-4,
          'head unsettled at handoff')
    start=inventoried(first,line)
    finish=inventoried(last,line)
    feed=accumulate([amount,change(finish['hose'],start['hose'])])
    rin=change(extract(last,f'line[{line}].toReceiver',TOTAL),extract(first,f'line[{line}].toReceiver',TOTAL))
    drain=change(start['receiver'],finish['receiver'])
    inactive=INACTIVE[line-1]
    side=change(extract(last,inactive,Q),extract(first,inactive,Q))
    sideflow=change(extract(last,inactive,TOTAL),extract(first,inactive,TOTAL))
    work=sum(last[name+'.mechanicalExchange']-first[name+'.mechanicalExchange']
             for name in (head,inactive,f'line[{line}].receiver'))
    net=change(accumulate([feed,side,sideflow]),accumulate([drain,rin,(0.,0.,work)]))
    near(net,EMPTY,STOCK_TOL,'metered transfer balance including both heads')
    return dict(start_command_tick=begin,close_command_tick=off,tail_accounted_through_tick=end,
                delivered_kg_tracer_J=amount,post_close_kg_tracer_J=tail,
                at_command_close_kg_tracer_J=change(amount,tail),head_inflow_kg_tracer_J=feed,
                receiver_inflow_kg_tracer_J=rin,work_J=work,closure_kg_kg_J=net,
                opening=start,remaining=finish)


def audit_arm(root,arm,cfg):
    check(arm in ARMS,'unknown arm')
    summary,native,join=check_headers(root,arm,cfg)
    folder=root/arm
    rows,edges,balances=read_native(folder,cfg,native,join)
    raw_solver=owner_readback(folder,native)
    join_tick,end=cfg['join_tick'],cfg['stop_tick']
    cup,readings=cup_schedule(cfg,rows) if arm=='prime' else (None,{})
    check(summary['cup_close_tick']==(cup['cutoff'] if cup else None),'wrong summary cutoff')
    c=cfg['b_cup']
    baseline_b=rows[join_tick][HEADS[1]+'.transferredMass']
    receipts=iter(lines(folder/'ledger.jsonl'))
    collected={k:[] for k in RECIPIENTS}
    unassigned=0.
    switches=Counter()
    denied=defaultdict(list)
    current=[1,1]
    tail=[None,None]
    grant_windows=defaultdict(list)
    order=[[],[]]
    for t in range(join_tick,end):
        row=rows[t]
        actual=rows[t+1]
        observed=next(receipts,None)
        check(observed is not None,'truncated ledger')
        want=expected(cfg,t,cup,readings)
        validate_commands(row,want['requests'],actual)
        deltas=[]
        for i,head in enumerate(HEADS):
            feed=want['requests'][i]
            value=row[head+'.transferredMass']
            current[i],tail[i]=tail_state(t,feed,current[i],value,tail[i])
            check((current[i]==2)==bool(feed),'unexpected wet grant')
            changes=change(extract(actual,head,TOTAL),extract(row,head,TOTAL))
            deltas.append(changes)
            check(all(x>=-limit for x,limit in zip(changes,TINY)), 'material reversal')
            owner=want['recipients'][i] or 'unassigned'
            if owner=='unassigned':
                unassigned+=abs(changes[0])
                check(unassigned<cfg['limits']['unassigned_kg'],'unassigned product or tail')
            if owner!='unassigned' and (not order[i] or order[i][-1]!=owner):
                order[i].append(owner)
            collected[owner].append(changes)
            if feed:
                grant_windows[owner].append(t)
        ledger_entry(observed,want,current,deltas)
        phase=want['phase']
        switches[phase]+=1
        if phase in ('absent','high','clearance'):
            check(current[1]==1 and not want['requests'][1] and want['recipients'][1] is None,
                  'inhibit or clearance bypass')
            denied[phase].append(deltas[1])
            near(deltas[1],EMPTY,TINY,'liquid transfer during inhibition')
        if phase in ('prime','settle'):
            bound_cup(actual[HEADS[1]+'.transferredMass']-baseline_b,cfg)
        if cup and t==cup['clearance']:
            check(current[1]==1 and abs(row[HEADS[1]+'.massFlow'])<1e-6,'cup released with active flow')
    check(current==[1,1] and next(receipts,None) is None,'truncated dose or extra records')
    check(order==[['A000','A001'],(['cup'] if cup else [])+['B000','B001']],'wrong receiver sequence')
    check(set(summary['receiver_totals'])==set(RECIPIENTS),'unreported material destination')
    totals={k:accumulate(v) for k,v in collected.items()}
    for name,amount in totals.items():
        near(amount,summary['receiver_totals'][name],STOCK_TOL,'summary totals differ for '+name)
    near(totals['unassigned'],EMPTY,STOCK_TOL,'unassigned mass, tracer or energy')
    transferred=accumulate([change(extract(rows[end],head,TOTAL),extract(rows[join_tick],head,TOTAL))
                            for head in HEADS+INACTIVE])
    near(accumulate(totals.values()),transferred,STOCK_TOL,'end-to-end destination balance')
    packages={}
    for i,lane in enumerate(LANES):
        windows=cfg['windows'][lane]
        for j,(start,off) in enumerate(windows):
            uid=f'{lane}{j:03d}'
            until=windows[j+1][0] if j+1<len(windows) else end
            check(grant_windows[uid]==list(range(start,off)),'shifted package grant')
            transfer=assess_transfer(rows,i+1,HEADS[i],start,until,off,totals[uid])
            packages[uid]=dict(**transfer,**grade_and_stress(cfg,lane,totals[uid],transfer['opening']))
    if cup:
        check([switches[k] for k in ('absent','high','settle','clearance')]==
              [c[k+'_ticks'] for k in ('absent','high','settle','clearance')],'incomplete blocked or settle period')
        check(grant_windows['cup']==list(range(cup['begin'],cup['cutoff'])),'cup grant mismatch')
        bounded=assess_transfer(rows,2,HEADS[1],cup['begin'],cup['clearance'],cup['cutoff'],totals['cup'])
        bound_cup(totals['cup'][0],cfg)
        check(0<totals['cup'][0] and abs(totals['cup'][0]-cup['final_reading_kg'])<=.000500001,'cup indication')
        cup.update(transfer=bounded,capacity_margin_kg=c['capacity_kg']-totals['cup'][0],
                   reservation_margin_kg=c['reserve_kg']-totals['cup'][0],
                   share=totals['cup'][1]/totals['cup'][0]/cfg['limits']['marker_per_stock_kg'])
    else:
        near(totals['cup'],EMPTY,STOCK_TOL,'reference cup material')
    return dict(arm=arm,wall_s=summary['wall_s'],observed_intervals=end-join_tick,raw_solver=raw_solver,
                balances=balances,cup=cup,phase_counts=dict(switches),
                switch_blocked_totals={k:accumulate(v) for k,v in denied.items()},
                unassigned_absolute_kg=unassigned,packages=packages,
                package_grade_exceptions=[k for k,v in packages.items() if not v['within_candidate_limits']],
                receiver_totals=totals,net_outlet_kg_tracer_J=transferred,
                initial={lane:inventoried(rows[join_tick],i) for i,lane in enumerate(LANES,1)},
                remaining={lane:inventoried(rows[end],i) for i,lane in enumerate(LANES,1)},
                files={k:sha(folder/k) for k in ('summary.json','ledger.jsonl','native_line/join.json',
                                                'native_line/result.json','native_line/line_res.csv')}),edges


def compare(cfg,reference,prime,ref_edges,prime_edges):
    for arm in (reference,prime):
        solver=arm['raw_solver']
        check(isinstance(solver,dict) and solver['samples']==cfg['stop_tick']
              and solver['native_returns']==solver['samples']+len(solver['intermediate_returns'])
              and len(solver['owner_sha256'])==64,'missing raw solver report')
    check(reference['balances']['startup_physics_sha256']==prime['balances']['startup_physics_sha256'],
          'different physics before the intervention')
    check(reference['initial']==prime['initial'],'different stock at join')
    commands=[dict.fromkeys(COMMANDS,0.),dict.fromkeys(COMMANDS,0.)]
    updates=[dict(ref_edges),dict(prime_edges)]
    counts=Counter()
    different=[]
    for tick in range(cfg['stop_tick']):
        for n in (0,1):
            if tick in updates[n]:
                commands[n]=updates[n][tick]
        for key in COMMANDS:
            if commands[0][key]!=commands[1][key]:
                counts[key]+=1
                if key=='line2_fill_b':
                    different.append(tick)
    cup=prime['cup']
    check(different==list(range(cup['begin'],cup['cutoff'])) and set(counts)=={'line2_fill_b'},
          'arm commands differ beyond the approved prime')
    diffs={}
    for uid in PACKAGES:
        before=reference['packages'][uid]
        after=prime['packages'][uid]
        check((before['start_command_tick'],before['close_command_tick'])==
              (after['start_command_tick'],after['close_command_tick']),'different production schedule')
        diffs[uid]=dict(mass_kg=after['mass_kg']-before['mass_kg'],
                        share_pp=100*(after['share']-before['share']),
                        enthalpy_J=after['enthalpy_J']-before['enthalpy_J'])
    by_line={lane:change(prime['remaining'][lane]['receiver'],reference['remaining'][lane]['receiver'])
             for lane in LANES}
    before,after=reference['packages']['B000'],prime['packages']['B000']
    return dict(total_applied_channels=len(COMMANDS),different_intervals=dict(counts),
                first_different_command_tick=min(different),last_different_command_tick=max(different),
                matched_package_schedules=True,other_applied_commands_identical=True,
                deltas_prime_minus_reference=diffs,receiver_stock_change_kg_kg_J=by_line,
                reference_b000_outside=not before['within_candidate_limits'],
                primed_b000_inside=after['within_candidate_limits'],
                all_primed_packages_inside=not prime['package_grade_exceptions'])


def audit(root):
    root=Path(root).resolve()
    report=dict(passed=False,verified=False,whole_testbed_qualified=False,customer_release=False,assay=False,
                formal_rank=None,reader_sha256=sha(Path(__file__)),scope='Wet-only synthetic startup receiver comparison',
                limitations=['No dry container, physical cup actuator, routing or QA assay.',
                             'Absent and high are separate simulated switch states. No liquid is added to emulate high.',
                             'Fixed request windows decouple this comparison from actual future dry fill feedback.',
                             'Share and mass perturbations are deterministic sensitivity bands, not metrology.',
                             'Displacement varies initial hold-up at fixed feed, starting composition and dose. No hydraulic rerun.',
                             'Negative grade endpoints remain in both arms regardless of verification.'])
    try:
        cfg,report['provenance']=inputs(root)
        edges={}
        for arm in ARMS:
            report[arm],edges[arm]=audit_arm(root,arm,cfg)
        report['contrast']=compare(cfg,report['reference'],report['prime'],edges['reference'],edges['prime'])
        report.update(passed=True,verified=True)
    except Exception as exc:
        report['error']=type(exc).__name__+': '+str(exc)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    with args.output.open('x',encoding='utf-8') as stream:
        result=audit(args.root)
        json.dump(result,stream,indent=2,allow_nan=False)
    print(result.get('contrast',result.get('error')))
    return 0 if result['verified'] else 1


if __name__=='__main__':
    sys.exit(main())
