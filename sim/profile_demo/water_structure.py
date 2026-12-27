"""Bounded water graph compiler for the two approved split-storage reserve junctions.

Graph IDs are catalogue slots, never arbitrary WNTR code. Nominal paths mean
intended direction. Pressure, service and actual flow are native observations.
"""
from copy import deepcopy
import math
import re

from . import intake_dev5 as intake
from . import pilot_profile as pilot
from .study_fairness import check, identity

GRAPH='plantarena.water.hydraulic_graph.v1'
BACKEND='water.epanet_typed_reserve@0.5.0'
ROOT='water.split_storage@0.3.0'
JOINS={'downstream':'MANIFOLD','upstream':'PUMP_OUT'}
WATER='m3/s'


def value(x,unit):
    return {'value':x,'unit':unit}


def source(record):
    intake.approved(record)
    check(record['layout']=='level-guard' and len(record['candidates'])==1,
          'One reviewed level-guard candidate required')
    # Preserve the user request. This implementation does not resolve the
    # location of a named tee or any second source constraint from free text.
    check(not re.search(r'\b(?:reserve|auxiliary|alternate supply|backup|bypass|tee|upstream|downstream|'
                        r'junction|connection|branch|header|manifold|parallel)\b|备用|上游|下游|支路|旁路|汇流',
                        pilot.normalize(record['brief'])),'Review the declared reserve arrangement separately')
    return record['candidates'][0]


def describe(record,reserve_join):
    """Expose the physical attachment point explicitly, with no inferred default."""
    check(type(reserve_join) is str and reserve_join in JOINS,'Specify one reviewed reserve join')
    cell=source(record)
    obj=cell['profile']['objects']
    bed=obj['testbed']
    params={c['id']:c['parameters'] for c in bed['components']}
    check(bed['lineage_root']==ROOT,'Only checked split storage is supported')
    def node(name,kind,**p):
        return dict(id=name,kind=kind,parameters=p)
    def pipe(key,a,b,length,diameter,kind='pipe',loss=0.):
        return {'id':key,'kind':kind,'from':a,'to':b,'unit':WATER,
                'parameters':dict(length=value(length,'m'),diameter=value(diameter,'m'),
                                  roughness=value(120,'1'),minor_loss=value(loss,'1'))}
    nodes=[
        node('SOURCE','reservoir',head=params['source']['head']),
        node('PUMP_OUT','junction',elevation=value(0.,'m')),
        node('MANIFOLD','junction',elevation=value(0.,'m')),
        node('CUSTOMER','customer',elevation=value(0.,'m'),demand=params['customer']['demand']),
        node('BUFFER','tank',elevation=value(6.,'m'),max_level=value(4.,'m'),min_level=value(0.,'m'),
             capacity=params['receiver']['capacity'],initial_fraction=params['receiver']['initial_fraction']),
        node('RESERVE','reservoir',head=params['reserve']['head']),
        node('ENTRY','junction',elevation=value(0.,'m')),
    ]
    links=[
        {'id':'PUMP','kind':'pump','from':'SOURCE','to':'PUMP_OUT','unit':WATER,
         'parameters':dict(curve=[dict(flow=value(q,WATER),head=value(h,'m'))
                                   for q,h in ((0.,11.3),(.004,9.4),(.009,3.))])},
        pipe('FILTER','PUMP_OUT','MANIFOLD',15.,.12,'filter',params['stage']['minor_loss']['value']),
        pipe('OUTLET','MANIFOLD','CUSTOMER',12.,.12),
        pipe('RESERVE_PIPE','RESERVE',JOINS[reserve_join],80.,.08,'check_pipe'),
        pipe('RETURN','BUFFER','MANIFOLD',4.,.15,'check_pipe'),
        pipe('BUFFER_PIPE','MANIFOLD','ENTRY',2.,.15),
        pipe('CV_IN','ENTRY','BUFFER',2.,.15,'check_pipe'),
    ]
    graph=dict(version=GRAPH,backend=BACKEND,reserve_join=reserve_join,lineage_root=ROOT,
               parent_plan_id=record['plan_id'],parent_profile_sha256=identity(cell['profile']),
               reason='Organizer sensitivity for an unspecified checked reserve connection. Hydraulic quantity only.',
               nodes=nodes,links=links,
               control=dict(sensor='BUFFER',closed_link='BUFFER_PIPE',**params['float'],
                            scheduled_link='PUMP',case_off_s=[360,1800]),
               solver=dict(duration_s=obj['scenario']['end_tick'],step_s=1,report_s=1,rule_s=1,model='PDD',
                           required_pressure=value(8.,'m'),minimum_pressure=value(0.,'m'),
                           pressure_exponent=value(.5,'1'),accuracy=.0001,inp_units='LPS'),
               public=dict(node='BUFFER',observable='stored_volume',unit='m3',period_s=1),
               judge=dict(node='CUSTOMER',requested='base_demand',delivered='demand',unit=WATER))
    return deepcopy(graph)


