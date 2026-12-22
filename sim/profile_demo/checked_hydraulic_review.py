"""Offline readback of one guarded water episode, using only the standard library.

This reader parses the seven-node EPANET report directly. It never imports
the episode producer, a numerical runtime or a detector. A malformed evidence
bundle raises ValueError. An aligned but physically inadmissible simulation
returns valid=False, with reasons. The pair owner must also verify the loaded
DLL and version receipts. A report header alone cannot prove library identity.
"""
from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import math
from pathlib import Path
import re
import struct

BACKEND = 'water.epanet23_checked_guard@0.7.0'
RESOURCE = 'water.checked_split_storage@0.7.0'
ENGINE_SHA256 = '2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
FILES = ('hydraulic.inp','hydraulic.bin','hydraulic.rpt','observed.csv','boundary.csv','observations.json')
END = 3600
DIRECT_LIMIT = .00028317
BINARY_LIMIT = .001
CLOCK_NS = 1_000_000_000
MAGIC = 516114521
ROW = struct.Struct('<84f')
NODES = ('PUMP_OUT','MANIFOLD','CUSTOMER','ENTRY','SOURCE','RESERVE','BUFFER')
LINKS = ('FILTER','OUTLET','RESERVE_PIPE','RETURN','BUFFER_PIPE','CV_IN','PUMP')
INCIDENCE = ((0,1),(1,2),(5,1),(6,1),(1,3),(3,6),(4,0))
LENGTH = (15,12,80,4,2,2)
MM = (120,120,80,150,150,150)
DIRECT = 'tick,pressure_m,delivery_lps,ideal_lps,iterations'
BOUNDARY = 'tick,storage_m3,demand_m3_s,delivery_m3_s,fill_m3_s,return_m3_s,pump,fill_open'
MODELS = dict(source='constant_head_source',drive='epanet_head_curve_pump',stage='filter_resistance',
              receiver='cylindrical_storage',customer='service_boundary',control='sim_time_switch',
              instrument='sensor',observer='service_reader_tap',reserve='check_supply',manifold='hydraulic_manifold',
              inlet='one_way_fill', **{'return':'one_way_outlet','float':'hysteretic_level_switch'})
EDGES = (
    ('source.out','drive.in'),('drive.out','stage.in'),('stage.out','manifold.feed'),
    ('reserve.out','manifold.backup'),('manifold.service','customer.in'),
    ('manifold.fill','inlet.in'),('inlet.out','receiver.in'),('receiver.out','return.in'),
    ('return.out','manifold.return'),('receiver.level','float.level'),('float.open','inlet.open'),
    ('receiver.state','instrument.sample'),('customer.demand','observer.demand'),
    ('customer.delivery','observer.delivery'),('control.requested','drive.enable'),
)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def finite(value):
    return type(value) in (int,float) and math.isfinite(value)


def f32(value):
    return struct.unpack('<f',struct.pack('<f',value))[0]


def flow(value):
    """Binary32 L/s to the standard reported binary32 m3/s ABI."""
    return f32(value*f32(.001))


def by_id(rows):
    result = {v['id']:v for v in rows}
    require(len(result)==len(rows), 'Duplicate component, port or clock')
    return result


def quantity(data,unit):
    require(set(data)=={'value','unit'} and data['unit']==unit and finite(data['value']),
            'Expected a finite '+unit+' quantity')
    return Decimal(str(data['value']))


