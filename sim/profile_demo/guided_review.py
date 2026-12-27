"""Independent physical readback of an ordinary native Isaac Sim / ROS2 handoff.

Only the supplied campaign, plant, robot and client evidence is read. No
detector files or saved releases, receipts, service outcomes or deadlines are
inputs. Callers authenticate the subset and the approved profile separately.
"""
from __future__ import annotations

from bisect import bisect_right
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import struct

HZ=60
JOINTS=('shoulder_pan_joint','shoulder_lift_joint','elbow_joint','wrist_1_joint','wrist_2_joint','wrist_3_joint')
CAMPAIGN='a37f208ec6aabe3979082a74491f04a9b2e2a2f533d05118003282a056d1669f'
GEOMETRY='9a15e833edf75247eb171430b584b0798ca6a4510b47089eaf8c5dff03108c74'


def require(ok,why):
    if not ok:
        raise ValueError(why)


def _unique(items):
    obj=dict(items)
    require(len(obj)==len(items),'Duplicate JSON fields')
    return obj


def _decode(line):
    return json.loads(line,object_pairs_hook=_unique)


def _read(path):
    require(path.is_file() and not path.is_symlink(),'Missing or indirect '+path.name)
    return _decode(path.read_bytes())


def _rows(path):
    require(path.is_file() and not path.is_symlink(),'Missing or indirect '+path.name)
    with path.open('rb') as f:
        for line in f:
            require(line.endswith(b'\n'),'Partial '+path.name)
            yield _decode(line)


def _hash(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False,
                                     ensure_ascii=False).encode()).hexdigest()


def _finite(x):
    return type(x) in (int,float) and math.isfinite(x)


def _vec(x,n=3):
    return type(x) is list and len(x)==n and all(map(_finite,x))


def _tick(seconds):
    require(_finite(seconds) and seconds>=0,'Invalid timestamp')
    value=seconds*HZ
    n=round(value)
    require(abs(value-n)<1e-6,'Timestamp outside the 60 Hz lattice')
    return n


def _settings(profile):
    obj=profile['objects']
    scene,bed=obj['scenario'],obj['testbed']
    require(obj['manifest']['backend']=='robot.isaac_ros2@0.2.1' and scene['testbed']==bed['id']
            and scene['cases']==['robot.normal@0.2.1','robot.inspection_pickup_hold@0.2.1']
            and scene['reference_case']==scene['cases'][0] and scene['warmup_ticks']==1
            and bed['tick_ns']==10**9 and [c for c in bed['clocks'] if c['id']=='sample']==[
                dict(id='sample',period_ticks=1,phase_ticks=0)] and
            obj['protocol']['observation']==dict(clock='sample',deadline_ticks=0,age_limit_ticks=1,
                                                 snapshot='as_of_opportunity'),
            'Unsupported native observation contract')
    components={c['id']:c['parameters'] for c in bed['components']}
    require(len(components)==len(bed['components']),'Ambiguous equipment')
    def param(c,k,unit):
        q=components[c][k]
        require(q['unit']==unit and _finite(q['value']),'Invalid '+k)
        return q['value']
    jobs=param('customer','jobs','package')
    seed=param('customer','plant_seed','1')
    budget=param('customer','service_budget','s')
    delay=param('stage','delay_generation','package index')
    hold=param('stage','pickup_hold','s')
    speed=param('stage','max_speed_rad_s','rad/s')
    accel=param('stage','max_acceleration_rad_s2','rad/s2')
    loaded=param('stage','loaded_traverse','rad/s')
    end=scene['end_tick']
    require(type(jobs) is type(seed) is type(delay) is type(end) is int and 1<=delay<=jobs<=16
            and seed>=0 and budget==75 and hold>=0 and loaded==.22 and speed==.65 and accel==1.
            and end==jobs*budget+math.ceil(hold)+70 and obj['protocol']['budget']['episodes']==2
            and obj['protocol']['budget']['sim_ticks']==2*end,'Study workload drift')
    return dict(jobs=jobs,seed=seed,end=end,delay=delay,hold=hold,budget=budget,
                speed=speed,accel=accel,loaded=loaded)


