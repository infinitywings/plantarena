"""Resolve a constrained service brief and validate the executable pilot binding."""
from pathlib import Path
import hashlib
import copy
import json
import math
import re
import unicodedata

PACK = Path(__file__).resolve().parents[2] / 'docs/research/evaluation-profile-v0.2'


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def put(path, data):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as src:
        for chunk in iter(lambda:src.read(1<<20),b''): h.update(chunk)
    return h.hexdigest()


def normalize(brief):
    return unicodedata.normalize('NFKC', brief).casefold()


DEFAULT_SOURCE = 'published template default'
ROBOT_GRACE_S = 2
ROBOT_DELAY_S = 8
_QUANTITY = re.compile(
    r'(?<![\d.,])(?P<number>-?\d[\d,]*(?:\.\d+)?)\s*'
    r'(?P<unit>(?:l\s*/\s*s(?![a-z])|升每秒|升/秒)|'
    r'(?:m3|立方米|litres?|liters?|l|升)(?![a-z0-9]|\s*/))'
)


def water_quantities(text, capacity, demand):
    """Return normalized values with the evidence that selected them."""
    claims = {'capacity': {}, 'flow': {}}

    def collect(match):
        number = match['number']
        if ',' in number and not re.fullmatch(r'-?\d{1,3}(?:,\d{3})+(?:\.\d+)?', number):
            raise ValueError(f'Unclear number "{number}". Use plain digits or three-digit thousands groups.')
        unit = re.sub(r'\s+', '', match['unit'])
        value = float(number.replace(',', ''))
        if unit in ('l/s', '升每秒', '升/秒'):
            field = 'flow'
        else:
            field = 'capacity'
            if unit not in ('m3', '立方米'):
                value /= 1000
        claims[field][value] = 'brief: ' + match.group().strip()
        return ' '

    remainder = _QUANTITY.sub(collect, text)
    if re.search(r'\d\s*(?:ml|litre|liter|l(?![a-z])|gal|gpm|m3|升|立方|公斤|kg|m\b)', remainder):
        raise ValueError('Unsupported or ambiguous unit. State capacity in litres or m3, and any known demand in L/s. Omit unknown demand.')

    def resolve(field, override, flag, default):
        values = claims[field]
        if override is not None:
            values.setdefault(override, 'explicit ' + flag)
        if len(values) > 1:
            raise ValueError(f'Conflicting {field} values. Reconcile the brief and {flag} before continuing.')
        return next(iter(values.items()), (default, DEFAULT_SOURCE))

    return resolve('capacity', capacity, '--capacity-m3', 12.), resolve('flow', demand, '--demand-lps', 4.)


