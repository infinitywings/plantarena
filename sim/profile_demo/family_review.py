"""Independent offline EPANET family review. Public tank and per-customer delivery only.

This module reads four raw files without importing a simulator or detector.
Malformed evidence raises ValueError. Well-formed evidence outside the numerical
or physical envelope is retained with valid=False and explicit reasons. The
calling organizer must check the DLL/source pins and compare paired prefixes.
"""
from __future__ import annotations

import csv
from fractions import Fraction
import hashlib
import math
from pathlib import Path
import re
import struct

from . import checked_hydraulic_review as base

FILES = ('hydraulic.inp','hydraulic.bin','hydraulic.rpt','observed.csv')
BACKEND = 'water.epanet23_family@0.9.0'
DIRECT = 'tick,customer,pressure_m,delivery_lps,ideal_lps,iterations'
END = 3600
DIRECT_LIMIT = .00028317
BINARY_LIMIT = .001
require = base.require


class Layout:
    """Checked names, directions, link classes and units in native binary order."""
    def __init__(self, spec):
        require(type(spec) is dict and set(spec)=={'filters','outlets','join','capacity_m3','demand_lps','split'},
                'Expected the exact hydraulic family contract')
        for field in ('filters','outlets'):
            require(type(spec[field]) is int and spec[field] in (1,2), 'Invalid '+field)
        require(spec['join'] in ('downstream','upstream') and spec['split']=='equal','Unsupported header or split')
        self.capacity = spec['capacity_m3']
        require(type(self.capacity) is float and 8<=self.capacity<=16,'Tank outside the reviewed interval')
        raw=spec['demand_lps']
        require(type(raw) is str and len(raw)<=16 and re.fullmatch(r'[0-9]+(?:\.[0-9]*)?',raw),'Expected decimal L/s')
        self.total = Fraction(raw)
        require(2<=self.total<=6 and (10**10)%self.total.denominator==0,
                'Customer demand precision or range outside the reviewed interval')
        self.request = self.total/spec['outlets']
        self.customers = ('CUSTOMER','CUSTOMER2')[:spec['outlets']]
        self.filters = ('FILTER','FILTER2')[:spec['filters']]
        self.outlets = ('OUTLET','OUTLET2')[:spec['outlets']]
        self.upstream = spec['join']=='upstream'
        self.nodes = ('PUMP_OUT','MANIFOLD',*self.customers,'ENTRY','SOURCE','RESERVE','BUFFER')
        self.links = (*self.filters,*self.outlets,'RESERVE_PIPE','RETURN','BUFFER_PIPE','CV_IN','PUMP')
        self.n,self.l = len(self.nodes),len(self.links)
        self.index = {k:i for i,k in enumerate(self.nodes)}
        self.edge = {k:i for i,k in enumerate(self.links)}
        pairs = [('PUMP_OUT','MANIFOLD')]*len(self.filters) + [('MANIFOLD',k) for k in self.customers]
        pairs.extend([('RESERVE','PUMP_OUT' if self.upstream else 'MANIFOLD'),('BUFFER','MANIFOLD'),
                      ('MANIFOLD','ENTRY'),('ENTRY','BUFFER'),('SOURCE','PUMP_OUT')])
        self.incidence = [(self.index[u],self.index[v]) for u,v in pairs]
        self.types = (1,)*(self.l-5)+(0,0,1,0,2)
        self.length = (15,)*len(self.filters)+(12,)*len(self.customers)+(80,4,2,2,0)
        self.mm = (120,)*(self.l-5)+(80,150,150,150,0)
        self.elevation = (0.,)*(self.n-2)+(base.f32(7.6),6.)
        self.width = struct.Struct('<'+str(4*self.n+8*self.l)+'f')
        self.offset = 884+32*(self.n+self.l)+12*self.l+24+4*self.n+8*self.l+32


