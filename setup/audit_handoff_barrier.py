"""Independent, standard-library timing evidence for a one-arm HOME release.

The panel is retrospective. It never establishes prospective barrier acceptance.
The native mode reads a completed capture only. The configuration, raw traces and
both receipts must agree. It does not authenticate an independent trial order.
"""
from pathlib import Path
from collections import Counter
import argparse
import hashlib
import json
import math
import statistics
import sys


ROOT=Path(__file__).resolve().parents[1]
PANEL=ROOT/'docs/evidence/plantarena-schedule-20261222/calendar/double01.json'
PANEL_SHA='29038b8000813fea5259a4d98f6830674d5880f3adce4f36135e8bc7ef99ccfc'
VERSION='plantarena.home_barrier.v1'
HZ=60
TARGET=721
MAX_AGE=3
ARMS=('reference','case')
STATES='controller_states.jsonl'
COMMANDS='joint_commands.jsonl'


def require(ok,why):
    if not ok:
        raise ValueError(why)


def sha(p):
    with p.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def unique(items):
    out=dict(items)
    require(len(out)==len(items),'Duplicate JSON field')
    return out


def decode(raw):
    def invalid(value):
        raise ValueError('Nonfinite field '+value)
    return json.loads(raw,object_pairs_hook=unique,parse_constant=invalid)


def read(path):
    require(path.is_file() and not path.is_symlink(),'Missing or linked '+path.name)
    return decode(path.read_bytes())


def stream(path):
    require(path.is_file() and not path.is_symlink(),'Missing or linked '+path.name)
    with path.open('rb') as f:
        for line in f:
            yield decode(line)


def number(x):
    return type(x) in (float,int) and math.isfinite(x)


def tick(time):
    require(number(time) and time>=0,'Invalid time')
    t=time*HZ
    require(abs(t-round(t))<=1e-6,'Time off the 60 Hz grid')
    return round(t)


def vector(values,n):
    return type(values) is list and len(values)==n and all(map(number,values))


def ready_manifest(native):
    server=native/'server'
    info=read(server/'ready.json')
    control=read(native/'control/ready.json')
    require(info['controller']=='external_topics' and tick(info['physics_dt_s'])==1 and
            len(info['joints'])==len(set(info['joints']))==6 and
            control['hardware_plugin']=='topic_based_ros2_control/TopicBasedSystem' and
            type(control['controller_process_id']) is int and control['controller_process_id']>0,
            'Missing external control readiness evidence')
    return info['joints']


def pose_at_release(poses,clocks,actor,cfg):
    """Require the exact endpoint, never a nearest-neighbor substitution."""
    matches=[r for r in poses if tick(r['time_s'])==TARGET]
    raw_clock=[c for c in clocks if tick(c['physics_s'])==TARGET]
    require(len(matches)==len(raw_clock)==1,'Missing or repeated exact barrier pose or clock')
    p=matches[0]
    c=raw_clock[0]
    require(tick(p['global_time_s'])==tick(c['global_s']) and
            tick(p['plant_integrated_time_s'])==tick(c['plant_s']) and
            abs(c['lag_s']-c['global_s']+c['plant_s'])<1e-6 and
            c['global_s']>=c['plant_s']-1e-6,'Clock mismatch')
    require(type(p['generation']) is int and p['generation']==1 and
            p['job_id']==actor['job_id'] and p['input_ready'] is True and
            p['held_objects']==[] and p['process_complete'] is False,'Missing ready unheld input')
    pos=p['part_position']
    dest=cfg['stations']['input']
    require(vector(pos,3) and vector(dest,3) and vector(p['part_velocity'],3),'Missing input pose')
    radius=cfg['inspection']['position_tolerance_m']
    require(number(radius) and radius>0 and math.dist(pos,dest)<radius,'Input outside fixture region')
    return dict(tick=TARGET,job_id=p['job_id'],input_ready=True,held_objects=[],
                distance_m=math.dist(pos,dest),speed_m_s=math.hypot(*p['part_velocity']),clock_lag_s=c['lag_s'])


def last_consumed(messages,count,names,controller):
    """Validate a 1-based prefix. Later messages can arrive on the paused tick."""
    require(count is None or type(count) is int and count>0,'Invalid message count')
    index=0
    prior=-1
    result=None
    for i,row in enumerate(messages,1):
        received=tick(row['received_sim_s'])
        require(received>=prior,'Transport record moved backward')
        prior=received
        if (count is not None and i>count) or (count is None and received>TARGET):
            require(received>=TARGET,'Excluded an earlier message from the prefix')
            break
        require(received<=TARGET,'Future message used at release')
        stamp=tick(row['stamp_s']) if controller else received
        require(stamp<=received and row['names']==names,'Future control update or wrong joint set')
        if controller:
            require(vector(row['reference']['positions'],6) and vector(row['feedback']['positions'],6),
                    'Missing controller vector')
        else:
            require(vector(row['positions'],6),'Missing command vector')
        index=i
        result=(stamp,received)
    require(result is not None and (count is None or count==index),'Missing consumed control prefix')
    return dict(tick=result[0],received_tick=result[1],age_ticks=TARGET-result[0],count=index)


