"""Native atmospheric elevated-storage service. No solver access during evidence review."""
from decimal import Decimal
import importlib.metadata
import math
import os
from pathlib import Path
import sys

from . import family_engine as family
from .study_fairness import check, digest, identity

BACKEND='water.epanet23_gravity@0.1.0'
RAW=family.RAW
CONTROL=dict(sensor='BUFFER',scheduled_link='PUMP',case_off_s=[360,1800],admissible_level_m=[.15,3.9])


def equipment(spec):
    check(set(spec)=={'layout','outlets','capacity_m3','demand_lps','split'} and spec['layout'] in ('direct','trunk')
          and type(spec['outlets']) is int and spec['outlets'] in (1,2) and spec['split']=='equal' and
          (spec['layout']=='direct' or spec['outlets']==2),'Unreviewed service geometry')
    check(type(spec['capacity_m3']) is float and 10<=spec['capacity_m3']<=16,'Unsupported storage')
    text=spec['demand_lps']
    check(type(text) is str and len(text)<=8 and text.isascii() and text.replace('.','',1).isdigit() and
          len(text.partition('.')[2])<=6 and Decimal('3.75')<=Decimal(text)<=5,'Unsupported total service')
    return ('CUSTOMER','CUSTOMER2')[:spec['outlets']]


def paths(graph,omit=None):
    """Node reachability after removing a node, with no use of service outcomes."""
    nodes={c['id'] for c in graph['nodes']}
    check(len(nodes)==len(graph['nodes']),'Duplicate hydraulic node')
    reachable={'SOURCE'}-{omit}
    for _ in nodes:
        old=set(reachable)
        for link in graph['links']:
            left,right=link['from'],link['to']
            check(left in nodes and right in nodes and left!=right,'Unknown hydraulic endpoint')
            if left in reachable and right!=omit:
                reachable.add(right)
        if old==reachable:
            break
    return reachable


def structure(spec,graph):
    customers=equipment(spec)
    header=spec['layout']=='trunk'
    nodes=['SOURCE','PUMP_OUT','BUFFER']+(['HEADER'] if header else [])+list(customers)
    check([n['id'] for n in graph['nodes']]==nodes and graph['backend']==BACKEND and
          [n['kind'] for n in graph['nodes']]==['reservoir','junction','tank']+
              (['junction'] if header else [])+['customer']*len(customers),'Node set or order')
    check(identity(graph['control'])==identity(CONTROL) and graph['solver']['duration_s']==3600 and
          all(graph['solver'][k]==1 for k in ('step_s','report_s','rule_s')),'Pump or clock changed')
    edges=[('PUMP','SOURCE','PUMP_OUT'),('FILTER','PUMP_OUT','BUFFER')]
    if header:
        edges.append(('TRUNK','BUFFER','HEADER'))
    for key in customers:
        edges.append(('OUTLET'+key.removeprefix('CUSTOMER'),'HEADER' if header else 'BUFFER',key))
    check([(v['id'],v['from'],v['to']) for v in graph['links']]==edges and
          all(k['unit']=='m3/s' for k in graph['links']),'Different hydraulic routing')
    check(paths(graph)==set(nodes) and not set(customers).intersection(paths(graph,'BUFFER')),
          'Every service path must pass through elevated storage')
    tank=graph['nodes'][2]['parameters']
    check(tank['capacity']==dict(value=spec['capacity_m3'],unit='m3') and
          [tank[key]['value'] for key in ('min_level','max_level','initial_fraction','elevation')]==
          [0.,4.,.75,6.],'Different tank geometry')
    demand=Decimal(spec['demand_lps'])/(1000*len(customers))
    check(all(n['parameters']['demand']==dict(value=float(demand),unit='m3/s')
              for n in graph['nodes'][-len(customers):]),'Different demand')
    return dict(nodes=nodes,edges=[list(e) for e in edges],storage_required=True,
                downstream_served_without_storage=[],public_sensor='BUFFER')


