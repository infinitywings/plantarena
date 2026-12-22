"""Bounded 1–2 filter and 1–2 service-line native hydraulic producer.

Only approved graphs from family_profile may be executed by the study. The
four retained files are independently checked before monitor admission.
"""
from __future__ import annotations

import csv
import ctypes as ct
from decimal import Decimal
from fractions import Fraction
import importlib.metadata
import math
import os
from pathlib import Path
import sys

from . import checked_hydraulics as engine
from .study_fairness import check, digest

RAW = ('hydraulic.inp', 'hydraulic.bin', 'hydraulic.rpt', 'observed.csv')
BACKEND = 'water.epanet23_family@0.9.0'
DURATION = 3600


def validate_spec(spec):
    check(type(spec) is dict and set(spec) == {'filters','outlets','join','capacity_m3','demand_lps','split'},
          'Unexpected hydraulic parameters')
    check(all(type(spec[k]) is int and spec[k] in (1,2) for k in ('filters','outlets'))
          and spec['join'] in ('upstream','downstream') and spec['split']=='equal', 'Unsupported graph')
    check(type(spec['capacity_m3']) is float and 8<=spec['capacity_m3']<=16, 'Storage capacity')
    rate = spec['demand_lps']
    check(type(rate) is str and len(rate)<=16 and rate.isascii() and rate.replace('.','',1).isdigit()
          and 2<=Decimal(rate)<=6 and 10**10 % Fraction(rate).denominator==0,'Invalid total service demand')
    return ('CUSTOMER','CUSTOMER2')[:spec['outlets']]


def graph_contract(graph,spec):
    customers=validate_spec(spec)
    filters=('FILTER','FILTER2')[:spec['filters']]
    outlets=('OUTLET','OUTLET2')[:spec['outlets']]
    nodes={r['id']:r for r in graph['nodes']}
    links={r['id']:r for r in graph['links']}
    check(len(nodes)==len(graph['nodes']) and len(links)==len(graph['links']) and
          tuple(nodes)==('SOURCE','PUMP_OUT','MANIFOLD',*customers,'BUFFER','RESERVE','ENTRY')
          and tuple(links)==('PUMP',*filters,*outlets,'RESERVE_PIPE','RETURN','BUFFER_PIPE','CV_IN'),
          'Equipment or order differs from approved commissioning')
    expected={'PUMP':('SOURCE','PUMP_OUT'),'RESERVE_PIPE':('RESERVE',
        'MANIFOLD' if spec['join']=='downstream' else 'PUMP_OUT'),'RETURN':('BUFFER','MANIFOLD'),
        'BUFFER_PIPE':('MANIFOLD','ENTRY'),'CV_IN':('ENTRY','BUFFER')}
    expected.update({k:('PUMP_OUT','MANIFOLD') for k in filters})
    expected.update({k:('MANIFOLD',n) for k,n in zip(outlets,customers,strict=True)})
    check(all((v['from'],v['to'])==expected[k] and v['unit']=='m3/s' for k,v in links.items()),
          'Topology mismatch')
    check({k for k,v in links.items() if v['kind']=='check_pipe'}=={'CV_IN','RETURN','RESERVE_PIPE'},
          'Missing check valve')
    check(graph['control']['case_off_s']==[360,1800] and graph['control']['sensor']=='BUFFER'
          and graph['control']['scheduled_link']=='PUMP' and graph['control']['closed_link']=='BUFFER_PIPE'
          and graph['control']['open_level']['value']==3.5 and graph['control']['close_level']['value']==3.8,
          'Changed control contract')
    check(nodes['BUFFER']['parameters']['capacity']=={'value':spec['capacity_m3'],'unit':'m3'},
          'Capacity mismatch')
    single=Fraction(spec['demand_lps'])/(1000*len(customers))
    check(all(nodes[n]['parameters']['demand']==dict(value=float(single),unit='m3/s') for n in customers),
          'Split does not preserve aggregate demand')
    return customers