def timing(client,job_id):
    first,done=client['events'][:2]
    require(first['event']=='motion_started' and first['name']=='home' and first['job_id']==job_id
            and not first['carrying'] and done['event']=='motion_done' and done['name']=='home',
            'Initial action is not HOME for this job')
    start,complete=tick(first['time_s']),tick(done['time_s'])
    require(complete>start,'HOME completed before motion began')
    return start,complete


def receipt(server,client,job_id,started,controller,command):
    require(set(client)=={'version','tick','job_id','sent'} and
            set(server)=={'version','tick','job_id','accepted','before_s','after_s','controller_tick',
                          'controller_count','command_tick','command_count','wall_wait_s'},
            'Missing or unrecognized startup record fields')
    for row in (server,client):
        require(row['version']==VERSION and type(row['tick']) is int and row['tick']==TARGET and
                row['job_id']==job_id,'Different barrier contract, tick or body')
    require(client['sent'] is True and server['accepted'] is True,'Unacknowledged start')
    require(tick(server['before_s'])==tick(server['after_s'])==started==TARGET and
            server['before_s']==server['after_s'],'Start delayed or clock advanced through wait')
    require(number(server['wall_wait_s']) and 0<=server['wall_wait_s']<=120,'Barrier wait out of bounds')
    for name,raw in [('controller',controller),('command',command)]:
        require(type(server[name+'_tick']) is int and type(server[name+'_count']) is int and
                server[name+'_tick']==raw['tick'] and server[name+'_count']==raw['count'] and
                0<=TARGET-raw['tick']<=MAX_AGE and raw['tick']<=raw['received_tick']<=TARGET,
                'Unverified or stale '+name+' receipt')
    return dict(verified=True,version=VERSION,tick=TARGET,job_id=job_id,wall_wait_s=server['wall_wait_s'],
                controller=controller,command=command,sim_clock_advanced=False)


