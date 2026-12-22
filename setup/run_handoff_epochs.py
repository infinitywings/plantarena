"""Preregister, run or recheck the controlled seed-203 ROS2 handoff timing pilot.

All input files are derived from fixed project resources. The PowerShell
entry point serializes native acquisitions with the other plant studies.
"""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'setup'),str(ROOT)]
import audit_handoff_barrier as audit
from sim.robotcell.handoff_start import OPTION
from sim.profile_demo.native_handoff import HandoffSettings
from sim.profile_demo.schedule_metrics import compare, tick, read_rows
from sim.profile_demo.study_fairness import check, digest, identity, inventory, read
from sim.profile_demo.pilot_profile import put

POOL = ROOT/'outputs/plantarena_epoch_20261222'
PHASE = ROOT/'docs/evidence/plantarena-schedule-20261222'
PROTOCOL = ROOT/'docs/research/HANDOFF_EPOCH_CONTROL_20261222_EN.md'
WORK = HandoffSettings(jobs=3,delay_generation=2,hold_s=6.,seed=203)
SEQUENCE = ('sync_ref','sync_hold','ordinary_hold','ordinary_ref')
CASES = tuple('a_'+s for s in SEQUENCE)+tuple('b_'+s for s in reversed(SEQUENCE))


def config(tag):
    check(tag in CASES,'Unexpected experiment arm')
    obj=WORK.campaign(tag.endswith('_hold'))
    if '_sync_' in tag:
        obj.update(handoff_start=OPTION.copy())
    return obj


def source_set():
    names=['setup/run_robotcell.py','setup/robot_runtime_inventory.py','setup/robot_runtime.ps1',
           'sim/materialflow/wet_display.py']
    for module in ('robotcell','plantwide','batchline'):
        names.extend(p.relative_to(ROOT).as_posix() for p in (ROOT/'sim'/module).glob('*.py'))
    names.extend(p.relative_to(ROOT).as_posix() for p in (ROOT/'configs/robot').rglob('*.*') if p.is_file())
    names.extend('configs/scenarios/'+name for name in ('batchline_v1.json','plantwide_runtime_v1.json','plantwide_cip_v1.json'))
    return {k:digest(ROOT/k) for k in sorted(names)}


def design():
    check(digest(PROTOCOL)=='26d77aadc49a67cbb30a951d836c1ed46813c8446881301ff327b6ceff46883a',
          'Timing design changed')
    check(digest(PHASE/'phase/panel02.json')=='63ae960bafb5604db92fa97805f1c97b53414c14eac63d56bf0a59d9a41eaa1c'
          and digest(PHASE/'epochs/review01.json')=='6bffbe5dd940a531f5cc7a86f362b3c3e97a9e0ab881dd25430c01853042a5dc',
          'Historical timing review changed')
    prior=read(PHASE/'phase/panel02.json')
    check(prior['summary']['exact_endpoint_ready_and_unheld']==66 and
          prior['reader_sha256']==digest(Path(audit.__file__)) and prior['tick']==OPTION['tick'],
          'Readiness screen differs from registered control')
    sources=source_set()
    settings={tag:config(tag) for tag in CASES}
    old=ROOT/'outputs/profile_demo/handoff_profile_sweep_20261211/s203_short/pair'
    for arm, tag in [('reference','ordinary_ref'),('case','ordinary_hold')]:
        check(read(old/arm/'campaign.json')==WORK.campaign(tag.endswith('_hold')),'Changed ordinary configuration')
    extra=['setup/run_handoff_epochs.py','setup/launch_handoff_epochs.ps1','setup/runtime_lock.ps1',
           'setup/audit_handoff_barrier.py','sim/profile_demo/native_handoff.py','sim/profile_demo/schedule_metrics.py',
           'sim/profile_demo/study_fairness.py','sim/profile_demo/pilot_profile.py']
    return dict(version='plantarena.handoff_timing_pilot.v1',protocol_sha256=digest(PROTOCOL),
                order=list(CASES),runs=settings,source_hashes=sources,other_hashes={k:digest(ROOT/k) for k in extra},
                calendars=[[4500,8847,13194],[4500,9000,13500]],start_tick=721,ticks_per_second=60,
                observation='Physical input at fixed dispatch and pre-hold as-of occupancy. Preserve both calendar outcomes.',
                intervention='First HOME dispatch gate only for sync runs. No clock or pose reset.',
                attempts_per_arm=1,registered_arms=8,detector_invocations=0,admitted=False,formal_rank=None)


def register(folder):
    protocol=design()
    folder.mkdir(parents=True,exist_ok=False)
    for tag,settings in protocol['runs'].items():
        put(folder/(tag+'.json'),settings)
    put(folder/'protocol.json',protocol)
    return digest(folder/'protocol.json')