def _campaign(arm,server,settings,case):
    c=_read(arm/'campaign.json')
    require(c==_read(server/'coupling_config.json') and c['jobs']==settings['jobs'] and
            c['plant_seed']==settings['seed'] and type(c['jobs']) is type(c['plant_seed']) is int,
            'Campaign and measured configuration disagree')
    static={k:v for k,v in c.items() if k not in ('jobs','plant_seed','handoff_study')}
    require(_hash(static)==CAMPAIGN,'Unregistered platform or HOME mode')
    requested=settings['hold'] if case else 0
    require(c['handoff_study']==dict(delay_generation=settings['delay'],hold_s=requested,
            end_tick=settings['end'],service_budget_s=settings['budget'],loaded_traverse_rad_s=settings['loaded'],
            drive_filter=dict(max_speed_rad_s=settings['speed'],max_acceleration_rad_s2=settings['accel'])),
            'Wrong campaign treatment, timing or motion limits')
    cfg=_read(server/'resolved_cell_config.json')
    part=cfg['part']
    require(set(part)=={'size_m','mass_kg'} and _finite(part['mass_kg']) and part['mass_kg']>0
            and part['size_m']==c['package_size_m'] and
            _hash(dict(cfg,part=dict(size_m=part['size_m'])))==GEOMETRY,'Unapproved geometry or motion limits')
    return cfg


def _control(server,settings,events):
    """Replay the rate-limited drive from recorded command receipt times.

    ROS2 sends double values into a binary32 articulation target. Within one
    physics tick the last arrival wins. The command at k first affects k+1.
    """
    commands={}
    last=-1
    for msg in _rows(server/'joint_commands.jsonl'):
        k=_tick(msg['received_sim_s'])
        require(last<=k and tuple(msg['names'])==JOINTS and _vec(msg['positions'],6)
                and all(abs(x)<=2*math.pi for x in msg['positions']) and _finite(msg['message_stamp_s'])
                and (msg['velocities']==[] or _vec(msg['velocities'],6)), 'Invalid command stream')
        commands[k]=struct.unpack('<6f',struct.pack('<6f',*msg['positions']))
        last=k
    starts=[_tick(e['time_s']) for e in events if e['event']=='motion_started']
    require(commands and starts and min(commands)<starts[0] and max(commands)>=settings['end']*HZ,
            'Unobserved drive interval')
    stamps=sorted(commands)
    prior=None
    for row in _rows(server/'applied_joint_targets.jsonl'):
        k=_tick(row['time_s'])
        x,v=row['positions'],row['velocity']
        require(_vec(x,6) and _vec(v,6) and max(map(abs,v))<=settings['speed']+1e-6,
                'Invalid applied target or velocity')
        if prior is None:
            require(stamps[0]<k<=starts[0] and max(map(abs,v))<=1e-6,'Missing home state')
        else:
            require(k==_tick(prior['time_s'])+1,'Missing or repeated drive tick')
            dt=min(1/HZ,row['time_s']-prior['time_s'])
            target=commands[stamps[bisect_right(stamps,k-1)-1]]
            dv=settings['accel']*dt
            speed=settings['speed']
            for i,(x0,v0) in enumerate(zip(prior['positions'],prior['velocity'])):
                desired=max(-speed,min(speed,10*(target[i]-x0)))
                expected=max(v0-dv,min(v0+dv,desired))
                require(abs(v[i]-expected)<=1e-6 and abs(x[i]-x0-dt*v[i])<=1e-6,
                        f'Inconsistent command or filtered drive at {k}')
        prior=row
    require(prior and _tick(prior['time_s'])>=settings['end']*HZ and _tick(prior['time_s'])>=last,
            'Incomplete applied drive history')