def parameters(profile):
    o = profile['objects']
    bed,manifest,scenario = o['testbed'],o['manifest'],o['scenario']
    require(manifest['backend']==BACKEND and manifest['interface']=='composite'
            and manifest['qualification']=='illustrative' and bed['lineage_root']=='water.split_storage@0.3.0',
            'Wrong guarded hydraulic realization')
    require(bed['tick_ns']==CLOCK_NS and by_id(bed['clocks'])=={
        k:dict(id=k,period_ticks=1,phase_ticks=0) for k in ('plant','sample','scan')}
        and scenario['testbed']==bed['id'] and scenario['end_tick']==END and scenario['warmup_ticks']==60
        and scenario['cases']==['water.normal@0.2.1','water.scheduled_standby_test@0.2.1']
        and scenario['reference_case']==scenario['cases'][0], 'Changed hydraulic case or clock')
    require(o['protocol']['observation']==dict(clock='sample',deadline_ticks=0,age_limit_ticks=1,
                                                snapshot='as_of_opportunity')
            and o['defense']['input_ports']==['instrument.reported']
            and o['threat']['allowed_cases']==['water.scheduled_standby_test@0.2.1'],'Wrong information boundary')
    equipment = by_id(bed['components'])
    require(set(equipment)==set(MODELS), 'Unknown hydraulic equipment')
    ownership = {r['adapter']:r for r in manifest['subsystems']}
    signals = {'control','instrument','observer'}
    require(len(ownership)==len(manifest['subsystems'])==2 and ownership[BACKEND]['resource']==RESOURCE
            and sorted(ownership[BACKEND]['components'])==sorted(set(MODELS)-signals)
            and sorted(ownership['water.io_bundle@0.2.1']['components'])==sorted(signals),
            'Inconsistent equipment assignment')
    capacity = quantity(equipment['receiver']['parameters']['capacity'],'m3')
    required = quantity(equipment['customer']['parameters']['demand'],'m3/s')
    demand = required*1000
    require(8<=capacity<=16 and 2<=demand<=6 and len(demand.normalize().as_tuple().digits)<=11,
            'Unsupported capacity or demand precision')
    fixed = {'receiver':dict(capacity=(capacity,'m3'),initial_fraction=(.75,'1')),
             'customer':dict(demand=(required,'m3/s')), 'source':dict(head=(0,'m')),
             'reserve':dict(head=(7.6,'m')), 'stage':dict(minor_loss=(3,'1')),
             'float':dict(close_level=(3.8,'m'),open_level=(3.5,'m'))}
    for name,model in MODELS.items():
        c = equipment[name]
        version = '@0.3.0' if name in ('inlet','return','float') else '@0.2.1'
        require(c['model']=='water.'+model+version and c['interface_revision']=='water.'+model+'.abi'+version
                and c['structural_slot']==name, 'Changed component '+name)
        expected = fixed.get(name,{})
        require(set(c['parameters'])==set(expected), 'Changed parameter set '+name)
        for field,(value,unit) in expected.items():
            require(quantity(c['parameters'][field],unit)==Decimal(str(value)),'Changed '+name+'.'+field)
    edges = bed['edges']
    require(len(edges)==len(EDGES) and all(e['delay_ticks']==0 for e in edges)
            and {(e['from'],e['to']) for e in edges}==set(EDGES), 'Changed split-storage graph')
    ports = by_id(bed['ports'])
    require(set(ports)=={name for edge in EDGES for name in edge}|{'instrument.reported'},
            'Unexpected port inventory')
    for name,p in ports.items():
        component,slot = name.split('.')
        output = name=='instrument.reported' or any(a==name for a,b in EDGES)
        command = name in ('control.requested','drive.enable','float.open','inlet.open')
        measurement = name in ('instrument.reported','instrument.sample','receiver.state','receiver.level','float.level')
        witness = name in ('customer.delivery','customer.demand','observer.delivery','observer.demand')
        unit = '1' if command else ('m' if slot=='level' else 'm3') if measurement else 'm3/s'
        classification = 'judge' if witness else 'released' if name in ('control.requested','instrument.reported') else 'model'
        expected_clock = 'sample' if component=='instrument' else 'scan' if component=='control' else 'plant'
        require(p['unit']==unit and p['component']==component and p['slot']==slot
                and p['direction']==('out' if output else 'in') and p['clock']==expected_clock
                and p['category']==('command' if command else 'witness' if witness else 'measurement' if measurement else 'material')
                and p['classification']==classification and p['type']==('boolean' if command else 'quantity'),
                'Unexpected hydraulic port '+name)
    return float(capacity),demand