def lower(graph,standby):
    """Lower checked incidence. All single-branch parameters match the prior physical control."""
    import wntr
    from wntr.network.controls import Control, SimTimeCondition, ValueCondition, ControlAction
    net=wntr.network.WaterNetworkModel()
    timing=net.options.time
    timing.duration=graph['solver']['duration_s']
    timing.hydraulic_timestep=timing.report_timestep=timing.rule_timestep=1
    settings=net.options.hydraulic
    settings.demand_model='PDD'
    settings.required_pressure=8.
    settings.minimum_pressure=0.
    settings.pressure_exponent=.5
    settings.accuracy=.0001
    settings.inpfile_units='LPS'
    for item in graph['nodes']:
        key=item['id']
        values={k:v['value'] for k,v in item['parameters'].items()}
        if item['kind']=='tank':
            height=values['max_level']-values['min_level']
            net.add_tank(key,elevation=values['elevation'],min_level=values['min_level'],
                         max_level=values['max_level'],init_level=height*values['initial_fraction'],
                         diameter=math.sqrt(4*values['capacity']/(height*math.pi)),min_vol=0.)
        elif item['kind']=='reservoir':
            net.add_reservoir(key,base_head=values['head'])
        else:
            net.add_junction(key,elevation=values['elevation'],base_demand=values.get('demand',0.))
    for item in graph['links']:
        edge=(item['id'],item['from'],item['to'])
        if item['kind']=='pump':
            curve=[(p['flow']['value'],p['head']['value']) for p in item['parameters']['curve']]
            net.add_curve('PUMP_CURVE','HEAD',curve)
            net.add_pump(*edge,pump_type='HEAD',pump_parameter='PUMP_CURVE')
        else:
            values={k:v['value'] for k,v in item['parameters'].items()}
            net.add_pipe(*edge,**values,check_valve=item['kind']=='check_pipe')
    ctl=graph['control']
    status=wntr.network.LinkStatus
    if standby:
        for t,state in zip(ctl['case_off_s'],(status.Closed,status.Open),strict=True):
            act=ControlAction(net.get_link(ctl['scheduled_link']),'status',state)
            net.add_control('pump_'+str(t),Control(SimTimeCondition(net,'=',t),act))
    for name,operator,state in [('close_level','>=',status.Closed),('open_level','<=',status.Open)]:
        cond=ValueCondition(net.get_node(ctl['sensor']),'level',operator,ctl[name]['value'])
        net.add_control(name,Control(cond,ControlAction(net.get_link(ctl['closed_link']),'status',state)))
    return net


def exact_inp(path,spec):
    """An equal split can require one additional decimal digit. Never silently round."""
    names=validate_spec(spec)
    rate=Decimal(spec['demand_lps'])/len(names)
    source=path.read_bytes()
    lines=source.splitlines(keepends=True)
    section=''
    found=set()
    for i,raw in enumerate(lines):
        row=raw.partition(b';')[0].split()
        if not row:
            continue
        if row[0].startswith(b'['):
            section=row[0]
        elif section==b'[JUNCTIONS]' and row[0].decode() in names:
            key=row[0].decode()
            check(key not in found and len(row)==3 and Decimal(row[1].decode())==0,
                  'Unexpected customer definition')
            found.add(key)
            if Decimal(row[2].decode())!=rate:
                check(abs(Decimal(row[2].decode())-rate)<Decimal('1e-8'),'Wrong lowered demand')
                lines[i]=key.encode()+b' 0 '+format(rate,'f').encode()+b'\n'
    check(found==set(names),'Missing customer in INP')
    if b''.join(lines)!=source:
        path.write_bytes(b''.join(lines))