def physical(native,prospective):
    server=native/'server'
    settings=read(server/'coupling_config.json')
    requested=settings.get('handoff_start')
    if prospective:
        require(requested==dict(version=VERSION,tick=TARGET) and type(requested['tick']) is int,
                'Missing explicit opt-in for this barrier')
        require(settings.get('version')=='plantwide-robot-coupling-v1'
                and settings.get('process_backend')!='openmodelica'
                and settings['handoff_study']['end_tick']*HZ>TARGET
                and settings['handoff_study']['drive_filter'],'Unexpected native enrollment')
        gate=read(server/'start_sync.json')
        sent=read(native/'client/start_sync.json')
    else:
        require('handoff_start' not in settings and not (server/'start_sync.json').exists() and
                not (native/'client/start_sync.json').exists(),'New instrumentation in historical input')
        gate=sent=None
    result=read(native/'result.json')
    client=read(native/'client/result.json')
    manifest=read(native/'manifest.json')
    final=read(server/'integrated_result.json')
    require(result['passed'] is True and result['task_success'] is True and result['failure_kind'] is None
            and all(result[k]==0 for k in ('simulator_exit','control_supervisor_exit','client_exit'))
            and manifest['task']=='plantwide' and manifest['controller']=='external_topics'
            and manifest['smoke_only'] is False and manifest['fault']=='none' and client['task_success'] is True
            and result['completed_jobs']==client['completed_jobs'] and result['events']==client['events']
            and final['passed'] is True and final['custody_valid'] is True and
            final['physical_deliveries']==settings['jobs']==len(client['completed_jobs']),'Incomplete native run')
    cfg=read(server/'resolved_cell_config.json')
    joints=ready_manifest(native)
    actors=list(stream(server/'actor_events.jsonl'))
    require(len(actors)==2*settings['jobs'] and actors[0]['event']=='actor_spawn'
            and actors[0]['generation']==1 and type(actors[0]['job_id']) is str and actors[0]['job_id']
            and actors[0]['job_id']==client['completed_jobs'][0],'Missing initial actor')
    first=actors[0]
    home,done=timing(client,first['job_id'])
    poses=list(stream(server/'part_trace.jsonl'))
    times=[tick(p['time_s']) for p in poses]
    offset=tick(poses[0]['global_time_s'])-times[0]
    require(times[0]<HZ and times[-1]>TARGET and all(0<b-a<=4 for a,b in zip(times,times[1:]))
            and all(tick(p['global_time_s'])-t==offset for p,t in zip(poses,times)),
            'Incomplete or changing simulation clock')
    birth=tick(first['global_time_s'])-offset
    require(0<=birth<=times[0] and birth<=TARGET<tick(actors[1]['global_time_s'])-offset,'Not the first actor')
    ready=pose_at_release(poses,stream(server/'clock_contract.jsonl'),first,cfg)
    states=last_consumed(stream(server/STATES),gate['controller_count'] if prospective else None,joints,True)
    cmds=last_consumed(stream(server/COMMANDS),gate['command_count'] if prospective else None,joints,False)
    arrival=[tick(row['time_s']) for row in stream(server/'cell_events.jsonl') if row['event']=='infeed_arrived'][0]
    require(birth<=arrival<=TARGET,'No infeed before the start')
    if prospective:
        require(times[-1]>=settings['handoff_study']['end_tick']*HZ,'Incomplete prospective pose horizon')
        require(all(not p['held_objects'] and not p['process_complete'] for p in poses if tick(p['time_s'])<=TARGET),
                'Earlier physical action at start')
        checked=receipt(gate,sent,first['job_id'],home,states,cmds)
    else:
        checked=None
    exports=[]
    pickups=[]
    for i,body in enumerate(client['completed_jobs']):
        spawn,retired=actors[2*i:2*i+2]
        require(spawn['job_id']==retired['job_id']==body and spawn['generation']==retired['generation']==i+1
                and spawn['event']=='actor_spawn' and retired['event']=='actor_retired','Changed actor sequence')
        stable=None
        picked=None
        for p in poses:
            if p['job_id']!=body:
                continue
            require(p['generation']==i+1,'Wrong actor generation')
            t=tick(p['time_s'])
            if p['held_objects'] and picked is None:
                picked=t
            ok=(not p['held_objects'] and p['process_complete'] and
                math.dist(p['part_position'],cfg['stations']['output'])<cfg['oracle']['output_position_tolerance_m'] and
                math.hypot(*p['part_velocity'])<cfg['oracle']['output_speed_tolerance_m_s'])
            if not ok:
                stable=None
            elif stable is None:
                stable=t
            elif t-stable>=tick(cfg['oracle']['stable_output_s']):
                require(picked is not None and tick(spawn['global_time_s'])-offset<=picked<t<=
                        tick(retired['global_time_s'])-offset,'Unwitnessed export')
                exports.append(t)
                pickups.append(picked)
                break
        else:
            raise ValueError('Unresolved stable export')
    require(done<=pickups[0],'First pickup before HOME completion')
    return dict(ready=ready,first_birth=birth,infeed=arrival,home=home,home_done=done,
                first_pick=pickups[0],exports=exports,controller=states,command=cmds,
                within_age_screen=all(0<=v['age_ticks']<=3 for v in (states,cmds)),barrier=checked)


def audit_native(native:Path)->dict:
    """Validate an enrolled, completed native run without reading a score."""
    try:
        root=Path(native).resolve(strict=True)
        data=physical(root,True)
        names=['result.json','manifest.json','client/result.json','client/start_sync.json','control/ready.json']
        names+=['server/'+name for name in ('start_sync.json','ready.json','actor_events.jsonl',
                'coupling_config.json','integrated_result.json','part_trace.jsonl','clock_contract.jsonl',
                'cell_events.jsonl','resolved_cell_config.json',STATES,COMMANDS)]
        return dict(verified=True,scope='Completed single native execution. No causal comparison.',
                    reader_sha256=sha(Path(__file__)),files={f:sha(root/f) for f in names},
                    observed=data,admitted=False,formal_rank=None)
    except (TypeError,KeyError,IndexError,OSError,ArithmeticError) as exc:
        raise ValueError('Malformed startup evidence. '+str(exc)) from exc


def signed(x):
    return dict(count=len(x),negative=sum(v<0 for v in x),zero=x.count(0),positive=sum(v>0 for v in x),
                min=min(x),median=statistics.median(x),max=max(x),mean=statistics.mean(x),
                mean_absolute=statistics.mean(map(abs,x)),over_one_second_abs=sum(abs(t)>HZ for t in x))


