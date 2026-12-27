"""Read the frozen 33-pair native panel with standard Python. No solver or detector launch.

Timestamps expressed as integer ticks on the 60 Hz simulation clock. Shifts
are case minus reference. The comparison boundary is target process_complete
in each arm. The public prefix ends before the earlier boundary in wall-free
simulation time. Credits from existing reports remain untouched.
"""
from collections import Counter,defaultdict
from fractions import Fraction
import argparse
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys


ROOT=Path(__file__).resolve().parents[1]
PANEL=ROOT/'docs/evidence/plantarena-schedule-20261222/calendar/double01.json'
PIN='29038b8000813fea5259a4d98f6830674d5880f3adce4f36135e8bc7ef99ccfc'
ROLLING='ffc32f1698040c6478f4a9615908af004d3727a3755260ffd8f51fb13402a298'
DWELL='4d648fe033280e7cd3445186fd5de265e0d4ac0be127ee023508e9ee8cf41d97'
ARMS=('reference','case')
OUT=ROOT/'outputs/plantarena_schedule_20261222/epochs'
HZ=60
NAMES=('birth','command','applied','state','home','home_done','first_pick','target_birth',
       'target_infeed','target_pick_start','target_grip','inspect_request','inspect_done',
       'machine_pick','export')


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def key(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,
                                    allow_nan=False).encode('utf8')).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def lines(p):
    with p.open('rb') as f:
        for x in f:
            yield json.loads(x)


def first(p):
    with p.open('rb') as f:
        return json.loads(next(f))


def tick(x):
    check(type(x) in (float,int) and math.isfinite(x) and x>=0 and abs(x*HZ-round(x*HZ))<1e-6,
          'Not a native simulation time')
    return round(x*HZ)


def when(event):
    return tick(event['time_s'])


def signed(values):
    check(values and all(type(x) is int for x in values),'Require nonempty integer shifts')
    return dict(n=len(values),negative=sum(v<0 for v in values),zero=values.count(0),
                positive=sum(v>0 for v in values),min=min(values),median=statistics.median(values),
                max=max(values),sum=sum(values),mean=statistics.mean(values),
                mean_abs=statistics.mean(map(abs,values)),over_one_second_abs=sum(abs(v)>HZ for v in values))


def inventory(pair,row):
    file=pair/'manifest.json'
    check(sha(file)==row['source_manifest_sha256'],'Altered panel manifest')
    m=read(file)
    check(m['status']=='complete' and m['stored_pair'] is True,'Incomplete archive')
    hashes={}
    for p in pair.rglob('*'):
        check(not p.is_symlink() and p.resolve().is_relative_to(pair.resolve()),'External evidence')
        if p.is_file() and p!=file:
            hashes[p.relative_to(pair).as_posix()]=sha(p)
    check(hashes==m['outputs'],'Changed files under '+row['source'])
    traces=[hashes[arm+'/native/server/part_trace.jsonl'] for arm in ARMS]
    check(traces==row['trace_sha256'] and key(traces)==row['pair_trace_sha256'],'Unenrolled trajectories')
    return hashes


def public(poses,end,config):
    clock=[when(x) for x in poses]
    check(0<=clock[0]<HZ and clock[-1]>=end*HZ and
          all(0<b-a<=4 for a,b in zip(clock,clock[1:])),'Missing pose observations')
    offset=tick(poses[0]['global_time_s'])-clock[0]
    check(all(tick(x['global_time_s'])-t==offset for x,t in zip(poses,clock)),'Changed native clock offset')
    machine=config['stations']['machine']
    radius=config['inspection']['position_tolerance_m']
    check(radius>0,'Wrong inspection radius')
    signals=[]
    pointer=-1
    for t in range(end):
        while pointer+1<len(poses) and clock[pointer+1]<=t*HZ:
            pointer+=1
        p=poses[pointer] if pointer>=0 else None
        signals.append(int(bool(p and p['job_id'] is not None and not p['held_objects'] and
                                math.dist(p['part_position'],machine)<radius)))
    return signals,offset


def reconstruct(values,detector):
    check(detector in (DWELL,ROLLING),'Other detector')
    streak=0
    for t,v in enumerate(values):
        check(type(v) is int and v in (0,1),'Invalid released signal')
        streak=streak+1 if v else 0
        yield [t,t,streak/48 if detector==DWELL else float(streak>=10)]


