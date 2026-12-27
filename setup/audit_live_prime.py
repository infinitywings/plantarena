"""Offline review of the isolated S1 live wet/PGS coupling.

Read the full native trajectory, not just the joined part. Construct all physical
transfers from the new solver rows before looking at the previous replay run.
The Windows and WSL wall clocks are independent. Their overlap is reported
without re-timing the wet or rigid-body simulation.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_s1_startup_prime as wet
import audit_carriage_clocks as clock
import audit_carriage_variants as travel
from audit_prime_carriage import CONFIG, JOIN, TARE, ROOT, station, trajectory, COLLECT, BASE

check, read, lines, digest = wet.check, wet.read, wet.lines, wet.sha
encode = travel.encode
BASE_DIR = ROOT/'outputs/plantarena_diag_20261221'
REFERENCE = BASE_DIR/'clocks01/fresh_PGS_position'
OUT = BASE_DIR/'live_review'
SCANS = 240
STOP = JOIN+SCANS
HEAD = wet.HEADS[1]
PROTOCOL_SHA = '68ed53cb16b371288957aa9b84dadc0149ca67aeafaa4c4dafbb087540484953'
WET_READER = 'c5ebea0e2ebdb9374b70bf5a284493b3c033766927f1e19810b94ad313a7c132'
CLOCK_READER = '934ecc3543380b007f37b5dabb5db4da10f6a105701a4376314e43a2fc4d57b5'
PHASES = {'absent':20,'high':30,'prime':90,'settle':60,'return':30,'parked':10}
SIGNED = ('wet_transactions.jsonl','timing.jsonl','receipts.jsonl','clock.json',
          'native_line/line_res.csv','native_line/result.json')
INPUTS = (*SIGNED,'protocol.json','result.json','frames.jsonl','scene.usda','native_line/join.json',
          'native_line/owner/native.log','native_line/owner/io_events.jsonl','wet_worker.stderr.log')


def linux(path):
    path = path.resolve()
    return '/mnt/'+path.drive[0].lower()+'/'+path.as_posix()[3:] if path.drive else str(path)


def payload(folder,plan):
    data = {key:plan[key] for key in ('lines','lane_heads','join_rule','release_hold','join_receiver_kg',
                                     'maximum_join_s','steady_local','step_wall_timeout_s')}
    return dict(data, output=linux(folder/'native_line'), python_grant=True,
                build=linux(ROOT/plan['build']),input_bridge=linux(ROOT/plan['input_bridge']))


def rpc(entry,index,expected):
    """Validate the unextended ProcessBridge schema, including initialize and close."""
    operation = 'initialize' if index==0 else 'close' if index==SCANS+1 else 'step'
    check(set(entry)=={'request','response'},'replay or extra RPC data')
    req,ack = entry['request'],entry['response']
    check(encode(req)==encode(dict(operation=operation,sequence=index+1,payload=expected)),
          f'wrong or replayed RPC request {index}')
    check(set(ack)=={'sequence','ok','snapshot','result'} and type(ack['sequence']) is int
          and ack['sequence']==index+1 and ack['ok'] is True,'unmatched RPC receipt')
    check((ack['result'] is None if index else encode(ack['result'])==encode(ack['snapshot'])),
          'unexpected RPC result')
    return ack['snapshot']


def stocks(row):
    hw = wet.HW
    material,marker,energy = (math.fsum(row[x+'.'+k] for x in hw['nodes']) for k in wet.Q)
    energy += row['hot.storedEnergy']+row['cold.storedEnergy']
    work = math.fsum(row[x+('.work' if x in hw['pumps'] else '.mechanicalExchange')] for x in hw['nodes'])
    work += math.fsum(row[unit+'.'+k] for unit in ('hot','cold') for k in
                      ('sourceHeat','pumpWork','ambientHeat','mechanicalExchange'))
    return material,marker,energy,work


def snapshot(sample,row,step,opening_work):
    check(set(sample)=={'time','native_time_s','dt','solver_events','root_counts','A','B'} and
          sample['dt']==.1 and sample['solver_events']==0 and sample['root_counts']==[],'snapshot header')
    wet.near([sample['time'],sample['native_time_s']],[step/10,row['time']],[0.,0.],'snapshot clock')
    m,tr,e,work = stocks(row)
    for i,(lane,h) in enumerate(zip(wet.LANES,wet.HEADS),1):
        line = f'line[{i}].'
        kg = row[line+'receiver.mass']
        expected = dict(bufferMass=kg,hoseMass=row[h+'.mass'],cupMass=0.,
                        valvePosition=row[h+'.drive.position'],nozzleFlow=row[h+'.massFlow'],
                        nozzleDensity=row[line+'productDensity'],nozzleFraction=row[line+'receiver.tracerMass']/kg,
                        nozzleEnthalpy=0.,inletMass=0.,inletTracer=0.,inletEnergy=0.,
                        outletMass=row[h+'.transferredMass'],outletTracer=row[h+'.transferredTracer'],
                        outletEnergy=row[h+'.transferredEnthalpy'])
        totals = dict(storedMass=m,storedTracer=tr,storedEnergy=e,mechanicalExchange=work-opening_work)
        got = sample[lane]
        check(set(got)==set(expected)|set(totals),'unexpected lane field')
        for key,x in expected.items():
            check(wet.finite(got[key]) and got[key]==x,f'{lane} snapshot {key} differs at {step}')
        wet.near([got[k] for k in totals],list(totals.values()) if lane=='A' else [0.]*4,
                 [1e-9,1e-13,1e-5,1e-5],'aggregate snapshot')
    check(row['line[2].productDensity']>=990,'freeboard density assumption')


def signal(frame,step,kg,cutoff):
    """Observed index and home switches remain independent of the scheduled phase."""
    p,v = frame['p'],frame['v']
    moving = math.hypot(*v)>.005
    present = not moving and math.dist(p,COLLECT)<=.002
    parked = not moving and math.dist(p,BASE)<=.002
    check(frame['frame']==12*step and abs(frame['time_s']-step/10)<=1e-6,'wrong left endpoint')
    # Integrator roundoff may be signed before opening. Keep the original
    # reading and use the same lower tolerance as the frozen wet-only audit.
    check(wet.finite(kg) and -wet.TINY[0]<=kg<=.3 and wet.finite(frame['mass_kg']),'input range')
    meter = round(kg*1000)/1000
    high = 20<=step<50 or frame['mass_kg']-TARE>=.3
    phase = ('absent' if step<20 else 'high' if step<50 else 'prime' if step<cutoff
             else 'settle' if step<cutoff+60 else 'return' if step<230 else 'parked')
    if phase=='high':
        check(present and high,'inhibition without physical index')
    if phase in ('prime','settle'):
        check(present and not high and 0<=meter<.3 and (meter<.25)==(phase=='prime'),
              'prime interlock, physical presence or threshold')
    if phase in ('return','parked'):
        check(step>=cutoff+60 and .25<=meter<.3 and not high,'early withdrawal')
    if step>=230:
        check(parked and not present,'park proof missing')
    return dict(frame=12*step,tick=JOIN+step,phase=phase,present=present,parked=parked,
                high=high,nozzle_up=True,reported_kg=meter,request=int(phase=='prime'),
                permit_lower=parked and step>=230 and step>=cutoff+60,permit_enter=True)


def receipt(actual,want,delta):
    check(encode(actual)==encode(dict(want,delta=delta)),f'inconsistent scan {want["tick"]}')


def receipt_chain(folder,frames,rows,cfg,plan):
    calls = list(lines(folder/'wet_transactions.jsonl'))
    records = list(lines(folder/'receipts.jsonl'))
    check(len(calls)==SCANS+2 and len(records)==SCANS,'incorrect RPC or sensor count')
    anchor = rows[JOIN][HEAD+'.transferredMass']
    mass = [rows[t][HEAD+'.transferredMass']-anchor for t in range(JOIN,STOP+1)]
    cutoff = next((j for j,kg in enumerate(mass) if round(kg*1000)/1000>=.25),None)
    check(cutoff==140,'cutoff inconsistent with the 20 second withdrawal')
    opening_work = stocks(rows[JOIN])[-1]
    initial = rpc(calls[0],0,payload(folder,plan))
    snapshot(initial,rows[JOIN],0,opening_work)
    counts,conditions = Counter(),Counter()
    matched,unassigned,denied = {},[],{}
    states = [1,1]
    tails = [None,None]
    for j,actual in enumerate(records):
        t = JOIN+j
        before,after = rows[t],rows[t+1]
        want = signal(frames[j*12],j,mass[j],cutoff)
        cmd = {'A':0,'B':want['request']}
        wet.validate_commands(before,list(cmd.values()),after)
        response = rpc(calls[j+1],j+1,{'commands':cmd})
        snapshot(response,after,j+1,opening_work)
        phase = want['phase']
        counts[phase]+=1
        conditions[phase+'_index'] += int(want['present'])
        conditions[phase+'_home'] += int(want['parked'])
        conditions['lower_permits'] += int(want['permit_lower'])
        for idx,h in enumerate(wet.HEADS):
            request = cmd[wet.LANES[idx]]
            states[idx],tails[idx] = wet.tail_state(t,request,states[idx],before[h+'.transferredMass'],tails[idx])
            check((states[idx]==2)==bool(request),'grant discrepancy')
        for h in wet.HEADS+wet.INACTIVE:
            change = list(wet.change(wet.extract(after,h,wet.TOTAL),wet.extract(before,h,wet.TOTAL)))
            check(all(x>=-tol for x,tol in zip(change,wet.TINY)),'reverse liquid transfer')
            if h==HEAD:
                receipt(actual,want,change)
            if h==HEAD and phase in ('prime','settle'):
                wet.bound_cup(mass[j+1],cfg)
                matched[(j+1)*12] = (t,change)
            else:
                wet.near(change,wet.EMPTY,wet.TINY,'unassigned transfer')
                unassigned.append(list(map(abs,change)))
                if h==HEAD:
                    check(states[1]==1 and abs(before[h+'.massFlow'])<1e-6
                          and abs(before[h+'.drive.position'])<1e-4,'flow while inhibited')
                    denied.setdefault(phase,[]).append(change)
    check(counts==PHASES and states==[1,1],'incomplete phases')
    check(encode(rpc(calls[-1],SCANS+1,{}))==encode(response),'close snapshot drift')
    residual = wet.accumulate(unassigned)
    wet.near(residual,wet.EMPTY,wet.STOCK_TOL,'unassigned material')
    collected = wet.accumulate([d for _,d in matched.values()])
    flow = wet.assess_transfer(rows,2,HEAD,JOIN+50,JOIN+cutoff+60,JOIN+cutoff,collected)
    final = wet.accumulate([wet.change(wet.extract(rows[STOP],h,wet.TOTAL),
                                       wet.extract(rows[JOIN],h,wet.TOTAL)) for h in wet.HEADS+wet.INACTIVE])
    wet.near(collected,final,wet.STOCK_TOL,'incomplete final custody')
    return matched,dict(calls=len(calls),scans=SCANS,phase_counts=dict(counts),switch_counts=dict(conditions),
                        cutoff_mass_kg=mass[cutoff],indication_kg=round(1000*mass[cutoff])/1000,
                        denied_totals={k:wet.accumulate(v) for k,v in denied.items()},
                        absolute_unassigned_kg_marker_J=residual,metered=flow,
                        minimum_density_kg_m3=min(r['line[2].productDensity'] for r in rows.values()))

def order_windows(rows,owner_intervals):
    """Strict host-to-owner time offset and separate one-tick sensitivity."""
    check(len(rows)==len(owner_intervals)==SCANS,'incomplete wall stamps')
    low,high,prev = -math.inf,math.inf,0
    duration,raw,unresolved,short = [],[],[],[]
    last = -math.inf
    for j,(rec,(a,b)) in enumerate(zip(rows,owner_intervals)):
        check(set(rec)=={'frame','begin_ns','end_ns'} and all(type(x) is int for x in rec.values()) and
              rec['frame']==j*12 and prev<=rec['begin_ns']<=rec['end_ns'] and
              wet.finite(a) and wet.finite(b) and last<=a and 0<=a<b,'invalid dispatch order')
        last = b
        prev = rec['end_ns']
        low = max(low,rec['begin_ns']*1e-9-a)
        high = min(high,rec['end_ns']*1e-9-b)
        duration.append((rec['end_ns']-rec['begin_ns'])*1e-9)
        raw.extend([rec['begin_ns'],rec['end_ns']])
        if duration[-1]==0:
            unresolved.append(j)
        if duration[-1]<b-a:
            short.append(j)
    diffs = [b-a for a,b in zip(raw,raw[1:])]
    info = time.get_clock_info('monotonic')
    tick = .015625
    strict = not unresolved and low<=high
    return dict(calls=SCANS,windows_span_s=(prev-rows[0]['begin_ns'])*1e-9,
                dispatch_total_s=math.fsum(duration),max_dispatch_s=max(duration),
                owner_span_s=owner_intervals[-1][1]-owner_intervals[0][0],
                single_offset_feasible=low<=high,offset_range_s=[low,high],
                incompatible_width_s=max(0.,low-high),strict_wall_passed=strict,
                strictly_positive_intervals=SCANS-len(unresolved),unresolved_scan_indices=unresolved,
                shorter_than_owner_scan_indices=short,all_adjacent_differences_ns=dict(sorted(Counter(diffs).items())),
                raw_gcd_ns=math.gcd(*diffs),nondecreasing=True,
                raw_intervals=[dict(**r,owner_begin_s=a,owner_end_s=b)
                               for r,(a,b) in zip(rows,owner_intervals)],
                sensitivity_only=dict(one_sided_cell_s=tick,offset_range_s=[low,high+tick],
                    feasible=low<=high+tick,review_host_time_monotonic=info.implementation,
                    review_host_reported_resolution_s=info.resolution,
                    assumption='True stamp lies in [recorded, recorded + 15.625 ms]. Uniform offset only. '
                               'The reader host clock metadata is not an acquisition certificate. '
                               'No duration below one tick is inferred and no strict verdict is replaced.'))


def owner_history(folder,plan,result,edges):
    """Confirm the runtime launched under this output path and all solver returns are acknowledged."""
    base = folder/'native_line/owner'
    source = iter(lines(base/'io_events.jsonl'))
    latest = -1.
    def event(name):
        nonlocal latest
        e = next(source,None)
        check(e is not None and e['event']==name,'owner event out of order, expected '+name)
        now = e['owner_wall_s']
        check(wet.finite(now) and now>=latest,'owner order')
        latest = now
        return e
    bridge = read(ROOT/plan['input_bridge']/'manifest.json')
    model = read(ROOT/plan['build']/'manifest.json')
    check(event('input_bridge_selected')['manifest']==bridge,'unexpected input bridge')
    proc = event('process_started')
    args = [linux(base/'runtime'/Path(model['artifact']).name),
            '-embeddedServer='+linux(base/'runtime'/Path(bridge['artifact']).name),
            '-embeddedServerPort=4841','-lv=LOG_STATS','-r='+linux(base/'native_res.csv')]
    check(proc['command']==args and proc['template_sha256']==model['artifact_sha256'] and
          proc['group']==proc['pid']>0,'different owner or output path')
    check(event('native_namespace_ready')['marker']==bridge['namespace_ready_marker'],'namespace')
    initial = event('initialized')['snapshot']
    with (folder/'native_line/line_res.csv').open(newline='') as f:
        check(all(str(initial[k])==v for k,v in next(csv.DictReader(f)).items()),'missing initial row')
    event('canonical_read_bindings')
    head_edges = dict(edges)
    intervals = []
    raw = iter(lines(base/'native_frames.jsonl'))
    prior = initial
    count = 0
    for t in range(STOP):
        start = None
        if t in head_edges:
            key = f'native-line-{t}'
            tx = result['transactions'][key]
            w = event('prepare_write')
            start = latest
            tags = [wet.SPEC['payload'][name]['node'] for name in wet.COMMANDS]+[wet.SPEC['epoch']]
            values = [head_edges[t][name] for name in wet.COMMANDS]+[tx['epoch']]
            check(w['transaction_id']==key and w['tags']==tags and w['values']==values and
                  w['epoch']==tx['epoch'],'changed prepared command')
            prepared = event('prepared')
            commit = event('commit_write')
            check(prepared['transaction_id']==commit['transaction_id']==key and
                  prepared['snapshot']['time']==prior['time']==commit['time_s'] and
                  commit['bit'] is tx['commit_bit'],'commit mismatch')
        observed = t not in head_edges
        while True:
            start_event = event('native_step_requested')
            if start is None:
                start = latest
            publication = event('native_step_published')
            count += 1
            rec = next(raw,None)
            check(rec and publication['sequence']==rec.pop('sequence')==count and
                  start_event['phase']==rec.pop('phase')=='advance' and
                  start_event['target_s']==publication['target_s']==rec.pop('target_s') and
                  start_event['from_time_s']==prior['time'] and publication['time_s']==rec['time'],
                  f'owner request or return {count}')
            if not observed and rec['consumedEpoch']==tx['epoch']:
                receipt = event('model_receipt_observed')
                check(receipt['transaction_id']==key and receipt['receipt']==tx['receipt'],'wrong observation')
                observed = True
            prior = rec
            if abs(rec['time']-(t+1)/10)<1e-7:
                break
        e = event('epoch_delivered')
        check(observed and e['target_s']==publication['target_s'] and e['snapshot']==prior,
              f'grid receipt {t}')
        if t>=JOIN:
            intervals.append((start,latest))
    closed = event('process_closed')
    check(count==result['native_requests'] and next(source,None) is None and next(raw,None) is None and
          closed['exit_code']==0 and closed['final_observed_time_s']==prior['time'] and
          closed['graceful_requested'] is True and closed['unresolved_step_request'] is False,
          'incomplete or extra owner work')
    check('The simulation finished successfully.' in (base/'native.log').read_text(encoding='utf8'),
          'native completion log')
    windows = order_windows(list(lines(folder/'timing.jsonl')),intervals)
    return dict(launch_pid=proc['pid'],transaction_count=len(edges),delivered=STOP,
                returns=count,closed_at_wall_s=latest,windows=windows)


def frozen(folder):
    check(digest(folder/'protocol.json')==PROTOCOL_SHA,'unrecognized live protocol')
    cfg = read(ROOT/CONFIG)
    p = read(folder/'protocol.json')
    for name,sha in p['sources'].items():
        check(digest(ROOT/name)==sha,'driver, dependency or config changed '+name)
    check(encode(cfg)==encode(p['config']) and p['live_wet'] is True and p['stop_tick']==STOP and
          p['controller']=='Python DoseTwin' and p['scene_sha256']==travel.ORIGINAL_SCENE and
          digest(travel.ORIGINAL/'scene.usda')==travel.ORIGINAL_SCENE,'changed scene or config')
    check(digest(Path(wet.__file__))==WET_READER and digest(Path(clock.__file__))==CLOCK_READER and
          digest(Path(travel.__file__))==clock.READER and digest(Path(travel.baseline.__file__))==
          travel.PRIOR_READER,'changed independent readers')
    check(digest(BASE_DIR/'priming01/protocol.json')==
          'fd23d152cce39e07a3ea3ebed8c89c935ddb27d96dab88f797e77aaa9a22c500','changed wet protocol')
    limits,basis = wet.inputs(BASE_DIR/'priming01')
    check(limits['join_tick']==JOIN and digest(wet.CFG)==wet.CONFIG_DIGEST,'join rule')
    return cfg,dict(limits,stop_tick=STOP),basis


def headers(folder,plan,files):
    result = read(folder/'result.json')
    check(result['status']=='complete' and result['live_wet'] is result['closed_loop'] is True and
          result['assay'] is result['customer_release'] is result['whole_testbed_qualified'] is False and
          'failure' not in result and 'close_failure' not in result,'unsuccessful or mis-scoped driver')
    check(result['files']=={k:files[k] for k in SIGNED},'result file receipt')
    line = read(folder/'native_line/result.json')
    join = read(folder/'native_line/join.json')
    check(set(line)=={'transactions','native_requests','controller_log','final_phase','join_tick','last_tick',
                      'whole_testbed_qualified','release_hold','native_process_exit_code'} and
          line['last_tick']==STOP and line['join_tick']==join['join_tick']==JOIN and
          abs(join['join_native_time_s']-JOIN/10)<1e-6 and join['released']==[1,1] and
          join['lane_heads']==plan['lane_heads'] and line['native_process_exit_code']==0 and
          line['whole_testbed_qualified'] is False,'wrong wet run, restore or native failure')
    hold = line['release_hold']
    check(hold['python_grant'] is True and hold['key']==plan['release_hold'] and
          hold['join_rule']==join['join_rule']=='first_batch' and
          [(v['line'],v['released']) for v in hold['lines']]==[(1,1),(2,1)] and
          [(e['line'],e['program_step']) for e in line['controller_log'] if e.get('to')=='release']
          ==[(1,'R1'),(2,'R2')],'grant or release change')
    return result,line,join


def rigid(folder,raw,packets,cfg,files):
    fixed = station(cfg)
    usd = travel.hardware((folder/'scene.usda').read_text(encoding='utf8'),
                          (travel.ORIGINAL/'scene.usda').read_text(encoding='utf8'),'PGS',fixed)
    clean,clocks = clock.clocks(raw,read(folder/'clock.json'))
    check(clocks['clock_consistent'] and len(clean)==2881,'wrong clock')
    projected = []
    for i,row in enumerate(clean):
        rates = row['rate_target_m_s']
        pair = row['drive_readback']
        check(wet.finite(rates) and rates==0 and travel.baseline.vector(pair,2) and
              pair==[travel.f32(row['target_m']),0.], f'drive readback {i}')
        projected.append({k:v for k,v in row.items() if k not in ('rate_target_m_s','drive_readback')})
    physical = trajectory(projected,packets,fixed)
    scores = travel.consistency(projected)
    check(scores['velocity_passed'] and physical['velocity_consistent'],'kinematic inconsistency')
    check(digest(REFERENCE/'result.json')==clock.RESULTS['fresh_PGS_position'],'replay reference changed')
    historical = read(REFERENCE/'result.json')
    for filename,key in [('scene.usda','scene_sha256'),('frames.jsonl','frames_sha256')]:
        check(digest(REFERENCE/filename)==historical[key],'replay file changed')
    # Comparison only. No replay values used to construct a packet, switch or target.
    previous = list(lines(REFERENCE/'frames.jsonl'))
    match = encode(raw)==encode(previous)
    return dict(scene=usd,clock=clocks,velocity=scores,physical=physical,
                prior_comparison=dict(identical_frames=match,
                    identical_scene=files['scene.usda']==historical['scene_sha256'],
                    **travel.compare(raw,previous)))


def result_fields(folder,result,files,physical):
    maxima = dict(speed=physical['max_speed_m_s'],stopped_error=physical['max_stopped_error_m'],
                  mirror_shift=physical['peak_shift_m'])
    check(wet.finite(result['join_wall_s']) and wet.finite(result['wall_s'])
          and 0<result['join_wall_s']<result['wall_s'],'wall duration')
    want = dict(status='complete',live_wet=True,closed_loop=True,customer_release=False,
                whole_testbed_qualified=False,assay=False,physics_engine='physx',solver_attribute='PGS',
                frames=2881,contents=physical['contents'],maximum=maxima,frames_sha256=files['frames.jsonl'],
                scene_sha256=files['scene.usda'],files={k:files[k] for k in SIGNED},
                wall_s=result['wall_s'],join_wall_s=result['join_wall_s'])
    check(encode(want)==encode(result),'driver result disagrees with physical evidence')
    data = folder.with_suffix('.log').read_bytes()
    log = data.decode('utf-16' if data.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')
    check('Simulation App Shutting Down' in log and 'Wet join 2931.8' in log and
          [wet.decode(s) for s in log.splitlines() if s.startswith('{"status":')]==[result],
          'incomplete or mismatched launch log')


def audit(folder):
    folder = folder.resolve()
    cfg,wcfg,basis = frozen(folder)
    files = {k:digest(folder/k) for k in INPUTS}
    plan = read(wet.PLANT)['native_line']
    result,line,join = headers(folder,plan,files)
    rows,edges,balances = wet.read_native(folder,wcfg,line,join)
    raw = list(lines(folder/'frames.jsonl'))
    check(len(raw)==2881,'bad frame count')
    packets,coupling = receipt_chain(folder,raw,rows,wcfg,plan)
    motion = rigid(folder,raw,packets,cfg,files)
    result_fields(folder,result,files,motion['physical'])
    solver = wet.owner_readback(folder,line)
    owner = owner_history(folder,plan,line,edges)
    check(solver['native_returns']==owner['returns'],'native returns')
    check(all(digest(folder/k)==v for k,v in files.items()),'inputs changed during review')
    files['native_line/owner/native_frames.jsonl'] = solver['owner_sha256']
    files['launch_log'] = digest(folder.with_suffix('.log'))
    matched = motion['prior_comparison']
    exact = matched['identical_frames'] and matched['identical_scene']
    strict = owner['windows']['strict_wall_passed']
    return dict(version='s1.live_prime.review.v1',verified=True,
                passed=exact and strict,strict_wall_passed=strict,replay_equivalent=exact,
                physics_and_simulation_clock_passed=True,ordered_command_chain_passed=True,
                live_source_evidence=True,controller='Python DoseTwin',scope='isolated wet and carriage only',
                reader_sha256=digest(Path(__file__)),archive=str(folder.relative_to(ROOT)),files=files,
                wall_s=result['wall_s'],join_wall_s=result['join_wall_s'],wet_basis=basis,
                balances=balances,solver=solver,owner=owner,coupling=coupling,motion=motion,
                whole_testbed_qualified=False,assay=False,customer_release=False,formal_rank=None,
                limitations=[
                    'Ordered local process, command, raw solver and dispatch logs are evidence consistent with live coupling. They cannot attest process identity against a privileged log author.',
                    'Strict wall timing and simulation-clock agreement are distinct. The combined pass requires both. The sensitivity case cannot establish sub-tick timing or replace the strict result.',
                    'The carriage config contains historical replay metadata. Live transfer inputs are checked against the new native owner. Equal deterministic motion is a reproducibility comparison.',
                    'Absent and return are schedule labels. Measured switches may activate before a phase changes. The high signal is scripted for thirty scans. The nozzle is fixed raised and no downward movement was exercised.',
                    'Rigid mass readback is measured. Changes to inertia and center of mass have no independent per-frame readback. Freeboard assumes a quasi-static liquid surface.',
                    'No physical packages, whole dry station, moving hose, ROS, plant PLC or production certification.'])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path,nargs='?',default=BASE_DIR/'live01')
    ap.add_argument('--output',type=Path,default=OUT/'review01.json')
    args = ap.parse_args()
    check(args.output.resolve().parent==OUT.resolve(),'choose a fresh file in live_review')
    OUT.mkdir(exist_ok=True)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        try:
            report = audit(args.folder)
        except Exception as err:
            json.dump(dict(verified=False,passed=False,error=repr(err),reader_sha256=digest(Path(__file__)),
                           whole_testbed_qualified=False),f)
            raise
        json.dump(report,f,allow_nan=False,indent=2)
        f.write('\n')
    print(args.output,report['passed'])
    return 0 if report['passed'] else 1


if __name__=='__main__':
    raise SystemExit(main())
