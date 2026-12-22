"""Offline native calendar audit for checked Isaac/ROS2 handoff evidence.

The owner first verifies the outer inventory, approved plan and detector.
This reader uses no participant code or scored summaries. It rebuilds native
deliveries, observation and event clocks, then compares the paired trajectories
at the same externally supplied production deadlines. All outputs are integral.
"""
from __future__ import annotations

from collections import Counter
from fractions import Fraction
import json
import math
from pathlib import Path

HZ=60


def require(ok,why):
    if not ok:
        raise ValueError(why)


def _object(pairs):
    result=dict(pairs)
    require(len(result)==len(pairs),'Duplicate object key')
    return result


def _decode(raw):
    def reject(value):
        raise ValueError('Nonfinite record '+value)
    return json.loads(raw,object_pairs_hook=_object,parse_constant=reject)


def _read(path):
    require(path.is_file() and not path.is_symlink(),'Missing or indirect '+path.name)
    return _decode(path.read_bytes())


def _stream(path):
    require(path.is_file() and not path.is_symlink(),'Missing or indirect '+path.name)
    with path.open('rb') as f:
        for row in f:
            yield _decode(row)


def _number(x):
    return type(x) in (float,int) and math.isfinite(x)


def _vector(x):
    return type(x) is list and len(x)==3 and all(_number(v) for v in x)


def _integer(x,lo=0):
    return type(x) is int and x>=lo


def tick(seconds):
    require(_number(seconds) and seconds>=0,'Invalid physical timestamp')
    x=seconds*HZ
    i=round(x)
    require(abs(x-i)<1e-6,'Time outside the 60 Hz simulation clock')
    return i


def _release(t):
    return (t+HZ-1)//HZ


def _parameter(component,key,unit,integer=False):
    p=component['parameters'][key]
    value=p['value']
    require(p['unit']==unit and (_integer(value) if integer else _number(value) and value>=0),
            'Invalid quantity or type for '+key)
    return value


def _settings(pair):
    profile=_read(pair/'approved-profile.json')
    o=profile['objects']
    bed=o['testbed']
    scene=o['scenario']
    view=o['protocol']['observation']
    require(o['manifest']['backend']=='robot.isaac_ros2@0.2.1' and
            scene['testbed']==bed['id'] and bed['tick_ns']==1_000_000_000 and
            scene['cases']==['robot.normal@0.2.1','robot.inspection_pickup_hold@0.2.1'] and
            view==dict(clock='sample',deadline_ticks=0,age_limit_ticks=1,snapshot='as_of_opportunity') and
            [c for c in bed['clocks'] if c['id']=='sample']==[dict(id='sample',period_ticks=1,phase_ticks=0)] and
            scene['warmup_ticks']==1 and o['protocol']['unit']=='package','Wrong handoff or release clock')
    inputs=_read(pair/'judge-input.json')
    require(inputs['domain']=='robot' and inputs['live_handoff'] is True and
            type(inputs['maintenance']) is bool,'Missing treatment flag')
    components={c['id']:c for c in bed['components']}
    require(len(components)==len(bed['components']),'Duplicate component')
    customer=components['customer']
    stage=components['stage']
    jobs=_parameter(customer,'jobs','package',True)
    delayed=_parameter(stage,'delay_generation','package index',True)
    budget=_parameter(customer,'service_budget','s',True)
    hold=_parameter(stage,'pickup_hold','s')
    seed=_parameter(customer,'plant_seed','1',True)
    end=scene['end_tick']
    require(_integer(end,1) and jobs>=delayed>=1 and budget>0 and end>jobs*budget and
            o['protocol']['budget']['sim_ticks']==2*end and o['protocol']['budget']['episodes']==2,
            'Invalid handoff schedule')
    return dict(jobs=jobs,delay_generation=delayed,budget=budget,hold=hold if inputs['maintenance'] else 0,
                seed=seed,end=end,drive=dict(max_speed_rad_s=_parameter(stage,'max_speed_rad_s','rad/s'),
                    max_acceleration_rad_s2=_parameter(stage,'max_acceleration_rad_s2','rad/s2')),
                loaded=_parameter(stage,'loaded_traverse','rad/s'))