def network(data, graph, standby):
    """Match every effective WNTR record, including outlet-specific demand."""
    lines = [' '.join(s.split()) for raw in data.decode('ascii').splitlines()
             if (s:=raw.split(';',1)[0].strip())]
    expected=[]
    for entry in base.TEMPLATE.splitlines():
        if entry.startswith('RESERVE_PIPE ') and graph.upstream:
            entry=entry.replace(' MANIFOLD ', ' PUMP_OUT ')
        if entry.startswith('BUFFER 6 '):
            diameter=lines[len(expected)].split()[5]
            require(float(diameter)>0 and abs(math.pi*float(diameter)**2-graph.capacity)<1e-8,
                    'Changed native tank diameter')
            entry=entry.replace('DIAMETER_M',diameter)
        if entry.startswith('CUSTOMER 0 DEMAND_LPS'):
            for name in graph.customers:
                value=lines[len(expected)].split()[-1]
                require(re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',value) and Fraction(value)==graph.request,
                        'Wrong native demand at '+name)
                expected.append(f'{name} 0 {value}')
            continue
        expected.append(entry)
        if entry.startswith('FILTER ') and len(graph.filters)==2:
            expected.append(entry.replace('FILTER ','FILTER2 '))
        if entry.startswith('OUTLET ') and len(graph.customers)==2:
            expected.append(entry.replace('OUTLET ','OUTLET2 ').replace(' CUSTOMER ',' CUSTOMER2 '))
        if entry.startswith('CUSTOMER 0.000000000') and len(graph.customers)==2:
            expected.append(entry.replace('CUSTOMER ','CUSTOMER2 '))
        if standby and entry=='[CONTROLS]':
            expected.extend(['Pump PUMP Closed AT TIME 0.1','Pump PUMP Open AT TIME 0.5'])
    require(lines==expected,'Unexpected input topology, units, physics or controller schedule')


def report(raw,graph):
    warning=base.reports(raw)
    text=raw.decode('ascii')
    for label,count in [('Junctions',graph.n-3),('Reservoirs',2),('Tanks',1),('Pipes',graph.l-1),
                        ('Pumps',1),('Valves',0)]:
        require(re.findall(r'^\s*Number of '+label+r'\s*\.+\s*(\d+)\s*$',text,re.M)==[str(count)],
                'Wrong equipment count in report: '+label)
    for field,value in [('Maximum Trials','200'),('Demand Multiplier','1.00'),('Quality Analysis','None'),
                        ('Hydraulic Timestep','0.02 min'),('Total Duration','60.00 min'),('Nodal Demand Model','PDA')]:
        require(re.findall(r'^\s*'+field+r'\s*\.+\s*([^\n\r]+?)\s*$',text,re.M)==[value],
                'Unexpected report setting: '+field)
    return warning


def decode(data, graph, standby):
    """Read the variable-width EPANET 2.3 binary, rejecting altered geometry or incidence."""
    n,l = graph.n,graph.l
    record=graph.width
    offset=graph.offset
    require(len(data)==offset+(END+1)*record.size+28,'Malformed binary period count or width')
    require(struct.unpack_from('<15i',data)==(base.MAGIC,20012,n,3,l,1,0,0,0,5,2,0,0,1,END)
            and data[300:560].split(b'\0',1)[0]==b'hydraulic.inp','Binary topology, quality, units or timing')
    periods,warning,magic=struct.unpack_from('<3i',data,len(data)-12)
    require(magic==base.MAGIC and periods==END+1 and warning>=0,'Binary footer')
    pos=884
    def take(fmt):
        nonlocal pos
        st=struct.Struct('<'+fmt)
        values=st.unpack_from(data,pos)
        pos+=st.size
        return values
    names=tuple(take('32s')[0].rstrip(b'\0').decode('ascii') for _ in range(n+l))
    require(names==graph.nodes+graph.links,'Changed binary equipment order or names')
    starts,ends,types=(take(str(l)+'i') for _ in range(3))
    require(tuple((x-1,y-1) for x,y in zip(starts,ends))==tuple(graph.incidence)
            and types==graph.types and take('3i')==(n-2,n-1,n),'Binary incidence or check valve discrepancy')
    areas=take('3f')
    require(areas[:2]==(0.,0.) and abs(areas[2]*.3048**2*4-graph.capacity)<2e-5,
            'Changed tank area or reservoir')
    require(take(str(n)+'f')==graph.elevation and take(str(l)+'f')==graph.length and
            take(str(l)+'f')==graph.mm,'Binary dimensions')
    pump,on,eta,specific,kw,peak,cost,other=take('i7f')
    require(pos==offset and pump==l and eta==75 and on==(60 if standby else 100)
            and cost==other==0 and 0<kw<=peak and all(map(math.isfinite,(kw,peak,specific))),
            'Binary pump energy or duty')
    payload=memoryview(data)[offset:-28]
    prefix=hashlib.sha256(payload[:360*record.size]).hexdigest()
    return record.iter_unpack(payload),bool(warning),on*.01*kw,prefix