# Effective INP records, excluding comments. Explicitly reject extra controls,
# schedules, emitters, patterns, demand rows, options and imported inputs.
TEMPLATE = """[TITLE]
[JUNCTIONS]
PUMP_OUT 0 0
MANIFOLD 0 0
CUSTOMER 0 DEMAND_LPS
ENTRY 0 0
[RESERVOIRS]
SOURCE 0
RESERVE 7.6
[TANKS]
BUFFER 6 3 0 4 DIAMETER_M 0
[PIPES]
FILTER PUMP_OUT MANIFOLD 15 120 120 3 Open
OUTLET MANIFOLD CUSTOMER 12 120 120 0 Open
RESERVE_PIPE RESERVE MANIFOLD 80 80 120 0 CV
RETURN BUFFER MANIFOLD 4 150 120 0 CV
BUFFER_PIPE MANIFOLD ENTRY 2 150 120 0 Open
CV_IN ENTRY BUFFER 2 150 120 0 CV
[PUMPS]
PUMP SOURCE PUMP_OUT HEAD PUMP_CURVE
[VALVES]
[TAGS]
[DEMANDS]
[STATUS]
[PATTERNS]
[CURVES]
PUMP_CURVE 0.000000 11.300000
PUMP_CURVE 4.000000 9.400000
PUMP_CURVE 9.000000 3.000000
[CONTROLS]
Pipe BUFFER_PIPE Closed IF Tank BUFFER above 3.8
Pipe BUFFER_PIPE Open IF Tank BUFFER below 3.5
[RULES]
[ENERGY]
GLOBAL PRICE 0.0000
[EMITTERS]
[QUALITY]
[SOURCES]
[REACTIONS]
ORDER BULK 1
ORDER TANK 1
ORDER WALL 1
GLOBAL BULK 0.0000
GLOBAL WALL 0.0000
[MIXING]
[TIMES]
DURATION 01:00:00
HYDRAULIC TIMESTEP 00:00:01
QUALITY TIMESTEP 00:06:00
PATTERN TIMESTEP 01:00:00
PATTERN START 00:00:00
REPORT TIMESTEP 00:00:01
REPORT START 00:00:00
START CLOCKTIME 00:00:00 AM
RULE TIMESTEP 00:00:01
STATISTIC NONE
[REPORT]
[OPTIONS]
UNITS LPS
HEADLOSS H-W
SPECIFIC GRAVITY 1
VISCOSITY 1
TRIALS 200
ACCURACY 0.0001
CHECKFREQ 2
MAXCHECK 10
UNBALANCED STOP
PATTERN 1
DEMAND MULTIPLIER 1
DEMAND MODEL PDA
MINIMUM PRESSURE 0.00
REQUIRED PRESSURE 8.00
PRESSURE EXPONENT 0.5
EMITTER EXPONENT 0.5
QUALITY NONE
DIFFUSIVITY 1
TOLERANCE 0.01
[COORDINATES]
SOURCE 0.000000000 0.000000000
PUMP_OUT 0.000000000 0.000000000
MANIFOLD 0.000000000 0.000000000
CUSTOMER 0.000000000 0.000000000
BUFFER 0.000000000 0.000000000
RESERVE 0.000000000 0.000000000
ENTRY 0.000000000 0.000000000
[VERTICES]
[LABELS]
[BACKDROP]
UNITS NONE
[END]"""