def difference(left,right,cut):
    check(len(left)==len(right) and type(cut) is int and 0<cut<=HZ*len(left),'Unmatched public clocks')
    use=[t for t in range(len(left)) if HZ*t<cut and left[t]!=right[t]]
    return dict(first_s=use[0] if use else None,disagree_s=len(use),opportunities=(cut+HZ-1)//HZ)


def deliveries(poses,config,jobs):
    limit=config['oracle']
    output=config['stations']['output']
    dwell=tick(limit['stable_output_s'])
    check(dwell>0,'Invalid output dwell')
    stable={}
    starts=None
    previous=None
    first_grip={}
    for p in poses:
        g=p['generation']
        uid=p['job_id']
        check(uid is None or (1<=g<=len(jobs) and uid==jobs[g-1]),'Actor mismatch')
        if uid and p['held_objects']:
            first_grip.setdefault(uid,when(p))
        present=(uid and p['process_complete'] and not p['held_objects']
                 and math.dist(p['part_position'],output)<limit['output_position_tolerance_m']
                 and math.hypot(*p['part_velocity'])<limit['output_speed_tolerance_m_s'])
        if not present:
            starts=None
        elif starts is None or previous!=uid:
            starts=when(p)
        elif when(p)-starts>=dwell:
            stable.setdefault(uid,when(p))
        previous=uid
    check(list(stable)==jobs==list(first_grip),'Unresolved lift or supported output')
    return list(stable.values()),list(first_grip.values())


def arm(root,role,row,digest):
    folder=root/role
    native=folder/'native'
    server=native/'server'
    cfg=read(server/'resolved_cell_config.json')
    campaign=read(folder/'campaign.json')
    settings=campaign['handoff_study']
    end=settings['end_tick']
    n,j=row['jobs'],row['target']-1
    check(campaign==read(server/'coupling_config.json') and campaign['jobs']==n and campaign['plant_seed']==row['seed']
          and settings['delay_generation']==j+1 and settings['hold_s']==(row['hold_s'] if role=='case' else 0),
          'Wrong native settings')
    client=read(native/'client/result.json')
    check(client['task_success'] and read(native/'result.json')['passed'],'Failed run')
    poses=list(lines(server/'part_trace.jsonl'))
    release,offset=public(poses,end,cfg)
    check(read(folder/'observations.json')==release,'Released observations disagree')
    scores=read(folder/'scores.json')
    check(scores==list(reconstruct(release,digest)),'Detector score mismatch')
    actors=list(lines(server/'actor_events.jsonl'))
    jobs=client['completed_jobs']
    check(len(actors)==2*n and len(jobs)==len(set(jobs))==n,'Incorrect job count')
    births=[]
    for i,uid in enumerate(jobs):
        a,b=actors[2*i:2*i+2]
        check((a['event'],b['event'])==('actor_spawn','actor_retired') and
              a['job_id']==uid==b['job_id'] and a['generation']==b['generation']==i+1,'Lost job identity')
        births.append(tick(a['global_time_s'])-offset)
    exported,lifts=deliveries(poses,cfg,jobs)
    receipt=read(folder/'robot-witness.json')
    for i,r in enumerate(receipt['receipts']):
        check(r['items']==actors[2*i]['items'] and r['body']==jobs[i] and r['generation']==i+1 and
              tick(r['physical_time_s'])==exported[i] and r['observed_export']==(exported[i]+59)//60 and
              r['due']==(births[i]+59)//60+settings['service_budget_s'],'Export ledger changed')
    srv=list(lines(server/'cell_events.jsonl'))
    moves=client['events']
    def exact(events,label):
        check(len(events)==n,'Wrong '+label+' count')
        return events[j]
    def started(kind):
        found=[e for e in moves if e['event']=='motion_started' and e['name']==kind]
        check([e['job_id'] for e in found]==jobs,'Motion job mismatch')
        return when(exact(found,kind))
    home=next(when(e) for e in moves if e['event']=='motion_started' and e['name']=='home')
    done=next(when(e) for e in moves if e['event']=='motion_done' and e['name']=='home')
    arrive=when(exact([e for e in srv if e['event']=='infeed_arrived'],'infeed'))
    inspect=when(exact([e for e in srv if e['event']=='process_request' and e['accepted']],'process request'))
    complete=when(exact([e for e in srv if e['event']=='process_complete'],'process completion'))
    applied=when(first(server/'applied_joint_targets.jsonl'))
    cmd=tick(first(server/'joint_commands.jsonl')['received_sim_s'])
    state=tick(first(server/'controller_states.jsonl')['received_sim_s'])
    pickup=started('input_pick')
    pick=started('machine_pick')
    holds=[e for e in moves if e['event'].startswith('handoff_hold_')]
    if role=='case':
        check([e['event'] for e in holds]==['handoff_hold_begin','handoff_hold_end'] and
              all(e['job_id']==jobs[j] for e in holds),'Wrong hold target')
        start,stop=map(when,holds)
        check(start==complete and stop==pick and
              tick(row['hold_s'])<=stop-start<tick(row['hold_s'])+HZ,'Hold does not start at the inspection boundary')
        check(receipt['event_window']==[start//60,(exported[j]+59)//60+1],'Hold window')
    else:
        check(not holds and complete==pick and receipt['event_window'] is None,'Reference boundary')
    check(births[0]<=cmd<=applied<=home<=done<=lifts[0] and
          births[j]<=arrive<=pickup<=lifts[j]<inspect<complete<=pick<exported[j],'Native stage order')
    epochs=[births[0],cmd,applied,state,home,done,lifts[0],births[j],arrive,pickup,lifts[j],inspect,complete,pick,exported[j]]
    check(complete-inspect==tick(cfg['inspection']['dwell_s']),'Inspection clock drift')
    ids=[(e['job_id'],e['items']) for e in actors[::2]]
    code=read(native/'manifest.json')['source_hashes']
    repeat_key=key([campaign,cfg,sha(native/'runtime_inventory.json'),code,ids,digest])
    return dict(epochs=epochs,exports=exported,public=release,scores=scores,ids=ids,repeat_key=repeat_key)


def inspect(row,index):
    pair=(ROOT/row['source']).resolve(strict=True)
    check(pair.is_relative_to(ROOT/'outputs'),'External archive')
    inventory(pair,row)
    det=read(pair/'detector.json')
    check(det['threshold']==.5 and det['abi']=='plantarena.passive.v1','Detector protocol changed')
    a,b=[arm(pair,name,row,det['sha256']) for name in ARMS]
    check(a['ids']==b['ids'],'Pair differs in product identities')
    delta=[y-x for x,y in zip(a['epochs'],b['epochs'],strict=True)]
    shifts=dict(zip(NAMES,delta))
    changes=[y-x for x,y in zip(a['exports'],b['exports'],strict=True)]
    check(changes==row['export_shifts_ticks'],'Panel exports changed')
    for cadence in (4347,4500):
        due=[4500+i*cadence for i in range(row['jobs'])]
        late=[i+1 for i,(x,d,y) in enumerate(zip(a['exports'],due,b['exports'])) if x<=d<y]
        check(late==row['schedules'][str(cadence)]['new_misses'],'Panel fixed deadline result changed')
    j=row['target']-1
    cut=min(a['epochs'][12],b['epochs'][12])
    signal=difference(a['public'],b['public'],cut)
    score=difference(a['scores'],b['scores'],cut)
    alarm=difference([v>.5 for _,_,v in a['scores']],[v>.5 for _,_,v in b['scores']],cut)
    hold=b['epochs'][13]-b['epochs'][12]
    residual=shifts['export']-shifts['inspect_done']-hold
    check(residual==shifts['export']-shifts['machine_pick'],'Non-additive time budget')
    base_due=4500*(j+1)
    return dict(index=index,seed=row['seed'],jobs=row['jobs'],generation=j+1,requested_s=row['hold_s'],
                repeat_key=key([a['repeat_key'],b['repeat_key']]),reference=a['epochs'],case=b['epochs'],
                delta=delta,cut_tick=cut,sensor=signal,score=score,alarm=alarm,
                measured_hold=hold,command_to_home_delta=shifts['home']-shifts['command'],
                home_to_inspection_delta=shifts['inspect_done']-shifts['home'],
                post_hold_delta=residual,pre_target_exports=changes[:j],
                delta_to_nominal_hold=shifts['export']-tick(row['hold_s']),
                target_lateness_75=b['exports'][j]-base_due,
                fixed_75=row['schedules']['4500']['new_misses'],
                fixed_72_45=row['schedules']['4347']['new_misses'],
                detector='rolling' if det['sha256']==ROLLING else 'dwell',frame_count=len(a['public']))


def repeat(first,second):
    check(first['repeat_key']==second['repeat_key'],'Same-setting native bindings differ')
    def diff(x):
        return second[x]-first[x]
    changes={name:[y-x for x,y in zip(first[name],second[name])] for name in ('reference','case','delta')}
    parts=[changes['reference'][-1],changes['delta'][12],diff('measured_hold'),diff('post_hold_delta')]
    check(sum(parts)==changes['case'][-1]==diff('target_lateness_75'),'Unexplained repeat shift')
    return dict(indices=[first['index'],second['index']],seed=first['seed'],jobs=first['jobs'],
                target=first['generation'],hold_s=first['requested_s'],bindings_match=True,
                case_export_change=changes['case'][-1],terms=parts,
                target_lateness_75=[first['target_lateness_75'],second['target_lateness_75']],
                miss_sets_75=[first['fixed_75'],second['fixed_75']],
                miss_sets_72_45=[first['fixed_72_45'],second['fixed_72_45']],
                before_hold_sensor_mismatch_s=[first['sensor']['disagree_s'],second['sensor']['disagree_s']],
                first_command_delta=[first['delta'][1],second['delta'][1]],
                home_begin_delta=[first['delta'][4],second['delta'][4]],
                pre_hold_delta=[first['delta'][12],second['delta'][12]])


def run():
    check(sha(PANEL)==PIN,'Changed panel enrollment')
    panel=read(PANEL)
    check(panel['summary']['verified']==panel['summary']['planned']==33 and panel['distinct_arm_traces']==66,
          'Incomplete or duplicate captures')
    results=[]
    for index,row in enumerate(panel['rows']):
        try:
            results.append(inspect(row,index))
        except Exception as exc:
            raise ValueError(f'Invalid row {index}: {exc}') from exc
    groups=defaultdict(list)
    for r in results:
        groups[(r['seed'],r['jobs'],r['generation'],r['requested_s'])].append(r)
    check(max(map(len,groups.values()))==2,'Unexpected repeats')
    replications=[repeat(*g) for g in groups.values() if len(g)>1]
    check(len(replications)==4,'Wrong number of matched repeats')
    stats={name:signed([r['delta'][i] for r in results]) for i,name in enumerate(NAMES)}
    for name in ('command_to_home_delta','home_to_inspection_delta','post_hold_delta','delta_to_nominal_hold'):
        stats[name]=signed([r[name] for r in results])
    stats['hold_rounding']=signed([r['measured_hold']-tick(r['requested_s']) for r in results])
    public={}
    for name in ('sensor','score','alarm'):
        pairs=[r for r in results if r[name]['disagree_s']]
        public[name]=dict(divergent_pairs=len(pairs),divergent_seconds=sum(r[name]['disagree_s'] for r in pairs),
                          earliest_s=min((r[name]['first_s'] for r in pairs),default=None),
                          pair_indices=[r['index'] for r in pairs])
    aggregate=dict(pairs=len(results),generations=sum(r['jobs'] for r in results),
                   distinct_settings=len(groups),detector_counts=dict(Counter(r['detector'] for r in results)),
                   reference_and_case_public_frames=sum(r['frame_count']*2 for r in results),
                   prefix_seconds=sum(r['sensor']['opportunities'] for r in results),
                   target_after_first=sum(r['generation']>1 for r in results),
                   changed_earlier_export_pairs=sum(any(r['pre_target_exports']) for r in results),
                   changed_earlier_generation_count=sum(sum(v!=0 for v in r['pre_target_exports']) for r in results),
                   prefix=public,
                   nonzero_timing_equal_public=sum(r['delta'][12]!=0 and not r['sensor']['disagree_s'] for r in results),
                   opposite_command_home_sign=sum(r['delta'][1]*r['delta'][4]<0 for r in results),
                   absolute_pre_hold_shift_over_one_second=sum(abs(r['delta'][12])>HZ for r in results),
                   fixed_repeat_reversals={k:sum(r['miss_sets_'+k][0]!=r['miss_sets_'+k][1] for r in replications)
                                           for k in ('75','72_45')})
    return dict(verified=True,version='plantarena.handoff_epochs.v1',panel_sha256=PIN,reader_sha256=sha(Path(__file__)),
                panel_file=PANEL.relative_to(ROOT).as_posix(),tick_hz=HZ,epoch_columns=NAMES,
                conventions='Zero-based panel ordinal. All epoch vectors are simulator ticks. Delta = case minus reference. Public comparisons use matched integer seconds t >= 0 strictly before both inspection completions. Cut is the earlier inspection completion, in ticks.',
                definitions=dict(command='first received_sim_s in joint_commands',applied='first applied_joint_targets time_s',
                    state='first controller_states received_sim_s',home='first client home motion start',home_done='first home completion',
                    first_pick='first held-object pose',target_grip='first held-object pose of target job',
                    inspect_done='server process_complete. Case hold begins here, reference machine pick starts here.',
                    machine_pick='client motion start. Case hold ends here.',export='first sampled stable supported output',
                    decomposition='case minus reference export = inspection completion shift + measured hold + post_hold_delta',
                    repeat_terms='second minus first: reference export, pre-hold shift, measured hold, post-hold duration shift'),
                aggregate=aggregate,signed_ticks=stats,matched_repeats=replications,rows=results,
                limits='Retrospective registered panel. Detector types differ across settings. No launch-time randomization or causal treatment contrast. Raw differences are descriptive and deadlines unchanged.',
                new_native_arms=0,detector_invocations=0,admitted=False,formal_rank=None)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    target=args.output.resolve()
    check(target.parent==OUT.resolve(),'Save in the isolated epochs directory')
    with target.open('x',encoding='utf8',newline='\n') as f:
        try:
            report=run()
        except Exception as e:
            json.dump(dict(verified=False,error=str(e),reader_sha256=sha(Path(__file__))),f)
            raise
        json.dump(report,f,separators=(',',':'),allow_nan=False)
        f.write('\n')
    print(sha(target))