def approved(folder,pin):
    check(digest(folder/'protocol.json')==pin,'External registration differs')
    protocol=read(folder/'protocol.json')
    check(identity(protocol)==identity(design()),'Source set or protocol changed')
    for tag,settings in protocol['runs'].items():
        check(identity(settings)==identity(read(folder/(tag+'.json'))),'Workload override')
    return protocol


def observed_times(root,phase):
    data=read(root/'server/resolved_cell_config.json')
    cfg=read(root/'server/coupling_config.json')
    records=read_rows(root/'server/cell_events.jsonl')
    inspections=[tick(x['time_s']) for x in records if x['event']=='process_complete']
    check(len(inspections)==3,'Missing target inspection')
    cutoff=inspections[1]
    client=read(root/'client/result.json')
    moves=client['events']
    holds=[x for x in moves if x['event'].startswith('handoff_hold_')]
    picks=[x for x in moves if x['event']=='motion_started' and x['name']=='machine_pick']
    check(len(picks)==3 and all(x['job_id']==j for x,j in zip(picks,client['completed_jobs'],strict=True)),
          'Workpiece and pickup dispatch differ')
    target=client['completed_jobs'][1]
    delay=tick(picks[1]['time_s'])-cutoff
    if cfg['handoff_study']['hold_s']:
        check([x['event'] for x in holds]==['handoff_hold_begin','handoff_hold_end'] and
              all(x['job_id']==target for x in holds) and tick(holds[0]['time_s'])==cutoff
              and tick(holds[1]['time_s'])==cutoff+delay and 360<=delay<420,'Hold receipt')
    else:
        check(not holds and delay==0,'Unexpected delay on reference')
    poses=read_rows(root/'server/part_trace.jsonl')
    check(cfg['jobs']==WORK.jobs and cfg['plant_seed']==WORK.seed
          and cfg['handoff_study']['end_tick']==WORK.end_tick
          and cfg['handoff_study']['delay_generation']==WORK.delay_generation,
          'Horizon, enrollment or timing target changed')
    frames=[]
    i=0
    for t in range(WORK.end_tick):
        while i<len(poses) and tick(poses[i]['time_s'])<=t*60:
            i+=1
        p=poses[i-1] if i else None
        frames.append(int(bool(p and p['job_id'] and not p['held_objects'] and
                      math.dist(p['part_position'],data['stations']['machine'])<data['inspection']['position_tolerance_m'])))
    final=read(root/'server/integrated_result.json')
    check(max(map(abs,final['plant_balance']['relative']))<1e-6 and abs(final['dry_packaging']['residual_kg'])<1e-9
          and final['clock_lag_min_s']>-1e-6 and final['clock_lag_max_s']<.100001,'Accounting or clock failure')
    actors=read_rows(root/'server/actor_events.jsonl')
    births=[x for x in actors if x['event']=='actor_spawn']
    check(len(births)==3 and [x['job_id'] for x in births]==client['completed_jobs'],'Wrong workpiece')
    ids=[[x['job_id'],x['items'],x['requested_mass_kg']] for x in births]
    return dict(phase,inspection_tick=cutoff,measured_hold_ticks=delay,ids=ids,public=frames,
                runtime=digest(root/'runtime_inventory.json'),geometry=digest(root/'server/resolved_cell_config.json'),
                balance=final['plant_balance']['relative'])


def arm(root,tag,protocol):
    native=root/tag
    m=read(native/'manifest.json')
    check(m['source_hashes']==protocol['source_hashes']==inventory(native/'source','_none_'),
          'Different native sources or snapshots')
    check(m['plant_seed_override'] is None and m['jobs_override'] is None and
          read(native/'server/coupling_config.json')==protocol['runs'][tag],'Native settings drift')
    if '_sync_' in tag:
        review=audit.audit_native(native)
        data=review['observed']
        check(data['barrier']['verified'] and data['home']==721,'Startup gate incomplete')
    else:
        data=audit.physical(native,False)
        check(data['barrier'] is None,'Barrier entered the comparison arm')
    check(data['first_birth']==7 and len(data['exports'])==WORK.jobs,'Unexpected job count or epoch')
    return dict(tag=tag,manifest=digest(native/'manifest.json'),files=inventory(native,'_none_'),
                observed=observed_times(native,data),admitted=False,formal_rank=None)


def pairing(a,b,calendars):
    check(a['ids']==b['ids'] and a['geometry']==b['geometry'] and a['runtime']==b['runtime'],
          'Unmatched actor identity, geometry or runtime')
    cut=min(a['inspection_tick'],b['inspection_tick'])
    diff=[t for t,(x,y) in enumerate(zip(a['public'],b['public'],strict=True)) if t*60<cut and x!=y]
    shift=[y-x for x,y in zip(a['exports'],b['exports'],strict=True)]
    periods=[compare(due,a['exports'],b['exports'],WORK.end_tick*60) for due in calendars]
    return dict(home=b['home']-a['home'],first_pick=b['first_pick']-a['first_pick'],
                inspection=b['inspection_tick']-a['inspection_tick'],cut_tick=cut,
                prehold_occupancy_differences=diff,export_shift=shift,hold=b['measured_hold_ticks'],
                remaining=shift[1]-(b['inspection_tick']-a['inspection_tick'])-b['measured_hold_ticks'],
                fixed_calendars=periods)