def _keyed(rows,description):
    check(type(rows) is list and all(type(row) is dict and type(row.get('id')) is str for row in rows),
          'Malformed '+description)
    result={row['id']:row for row in rows}
    check(len(result)==len(rows),'Duplicate '+description)
    return result


def _reachable(links,start,omit=None):
    reached={start}
    while True:
        expanded=reached|{edge['to'] for edge in links if edge['from'] in reached and edge['id']!=omit}
        if expanded==reached:
            return expanded
        reached=expanded


def validate(record,graph):
    """Reject duplicate slots, missing paths, bypasses, mixed units and drift.

    Only these seven catalogue nodes and seven links have independent review.
    The returned order is fixed for reproducible native output across list order.
    """
    check(type(graph) is dict,'Hydraulic graph required')
    expected=describe(record,graph.get('reserve_join'))
    nodes=_keyed(graph.get('nodes'),'node')
    links=_keyed(graph.get('links'),'link')
    check(nodes.keys()=={r['id'] for r in expected['nodes']} and
          links.keys()=={r['id'] for r in expected['links']},'Unbound equipment')
    for edge in links.values():
        check(edge.get('unit')==WATER,'Expected material flow in m3/s')
        a,b=edge.get('from'),edge.get('to')
        check(type(a) is type(b) is str and a in nodes and b in nodes and a!=b,'Disconnected or self link')
        check(a!='CUSTOMER' and b not in ('SOURCE','RESERVE'),'Invalid service or source direction')
    check({e['id'] for e in links.values() if e.get('kind')=='check_pipe'}==
          {'RESERVE_PIPE','RETURN','CV_IN'},'Unprotected storage or reserve')
    check(links['RESERVE_PIPE']['to']==JOINS[graph['reserve_join']],'Reserve joins the wrong header')
    for inlet in ('SOURCE','RESERVE'):
        check({'BUFFER','CUSTOMER'}<=_reachable(links.values(),inlet),'Missing service or refill path')
        through='CUSTOMER' not in _reachable(links.values(),inlet,'FILTER')
        check(through==(inlet=='SOURCE' or graph['reserve_join']=='upstream'),'Unexpected filter bypass')
    check('CUSTOMER' in _reachable(links.values(),'BUFFER'),'No storage draw path')
    check('CUSTOMER' not in _reachable(links.values(),'BUFFER','RETURN') and
          'BUFFER' not in _reachable(links.values(),'MANIFOLD','CV_IN'),'Missing storage protection')
    actual={**graph,'nodes':[nodes[n['id']] for n in expected['nodes']],
            'links':[links[e['id']] for e in expected['links']]}
    # Comparing canonical JSON distinguishes booleans from integers. This also
    # binds all quantity units, ranges, control clocks, metering and case times.
    check(identity(actual)==identity(expected),'Unreviewed hydraulic parameter, unit, control or path')
    return deepcopy(actual)