def network(data,capacity,demand,standby):
    rows = [text for line in data.decode('ascii').splitlines()
            if (text:=' '.join(line.split(';',1)[0].split()))]
    template = TEMPLATE.splitlines()
    if standby:
        i = template.index('[CONTROLS]')+1
        template[i:i] = ['Pump PUMP Closed AT TIME 0.1','Pump PUMP Open AT TIME 0.5']
    require(len(rows)==len(template),'Unexpected INP section, control or equipment')
    i = template.index('CUSTOMER 0 DEMAND_LPS')
    token = rows[i].split()[-1]
    require(Decimal(token)==demand,'Native demand differs from the exact requested value')
    template[i] = 'CUSTOMER 0 '+token
    j = template.index('BUFFER 6 3 0 4 DIAMETER_M 0')
    diameter = rows[j].split()[5]
    require(float(diameter)>0 and abs(math.pi*float(diameter)**2-capacity)<1e-8,'Native tank capacity')
    template[j] = 'BUFFER 6 3 0 4 '+diameter+' 0'
    require(template==rows,'INP disagrees with approved hydraulic model')


def reports(data):
    text = data.decode('ascii')
    require('Analysis begun' in text and 'Analysis ended' in text and 'Version 2.3' in text
            and re.search(r'Input Data File +\.+ hydraulic\.inp',text)
            and re.search(r'Nodal Demand Model +\.+ PDA',text)
            and re.search(r'Hydraulic Accuracy +\.+ 0\.000100',text)
            and re.search(r'Headloss Formula +\.+ Hazen-Williams',text),
            'Wrong solver version, settings or incomplete report')
    return bool(re.search(r'warning|error|unbalanced',text,re.I))


def decode(data,capacity,standby):
    require(len(data)==1556+3601*ROW.size+28,'Binary horizon or record width')
    require(struct.unpack_from('<15i',data)==(MAGIC,20012,7,3,7,1,0,0,0,5,2,0,0,1,3600),
            'Unexpected EPANET layout or reporting schedule')
    require(data[300:560].split(b'\0',1)[0]==b'hydraulic.inp','Binary input name')
    count,warning,magic = struct.unpack_from('<3i',data,len(data)-12)
    require(magic==MAGIC and count==END+1 and warning>=0,'Binary footer')
    ids = tuple(data[n:n+32].rstrip(b'\0').decode('ascii') for n in range(884,1332,32))
    require(ids==NODES+LINKS and struct.unpack_from('<24i',data,1332)==
            (1,2,6,7,2,4,5, 2,3,2,2,4,7,1, 1,1,0,0,1,0,2, 5,6,7),
            'Binary equipment, incidence, source or check valve changed')
    h1,h2,area_ft = struct.unpack_from('<3f',data,1428)
    require(h1==h2==0. and abs(area_ft*.3048**2*4-capacity)<2e-5
            and struct.unpack_from('<7f',data,1440)==(0.,0.,0.,0.,0.,f32(7.6),6.)
            and struct.unpack_from('<7f',data,1468)==LENGTH+(0,)
            and struct.unpack_from('<7f',data,1496)==MM+(0,), 'Binary dimensions')
    pump,on,eta,specific,kw,peak,cost,other = struct.unpack_from('<i7f',data,1524)
    require(pump==7 and eta==75 and on==(60 if standby else 100) and cost==other==0
            and 0<kw<=peak and all(map(finite,(kw,peak,specific))), 'Binary duty or energy metadata')
    return list(ROW.iter_unpack(memoryview(data)[1556:-28])),bool(warning),on*.01*kw



def table(data, header):
    rows = csv.reader(io.StringIO(data.decode('ascii'),newline=''),strict=True)
    require(next(rows,None)==header.split(','),'Wrong CSV schema')
    return rows


def pda(p,demand):
    if p<=0:
        return 0.
    if p>=8.:
        return demand
    return math.sqrt(p/8.)*demand


def residual(values, limit):
    worst = max(values)
    failed = [t for t,v in enumerate(values) if v>limit]
    return dict(peak_lps=worst,peak_s=values.index(worst),outside=len(failed),
                scored_outside=sum(60<=t<END for t in failed),first_outside=failed[0] if failed else None)