def contrasts(results,calendars):
    check(set(results)==set(CASES),'Incomplete arm roster')
    for name, result in results.items():
        expected=6 if name.endswith('_hold') else 0
        check(expected*60<=result['measured_hold_ticks']<expected*60+(60 if expected else 1),
              'Arm condition or duration drift')
        check(('_sync_' in name)==(result['barrier'] is not None),'Different synchronization mode')
        if '_sync_' in name:
            check(result['home']==721 and result['barrier']['verified'] is True,'Unverified gate')
    for name in ('ids','geometry','runtime'):
        check(len({identity(r[name]) for r in results.values()})==1,'Mismatch across blocks '+name)
    values={}
    for block in ('a','b'):
        for mode in ('sync','ordinary'):
            key=block+'_'+mode
            values[key]=pairing(results[key+'_ref'],results[key+'_hold'],calendars)
    for mode in ('sync','ordinary'):
        values['zero_hold_'+mode]=pairing(results['a_'+mode+'_ref'],results['b_'+mode+'_ref'],calendars)
    checks={}
    for block in ('a','b'):
        fixed=values[block+'_sync']
        original=values[block+'_ordinary']
        checks[block+'_inspection']=abs(fixed['inspection'])<abs(original['inspection'])
        checks[block+'_public']=len(fixed['prehold_occupancy_differences'])<=len(original['prehold_occupancy_differences'])
    checks['zero_hold_repeat']=abs(values['zero_hold_sync']['export_shift'][0])<=abs(
        values['zero_hold_ordinary']['export_shift'][0])
    return dict(conditions=checks,comparisons=values,preliminary_improvement=all(checks.values()),
                causal_effect_established=False,admitted=False,formal_rank=None)


def acquire(root,pin):
    check(os.environ.get('PLANTARENA_EPOCH_LOCK')=='held','Use the exclusive PowerShell launcher')
    protocol=approved(root,pin)
    check(not (root/'begun.json').exists() and not any((root/tag).exists() for tag in CASES),
          'Do not resume or overwrite this registered series')
    put(root/'begun.json',dict(protocol=pin,planned=len(CASES)))
    observed={}
    for tag in CASES:
        start=time.monotonic()
        print('Starting',tag,flush=True)
        try:
            approved(root,pin)
            cmd=[sys.executable,'-B','setup/run_robotcell.py','--task','plantwide','--plant-config',
                 str(root/(tag+'.json')),'--output',str(root/tag)]
            with (root/(tag+'.log')).open('xb') as log:
                subprocess.run(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
            record=arm(root,tag,protocol)
            put(root/(tag+'-audit.json'),record)
            observed[tag]=record['observed']
            put(root/(tag+'-cost.json'),dict(seconds=time.monotonic()-start))
            print('Readback complete',tag,record['observed']['exports'],flush=True)
        except Exception as error:
            put(root/'interruption.json',dict(failed=tag,reason=repr(error),completed=list(observed),
                                             planned=len(CASES),eligible=False,formal_rank=None))
            raise
    summary=contrasts(observed,protocol['calendars'])
    put(root/'results.json',summary)
    put(root/'receipt.json',inventory(root,'receipt.json'))
    print('Acquired',digest(root/'receipt.json'),flush=True)


def verify(root,pin,receipt):
    check(digest(root/'receipt.json')==receipt and inventory(root,'receipt.json')==read(root/'receipt.json'),
          'Trial inventory mismatch')
    protocol=approved(root,pin)
    observed={}
    for tag in CASES:
        actual=arm(root,tag,protocol)
        check(identity(actual)==identity(read(root/(tag+'-audit.json'))),'Changed timing evidence')
        observed[tag]=actual['observed']
    result=contrasts(observed,protocol['calendars'])
    check(identity(result)==identity(read(root/'results.json')),'Changed timing conclusion')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('register','check','acquire','verify'))
    parser.add_argument('folder',type=Path)
    parser.add_argument('--protocol')
    parser.add_argument('--receipt')
    args=parser.parse_args()
    location=args.folder.resolve()
    check(location.parent==POOL.resolve() and location.name.isidentifier(),'Expected a fresh experiment name')
    if args.mode=='register':
        print(register(location))
    elif args.mode=='check':
        print(len(approved(location,args.protocol)['runs']),'registered native arms')
    elif args.mode=='acquire':
        acquire(location,args.protocol)
    else:
        print(json.dumps(verify(location,args.protocol,args.receipt)))
