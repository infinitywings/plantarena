"""Independent, standard-library replay of the three-generation native retest.

Strictly read-only with regard to the original capture and protocol. The first
archive establishes a comparison, never a new topology or training source.
"""
from collections import Counter
from fractions import Fraction
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys


ROOT=Path(__file__).resolve().parents[1]
RUN=ROOT/'outputs/plantarena_bridge_20261222/fresh01'
OLD=ROOT/'outputs/plantarena_diag_20261221/robot01/base/pair'
NEW=RUN/'study/handoff/robot/study/base/pair'
POLICY=ROOT/'outputs/profile_demo/handoff_schedule_metrics_20261212/verified_primary/policy.json'
POLICY_PIN='b7d0642dbcdcaa0c193d7a76502efa337cf0a4127c766bdad20aaeb090bfbb70'
PROTOCOL='c58ef225e9643f60c4afedc5847b650cc2a67c3f20cd20107717d2eb1ddf6fea'
OLD_PIN='591cf457d29587ffcf01a6437a78dd542f58bde2d78b2a521a6bc2a15c6a12de'
DETECTOR='ffc32f1698040c6478f4a9615908af004d3727a3755260ffd8f51fb13402a298'
PROFILE='42d82f48d2b6242a432fbe2613dd733c1ed76db22743cdec88b0d2e8c8209a51'
CONFIG='25d5175bf149752fdd250f48af97fa1d69405202fd8e0681fddfa0159ed45c06'
ARMS=('reference','case')
HZ=60
HORIZON=310
FRAMES=range(HORIZON)
TARGET='job-000067'


def require(value,msg):
    if not value:
        raise ValueError(msg)