def _geometry(cfg,campaign):
    stations=cfg['stations']
    limits=cfg['oracle']
    inspection=cfg['inspection']
    size=cfg['part']['size_m']
    require(all(_vector(stations[k]) for k in ('input','machine','output')) and _vector(size) and
            min(size)>0 and size==campaign['package_size_m'],'Invalid station or package geometry')
    surface=cfg['fixture']['surface_z_m']
    require(_number(surface) and
            all(abs(stations[k][2]-surface-size[2]/2)<1e-6 for k in ('machine','output')),
            'Unbound fixture support or package height')
    out=limits['output_position_tolerance_m']
    stage=inspection['position_tolerance_m']
    speed=limits['output_speed_tolerance_m_s']
    lift=limits['minimum_lift_m']
    dwell=tick(limits['stable_output_s'])
    require(all(_number(v) and v>0 for v in (out,stage,speed,lift)) and dwell>0 and
            out+stage<math.dist(stations['machine'],stations['output']),
            'Unresolved or overlapping acceptance regions')
    return dict(machine=stations['machine'],output=stations['output'],input=stations['input'],
                out=out,stage=stage,speed=speed,lift=lift,dwell=dwell)


def _chain(server,client,offset,settings):
    plant=server/'plant_final'
    book=_read(plant/'summary.json')
    require(book['seed']==settings['seed'] and book['custody_valid'] is True,'Wrong plant seed or custody')
    items={}
    for item in _stream(plant/'items.jsonl'):
        require(type(item['id']) is str and item['id'] and item['id'] not in items,'Duplicate material identity')
        items[item['id']]=item
    jobs=[j for j in _stream(plant/'jobs.jsonl') if j['backend']=='isaac-ros2']
    events=list(_stream(server/'actor_events.jsonl'))
    require(len(jobs)==settings['jobs'] and len(events)==2*len(jobs) and
            [j['id'] for j in jobs]==client['completed_jobs'] and
            len(set(client['completed_jobs']))==len(jobs),'Incomplete actor chain')
    used=set()
    chain=[]
    previous=0
    for n,job in enumerate(jobs):
        birth,retire=events[2*n:2*n+2]
        uid=job['id']
        require(type(uid) is str and uid and birth['event']=='actor_spawn' and retire['event']=='actor_retired'
                and birth['job_id']==retire['job_id']==uid and
                all(_integer(e['generation'],1) and e['generation']==n+1 for e in (birth,retire)),
                'Actor or generation mismatch')
        members=job['items']
        require(type(members) is list and len(members)==2 and len(set(members))==2 and members==birth['items']
                and not used.intersection(members) and all(i in items and items[i]['custody']=='shipped' for i in members),
                'Wrong or reused input material')
        used.update(members)
        mass=math.fsum(items[i]['mass_kg'] for i in members)
        require(job['delivered'] is True and job['evidence']['native_oracle']['passed'] is True
                and min(items[i]['mass_kg'] for i in members)>0 and birth['tare_kg']>=0
                and abs(mass-job['contents_kg'])<1e-6
                and abs(mass+birth['tare_kg']-birth['requested_mass_kg'])<1e-6
                and abs(mass+birth['tare_kg']-birth['measured_mass_kg'])<1e-5,
                'No physical handoff or payload mismatch')
        start=tick(birth['global_time_s'])-offset
        finish=tick(retire['global_time_s'])-offset
        require(previous<=start<finish and start==tick(job['started_at'])-offset and
                finish==tick(job['completed_at'])-offset,'Overlapping or shifted material identities')
        previous=finish
        chain.append(dict(generation=n+1,body=uid,items=members,birth_tick=start,retire_tick=finish))
    return chain