def _direct(row, tick, name, request, p, y):
    require(row and len(row)==6 and row[:2]==[str(tick),name],
            f'Missing or out-of-order direct sample for {name} at {tick}')
    dp,dq,ideal=map(float,row[2:5])
    require(row[5].isascii() and row[5].isdigit() and int(row[5])>=1,'Invalid iteration count')
    require(all(map(math.isfinite,(dp,dq,ideal))) and abs(ideal-base.pda(dp,request))<=1e-12,
            'Changed direct pressure law')
    require(abs(dp-p)<=2e-6 and abs(dq-y)<=2e-6,'Direct and binary sample disagreement')
    return int(row[5]),dp,dq


def review(graph,periods,direct,standby,electric):
    n,l = graph.n,graph.l
    node,link=graph.index,graph.edge
    source,reserve,tank = (node[k] for k in ('SOURCE','RESERVE','BUFFER'))
    reserve_pipe,ret,entry,inlet,pump = (link[k] for k in ('RESERVE_PIPE','RETURN','BUFFER_PIPE','CV_IN','PUMP'))
    customer_indices=[node[k] for k in graph.customers]
    f_count=len(graph.filters)
    no_load=[node[k] for k in ('PUMP_OUT','MANIFOLD','ENTRY')]
    request=float(graph.request)
    scale=graph.capacity/4.
    expo=math.log(8.3/1.9)/math.log(9./4.)
    physics=dict(node_error_m3_s=0.,peak_step_m3=0.,peak_head_step_m3=0.,reverse_m3_s=0.,
        pressure_head_m=0.,pump_curve_m=0.,passive_drop_m=0.,power_W=0.,velocity_m_s=0.,
        pump_out_error_m3_s=0.,manifold_error_m3_s=0.,filter_symmetry_m3_s=0.,
        outlet_symmetry_m3_s=0.,pressure_symmetry_m=0.,delivery_symmetry_m3_s=0.,
        reported_pressure_gap_m=0.,reported_delivery_gap_lps=0.)
    errors=set()
    def test(ok, why):
        if not ok:
            errors.add(why)
    def maximum(name,error):
        physics[name]=max(physics[name],abs(error))
    customers=graph.customers
    deliveries={k:[] for k in customers}
    toolkit={k:[] for k in customers}
    binary={k:[] for k in customers}
    iterations=[]
    stores=[]
    heads=[]
    previous_net=None
    opened=True
    switches=[]
    work=[]
    supply=[]
    uses=[]
    fills=[]
    returns=[]
    reserve_in=[]
    pump_seconds=fill_seconds=return_seconds=reserve_seconds=0
    for tick,row in zip(range(END+1),periods,strict=True):
        require(len(row)==4*n+8*l and all(map(math.isfinite,row)),'Nonfinite or missing binary field')
        y,h,p,chem=(row[i*n:(i+1)*n] for i in range(4))
        q,v,loss,quality,status,settings,reaction,friction=(
            row[4*n+i*l:4*n+(i+1)*l] for i in range(8))
        require(all(x in (2.,3.) for x in status) and settings[:-1]==(120.,)*(l-1) and settings[-1] in (0.,1.)
                and not any((*chem,*quality,*reaction)), 'Status, roughness or unplanned quality')
        test(h[source]==0. and abs(h[reserve]-7.6)<=1e-6,'SOURCE_HEAD')
        test(max(abs(y[i]) for i in no_load)<=1e-7,'UNPLANNED_LOAD')
        for i in range(n):
            maximum('pressure_head_m',h[i]-graph.elevation[i]-p[i])
        count=None
        for k,i in zip(customers,customer_indices):
            at,dp,dq=_direct(next(direct,None),tick,k,request,p[i],y[i])
            require(count is None or count==at,'Inconsistent solver iterations between customers')
            count=at
            test(dq>=0. and y[i]>=0.,'NEGATIVE_CUSTOMER_DELIVERY')
            maximum('reported_pressure_gap_m',dp-p[i])
            maximum('reported_delivery_gap_lps',dq-y[i])
            value=base.flow(y[i])
            toolkit[k].append(abs(dq-base.pda(dp,request)))
            binary[k].append(abs(value*1000-base.pda(p[i],request)))
            if tick<END:
                deliveries[k].append(value)
        iterations.append(count)
        on=status[pump]==3.
        active=status[entry]==3.
        test(on==(not standby or tick<360 or tick>=1800) and settings[pump]==float(on),'PUMP_SCHEDULE')
        test(all(x==3. for x in status[:reserve_pipe]),'SERVICE_PIPE_STATUS')
        if opened!=active:
            switches.append([tick,active,p[tank]])
            test(abs(p[tank]-(3.5 if active else 3.8))<=.006,'INLET_HYSTERESIS')
        test((active or p[tank]>=3.494) and (not active or p[tank]<=3.806),'INLET_HYSTERESIS')
        opened=active
        physics['reverse_m3_s']=max(physics['reverse_m3_s'],-.001*min(q[i] for i in (pump,reserve_pipe,inlet,ret)))
        test(min(q[inlet],q[ret])<1e-4,'SIMULTANEOUS_TANK_TRANSFER')
        test(opened or abs(q[inlet])<=1e-5,'FLOW_WHILE_INLET_SHUT')
        test(all(abs(q[i])<=1e-5 for i in range(l) if status[i]==2.),'FLOW_THROUGH_CLOSED_LINK')
        rise=h[node['PUMP_OUT']]-h[source]
        if on:
            test(q[pump]>0. and rise>0. and abs(rise+loss[pump])<=2e-6,'PUMP_HEAD_DIRECTION')
            maximum('pump_curve_m',rise-(11.3-1.9*(max(0.,q[pump])/4.)**expo))
        else:
            test(loss[pump]==0.,'DISABLED_PUMP')
        nodal=list(y)
        dissipation=0.
        for i,(u,w) in enumerate(graph.incidence):
            nodal[u]+=q[i]
            nodal[w]-=q[i]
            if i==pump:
                continue
            drop=h[u]-h[w]
            if status[i]==3.:
                test(abs(q[i])<=1e-5 or math.copysign(1.,q[i])*drop>=-2e-6,'PASSIVE_HEAD_DIRECTION')
                maximum('passive_drop_m',abs(drop)-loss[i]*graph.length[i]*.001)
                maximum('velocity_m_s',abs(q[i])*.001/(math.pi*(graph.mm[i]/2000)**2)-v[i])
            dissipation+=9.81*drop*q[i]
        maximum('node_error_m3_s',.001*max(map(abs,nodal)))
        branch=math.fsum(q[:f_count])
        maximum('pump_out_error_m3_s',.001*(q[pump]+(q[reserve_pipe] if graph.upstream else 0.)-branch))
        maximum('manifold_error_m3_s',.001*(branch+q[ret]+(0. if graph.upstream else q[reserve_pipe])
                                            -math.fsum(q[f_count:reserve_pipe])-q[entry]))
        if f_count==2:
            maximum('filter_symmetry_m3_s',.001*(q[0]-q[1]))
        if len(customers)==2:
            a,b=customer_indices
            maximum('pressure_symmetry_m',p[a]-p[b])
            maximum('delivery_symmetry_m3_s',.001*(y[a]-y[b]))
            maximum('outlet_symmetry_m3_s',.001*(q[f_count]-q[f_count+1]))
        power=9.81*rise*q[pump]
        taps=math.fsum(h[i]*y[i] for i in customer_indices)
        residual=power+9.81*(h[reserve]*q[reserve_pipe]-taps-h[tank]*(q[inlet]-q[ret]))-dissipation
        maximum('power_W',residual)
        volume=p[tank]*scale
        level=(h[tank]-6)*scale
        if previous_net is not None:
            maximum('peak_step_m3',volume-stores[-1]-previous_net)
            maximum('peak_head_step_m3',level-heads[-1]-previous_net)
        stores.append(volume)
        heads.append(level)
        if tick<END:
            pump_seconds+=int(on)
            fill_seconds+=int(active)
            return_seconds+=int(q[ret]>1e-3)
            reserve_seconds+=int(q[reserve_pipe]>1e-3)
            work.append(power)
            supply.append(.001*(q[pump]+q[reserve_pipe]))
            reserve_in.append(q[reserve_pipe])
            uses.append(.001*math.fsum(y[i] for i in customer_indices))
            fills.append(.001*q[inlet])
            returns.append(.001*q[ret])
            previous_net=.001*(q[inlet]-q[ret])
    require(next(direct,None) is None,'Unexpected additional customer record')
    test(abs(stores[0]-.75*graph.capacity)<=2e-5 and min(stores)>=-1e-5 and
         max(stores)<=graph.capacity+1e-5,'VOLUME_RANGE')
    net=math.fsum(supply)-math.fsum(uses)
    drift=net-(stores[-1]-stores[0])
    drift_head=net-(heads[-1]-heads[0])
    hydraulic=math.fsum(work)/3600000.
    test(physics['reverse_m3_s']<=1e-8,'BACKFLOW')
    test(max(physics['pressure_head_m'],physics['passive_drop_m'])<=2e-6,'HEAD_BALANCE')
    test(physics['velocity_m_s']<=1e-5,'VELOCITY')
    test(physics['pump_curve_m']<=2e-5,'PUMP_HEAD_CURVE')
    test(physics['power_W']<.05 and abs(hydraulic/electric-.75)<=.002,'HYDRAULIC_POWER')
    test(physics['node_error_m3_s']<1e-6,'JUNCTION_BALANCE')
    test(physics['pump_out_error_m3_s']<1e-6,'PUMP_OUT_BALANCE')
    test(physics['manifold_error_m3_s']<1e-6,'MANIFOLD_BALANCE')
    test(physics['filter_symmetry_m3_s']<1e-6,'FILTER_SYMMETRY')
    test(max(physics['delivery_symmetry_m3_s'],physics['outlet_symmetry_m3_s'])<1e-6 and
         physics['pressure_symmetry_m']<=2e-6,'CUSTOMER_SYMMETRY')
    test(max(physics['peak_step_m3'],physics['peak_head_step_m3'])<1e-5,'TANK_BALANCE')
    test(max(abs(drift),abs(drift_head))<1e-4,'GLOBAL_BALANCE')
    test(max(iterations)<=200,'ITERATION_LIMIT')
    checks={}
    for k in customers:
        a,b=base.residual(toolkit[k],DIRECT_LIMIT+1e-12),base.residual(binary[k],BINARY_LIMIT)
        checks[k]=dict(demand_lps=request,direct_check=a,binary_check=b)
        test(not a['outside'],'DIRECT_DEMAND_RESIDUAL')
        test(not b['outside'],'BINARY_DEMAND_RESIDUAL')
    metrics=dict(**physics,endpoints=END+1,observations=END,scored_seconds=END-60,
                 node_count=n,link_count=l,capacity_m3=graph.capacity,demand_lps=float(graph.total),
                 customers=checks,direct_limit_lps=DIRECT_LIMIT,binary_limit_lps=BINARY_LIMIT,
                 direct_peak_lps=max(max(x) for x in toolkit.values()),binary_peak_lps=max(max(x) for x in binary.values()),
                 iterations=[min(iterations),max(iterations)],global_residual_m3=drift,head_global_residual_m3=drift_head,
                 volume_limits_m3=[min(stores),max(stores)],switches=switches,pumped_seconds=pump_seconds,
                 inlet_open_seconds=fill_seconds,return_active_seconds=return_seconds,reserve_active_seconds=reserve_seconds,
                 supply_m3=math.fsum(supply),delivered_m3=math.fsum(uses),fill_m3=math.fsum(fills),
                 return_m3=math.fsum(returns),hydraulic_kWh=hydraulic,electric_kWh=electric,
                 reserve_L=math.fsum(reserve_in),storage_change_m3=stores[-1]-stores[0])
    return metrics,errors,deliveries,stores[:-1]