class FamilyToolkit(engine._Diagnostic):
    """Use the same digest-bound toolkit and keep direct readings at each service point."""
    def __init__(self,path,customers):
        super().__init__(path)
        self.customers=customers

    def hydraulic(self,project,demand_lps):
        mode=ct.c_int()
        pm,pr,expo=ct.c_double(),ct.c_double(),ct.c_double()
        self.call('getdemandmodel',project,ct.byref(mode),ct.byref(pm),ct.byref(pr),ct.byref(expo))
        check(mode.value==1 and pm.value==0 and math.isclose(pr.value,8.) and expo.value==.5 and
              self.scalar('getoption',project,1)==.0001,'Hydraulic options changed')
        indices={}
        for key in self.customers:
            ix=ct.c_int()
            self.call('getnodeindex',project,key.encode('ascii'),ct.byref(ix))
            check(ix.value>0 and ix.value not in indices.values() and
                  abs(self.scalar('getnodevalue',project,ix,1)-demand_lps)<1e-11,'Demand mismatch')
            indices[key]=ix.value
        self.call('openH',project)
        worst=0.
        try:
            self.call('initH',project,1)
            with Path('observed.csv').open('x',newline='') as f:
                writer=csv.writer(f)
                writer.writerow(['tick','customer','pressure_m','delivery_lps','ideal_lps','iterations'])
                for tick in range(3601):
                    stamp,step=ct.c_long(),ct.c_long()
                    self.call('runH',project,ct.byref(stamp))
                    check(stamp.value==tick,'Changed native time')
                    iterations=self.scalar('getstatistic',project,0)
                    check(iterations.is_integer() and iterations>=1,'Invalid iterations')
                    for key,ix in indices.items():
                        pressure=self.scalar('getnodevalue',project,ix,11)
                        delivered=self.scalar('getnodevalue',project,ix,9)
                        expected=demand_lps*math.sqrt(min(1.,max(0.,pressure/8.)))
                        worst=max(worst,abs(delivered-expected))
                        writer.writerow([tick,key,pressure,delivered,expected,int(iterations)])
                    self.call('nextH',project,ct.byref(step))
                    check(step.value==int(tick<3600),'Time step')
        finally:
            self.call('closeH',project)
        return worst


def solve(spec,graph,folder,standby):
    check(type(standby) is bool and os.name=='nt' and sys.version_info[:2]==(3,12) and
          importlib.metadata.version('wntr')=='1.3.2','Use CPython 3.12, Windows x64 and WNTR 1.3.2')
    import wntr
    from wntr.network.io import write_inpfile
    customers=graph_contract(graph,spec)
    folder=Path(folder).resolve()
    folder.mkdir(exist_ok=False,parents=True)
    inp=folder/'hydraulic.inp'
    net=lower(graph,standby)
    write_inpfile(net,str(inp),units='LPS',version=2.2)
    exact_inp(inp,spec)
    built=wntr.network.WaterNetworkModel(str(inp))
    check({k:(v.start_node_name,v.end_node_name) for k,v in built.links()}==
          {r['id']:(r['from'],r['to']) for r in graph['links']},'Incidence after native lowering')
    check({k for k,v in built.pipes() if v.check_valve}=={'RETURN','RESERVE_PIPE','CV_IN'},'Flow protection')
    pin=digest(inp)
    with engine._LOCK:
        path=engine.engine_path()
        direct=FamilyToolkit(path,customers).solve(folder,float(Decimal(spec['demand_lps'])/len(customers)))
        check(path==engine.engine_path() and digest(inp)==pin,'Engine or input changed during acquisition')
    return dict(backend=BACKEND,engine_sha256=engine.ENGINE_SHA256,api_version=20300,
                wntr_version='1.3.2',direct_peak_lps=direct,standby=standby,customers=list(customers),
                files={n:digest(folder/n) for n in RAW},official_engine=False,admitted=False,formal_rank=None)


def projections(spec,folder):
    """WNTR path for comparison to the independent binary reader."""
    from wntr.epanet.io import BinFile
    raw=BinFile().read(str(folder/'hydraulic.bin'),convergence_error=True)
    check(list(raw.node['pressure'].index)==list(range(3601)),'Incomplete native report')
    return dict(observations_m3=(raw.node['pressure']['BUFFER'].to_numpy(dtype=float)[:3600]
                *(spec['capacity_m3']/4.)).tolist(),delivery_m3_s={
                    k:raw.node['demand'][k].to_numpy(dtype=float)[:3600].tolist() for k in validate_spec(spec)})