def historical():
    require(sha(PANEL)==PANEL_SHA,'Historical enrollment changed')
    panel=read(PANEL)
    require(panel['summary']['verified']==33 and panel['distinct_arm_traces']==66,'Panel coverage')
    arms=[]
    paired=[]
    for i,study in enumerate(panel['rows']):
        path=(ROOT/study['source']).resolve(strict=True)
        require(path.is_relative_to(ROOT/'outputs') and sha(path/'manifest.json')==study['source_manifest_sha256'],
                'Wrong input manifest')
        pins=read(path/'manifest.json')['outputs']
        two=[]
        for arm in ARMS:
            root=path/arm/'native'
            names=['result.json','manifest.json','client/result.json','control/ready.json']
            names+=['server/'+name for name in ('ready.json','actor_events.jsonl','coupling_config.json',
                     'integrated_result.json','part_trace.jsonl','clock_contract.jsonl','cell_events.jsonl',
                     'resolved_cell_config.json',STATES,COMMANDS)]
            require(all(sha(root/f)==pins[arm+'/native/'+f] for f in names),'Changed raw trace')
            d=physical(root,False)
            two.append(d)
            arms.append(dict(index=i,arm=arm,birth=d['first_birth'],input_arrival=d['infeed'],
                        home=d['home'],home_done=d['home_done'],first_pick=d['first_pick'],
                        export1=d['exports'][0],target_export=d['exports'][study['target']-1],
                        controller_age=d['controller']['age_ticks'],command_age=d['command']['age_ticks'],
                        input_distance_m=d['ready']['distance_m'],speed_m_s=d['ready']['speed_m_s'],
                        clock_lag_s=d['ready']['clock_lag_s'],within_age_screen=d['within_age_screen']))
        a,b=two
        export=[y-x for x,y in zip(a['exports'],b['exports'],strict=True)]
        require(export==study['export_shifts_ticks'],'Stable delivery disagreement')
        start=b['home']-a['home']
        finish=b['home_done']-a['home_done']
        index=study['target']-1
        paired.append(dict(index=i,target=study['target'],startup=start,home_duration=finish-start,
                      home_done=finish,first_pick=b['first_pick']-a['first_pick'],
                      first_export=export[0],post_home_first=export[0]-finish,
                      target_export=export[index],post_home_target=export[index]-finish,
                      requested_hold=tick(study['hold_s']),
                      untreated_first_export=export[0] if index else None))
    shifts={key:signed([row[key] for row in paired]) for key in ('startup','home_duration','home_done',
            'first_pick','first_export','post_home_first','target_export','post_home_target')}
    previous=[r for r in paired if r['target']>1]
    untreated={k:signed([r[k] for r in previous]) for k in ('startup','home_duration','home_done',
               'first_pick','first_export','post_home_first')}
    summary=dict(historical_arms=len(arms),exact_endpoint_ready_and_unheld=len(arms),
                 historical_age_screen=sum(a['within_age_screen'] for a in arms),
                 controller_age_histogram=dict(Counter(a['controller_age'] for a in arms)),
                 command_age_histogram=dict(Counter(a['command_age'] for a in arms)),
                 home_before=sum(a['home']<TARGET for a in arms),home_at=sum(a['home']==TARGET for a in arms),
                 home_after=sum(a['home']>TARGET for a in arms),
                 max_distance_m=max(a['input_distance_m'] for a in arms),
                 max_speed_m_s=max(a['speed_m_s'] for a in arms),
                 max_clock_lag_s=max(a['clock_lag_s'] for a in arms),
                 overall_ticks={k:signed([a[k] for a in arms]) for k in
                                ('birth','input_arrival','home','home_done','first_pick','export1')},
                 signed_case_minus_reference_ticks=shifts,
                 first_delivery_before_target_only=untreated)
    return dict(verified=True,reader_sha256=sha(Path(__file__)),panel_sha256=PANEL_SHA,
                version=VERSION,tick=TARGET,hz=HZ,summary=summary,arms=arms,pairs=paired,
                conventions='Case minus reference. Startup ends at first HOME start. HOME duration shift ends at first HOME completion. Post-home differences include all remaining activity through the named delivery.',
                scope='Retrospective exact endpoints. Age at recorded tick uses the last received sample through the entire tick. Messages at the same tick are not evidence of ordering relative to a future guard. Many arms had already started HOME. No causal adjustment, barrier validation or additional independent samples.',
                new_runs=0,accepted_barriers=0,admitted=False,formal_rank=None)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    for name in ('panel','native'):
        cmd=sub.add_parser(name)
        if name=='native':
            cmd.add_argument('folder',type=Path)
        cmd.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    if args.command=='native':
        require(not args.output.resolve().is_relative_to(args.folder.resolve()),'Preserve native evidence')
    with args.output.open('x',encoding='utf8',newline='\n') as stream_out:
        try:
            result=historical() if args.command=='panel' else audit_native(args.folder)
        except Exception as exc:
            json.dump(dict(verified=False,error=repr(exc),reader_sha256=sha(Path(__file__))),stream_out)
            raise
        json.dump(result,stream_out,separators=(',',':'),allow_nan=False)
        stream_out.write('\n')
    print(sha(args.output))