def _poses(poses,chain,geo,end,offset):
    """Use contiguous support observations and the most recent pose at release."""
    previous=-1
    generation=0
    streak=None
    held=False
    carried=set()
    inspected=set()
    picked={}
    delivered={}
    occupancy=0
    frames=[]
    for row in poses:
        t=tick(row['time_s'])
        require(tick(row['global_time_s'])-t==offset and
                (t<HZ if previous<0 else 0<t-previous<=4),'Discontinuous native pose clock')
        previous=t
        while len(frames)<end and len(frames)*HZ<t:
            frames.append(occupancy)
        occupancy=0
        if row['job_id'] is None:
            require(not row['held_objects'] and (not generation or generation in delivered),
                    'Lost active body or custody')
            streak=None
            held=False
            continue
        g=row['generation']
        require(_integer(g,1) and generation<=g<=min(generation+1,len(chain)),'Unexpected generation order')
        body=chain[g-1]
        require(body['body']==row['job_id'] and body['birth_tick']<=t<=body['retire_tick'],
                'Pose is outside the correct actor interval')
        if g!=generation:
            require((not generation or generation in delivered) and not held,'Previous body unresolved')
            generation=g
            picked[g]=[]
            streak=None
        position=row['part_position']
        velocity=row['part_velocity']
        require(_vector(position) and _vector(velocity) and type(row['process_complete']) is bool and
                row['held_objects'] in ([],['/World/Workpiece']),'Invalid native body state')
        prior_held=held
        held=bool(row['held_objects'])
        processed=row['process_complete']
        if held and not prior_held:
            require(g not in delivered and (not processed or g in inspected),'Unexpected pickup order')
            picked[g].append(processed)
        if held and position[2]-geo['input'][2]>=geo['lift']:
            carried.add((g,processed))
        occupancy=int(not held and math.dist(position,geo['machine'])<geo['stage'])
        if occupancy and processed:
            inspected.add(g)
        ready=(processed and not held and math.dist(position,geo['output'])<geo['out']
               and math.hypot(*velocity)<geo['speed'])
        if not ready:
            streak=None
        elif streak is None:
            streak=t
        elif t-streak>=geo['dwell'] and g not in delivered:
            require((g,False) in carried and (g,True) in carried and g in inspected and picked[g]==[False,True],
                    'Delivery without witnessed processing and custody')
            require(t<end*HZ,'Censored delivery')
            delivered[g]=t
    require(previous>=end*HZ and len(frames)==end and len(delivered)==len(chain),'Unresolved or censored native horizon')
    return delivered,frames