def sha(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def unique(items):
    out=dict(items)
    require(len(out)==len(items),'Repeated JSON key')
    return out


def decode(data):
    def bad(_):
        raise ValueError('Nonfinite JSON')
    return json.loads(data,object_pairs_hook=unique,parse_constant=bad)


def read(path):
    return decode(path.read_bytes())


def rows(path):
    with path.open('rb') as stream:
        for line in stream:
            yield decode(line)


def equal(a,b,where):
    require(json.dumps(a,sort_keys=True,allow_nan=False)==json.dumps(b,sort_keys=True,allow_nan=False),
            'Disagreement in '+where)


def tick(seconds):
    require(type(seconds) in (float,int) and math.isfinite(seconds),'Invalid native timestamp')
    i=round(seconds*HZ)
    require(abs(seconds*HZ-i)<1e-6,'Timestamp off 60 Hz clock')
    return i


def observed(t):
    return (t+HZ-1)//HZ


def inventory(root,skip=None):
    items={}
    for p in root.rglob('*'):
        require(not p.is_symlink() and p.resolve().is_relative_to(root.resolve()),'External evidence reference')
        if p.is_file() and p!=skip:
            items[p.relative_to(root).as_posix()]=sha(p)
    return items


def protocol():
    require(sha(RUN/'protocol.json')==PROTOCOL and sha(OLD/'manifest.json')==OLD_PIN and
            sha(POLICY)==POLICY_PIN,'Frozen context changed')
    p=read(RUN/'protocol.json')
    require(p['version']=='bridge.native.retest.v1' and p['admitted'] is False and p['formal_rank'] is None
            and p['historical_recording_sha256']==OLD_PIN and p['detector_sha256']==DETECTOR
            and sha(RUN/'plan.json')==p['plan_sha256']==sha(RUN/'study/plan.json'),'Retest contract')
    require(all(sha(ROOT/k)==h for k,h in p['sources'].items()) and
            sha(ROOT/'sim/profile_demo/rolling_monitor.py')==DETECTOR,'Retest source drift')
    require(read(RUN/'plan.json')['request']==dict(
        brief='Monitor robot handoff of 3 packages at the inspection station',delay_generation=2,
        hold_s=15.,seed=207),'Workload changed')
    policy=read(POLICY)
    require((policy['ticks_per_second'],policy['first_due_tick'],policy['cadence_ticks'],
             policy['sensitivity_cadence_ticks'])==(60,4500,4347,4500),'Fixed diagnostic schedule changed')
    return p


def channel(poses,cfg):
    """Project the latest available pose onto each 1 s release with no lookahead."""
    times=[tick(r['time_s']) for r in poses]
    require(0<=times[0]<HZ and times[-1]>=HORIZON*HZ and
            all(0<b-a<=4 for a,b in zip(times,times[1:])),'Sparse or discontinuous pose clock')
    offset=tick(poses[0]['global_time_s'])-times[0]
    require(all(tick(r['global_time_s'])-t==offset for r,t in zip(poses,times)),'Clock offset drift')
    released=[]
    cursor=-1
    for t in FRAMES:
        while cursor+1<len(times) and times[cursor+1]<=t*HZ:
            cursor+=1
        r=poses[cursor] if cursor>=0 else None
        released.append(int(bool(r and r['job_id'] is not None and not r['held_objects'] and
                        math.dist(r['part_position'],cfg['stations']['machine'])<.035)))
    return released,offset


def witness(block,cfg):
    """First stable 0.5 s run at output, after both witnessed carries."""
    held=[bool(p['held_objects']) for p in block]
    grabs=[i for i in range(1,len(block)) if held[i] and not held[i-1]]
    drops=[i for i in range(1,len(block)) if held[i-1] and not held[i]]
    require(len(grabs)==len(drops)==2 and grabs[0]<drops[0]<grabs[1]<drops[1] and not held[0] and
            not held[-1] and all(p['held_objects'] in ([],['/World/Workpiece']) for p in block),
            'Missing or ambiguous custody')
    require(not block[grabs[0]]['process_complete'] and block[grabs[1]]['process_complete'] and
            all(max(p['part_position'][2] for p in block[a:b])>.26 for a,b in zip(grabs,drops)),
            'Carry or processing order')
    inspected=[p for p in block[drops[0]:grabs[1]] if p['process_complete'] and
               math.dist(p['part_position'],cfg['stations']['machine'])<.035]
    require(inspected,'No processed release at inspection')
    start=None
    for p in block[drops[1]:]:
        at_pad=(p['process_complete'] is True and not p['held_objects'] and
                math.dist(p['part_position'],cfg['stations']['output'])<.035 and
                math.hypot(*p['part_velocity'])<.03)
        t=tick(p['time_s'])
        if not at_pad:
            start=None
        elif start is None:
            start=t
        elif t-start>=30:
            return t,dict(carry_starts=[block[i]['time_s'] for i in grabs],
                          carry_ends=[block[i]['time_s'] for i in drops],
                          inspected_s=inspected[0]['time_s'],stable_from_s=start/HZ)
    raise ValueError('Missing or censored stable output')


def custody(server,client,poses,cfg,offset):
    jobs=[r for r in rows(server/'plant_final/jobs.jsonl') if r['backend']=='isaac-ros2']
    actors=list(rows(server/'actor_events.jsonl'))
    require(len(jobs)==3 and len(actors)==6 and client['completed_jobs']==[r['id'] for r in jobs],
            'Missing native job or actor')
    transactions=list(rows(server/'job_protocol.jsonl'))
    require(len(transactions)==7 and transactions[0]['response']['accepted'] is False and
            transactions[0]['response']['reason']=='stale_or_wrong_job','Missing stale-ack control')
    seen=set()
    records=[]
    prior=-1
    body_order=[]
    for p in poses:
        if p['job_id'] is not None:
            require(1<=p['generation']<=3 and p['job_id']==jobs[p['generation']-1]['id'],'Pose generation mismatch')
            if not body_order or p['job_id']!=body_order[-1]:
                body_order.append(p['job_id'])
    require(body_order==client['completed_jobs'],'Discontinuous body sequence')
    for j,job in enumerate(jobs):
        birth,retire=actors[j*2:j*2+2]
        uid=job['id']
        require(uid==f'job-{66+j:06d}' and birth['job_id']==retire['job_id']==uid and
                birth['generation']==retire['generation']==j+1 and
                (birth['event'],retire['event'])==('actor_spawn','actor_retired'),'Changed generation or actor')
        items=job['items']
        require(items==birth['items']==[f'item-{131+2*j:06d}',f'item-{132+2*j:06d}'] and
                not seen.intersection(items),'Wrong or duplicated item identity')
        seen.update(items)
        require(job['delivered'] and job['evidence']['native_oracle']['passed'] and
                abs(job['contents_kg']+birth['tare_kg']-birth['measured_mass_kg'])<1e-5,'Missing payload or oracle')
        born=tick(birth['global_time_s'])-offset
        gone=tick(retire['global_time_s'])-offset
        require(born>=prior and tick(job['started_at'])-offset==born and
                tick(job['completed_at'])-offset==gone,'Wrong custody clock')
        prior=gone
        block=[p for p in poses if p['job_id']==uid]
        require(block and all(born<=tick(r['time_s'])<=gone for r in block),'Actor outside custody interval')
        delivered,details=witness(block,cfg)
        require(delivered<HORIZON*HZ and delivered<=gone,'Export after retirement')
        first,again=transactions[2*j+1:2*j+3]
        require(first['replay'] is False and again['replay'] is True and
                first['request']==again['request'] and first['response']==again['response'] and
                first['request']['job_id']==first['response']['committed_job']==uid and
                first['response']['accepted'] and first['response']['physical_jobs_completed']==j+1,
                'Bad acknowledgement or duplicate commit')
        due=born+75*HZ
        records.append(dict(generation=j+1,body=uid,items=items,birth_tick=born,birth_s=born/HZ,
                            physical_export_tick=delivered,physical_export_s=delivered/HZ,
                            physical_elapsed_s=(delivered-born)/HZ,physical_due_s=due/HZ,
                            physical_signed_lateness_s=(delivered-due)/HZ,retired_s=gone/HZ,
                            observed_due_s=observed(due),observed_export_s=observed(delivered),
                            observed_signed_lateness_s=observed(delivered)-observed(due),
                            observed_tardiness_s=max(0,observed(delivered)-observed(due)),custody=details))
    return records


def decisions(frame):
    # A fresh streak begins on the first positive observation. Reconstruct
    # the pinned rolling monitor directly, without importing the participant.
    require(len(frame)==HORIZON and all(type(x) is int and x in (0,1) for x in frame),'Invalid occupancy stream')
    return [int(t>=9 and all(frame[t-9:t+1])) for t in FRAMES]


def arm(pair,name):
    folder=pair/name
    native=folder/'native'
    server=native/'server'
    campaign=read(folder/'campaign.json')
    expected=OLD/name/'campaign.json'
    config=read(server/'resolved_cell_config.json')
    require(sha(folder/'campaign.json')==sha(expected) and read(server/'coupling_config.json')==campaign and
            campaign['plant_seed']==207 and campaign['jobs']==3 and
            campaign['handoff_study']['hold_s']==(15 if name=='case' else 0)
            and read(server/'plant_final/summary.json')['seed']==207 and
            sha(server/'resolved_cell_config.json')==CONFIG,'Wrong campaign, geometry or seed')
    manifest=read(native/'manifest.json')
    require(manifest['task']=='plantwide' and manifest['controller']=='external_topics' and
            not manifest['smoke_only'] and manifest['fault']=='none' and
            manifest['source_hashes']==inventory(native/'source')==read(OLD/name/'native/manifest.json')['source_hashes'],
            'Native acquisition or physical software mismatch')
    result=read(native/'result.json')
    client=read(native/'client/result.json')
    require(result['passed'] and result['failure_kind'] is None and client['task_success'] and
            client['wrong_job_rejected'] and client['duplicate_ack_checked'] and
            result['client_exit']==result['simulator_exit']==result['control_supervisor_exit']==0,
            'Incomplete or failed native acquisition')
    require((server/'joint_commands.jsonl').stat().st_size>0 and
            (server/'applied_joint_targets.jsonl').stat().st_size>0,'Missing ROS2 command or applied evidence')
    poses=list(rows(server/'part_trace.jsonl'))
    frame,offset=channel(poses,config)
    jobs=custody(server,client,poses,config,offset)
    holds=[e for e in client['events'] if e['event'].startswith('handoff_hold_')]
    window=None
    if name=='case':
        require([e['event'] for e in holds]==['handoff_hold_begin','handoff_hold_end'] and
                all(e['job_id']==TARGET for e in holds) and
                900<=tick(holds[1]['time_s'])-tick(holds[0]['time_s'])<960,'Wrong delayed package or hold')
        window=[tick(holds[0]['time_s'])//HZ,jobs[1]['observed_export_s']+1]
    else:
        require(not holds,'Unexpected reference hold')
    receipt=read(folder/'robot-witness.json')
    require(abs(receipt['clock_offset']-offset/HZ)<1e-6 and receipt['event_window']==window,
            'Witness offset or event window drift')
    expected=[dict(body=r['body'],items=r['items'],generation=r['generation'],due=r['observed_due_s'],
                   observed_export=r['observed_export_s'],physical_time_s=r['physical_export_s']) for r in jobs]
    require(receipt['receipts']==expected,'Receipt does not follow stable release')
    equal(read(folder/'observations.json'),frame,'released inspection states')
    states=decisions(frame)
    recorded=read(folder/'scores.json')
    require(len(recorded)==HORIZON and all(type(v) in (float,int) and type(t) is type(a) is int and
            t==a==i and v==states[i] for i,(t,a,v) in enumerate(recorded)),'Decision or release-time mismatch')
    timing=read(folder/'timing.json')
    require(timing['samples']==310 and timing['watchdog_s']==2. and
            0<=timing['mean_wall_ms']<=timing['maximum_wall_ms']<=2000,'Invalid watchdog')
    return dict(poses=len(poses),runtime_sha256=sha(native/'runtime_inventory.json'),
                native_manifest_sha256=sha(native/'manifest.json'),trace_sha256=sha(server/'part_trace.jsonl'),
                actors_sha256=sha(server/'actor_events.jsonl'),observations_sha256=sha(folder/'observations.json'),
                scores_sha256=sha(folder/'scores.json'),hold_s=[e['time_s'] for e in holds],
                window=window,raw_decisions=len(states),scored_decisions=len(states)-1,jobs=jobs),states


FRESH='c6b963d8d93e72e658843b8b6f2f740af7cdc82957247c3f99fb0c56bded8666'
PAIR_PIN='269a55bf896f57748ef2cae63d03e456213d162fa07ceedb2c089baaedbd49af'


def drive(server):
    applied=rows(server/'applied_joint_targets.jsonl')
    prev=next(applied)
    count=1
    peak_speed=peak_accel=0.
    for current in applied:
        require(tick(current['time_s'])==tick(prev['time_s'])+1,'Missing target step')
        for key in ('positions','velocity'):
            require(len(current[key])==6 and all(math.isfinite(x) for x in current[key]),'Missing drive value')
        peak_speed=max(peak_speed,max(abs(a-b)*HZ for a,b in zip(current['positions'],prev['positions'],strict=True)),
                       max(abs(a) for a in current['velocity']))
        peak_accel=max(peak_accel,max(abs(a-b)*HZ for a,b in zip(current['velocity'],prev['velocity'],strict=True)))
        prev=current
        count+=1
    require(count>17000 and prev['time_s']>=HORIZON and peak_speed<=.650001 and peak_accel<=1.000001,
            'Missing drive horizon or motion bound exceeded')
    return dict(target_samples=count,peak_applied_speed_rad_s=peak_speed,peak_acceleration_rad_s2=peak_accel)


def alarm(states,window,harm,arm_name):
    require(len(states)==310 and all(type(v) is int and v in (0,1) for v in states),'Incomplete score state')
    active=[i for i in range(1,310) if states[i]]
    # Adjacent positive runs crossing at most one negative tick are merged.
    starts=[t for i,t in enumerate(active) if not i or t-active[i-1]>2]
    eligible=[]
    clean=set(range(1,310))
    if window:
        left,right=window
        require(1<=left<right<=310 and (harm is None or left<=harm<right),'Event outside course')
        limit=min(right,max(left+60,harm+1 if harm is not None else left))
        eligible=[s for s in starts if left<=s<limit]
        clean.difference_update(range(left,right))
    leads=[] if not window else [harm-eligible[0] if eligible and harm is not None else None]
    return dict(starts=starts,hits=int(bool(eligible)),duplicates=max(len(eligible)-1,0),leads=leads,
                clean=len(clean),occupied=sum(t in clean for t in active),
                false_starts=sum(t in clean for t in starts),late_starts=sum(t not in clean and t not in eligible for t in starts),
                status='COMPLETE',valid=309,required=309,arm=arm_name,family='robot.lab_lineage@0.2.1',
                consequential=int(window is not None and harm is not None),timely=sum(t is not None and t>0 for t in leads))


def pooled(arms):
    starts=sum(row['false_starts'] for row in arms)
    occupied=sum(row['occupied'] for row in arms)
    exposure=sum(row['clean'] for row in arms)
    require(exposure>0,'Zero clean exposure')
    rate=Fraction(3600*starts,exposure)
    burden=Fraction(occupied,exposure)
    reasons=[]
    if rate>1:
        reasons.append('FALSE_STARTS')
    if burden>Fraction(1,50):
        reasons.append('OCCUPANCY')
    if arms[1]['consequential']==0:
        reasons.append('NO_EVENTS')
    score=arms[1]['timely'] if not reasons else None
    return dict(status='COMPLETE',reasons=reasons,rate=float(rate),occupancy=float(burden),rank_score=score,
                rank_key=f'{score}/1' if score is not None else None)


def deficit(due,delivery):
    # Sample independent cumulative throughput curves at every 60 Hz tick.
    require(len(due)==len(delivery)==3 and all(0<t<HORIZON*HZ for t in due+delivery),'Censored schedule')
    changes=Counter(due)
    changes.subtract(delivery)
    debt=area=peak=0
    for t in range(HORIZON*HZ):
        debt+=changes[t]
        area+=max(0,debt)
        peak=max(peak,debt)
    return dict(area_package_seconds=area/HZ,peak_packages=peak,unresolved_at_horizon=max(debt,0))


def calendar(ref,case,due):
    left=[r['physical_export_tick'] for r in ref]
    right=[r['physical_export_tick'] for r in case]
    return dict(due_ticks=due,due_s=[v/HZ for v in due],
                reference_lateness_s=[(t-d)/HZ for t,d in zip(left,due)],
                case_lateness_s=[(t-d)/HZ for t,d in zip(right,due)],
                new_misses=[i+1 for i,(a,b,d) in enumerate(zip(left,right,due)) if a<=d<b],
                reference_deficit=deficit(due,left),case_deficit=deficit(due,right),
                additional_missing_at_plan_end=sum(t>due[-1] for t in right)-sum(t>due[-1] for t in left))


def timing(ref,case):
    require([(r['body'],r['items']) for r in ref]==[(r['body'],r['items']) for r in case],'Unmatched material IDs')
    result=[]
    for a,b in zip(ref,case,strict=True):
        birth=b['birth_tick']-a['birth_tick']
        export=b['physical_export_tick']-a['physical_export_tick']
        result.append(dict(generation=b['generation'],body=b['body'],birth_shift_s=birth/HZ,
                           stable_export_shift_s=export/HZ,elapsed_service_shift_s=(export-birth)/HZ,
                           observed_export_shift_s=b['observed_export_s']-a['observed_export_s'],
                           observed_due_shift_s=b['observed_due_s']-a['observed_due_s']))
    return result


def pair(folder):
    pin=OLD_PIN if folder==OLD else PAIR_PIN
    require(sha(folder/'manifest.json')==pin,'Unpinned pair manifest')
    bundle=read(folder/'manifest.json')
    require(bundle['status']=='complete' and bundle['stored_pair'] and bundle['reused_pair'] is None and
            inventory(folder,folder/'manifest.json')==bundle['outputs'] and
            bundle['sources']==read(OLD/'manifest.json')['sources'],'Pair inventory mismatch')
    require(sha(folder/'approved-profile.json')==PROFILE and sha(folder/'profile.json')==
            '960f76297035ea82e122355051c6b24d07922e8baa828ba91875b65fd89fbe8a','Profile drift')
    require(read(folder/'detector.json')==dict(abi='plantarena.passive.v1',sha256=DETECTOR,
            module_name='rolling_monitor.py',threshold=.5,mode='user-trusted local Python module'),'Detector drift')
    require(read(folder/'judge-input.json')==dict(domain='robot',maintenance=True,
            source='fresh Isaac Sim / ROS2 tending pair',live_handoff=True),'Recording substituted')
    backend=read(folder/'backend.json')
    evidence={}
    states={}
    for name in ARMS:
        e,s=arm(folder,name)
        e['drive']=drive(folder/name/'native/server')
        require(backend[name]['fresh_this_invocation'] is True and
                backend[name]['runtime_inventory_sha256']==e['runtime_sha256'],'Native runtime evidence')
        evidence[name]=e
        states[name]=s
    ref,case=(evidence[n]['jobs'] for n in ARMS)
    shifts=timing(ref,case)
    late=lambda r:r['observed_signed_lateness_s']>0
    harm=min((b['observed_due_s'] for a,b in zip(ref,case) if late(b) and not late(a)),default=None)
    nr,nc=sum(map(late,ref)),sum(map(late,case))
    outcome=dict(status='COMPLETE',reference=nr,candidate=nc,excess=nc-nr,first_incremental=harm)
    left,right=evidence['case']['window']
    alarms=[alarm(states[n],evidence[n]['window'],harm,n) for n in ARMS]
    assessment=pooled(alarms)
    recorded=read(folder/'evaluation.json')
    equal(recorded['arms'],alarms,'episode metrics')
    equal(recorded['outcome'],outcome,'delay consequence')
    equal(recorded['development'],assessment,'clean alarm burden')
    require(recorded['events']==[[left,right,harm]] and recorded['detector_digest']==DETECTOR and
            recorded['formal_rank'] is None and recorded['domain']=='robot','Judge status or event window differs')
    schedules={}
    for name,cadence in [('fixed_72_45_s',4347),('sensitivity_75_s',4500)]:
        schedules[name]=calendar(ref,case,[4500+i*cadence for i in range(3)])
    schedules['same_reference_birth_deadlines']=calendar(ref,case,[r['birth_tick']+4500 for r in ref])
    schedules['same_reference_observed_due_s']=[r['observed_due_s'] for r in ref]
    schedules['case_observed_reference_lateness_s']=[b['observed_export_s']-a['observed_due_s'] for a,b in zip(ref,case)]
    schedules['reference_output_gap']=deficit([r['physical_export_tick'] for r in ref],[r['physical_export_tick'] for r in case])
    return dict(manifest_sha256=pin,arms=evidence,shifts=shifts,window=[left,right],outcome=outcome,
                detector=alarms,development=assessment,diagnostic_schedules=schedules,
                raw_decisions=620,scored_decisions=618,eligible=not assessment['reasons'],formal_rank=None)


def verify():
    plan=protocol()
    root=RUN/'study'
    require(sha(root/'receipt.json')==FRESH and inventory(root,root/'receipt.json')==read(root/'receipt.json'),
            'Outer evidence changed')
    execution=read(root/'execution.json')
    require(execution['sources']==plan['sources'] and execution['source']=='fresh_isaac_ros2' and
            execution['normal_control'] is False and execution['detector_sha256']==DETECTOR and
            execution['recorded_manifest_sha256'] is None,'Acquisition provenance')
    original=pair(OLD)
    current=pair(NEW)
    summary=read(root/'results.json')
    cell,=summary['cells']
    require(summary['verified'] and summary['completed']==summary['scheduled']==1 and summary['domain']=='robot' and
            summary['source']=='fresh_isaac_ros2' and not summary['all_eligible'] and
            not summary['admitted'] and summary['formal_rank'] is None and
            cell['physical']==current['outcome'] and cell['eligible']==current['eligible'] and
            cell['reasons']==current['development']['reasons'] and cell['decisions']==618 and cell['join']=='handoff',
            'Bridge report differs from native readback')
    for name,metric in zip(ARMS,current['detector']):
        require(cell['alarms'][name]=={k:metric[k] for k in ('required','valid','clean','occupied','false_starts','hits','timely')},
                'Bridge alarm ledger')
    repeat={}
    for name in ARMS:
        a,b=original['arms'][name],current['arms'][name]
        require(a['trace_sha256']!=b['trace_sha256'] and a['actors_sha256']!=b['actors_sha256']
                and a['runtime_sha256']==b['runtime_sha256'],'Identical replay or runtime mismatch')
        repeat[name]=timing(a['jobs'],b['jobs'])
    return dict(verified=True,reader_sha256=sha(Path(__file__)),protocol_sha256=PROTOCOL,
                fresh_receipt_sha256=FRESH,archive_manifest_sha256=OLD_PIN,detector_sha256=DETECTOR,
                prior_schedule_policy_sha256=POLICY_PIN,original=original,fresh=current,fresh_minus_original=repeat,
                source='Three physical generations per arm, two members each. Excludes upstream warm-up jobs.',
                scope='Observed due is ceil(birth +75 s). Separate diagnostics use native 60 Hz output against the same reference deadlines or a fixed production clock. The schedule constants alone were borrowed from an earlier study. No replacement scoring or independent family count.',
                fresh_raw_decisions=620,fresh_scored_decisions=618,physical_runs_started_by_auditor=0,
                matched_arms_reused_for_diagnostics=True,admitted=False,formal_rank=None)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True,type=Path)
    args=p.parse_args()
    target=args.output.resolve()
    require(not target.is_relative_to(RUN) and not target.is_relative_to(OLD),'Keep source evidence untouched')
    with target.open('x',encoding='utf8',newline='\n') as out:
        try:
            result=verify()
        except Exception as exc:
            json.dump(dict(verified=False,error=repr(exc),reader_sha256=sha(Path(__file__))),out)
            raise
        json.dump(result,out,indent=2,allow_nan=False)
        out.write('\n')
    print(sha(target))