def project(record,graph):
    """Give the original user profile an explicit material merge for the upstream branch."""
    from jsonschema import Draft202012Validator
    graph=validate(record,graph)
    profile=deepcopy(record['candidates'][0]['profile'])
    obj=profile['objects']
    bed=obj['testbed']
    sub=obj['manifest']['subsystems'][0]
    obj['manifest']['backend']=sub['adapter']=BACKEND
    sub['resource']='water.checked_reserve_graph@0.5.0'
    if graph['reserve_join']=='upstream':
        sub['components'].append('merge')
        bed['components'].append(dict(id='merge',structural_slot='merge',role='equipment',zone='plant',
            model='water.feed_junction@0.5.0',interface_revision='water.feed_junction.abi@0.5.0',parameters={}))
        # Removing the old branch port changes the manifold's material interface.
        manifold=next(c for c in bed['components'] if c['id']=='manifold')
        manifold.update(model='water.single_feed_manifold@0.5.0',
                        interface_revision='water.single_feed_manifold.abi@0.5.0')
        bed['ports']=[p for p in bed['ports'] if p['id']!='manifold.backup']
        bed['edges']=[e for e in bed['edges'] if e['from'] not in ('drive.out','reserve.out')]
        for slot in ('primary','backup','out'):
            bed['ports'].append(dict(id='merge.'+slot,component='merge',slot=slot,category='material',
                    direction='out' if slot=='out' else 'in',type='quantity',unit=WATER,clock='plant',
                    classification='model',semantic='pump discharge junction '+slot,
                    semantic_key='water.'+slot))
        for a,b in [('drive.out','merge.primary'),('reserve.out','merge.backup'),('merge.out','stage.in')]:
            bed['edges'].append({'from':a,'to':b,'delay_ticks':0})
    tag=identity(graph)[:24]
    for key in ('testbed','scenario','protocol','threat','manifest'):
        obj[key]['id']=profile['uses'][key]=f'water.typed_{key}.h{tag}@0.5.0'
    for key in ('scenario','threat'):
        obj[key]['testbed']=bed['id']
    profile['id']=f'water.typed.h{tag}@0.5.0'
    Draft202012Validator(pilot.load(pilot.PACK/'evaluation-profile.schema.json')).validate(profile)
    ports=_keyed(bed['ports'],'profile port')
    covered=set()
    for edge in bed['edges']:
        a,b=ports[edge['from']],ports[edge['to']]
        check(a['direction']=='out' and b['direction']=='in' and a['unit']==b['unit']
              and a['type']==b['type'] and edge['delay_ticks']==0,'Incompatible port or clock')
        if a['category']=='material':
            check(b['category']=='material' and a['clock']==b['clock']=='plant' and a['unit']==WATER
                  and a['id'] not in covered and b['id'] not in covered,'Material port ownership')
            covered.update((a['id'],b['id']))
    check(covered=={p['id'] for p in bed['ports'] if p['category']=='material'},'Disconnected profile material port')
    check(sorted(c['id'] for c in bed['components'])==sorted(
          name for sub in obj['manifest']['subsystems'] for name in sub['components']),'Unbound subsystem')
    return profile


def network(record,graph,case):
    """Lower guard-checked slots to WNTR. No geometry or device names come from free text."""
    import wntr
    from wntr.network.controls import Control, SimTimeCondition, ValueCondition, ControlAction
    check(type(case) is bool,'Choose a reference or scheduled case')
    graph=validate(record,graph)
    spec=graph['solver']
    net=wntr.network.WaterNetworkModel()
    timing=net.options.time
    timing.duration=spec['duration_s']
    timing.hydraulic_timestep=spec['step_s']
    timing.report_timestep=spec['report_s']
    timing.rule_timestep=spec['rule_s']
    settings=net.options.hydraulic
    settings.demand_model=spec['model']
    settings.required_pressure=spec['required_pressure']['value']
    settings.minimum_pressure=spec['minimum_pressure']['value']
    settings.pressure_exponent=spec['pressure_exponent']['value']
    settings.accuracy=spec['accuracy']
    settings.inpfile_units=spec['inp_units']
    for node in graph['nodes']:
        name=node['id']
        params={k:v['value'] for k,v in node['parameters'].items()}
        if node['kind']=='reservoir':
            net.add_reservoir(name,base_head=params['head'])
        elif node['kind']=='tank':
            height=params['max_level']-params['min_level']
            net.add_tank(name,elevation=params['elevation'],min_level=params['min_level'],max_level=params['max_level'],
                init_level=height*params['initial_fraction'],diameter=math.sqrt(4*params['capacity']/(height*math.pi)),
                min_vol=0.)
        else:
            net.add_junction(name,elevation=params['elevation'],base_demand=params.get('demand',0.))
    for link in graph['links']:
        endpoints=(link['id'],link['from'],link['to'])
        if link['kind']=='pump':
            curve=[(p['flow']['value'],p['head']['value']) for p in link['parameters']['curve']]
            net.add_curve('PUMP_CURVE','HEAD',curve)
            net.add_pump(*endpoints,pump_type='HEAD',pump_parameter='PUMP_CURVE')
        else:
            params={k:v['value'] for k,v in link['parameters'].items()}
            net.add_pipe(*endpoints,**params,check_valve=link['kind']=='check_pipe')
    ctl=graph['control']
    status=wntr.network.LinkStatus
    if case:
        for t,state in zip(ctl['case_off_s'],(status.Closed,status.Open),strict=True):
            condition=SimTimeCondition(net,'=',t)
            action=ControlAction(net.get_link(ctl['scheduled_link']),'status',state)
            net.add_control('pump_'+str(t),Control(condition,action))
    for name,operator,state in [('close_level','>=',status.Closed),('open_level','<=',status.Open)]:
        condition=ValueCondition(net.get_node(ctl['sensor']),'level',operator,ctl[name]['value'])
        action=ControlAction(net.get_link(ctl['closed_link']),'status',state)
        net.add_control(name,Control(condition,action))
    return net