def physical(rows, capacity, standby, electrical):
    """Check signs and balances from all 3,601 hydraulic endpoints.

    Link and nodal flows are L/s. Convert to m3/s for conservation. The
    binary pressure, already in metres, defines the public tank reading.
    """
    volume = [r[20]*capacity/4 for r in rows]
    stock_from_head = [(r[13]-6.)*capacity/4 for r in rows]
    maximum = dict(node_error_m3_s=0.,peak_step_m3=0.,peak_head_step_m3=0.,reverse_m3_s=0.,
                   pressure_head_m=0.,pump_curve_m=0.,passive_drop_m=0.,power_W=0.,velocity_m_s=0.)
    reasons = set()
    prior = True
    switches = []
    pump_seconds = fill_seconds = discharge_seconds = reserve_seconds = 0
    inputs,uses,work,fill,draw = [],[],[],[],[]
    exp = math.log(8.3/1.9)/math.log(9./4.)
    def test(ok, key):
        if not ok:
            reasons.add(key)
    test(abs(volume[0]-.75*capacity)<=2e-5 and min(volume)>=-1e-5 and max(volume)<=capacity+1e-5,
         'VOLUME_RANGE')
    for t,r in enumerate(rows):
        y,h,p = r[:7],r[7:14],r[14:21]
        q,v,loss,status,settings = (r[k:k+7] for k in (28,35,42,56,63))
        require(all(s in (2.,3.) for s in status) and settings[:6]==(120.,)*6 and settings[6] in (0.,1.)
                and not any((*r[21:28],*r[49:56],*r[70:77])), 'Unexpected status, settings or quality')
        on = status[6]==3.
        opened = status[4]==3.
        test(on==(not standby or not 360<=t<1800) and settings[6]==float(on), 'PUMP_SCHEDULE')
        test(status[:2]==(3.,3.),'SERVICE_PIPE_STATUS')
        test(h[4]==0. and abs(h[5]-7.6)<=1e-6,'SOURCE_HEAD')
        test(y[2]>=0.,'NEGATIVE_CUSTOMER_DELIVERY')
        test(max(abs(y[i]) for i in (0,1,3))<=1e-7,'UNPLANNED_LOAD')
        maximum['pressure_head_m'] = max(maximum['pressure_head_m'],
               *(abs(a-b) for a,b in zip(p,(*h[:4],0.,0.,h[6]-6))))
        if opened!=prior:
            switches.append([t,opened,p[6]])
            test(abs(p[6]-(3.5 if opened else 3.8))<=.006,'INLET_HYSTERESIS')
        test((opened or p[6]>=3.494) and (not opened or p[6]<=3.806),'INLET_HYSTERESIS')
        prior = opened
        maximum['reverse_m3_s'] = max(maximum['reverse_m3_s'],-.001*min(q[i] for i in (2,3,5,6)))
        test(min(q[5],q[3])<1e-4,'SIMULTANEOUS_TANK_TRANSFER')
        test(opened or abs(q[5])<=1e-5,'FLOW_WHILE_INLET_SHUT')
        test(all(abs(q[i])<=1e-5 for i in range(7) if status[i]==2.),'FLOW_THROUGH_CLOSED_LINK')
        if on:
            test(q[6]>0. and h[0]>h[4] and abs(h[0]-h[4]+loss[6])<=2e-6,'PUMP_HEAD_DIRECTION')
            target = 11.3-1.9*(max(0.,q[6])/4.)**exp
            maximum['pump_curve_m'] = max(maximum['pump_curve_m'],abs(h[0]-h[4]-target))
        else:
            test(loss[6]==0.,'DISABLED_PUMP')
        nodal = list(y)
        dissipation = 0.
        for k,(a,b) in enumerate(INCIDENCE):
            nodal[a] += q[k]
            nodal[b] -= q[k]
            if k==6:
                continue
            delta = h[a]-h[b]
            if status[k]==3:
                test(abs(q[k])<=1e-5 or math.copysign(1.,q[k])*delta>=-2e-6,
                     'PASSIVE_HEAD_DIRECTION')
                maximum['passive_drop_m'] = max(maximum['passive_drop_m'],abs(abs(delta)-loss[k]*LENGTH[k]*.001))
                velocity = abs(q[k])*.001/(math.pi*(MM[k]/2000)**2)
                maximum['velocity_m_s'] = max(maximum['velocity_m_s'],abs(velocity-v[k]))
            dissipation += 9.81*delta*q[k]
        maximum['node_error_m3_s'] = max(maximum['node_error_m3_s'],.001*max(map(abs,nodal)))
        power = 9.81*(h[0]-h[4])*q[6]
        residual_W = power + 9.81*(h[5]*q[2]-h[2]*y[2]-h[6]*(q[5]-q[3])) - dissipation
        maximum['power_W'] = max(maximum['power_W'],abs(residual_W))
        if t<END:
            pump_seconds += int(on)
            fill_seconds += int(opened)
            discharge_seconds += int(q[3]>1e-3)
            reserve_seconds += int(q[2]>1e-3)
            work.append(power)
            inputs.append(.001*(q[6]+q[2]))
            uses.append(.001*y[2])
            fill.append(.001*q[5])
            draw.append(.001*q[3])
            net = .001*(q[5]-q[3])
            for x,field in ((volume,'peak_step_m3'),(stock_from_head,'peak_head_step_m3')):
                maximum[field] = max(maximum[field],abs(x[t+1]-x[t]-net))
    net = math.fsum(inputs)-math.fsum(uses)
    total = net-(volume[-1]-volume[0])
    total_head = net-(stock_from_head[-1]-stock_from_head[0])
    hydraulic = math.fsum(work)/3600000.
    test(maximum['reverse_m3_s']<=1e-8,'BACKFLOW')
    test(maximum['pressure_head_m']<=2e-6 and maximum['passive_drop_m']<=2e-6,'HEAD_BALANCE')
    test(maximum['velocity_m_s']<=1e-5,'VELOCITY')
    test(maximum['pump_curve_m']<=2e-5,'PUMP_HEAD_CURVE')
    test(maximum['power_W']<.05 and abs(hydraulic/electrical-.75)<=.002,'HYDRAULIC_POWER')
    test(maximum['node_error_m3_s']<1e-6,'JUNCTION_BALANCE')
    test(max(maximum['peak_step_m3'],maximum['peak_head_step_m3'])<1e-5,'TANK_BALANCE')
    test(max(abs(total),abs(total_head))<1e-4,'GLOBAL_BALANCE')
    return dict(**maximum,global_residual_m3=total,head_global_residual_m3=total_head,
                volume_limits_m3=[min(volume),max(volume)],switches=switches,
                pumped_seconds=pump_seconds,inlet_open_seconds=fill_seconds,return_active_seconds=discharge_seconds,
                reserve_active_seconds=reserve_seconds,supply_m3=math.fsum(inputs),delivered_m3=math.fsum(uses),
                fill_m3=math.fsum(fill),return_m3=math.fsum(draw),hydraulic_kWh=hydraulic,
                electric_kWh=electrical,storage_change_m3=volume[-1]-volume[0]), sorted(reasons)