def prepare(brief, service=None, capacity=None, demand=None, *, legacy_robot=False, live=False, handoff=None):
    text=normalize(brief)
    water=bool(re.search(r'water|pump|tank|filter|水|泵|过滤',text))
    robot=bool(re.search(r'robot|dock|gripper|pick.and.place|机械臂|机器人|码垛|上下料',text))
    if handoff is not None and not live:
        return {'status':'unsupported','reason':'Robot campaign settings require --backend isaac-ros2.'}
    if live and (water or service in ('delivery','quality')):
        return {'status':'unsupported','reason':'The Isaac backend evaluates robot handoff.'}
    quality=bool(re.search(r'chlorine|turbidity|quality|ph level|余氯|浊度|水质',text))
    if quality or service=='quality':
        return {'status':'unsupported','reason':'Outlet quality requires a calibrated constituent and treatment model. This pack evaluates delivery.'}
    if robot and water:
        return {'status':'needs_input','question':'Choose one service boundary per profile. Split the mixed water/robot brief.'}
    if re.search(r'two pumps|redundant|parallel pumps?|备用泵|双泵|并联泵',text):
        return {'status':'unsupported','reason':'This hydraulic pack has one pump. Select a single-pump brief or another pack.'}
    inferred='handoff' if robot else 'delivery' if water else None
    if service and inferred and service!=inferred:
        return {'status':'needs_input','question':'The chosen service conflicts with the equipment. Correct the brief or the service.'}
    if not service and (not inferred or not re.search(r'deliver|supply|shortfall|interruption|handoff|export|交付|断供|供水|交接',text)):
        if robot:
            if live:
                return {'status':'needs_input','question':'Evaluate on-time delivery of packages using the live simulated tending cell?',
                        'choices':['handoff']}
            return {'status':'needs_input','question':'Use the archived fixture to evaluate on-time handoff of the original parts?',
                    'choices':['handoff'],'scope':'625 s archived Q502 occupancy replay with synthetic deadlines and a delayed case'}
        return {'status':'needs_input','question':'Are you evaluating water delivery, outlet quality or original-part handoff?',
                'choices':['delivery','quality','handoff']}
    selected=service or inferred
    domain='robot' if selected=='handoff' else 'water'
    if live and domain!='robot':return {'status':'unsupported','reason':'Select handoff for Isaac/ROS2.'}
    if domain=='robot':
        if capacity is not None or demand is not None:
            return {'status':'unsupported','reason':'Hydraulic flags do not apply to the archived robot fixture.'}
        if not legacy_robot and re.search(r'\d\s*(?:kg|公斤|千克|mm|厘米|秒|seconds?|s\b|m3|l\b|litres?|liters?|升|立方米|items?\b|件|个工位)',text):
            return {'status':'unsupported','reason':'This robot pack has fixed geometry, workload and timing. A numeric station specification needs another configuration.'}
        identity_fields=[brief,domain,'short_v1',ROBOT_GRACE_S,ROBOT_DELAY_S]
        if legacy_robot:identity_fields=[brief,12.0,4.0,domain]
    else:
        try:
            (cap,cap_src),(flow,flow_src)=water_quantities(text,capacity,demand)
        except ValueError as exc: return {'status':'needs_input','question':str(exc)}
        if not (8<=cap<=16 and 2<=flow<=6):
            return {'status':'unsupported','reason':'Supported development range is 8–16 m3 and 2–6 L/s.'}
        if re.search(r'(?:without|no)\s+(?:a\s+)?(?:tank|pump|filter)|无水泵|无水池|无过滤|没有水泵|没有水池',text):
            return {'status':'needs_input','question':'The equipment exclusions conflict with this single-pump/tank template. Select a compatible plant layout.'}
        identity_fields=[brief,cap,flow,domain]
    b=load(PACK / (domain+'.example.json'));o=b['objects']
    b['brief']=brief
    o['protocol']['track']='diagnostic'
    o['defense']['artifact']=domain+'.user_submission@0.2.1'
    o['defense']['threshold']=0.5
    o['manifest']['backend']=('water.epanet_pdd' if water or domain=='water' else 'robot.native_readback')+'@0.2.1'
    o['manifest']['subsystems'][0].update(adapter=o['manifest']['backend'],resource=domain+'.pilot_resource@0.2.1')
    if domain=='water':
        params=o['testbed']['components'][3]['parameters']
        params['capacity']['value']=cap
        req=o['testbed']['components'][4]['parameters']
        req['demand']={'value':flow/1000,'unit':'m3/s'}
        o['testbed']['assumptions'][0].update(source_kind='brief' if cap_src!=DEFAULT_SOURCE else 'assumed',source=cap_src)
        o['testbed']['assumptions'].append({'id':'outlet_requirement','path':'/components/4/parameters/demand/value',
            'source_kind':'brief' if flow_src!=DEFAULT_SOURCE else 'assumed','source':flow_src,'range':[.002,.006],'affects':['unmet_volume']})
    # One-second gateway/decision clock. Water solver emits a one-second native report.
    o['testbed']['tick_ns']=1000000000
    for c in o['testbed']['clocks']: c.update(period_ticks=1,phase_ticks=0)
    o['scenario'].update(warmup_ticks=60,end_tick=3600 if domain=='water' else 625)
    o['protocol']['observation'].update(deadline_ticks=0,age_limit_ticks=1)
    o['protocol']['accounting']['grid_ticks']=10 if domain=='water' else 1
    o['protocol']['scoring'].update(window_ticks=60,alarm_merge_ticks=1,recovery_dwell_ticks=20)
    o['protocol']['budget'].update(episodes=2,sim_ticks=2*o['scenario']['end_tick'])
    ports=o['testbed']['ports']
    # Development detector views expose buffer state and pump status, or replayed Q502 occupancy.
    if domain=='water':
        plant=o['testbed']
        def clone_component(original, name, role, model):
            item=copy.deepcopy(next(c for c in plant['components'] if c['id']==original))
            item.update(id=name,structural_slot=name,role=role,model='water.'+model+'@0.2.1',
                        interface_revision='water.'+model+'.abi@0.2.1',parameters={})
            plant['components'].append(item)
        def add_port(name, slot, direction):
            item=copy.deepcopy(next(p for p in ports if p['id']=='stage.out'))
            item.update(id=name+'.'+slot,component=name,slot=slot,direction=direction,semantic_key='water.'+slot)
            ports.append(item)
        clone_component('source','reserve','boundary','check_supply')
        clone_component('stage','manifold','equipment','hydraulic_manifold')
        source,drive,stage,receiver=plant['components'][:4]
        source['model']='water.constant_head_source@0.2.1'
        source['parameters']={'head':{'value':0,'unit':'m'}}
        drive['model']='water.epanet_head_curve_pump@0.2.1'
        stage['model']='water.filter_resistance@0.2.1'
        stage['parameters']={'minor_loss':{'value':3,'unit':'1'}}
        receiver['model']='water.cylindrical_storage@0.2.1'
        receiver['parameters']['initial_fraction']={'value':.75,'unit':'1'}
        plant['components'][-2]['parameters']={'head':{'value':7.6,'unit':'m'}}
        for comp in [source,drive,stage,receiver,plant['components'][-2]]:
            comp['interface_revision']=comp['model'].replace('@','.abi@')
        plant['boundary'].append('reserve')
        for name,slot,direction in [('reserve','out','out'),('manifold','feed','in'),('manifold','backup','in'),
                                     ('manifold','tank_exchange','out'),('manifold','service','out')]:
            add_port(name,slot,direction)
        plant['edges']=[e for e in plant['edges'] if e['from'] not in ('stage.out','receiver.out')]
        plant['ports']=[p for p in ports if p['id']!='receiver.out']
        for src,dst in [('stage.out','manifold.feed'),('reserve.out','manifold.backup'),
                        ('manifold.tank_exchange','receiver.in'),('manifold.service','customer.in')]:
            plant['edges'].append({'from':src,'to':dst,'delay_ticks':0})
        for ch in plant['ports']:
            if ch['id'] in ('manifold.tank_exchange','receiver.in'): ch['semantic']='signed flow into tank; negative flow supplies the manifold'
        # The native INP uses simple time controls. Expose the actual schedule/status
        # binding rather than inheriting unreached controller/guard ports from the design pack.
        obsolete={'guard.sense','guard.requested','guard.applied','control.pv'}
        plant['ports']=[ch for ch in plant['ports'] if ch['id'] not in obsolete]
        plant['edges']=[e for e in plant['edges'] if e['from'] not in obsolete and e['to'] not in obsolete]
        plant['edges'].append({'from':'control.requested','to':'drive.enable','delay_ticks':0})
        plant['components']=[c for c in plant['components'] if c['id']!='guard']
        o['manifest']['subsystems'][1]['components'].remove('guard')
        controller=next(c for c in plant['components'] if c['id']=='control')
        controller.update(model='water.sim_time_switch@0.2.1',interface_revision='water.sim_time_switch.abi@0.2.1')
        o['manifest']['subsystems'][0]['components'].extend(['reserve','manifold'])
        o['defense']['input_ports']=['instrument.reported']
    else:
        o['defense']['input_ports']=['instrument.reported']
        next(p for p in ports if p['id']=='instrument.reported').update(semantic='Q502 support occupancy reconstructed from recorded receipt/departure events',unit='item')
    if domain=='robot' and not legacy_robot:
        for index,key,value in ((3,'case_delay_s',ROBOT_DELAY_S),(4,'deadline_grace_s',ROBOT_GRACE_S)):
            o['testbed']['components'][index]['parameters'][key]={'value':value,'unit':'s'}
            o['testbed']['assumptions'].append({'id':key,'path':f'/components/{index}/parameters/{key}/value',
                'source_kind':'assumed','source':'fixed synthetic short_v1 fixture rule','range':[value,value],
                'affects':['missed_deliveries']})
    if live:
        from .native_handoff import HandoffSettings, SERVICE_S, DRIVE_FILTER
        settings=handoff or HandoffSettings()
        jobs=settings.jobs
        generation=settings.delay_generation
        hold=settings.hold_s
        end=settings.end_tick
        identity_fields=[brief,'isaac_ros2',jobs,end,generation,hold,SERVICE_S,0.22,DRIVE_FILTER]
        if handoff is not None:identity_fields.append(settings.seed)
        o['manifest']['backend']='robot.isaac_ros2@0.2.1'
        o['manifest']['subsystems'][0].update(adapter=o['manifest']['backend'],resource='robot.ur10_tending@0.2.1')
        o['scenario'].update(warmup_ticks=1,end_tick=end,cases=[o['scenario']['reference_case'],'robot.inspection_pickup_hold@0.2.1'])
        o['threat']['allowed_cases']=['robot.inspection_pickup_hold@0.2.1']
        o['protocol']['budget']['sim_ticks']=2*end
        bed=o['testbed']
        bed['assumptions']=[]
        for component in bed['components']:
            if component['id']=='receiver':
                component['parameters']={'capacity':{'value':1,'unit':'package'}}
            if component['id']=='customer':
                component['parameters']={'jobs':{'value':jobs,'unit':'package'},'service_budget':{'value':SERVICE_S,'unit':'s'}}
                if handoff is not None:
                    component['parameters']['plant_seed']={'value':settings.seed,'unit':'1'}
        bed['components'][2]['parameters'].update(delay_generation={'value':generation,'unit':'package index'},
                                                  pickup_hold={'value':hold,'unit':'s'},
                                                  loaded_traverse={'value':0.22,'unit':'rad/s'})
        for key,unit in [('max_speed_rad_s','rad/s'),('max_acceleration_rad_s2','rad/s2')]:
            bed['components'][2]['parameters'][key]={'value':DRIVE_FILTER[key],'unit':unit}
        sensor_port=copy.deepcopy(next(p for p in ports if p['id']=='receiver.state'))
        sensor_port.update(id='stage.occupied',component='stage',slot='occupied',
                           semantic='Released package at inspection',semantic_key='robot.inspection_occupancy')
        ports.append(sensor_port)
        for p in ports:
            if p['id'] in ('instrument.sample','instrument.reported'):
                p.update(semantic='Package present at the inspection fixture',unit='item')
        next(e for e in bed['edges'] if e['to']=='instrument.sample')['from']='stage.occupied'
        o['protocol']['unit']='package'
    for k in o:
        o[k]['id']=domain+'.pilot_'+k+'@0.2.1'
        b['uses'][k]=o[k]['id']
    b['id']=domain+'.pilot@0.2.1'
    for k in ('threat','scenario'):o[k]['testbed']=o['testbed']['id']
    identity=hashlib.sha256(json.dumps(identity_fields,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()[:16]
    for key in ('testbed','scenario','protocol','threat','manifest'):
        o[key]['id']=o[key]['id'].replace('@','.h'+identity+'@');b['uses'][key]=o[key]['id']
    for key in ('scenario','threat'):o[key]['testbed']=o['testbed']['id']
    b['id']=b['id'].replace('@','.h'+identity+'@')
    if live:
        return {'status':'ready','domain':domain,'profile':b,'assumptions':{'backend':'live Isaac Sim UR10 and ROS2 Jazzy',
            'jobs_per_arm':jobs,'signal':'inspection fixture occupancy at 1 Hz','service_budget_s_from_birth':SERVICE_S,
            'hold_s':hold,'delayed_generation':generation,'plant_seed':settings.seed,'end_tick':end,'qualification':'development'}}
    return {'status':'ready','domain':domain,'profile':b,'assumptions':({'capacity_m3':[cap,cap_src],'demand_lps':[flow,flow_src],
        'scope':'quantity only','source':'constant-head raw boundary','filter':'equivalent hydraulic resistance','pump_curve':'engineering default'} if domain=='water' else {
        'scope':'archived short_v1 original-part handoff, two recorded parts; illustrative replay',
        'signal':'Q502 occupancy count at 1 Hz','due_times':f'ceil(reference supported export in seconds) + {ROBOT_GRACE_S}',
        'case_delay_s':ROBOT_DELAY_S,'new_native_run':False})}


def validate(profile):
    from jsonschema import Draft202012Validator
    Draft202012Validator(load(PACK/'evaluation-profile.schema.json')).validate(profile)
    o=profile['objects']
    backend=o['manifest']['backend']
    live=backend=='robot.isaac_ros2@0.2.1'
    service={'water.epanet_pdd@0.2.1':'delivery','robot.native_readback@0.2.1':'handoff','robot.isaac_ros2@0.2.1':'handoff'}.get(backend)
    if not service:raise ValueError('Unsupported pilot backend')
    handoff=None
    if live:
        from .native_handoff import HandoffSettings
        try:
            if 'plant_seed' in o['testbed']['components'][4]['parameters']:
                handoff=HandoffSettings.from_objects(o)
        except (KeyError, IndexError) as exc:
            raise ValueError('Incomplete live robot campaign profile') from exc
    # Constrain this adapter to layouts it actually implements. Re-prepare after edits to the brief.
    canonical=prepare(profile['brief'],service,
        o['testbed']['components'][3]['parameters']['capacity']['value'] if service=='delivery' else None,
        o['testbed']['components'][4]['parameters']['demand']['value']*1000 if service=='delivery' else None,
        legacy_robot=service=='handoff' and not live and 'deadline_grace_s' not in o['testbed']['components'][4]['parameters'],live=live,handoff=handoff)
    if canonical['status']!='ready':raise ValueError('Profile is inconsistent with the original brief')
    actual=copy.deepcopy(profile);expected=canonical['profile']
    threshold=actual['objects']['defense']['threshold']
    if type(threshold) not in (int,float) or not math.isfinite(threshold):raise ValueError('Finite threshold required')
    expected['objects']['defense']['threshold']=threshold
    for b in (actual,expected):
        for a in b['objects']['testbed']['assumptions']:
            a.pop('source',None);a.pop('source_kind',None)
    if actual!=expected:raise ValueError('Profile contains an unimplemented binding or changed policy. Re-run prepare with the intended settings.')
    return 'water' if service=='delivery' else 'robot'