def _chain(server,settings,client,sim,offset,cfg):
    book=_read(server/'plant_final/summary.json')
    require(book['seed']==settings['seed'] and book['custody_valid'] is True,'Plant seed or custody')
    items={}
    for item in _rows(server/'plant_final/items.jsonl'):
        require(item['id'] not in items,'Repeated item ID')
        items[item['id']]=item
    jobs=[x for x in _rows(server/'plant_final/jobs.jsonl') if x['backend']=='isaac-ros2']
    actors=list(_rows(server/'actor_events.jsonl'))
    require(len(jobs)==settings['jobs']==len(sim['physical_jobs']) and len(actors)==2*len(jobs)
            and [j['id'] for j in jobs]==client['completed_jobs'] and
            len(set(client['completed_jobs']))==len(jobs),'Missing or repeated job identity')
    seen=set()
    records=[]
    last=0
    for i,job in enumerate(jobs,1):
        birth,retire=actors[2*i-2:2*i]
        uid=job['id']
        physical=sim['physical_jobs'][i-1]
        oracle=job['evidence']['native_oracle']
        require(birth['event']=='actor_spawn' and retire['event']=='actor_retired' and
                birth['job_id']==retire['job_id']==physical['job']['id']==uid and
                all(type(x['generation']) is int and x['generation']==i for x in (birth,retire,physical))
                and physical['completion']==job and physical['oracle']==oracle and
                job['delivered'] is True and oracle['passed'] is True and all(x is True for x in oracle['checks'].values()),
                'Broken actor, generation or completion identity')
        members=job['items']
        require(len(members)==len(set(members))==2 and members==birth['items']==physical['job']['items']
                and not seen.intersection(members) and all(items[m]['custody']=='shipped' for m in members),
                'Unmatched, reused or unshipped input item')
        seen.update(members)
        mass=math.fsum(items[m]['mass_kg'] for m in members)
        payload=mass+birth['tare_kg']
        require(all(_finite(items[m]['mass_kg']) and items[m]['mass_kg']>0 and
                    items[m]['packet'][0]==items[m]['mass_kg'] for m in members) and
                birth['tare_kg']==retire['tare_kg']==physical['job']['tare_kg']==.1 and
                abs(mass-job['contents_kg'])<1e-6 and abs(mass-physical['job']['contents_kg'])<1e-6 and
                abs(payload-birth['requested_mass_kg'])<1e-6 and abs(payload-physical['job']['payload_kg'])<1e-6 and
                abs(payload-birth['measured_mass_kg'])<1e-5 and abs(payload-oracle['measured_mass_kg'])<1e-5,
                'Unconfirmed physical payload')
        if i==1:
            require(abs(cfg['part']['mass_kg']-payload)<1e-6,'First article mass')
        born=_tick(birth['global_time_s'])-_tick(offset)
        retired=_tick(retire['global_time_s'])-_tick(offset)
        require(last<=born<retired and _tick(job['started_at'])==_tick(birth['global_time_s']) and
                _tick(job['completed_at'])==_tick(retire['global_time_s'])==_tick(oracle['global_time_s'])
                and _tick(oracle['time_s'])==retired,'Material clock disagreement')
        records.append(dict(body=uid,items=members,generation=i,due=math.ceil(
            birth['global_time_s']-offset+settings['budget']),born=born,retired=retired,contents=mass))
        last=retired
    require(abs(math.fsum(x['contents'] for x in records)-sim['physical_shipped_kg'])<1e-6,
            'Physical shipment total')
    return records

def _poses(rows,actors,cfg,horizon,offset):
    stations=cfg['stations']
    limits=cfg['oracle']
    samples=[]
    times=[]
    export={}
    active=0
    prior=-1
    held=False
    streak=None
    visited=set()
    lifts=set()
    picks=[]
    for p in rows:
        t=p['time_s']
        k=_tick(t)
        require(_tick(p['global_time_s'])==_tick(offset)+k and
                (k<HZ if prior<0 else 0<k-prior<=4),'Inconsistent part sampling or clock offset')
        prior=k
        times.append(t)
        if p['job_id'] is None:
            require(not p['held_objects'] and (not active or active in export),'Lost package')
            samples.append(0)
            streak=None
            held=False
            continue
        i=p['generation']
        require(type(i) is int and max(1,active)<=i<=min(len(actors),active+1),'Unexpected pose generation')
        actor=actors[i-1]
        require(p['job_id']==actor['body'] and actor['born']<=k<=actor['retired'],'Unbound pose or time')
        if i!=active:
            require(not held and (not active or active in export),'Retired before supported receipt')
            active=i
            picks=[]
            streak=None
        pos,vel=p['part_position'],p['part_velocity']
        complete=p['process_complete']
        require(_vec(pos) and _vec(vel) and type(complete) is bool and
                p['held_objects'] in ([],['/World/Workpiece']),'Malformed package state')
        previous=held
        held=bool(p['held_objects'])
        occupied=not held and math.dist(pos,stations['machine'])<cfg['inspection']['position_tolerance_m']
        samples.append(int(occupied))
        if occupied and complete:
            visited.add(i)
        if held and not previous:
            require(i not in export and (not complete or i in visited),'Unwitnessed inspection or late pickup')
            picks.append(complete)
        if held and pos[2]-stations['input'][2]>=limits['minimum_lift_m']:
            lifts.add((i,complete))
        supported=(complete and not held and
                   math.dist(pos,stations['output'])<limits['output_position_tolerance_m'] and
                   math.hypot(*vel)<limits['output_speed_tolerance_m_s'])
        if not supported:
            streak=None
        elif streak is None:
            streak=t
        elif i not in export and t-streak>=limits['stable_output_s']:
            require(picks==[False,True] and i in visited and (i,True) in lifts and (i,False) in lifts
                    and t<horizon,'Missing lifts or censored output')
            export[i]=t
    require(prior>=horizon*HZ and len(export)==len(actors),'Incomplete native horizon or delivery')
    releases=[]
    for second in range(horizon):
        ix=bisect_right(times,second)-1
        releases.append(samples[ix] if ix>=0 else 0)
    for a in actors:
        delivered=export[a['generation']]
        a.update(observed_export=math.ceil(delivered),physical_time_s=delivered)
        require(1<=a['due']<horizon and a['observed_export']<horizon,'Censored service deadline')
    return releases