def readback(profile, data, standby):
    require(type(standby) is bool, 'Expected explicit standby state')
    capacity,demand = parameters(profile)
    network(data['hydraulic.inp'],capacity,demand,standby)
    report_warning = reports(data['hydraulic.rpt'])
    rows,binary_warning,electrical = decode(data['hydraulic.bin'],capacity,standby)
    require(all(all(map(math.isfinite,r)) for r in rows), 'Nonfinite binary measurement')
    direct = table(data['observed.csv'],DIRECT)
    boundary = table(data['boundary.csv'],BOUNDARY)
    public = json.loads(data['observations.json'])
    require(type(public) is list and len(public)==END and all(map(finite,public)), 'Invalid public arm')
    deliveries,observations,toolkit,reported,iterations = [],[],[],[],[]
    pressure_gap = delivery_gap = 0.
    request = float(demand)
    for t,r in enumerate(rows):
        line = next(direct,None)
        require(line and len(line)==5 and line[0]==str(t), 'Missing direct endpoint at '+str(t))
        p,q,ideal = map(float,line[1:4])
        n = int(line[4])
        require(all(map(math.isfinite,(p,q,ideal))) and n>=1 and abs(ideal-pda(p,request))<=1e-12,
                'Changed direct formula or sample')
        pressure_gap = max(pressure_gap,abs(p-r[16]))
        delivery_gap = max(delivery_gap,abs(q-r[2]))
        require(pressure_gap<=2e-6 and delivery_gap<=2e-6,'Inconsistent double and binary endpoint')
        iterations.append(n)
        toolkit.append(abs(q-pda(p,request)))
        actual = flow(r[2])
        reported.append(abs(actual*1000-pda(r[16],request)))
        if t<END:
            vals = next(boundary,None)
            require(vals and len(vals)==8 and vals[0]==str(t) and Decimal(vals[2])==demand/1000,
                    'Missing, shifted or rounded demand')
            stock = r[20]*capacity/4.
            require(float(vals[1])==public[t]==stock and float(vals[3])==actual
                    and [float(vals[4]),float(vals[5])]==[flow(r[33]),flow(r[31])]
                    and vals[6:]==[str(int(r[62]==3.)),str(int(r[60]==3.))],
                    'Boundary, observation or command mismatch at '+str(t))
            observations.append(stock)
            deliveries.append(actual)
    require(next(boundary,None) is None and next(direct,None) is None,'Surplus hydraulic record')
    a,b = residual(toolkit,DIRECT_LIMIT+1e-12),residual(reported,BINARY_LIMIT)
    hydraulics,reasons = physical(rows,capacity,standby,electrical)
    if report_warning or binary_warning:
        reasons.append('SOLVER_WARNING')
    if max(iterations)>200:
        reasons.append('ITERATION_LIMIT')
    if a['outside']:
        reasons.append('DIRECT_DEMAND_RESIDUAL')
    if b['outside']:
        reasons.append('BINARY_DEMAND_RESIDUAL')
    ok = not reasons
    checks = dict(direct_peak_lps=a['peak_lps'],binary_peak_lps=b['peak_lps'],
                  direct_check=a,binary_check=b,direct_limit_lps=DIRECT_LIMIT,binary_limit_lps=BINARY_LIMIT,
                  endpoints=END+1,scored_seconds=END-60)
    metrics = dict(**checks,capacity_m3=capacity,demand_lps=request,iterations=[min(iterations),max(iterations)],
                   reported_pressure_gap_m=pressure_gap,reported_delivery_gap_lps=delivery_gap,
                   observations=END,**hydraulics)
    return dict(**checks,valid=ok,status='verified' if ok else 'withheld',
                numerical_status='within_tolerance' if ok else 'withheld',admissible_for_scoring=ok,
                reasons=reasons,metrics=metrics,hydraulic_checks=hydraulics,
                delivery_m3_s=deliveries,observations_m3=observations,
                files={k:hashlib.sha256(data[k]).hexdigest() for k in FILES},standby=standby,
                expected_engine_sha256=ENGINE_SHA256,expected_api_version=20300,
                expected_wntr_version='1.3.2',backend=BACKEND,resource=RESOURCE,
                official_release=False,admitted=False,formal_rank=None,physical_service_validity_established=False)


def audit_arm(approved_profile:dict, folder:Path, standby:bool)->dict:
    """Verify exactly the six hydraulic files. Scoring evidence belongs to the pair owner."""
    try:
        root = Path(folder)
        require(root.is_dir(),'Missing arm directory')
        data = {}
        for name in FILES:
            path = root/name
            require(path.resolve().parent==root.resolve() and not path.is_symlink() and path.is_file(),
                    'Missing or linked hydraulic artifact '+name)
            data[name] = path.read_bytes()
        return readback(approved_profile,data,standby)
    except (OSError,ArithmeticError,KeyError,IndexError,TypeError,struct.error,csv.Error,InvalidOperation) as exc:
        raise ValueError('Malformed hydraulic evidence: '+str(exc)) from exc