def readback(spec, data, standby):
    require(type(standby) is bool,'Specify reference or standby explicitly')
    graph=Layout(spec)
    network(data['hydraulic.inp'],graph,standby)
    warnings=report(data['hydraulic.rpt'],graph)
    periods,flag,energy,prefix=decode(data['hydraulic.bin'],graph,standby)
    direct=base.table(data['observed.csv'],DIRECT)
    metrics,reasons,deliveries,observations=review(graph,periods,direct,standby,energy)
    metrics['pre_standby_sha256']=prefix
    if flag or warnings:
        reasons.add('SOLVER_WARNING')
    return dict(valid=not reasons,reasons=sorted(reasons),metrics=metrics,observations_m3=observations,
                delivery_m3_s=deliveries,files={k:hashlib.sha256(data[k]).hexdigest() for k in FILES},
                status='withheld' if reasons else 'verified',standby=standby,backend=BACKEND,
                expected_engine_sha256=base.ENGINE_SHA256,expected_wntr_version='1.3.2',expected_api_version=20300,
                admitted=False,official_release=False,physical_service_validity_established=False,formal_rank=None)


def audit_arm(spec:dict,folder:Path,standby:bool)->dict:
    """Read the four raw witnesses only. Derived files have no decision authority."""
    try:
        require(type(standby) is bool,'Expected explicit standby selection')
        root=Path(folder)
        require(root.is_dir() and not root.is_symlink(),'Missing or indirect arm directory')
        data={}
        for name in FILES:
            path=root/name
            require(path.is_file() and not path.is_symlink() and path.resolve().parent==root.resolve(),
                    'Missing or indirect raw witness '+name)
            data[name]=path.read_bytes()
        return readback(spec,data,standby)
    except (OSError,ArithmeticError,KeyError,IndexError,TypeError,struct.error,csv.Error) as exc:
        raise ValueError('Malformed hydraulic evidence: '+str(exc)) from exc