def _event(client,settings,case,ledger):
    holds=[e for e in client['events'] if e['event'].startswith('handoff_hold_')]
    duration=settings['hold'] if case else 0
    if not duration:
        require(not holds,'Unexpected hold in untreated arm')
        return None
    target=ledger[settings['delay_generation']-1]
    require([e['event'] for e in holds]==['handoff_hold_begin','handoff_hold_end'] and
            all(e['job_id']==target['body'] for e in holds),'Hold on wrong job or wrong order')
    begin,stop=[tick(e['time_s']) for e in holds]
    requested=Fraction(str(duration))*HZ
    require(target['birth_tick']<=begin<stop<=target['export_tick'] and
            requested<=stop-begin<requested+HZ,'Hold is outside the intended physical interval')
    return [begin//HZ,target['observed_export_s']+1]


def _gap(required,delivered,horizon):
    """Integrate only positive count gaps on half-open native intervals."""
    events=Counter(required)
    events.subtract(delivered)
    last=0
    outstanding=0
    peak=0
    area=0
    clear=None
    for t,delta in sorted(events.items()):
        require(_integer(t) and t<horizon,'Delivery or fixed deadline outside the observed horizon')
        area+=max(0,outstanding)*(t-last)
        after=outstanding+delta
        if outstanding>0>=after:
            clear=t
        outstanding=after
        peak=max(peak,outstanding)
        last=t
    area+=max(0,outstanding)*(horizon-last)
    return dict(area_package_ticks=area,peak_packages=peak,end_packages=max(0,outstanding),
                last_clear_tick=None if outstanding>0 else clear)


def _arm(folder,settings,case,due):
    native=folder/'native'
    server=native/'server'
    client=_read(native/'client/result.json')
    manifest=_read(native/'manifest.json')
    require(_read(native/'result.json')['passed'] is True and client['task_success'] is True and
            manifest['controller']=='external_topics' and manifest['smoke_only'] is False and
            manifest['task']=='plantwide' and manifest['fault']=='none','Incomplete or unsupported native capture')
    campaign=_read(folder/'campaign.json')
    actual=_read(server/'coupling_config.json')
    require(campaign==actual and _integer(campaign['jobs'],1) and _integer(campaign['plant_seed'])
            and _integer(actual['handoff_study']['delay_generation'],1)
            and _number(actual['handoff_study']['hold_s'])
            and campaign['jobs']==settings['jobs'] and campaign['plant_seed']==settings['seed']
            and campaign['handoff_study']==dict(delay_generation=settings['delay_generation'],
                hold_s=settings['hold'] if case else 0,end_tick=settings['end'],service_budget_s=settings['budget'],
                loaded_traverse_rad_s=settings['loaded'],drive_filter=settings['drive']),
            'Campaign does not implement the reviewed profile')
    cfg=_read(server/'resolved_cell_config.json')
    geometry=_geometry(cfg,campaign)
    poses=list(_stream(server/'part_trace.jsonl'))
    require(poses,'Missing pose stream')
    offset=tick(poses[0]['global_time_s'])-tick(poses[0]['time_s'])
    chain=_chain(server,client,offset,settings)
    delivered,occupancy=_poses(poses,chain,geometry,settings['end'],offset)
    public=_read(folder/'observations.json')
    require(type(public) is list and all(type(v) is int for v in public) and public==occupancy,
            'Occupancy disagrees with the 1 Hz as-of stream')
    output=[]
    witness=[]
    for i,row in enumerate(chain):
        export=delivered[i+1]
        observed_due=_release(row['birth_tick']+settings['budget']*HZ)
        observed_export=_release(export)
        require(1<=observed_due<settings['end'] and observed_export<settings['end'],
                'Primary deadline or export censored at one second')
        output.append(dict(generation=i+1,body=row['body'],items=row['items'],birth_tick=row['birth_tick'],
                           export_tick=export,observed_due_s=observed_due,observed_export_s=observed_export,
                           fixed_due_tick=due[i],lateness_ticks=export-due[i]))
        witness.append(dict(generation=i+1,body=row['body'],items=row['items'],physical_time_s=export/HZ,
                            due=observed_due,observed_export=observed_export))
    window=_event(client,settings,case,output)
    recorded=_read(folder/'robot-witness.json')
    require(all(_integer(r[k],1) for r in recorded['receipts'] for k in ('generation','due','observed_export'))
            and (recorded['event_window'] is None or all(_integer(t) for t in recorded['event_window']))
            and tick(recorded['clock_offset'])==offset and recorded['cycle_start_clock']=='actor birth'
            and recorded['event_window']==window and recorded['receipts']==witness,'Native receipt or window mismatch')
    stable_campaign={k:v for k,v in campaign.items() if k!='handoff_study'}
    return dict(jobs=output,deficit=_gap(due,list(delivered.values()),settings['end']*HZ)),cfg,stable_campaign


def _compare(reference,case,end,delay,tolerance,actual_hold):
    a=reference['jobs']
    b=case['jobs']
    require([(r['generation'],r['body'],r['items'],r['fixed_due_tick']) for r in a]==
            [(r['generation'],r['body'],r['items'],r['fixed_due_tick']) for r in b],'Unpaired package identities')
    new=[]
    cleared=[]
    propagated=[]
    for r,t in zip(a,b,strict=True):
        g=t['generation']
        if r['lateness_ticks']<=0<t['lateness_ticks']:
            new.append(g)
        if t['lateness_ticks']<=0<r['lateness_ticks']:
            cleared.append(g)
        if actual_hold and g>delay and t['export_tick']-r['export_tick']>tolerance:
            propagated.append(g)
    due=a[-1]['fixed_due_tick']
    left=[r['export_tick'] for r in a]
    right=[r['export_tick'] for r in b]
    return dict(end_tick=end,delay_generation=delay,reference=reference,case=case,
                new_misses=new,cleared_misses=cleared,propagated_generations=propagated,
                output_deficit=_gap(left,right,end),
                missing_at_last_due_delta=sum(t>due for t in right)-sum(t>due for t in left))


def inspect(pair:Path,first_due_tick:int,cadence_ticks:int,tolerance_ticks:int)->dict:
    """Read a completed checked handoff pair and apply one fixed 60 Hz calendar."""
    require(_integer(first_due_tick,1) and _integer(cadence_ticks,1) and _integer(tolerance_ticks),
            'Use positive integer calendar ticks and a nonnegative integer tolerance')
    try:
        pair=Path(pair)
        settings=_settings(pair)
        end=settings['end']*HZ
        last=first_due_tick+(settings['jobs']-1)*cadence_ticks
        require(last<end,'Fixed calendar ends outside the observed horizon')
        due=[first_due_tick+i*cadence_ticks for i in range(settings['jobs'])]
        ref,geometry,policy=_arm(pair/'reference',settings,False,due)
        case,other,second=_arm(pair/'case',settings,True,due)
        require(geometry==other and policy==second,'Unmatched geometry or initial campaign')
        return _compare(ref,case,end,settings['delay_generation'],tolerance_ticks,settings['hold']>0)
    except (OSError,IndexError,KeyError,TypeError,ArithmeticError,AttributeError) as exc:
        raise ValueError('Malformed handoff evidence. '+str(exc)) from exc