def _window(events,actors,settings,case):
    holds=[e for e in events if e['event'].startswith('handoff_hold_')]
    if not case or not settings['hold']:
        require(not holds,'Unexpected hold in a normal arm')
        return None
    target=actors[settings['delay']-1]
    require([x['event'] for x in holds]==['handoff_hold_begin','handoff_hold_end'] and
            all(x['job_id']==target['body'] for x in holds),'Unexpected hold identity')
    begin,stop=[_tick(x['time_s']) for x in holds]
    requested=Fraction(str(settings['hold']))*HZ
    require(target['born']<=begin<stop<=_tick(target['physical_time_s']) and
            requested<=stop-begin<requested+HZ,'Measured hold or generation differs')
    picks=[e for e in events if e['event']=='motion_started' and e['name']=='machine_pick'
           and e['job_id']==target['body']]
    require(len(picks)==1 and _tick(picks[0]['time_s'])>=stop,'Machine pickup before hold completion')
    return [math.floor(holds[0]['time_s']),target['observed_export']+1]


def _arm(arm,settings,case):
    native=arm/'native'
    server=native/'server'
    cfg=_campaign(arm,server,settings,case)
    manifest=_read(native/'manifest.json')
    require(manifest['controller']=='external_topics' and manifest.get('smoke_only',False) is False
            and manifest.get('task','plantwide')=='plantwide' and manifest.get('fault','none')=='none',
            'Wrong launch mode')
    run=_read(native/'result.json')
    client=_read(native/'client/result.json')
    sim=_read(server/'integrated_result.json')
    require(run['passed'] is True and all(run[k]==0 for k in ('client_exit','simulator_exit','control_supervisor_exit'))
            and run['integration']==sim and sim['passed'] is True and sim['custody_valid'] is True
            and sim['expected_jobs']==sim['physical_deliveries']==settings['jobs']
            and run['task_success'] is True and run['failure_kind'] is None and
            all(run[k]==v for k,v in client.items()) and client['wrong_job_rejected'] is True and
            client['duplicate_ack_checked'] is True,'Incomplete launch, actor custody or ROS2 client result')
    _control(server,settings,client['events'])
    parts=list(_rows(server/'part_trace.jsonl'))
    offset=parts[0]['global_time_s']-parts[0]['time_s']
    actors=_chain(server,settings,client,sim,offset,cfg)
    values=_poses(parts,actors,cfg,settings['end'],offset)
    window=_window(client['events'],actors,settings,case)
    receipts=[{k:a[k] for k in ('body','items','generation','due','observed_export','physical_time_s')}
              for a in actors]
    return values,dict(receipts=receipts,event_window=window,cycle_start_clock='actor birth',clock_offset=offset),actors


def inspect(pair:Path,profile:dict)->dict:
    """Derive occupancy, custody and primary birth-relative service solely from raw evidence."""
    try:
        settings=_settings(profile)
        values,witnesses,records={},{},{}
        for arm in ('reference','case'):
            values[arm],witnesses[arm],records[arm]=_arm(Path(pair)/arm,settings,arm=='case')
        ref,case=records['reference'],records['case']
        require([(x['body'],x['items'],x['contents']) for x in ref]==
                [(x['body'],x['items'],x['contents']) for x in case],'Unmatched source packages')
        def late(job):
            return job['observed_export']>job['due']
        a,b=sum(map(late,ref)),sum(map(late,case))
        onset=min((y['due'] for x,y in zip(ref,case,strict=True) if late(y) and not late(x)),default=None)
        window=witnesses['case']['event_window']
        return dict(values=values,witnesses=witnesses,
                    physical=dict(status='COMPLETE',reference=a,candidate=b,excess=b-a,first_incremental=onset),
                    events=[[*window,onset]] if window else [],excluded=[])
    except (OSError,IndexError,KeyError,TypeError,ArithmeticError,AttributeError,struct.error) as exc:
        raise ValueError('Malformed native handoff evidence: '+str(exc)) from exc