def lower(graph,standby):
    import wntr
    from wntr.network.controls import Control, SimTimeCondition, ControlAction
    net=wntr.network.WaterNetworkModel()
    clock=net.options.time
    clock.duration=graph['solver']['duration_s']
    clock.hydraulic_timestep=clock.report_timestep=clock.rule_timestep=1
    opts=net.options.hydraulic
    opts.demand_model='PDD'
    opts.required_pressure=8.
    opts.minimum_pressure=0.
    opts.pressure_exponent=.5
    opts.accuracy=.0001
    opts.inpfile_units='LPS'
    for node in graph['nodes']:
        key=node['id']
        values={n:v['value'] for n,v in node['parameters'].items()}
        if node['kind']=='tank':
            height=values['max_level']-values['min_level']
            net.add_tank(key,elevation=values['elevation'],init_level=height*values['initial_fraction'],
                         diameter=math.sqrt(4*values['capacity']/(math.pi*height)),min_vol=0.,
                         min_level=values['min_level'],max_level=values['max_level'])
        elif node['kind']=='reservoir':
            net.add_reservoir(key,base_head=values['head'])
        else:
            net.add_junction(key,elevation=values['elevation'],base_demand=values.get('demand',0.))
    for edge in graph['links']:
        args=(edge['id'],edge['from'],edge['to'])
        if edge['kind']=='pump':
            curve=[(point['flow']['value'],point['head']['value']) for point in edge['parameters']['curve']]
            net.add_curve('PUMP_CURVE','HEAD',curve)
            net.add_pump(*args,pump_type='HEAD',pump_parameter='PUMP_CURVE')
        else:
            net.add_pipe(*args,**{k:v['value'] for k,v in edge['parameters'].items()},check_valve=False)
    if standby:
        for t,target in zip(graph['control']['case_off_s'],(wntr.network.LinkStatus.Closed,wntr.network.LinkStatus.Open),
                            strict=True):
            command=ControlAction(net.get_link(graph['control']['scheduled_link']),'status',target)
            net.add_control('pump_'+str(t),Control(SimTimeCondition(net,'=',t),command))
    return net


def solve(spec,graph,folder,standby):
    check(type(standby) is bool and os.name=='nt' and sys.version_info[:2]==(3,12)
          and importlib.metadata.version('wntr')=='1.3.2','Requires pinned Windows 3.12 environment')
    import wntr
    from wntr.network.io import write_inpfile
    structure(spec,graph)
    customers=equipment(spec)
    folder=Path(folder).resolve()
    folder.mkdir(exist_ok=False,parents=True)
    inp=folder/'hydraulic.inp'
    net=lower(graph,standby)
    write_inpfile(net,str(inp),units='LPS',version=2.2)
    check(all(not link.check_valve for k,link in net.pipes()),'Unexpected pipe valve')
    lowered=wntr.network.WaterNetworkModel(str(inp))
    check({k:(v.start_node_name,v.end_node_name) for k,v in lowered.links()}==
          {x['id']:(x['from'],x['to']) for x in graph['links']},'Changed lowered incidence')
    check(len(lowered.control_name_list)==(2 if standby else 0),'Unexpected controller')
    pin=digest(inp)
    with family.engine._LOCK:
        path=family.engine.engine_path()
        peak=family.FamilyToolkit(path,customers).solve(folder,float(Decimal(spec['demand_lps'])/len(customers)))
        check(path==family.engine.engine_path() and digest(inp)==pin,'Runtime changed during simulation')
    return dict(backend=BACKEND,engine_sha256=family.engine.ENGINE_SHA256,api_version=20300,wntr_version='1.3.2',
                direct_peak_lps=peak,standby=standby,customers=list(customers),
                files={k:digest(folder/k) for k in RAW},official_engine=False,admitted=False,formal_rank=None)


def projections(spec,folder):
    from wntr.epanet.io import BinFile
    raw=BinFile().read(str(folder/'hydraulic.bin'),convergence_error=True)
    check(list(raw.node['pressure'].index)==list(range(3601)),'Incomplete native report')
    return dict(observations_m3=(raw.node['pressure']['BUFFER'].to_numpy(dtype=float)[:3600]
                *(spec['capacity_m3']/4.)).tolist(),delivery_m3_s={
                    k:raw.node['demand'][k].to_numpy(dtype=float)[:3600].tolist() for k in equipment(spec)})
