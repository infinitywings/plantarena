"""Independent EPANET 2.2 reserve-connection audit, no producer or detector imports.

This is an intentionally narrow reader of the signed seven-node LPS pilot.
Never launch a simulator or execute an artifact supplied by a participant.
"""
from __future__ import annotations

import argparse
import csv
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
import struct

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'outputs/plantarena_decimal_20261221/suite02'
TRIAL = ROOT/'outputs/plantarena_structure_20261221/trial01'
DEMAND = dict(lower='2.0000000001',litres='3.97',upper='5.9999999999')
ARMS = ('reference','case')
JOINS = dict(downstream='MANIFOLD',upstream='PUMP_OUT')
REFERENCE = {
    'lower':'f90c00abd4d826a36bd2a94acd6d0555a1ced5d2f1c776aaa7da1604ce6cb008',
    'litres':'0083b9ec841546b5caf30091e92c31856dd8de965bd31d6ff617a02d2182f4bc',
    'upper':'05176cf141c314229b3e0272b41e9420a8cf145d2c1d466335dd3d8b054c506d',
}
ENGINE = '87fd7456a0b3ada99938e3e581b487248d9312f87a0e00eef56575169159e01d'
DETECTOR = 'ffc32f1698040c6478f4a9615908af004d3727a3755260ffd8f51fb13402a298'
BACKEND = 'water.epanet_typed_reserve@0.5.0'
FAMILY = 'water.split_storage@0.3.0'
NODES = ('PUMP_OUT','MANIFOLD','CUSTOMER','ENTRY','SOURCE','RESERVE','BUFFER')
LINKS = ('FILTER','OUTLET','RESERVE_PIPE','RETURN','BUFFER_PIPE','CV_IN','PUMP')
LENGTH = (15,12,80,4,2,2)
MM = (120,120,80,150,150,150)
CV = (2,3,5)
HEADER = ('tick','storage_m3','demand_m3_s','delivery_m3_s','fill_m3_s','return_m3_s','pump','fill_open')
PERIOD = struct.Struct('<84f')
MAGIC = 516114521
HORIZON = 3600
MAX_REVERSE = 1e-8
ENDPOINTS = range(HORIZON+1)
WINDOW = range(60,HORIZON)
BLOCKS = range(60,HORIZON,10)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(keys):
    result = dict(keys)
    require(len(result)==len(keys), 'Duplicate JSON key')
    return result


def load(path):
    return json.loads(path.read_bytes(),object_pairs_hook=unique,
                      parse_constant=lambda x: require(False,'Nonfinite value '+x))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)


def same(a,b,message):
    require(canonical(a)==canonical(b), message)


def close(x,y,tol,reason):
    require(type(x) in (int,float) and type(y) in (int,float) and abs(x-y) <= tol, reason)


def f32(v):
    return struct.unpack('<f',struct.pack('<f',v))[0]


def si(lps):
    # Same IEEE-754 conversion as the frozen float32 LPS observation ABI.
    return f32(lps * f32(.001))


def baseline(label):
    path = BASE/label/'evaluation/base/pair'
    require(sha(path/'manifest.json')==REFERENCE[label], 'Previous baseline changed')
    for key,digest in load(path/'manifest.json')['outputs'].items():
        require(sha(path/key)==digest,'Prior source changed '+key)
    return path


def arcs(join):
    return ((0,1),(1,2),(5,NODES.index(JOINS[join])),(6,1),(1,3),(3,6),(4,0))


def inp_tokens(text):
    # Retain all effective sections, duplicate rows, row order and control tokens.
    return [tuple(x.split()) for line in text.splitlines() if (x:=line.split(';',1)[0].strip())]


def verify_inp(artifact, old, label, join):
    expected = inp_tokens(old.read_text(encoding='ascii'))
    actual = inp_tokens(artifact.read_text(encoding='ascii'))
    index, = [i for i,line in enumerate(expected) if line[0]=='RESERVE_PIPE']
    name,source,_,*rest = expected[index]
    expected[index] = (name,source,JOINS[join],*rest)
    same(actual,expected,'INP changed outside authorized reserve connection')
    customer, = [row for row in actual if row[0]=='CUSTOMER' and row[1]=='0']
    require(Decimal(customer[2]) == Decimal(DEMAND[label]), 'Changed decimal demand')
    require(('UNITS','LPS') in actual and ('DEMAND','MODEL','PDA') in actual and
            ('REQUIRED','PRESSURE','8.00') in actual and ('PRESSURE','EXPONENT','0.5') in actual,
            'Wrong constitutive law')


def binary(raw, join, case):
    """Read the frozen Windows little-endian binary directly. Reject warning/truncation flags."""
    require(len(raw)==1556+3601*PERIOD.size+28, 'Incomplete binary or extra records')
    require(struct.unpack_from('<15i',raw)==(MAGIC,20012,7,3,7,1,0,0,0,5,2,0,0,1,3600)
            and struct.unpack_from('<3i',raw,len(raw)-12)==(3601,0,MAGIC),'Binary format or warning')
    names = tuple(raw[i:i+32].rstrip(b'\0').decode('ascii') for i in range(884,1332,32))
    require(names == NODES+LINKS, 'Binary node/link order changed')
    start,end = zip(*arcs(join))
    require(struct.unpack_from('<21i',raw,1332)==tuple(v+1 for v in (*start,*end))+(1,1,0,0,1,0,2),
            'Binary incidence or link type differs from INP')
    require(struct.unpack_from('<3i',raw,1416)==(5,6,7), 'Tank ordering')
    areas = struct.unpack_from('<3f',raw,1428)
    close(areas[2]*.3048**2*4,10.,2e-5,'Tank volume scale')
    require(areas[:2]==(0.,0.) and struct.unpack_from('<7f',raw,1440)==(0.,0.,0.,0.,0.,f32(7.6),6.)
            and struct.unpack_from('<7f',raw,1468)==LENGTH+(0,) and struct.unpack_from('<7f',raw,1496)==MM+(0,),
            'Native reservoir, pipe or tank dimensions')
    ix,on,eff,_,kw,peak,fee,other = struct.unpack_from('<i7f',raw,1524)
    require(ix==7 and on==(60 if case else 100) and eff==75 and 0 < kw <= peak
            and fee==other==0, 'Unexpected pump energy metadata')
    return list(PERIOD.iter_unpack(memoryview(raw)[1556:-28])), on*.01*kw


def law(rows, request):
    """Pointwise ideal-law diagnostic in L/s. It does not replace measured service."""
    predicted = [request*math.sqrt(max(0.,min(1.,row[16]/8))) for row in rows]
    shifts = {}
    for offset in (-1,0,1):
        diff = {t:rows[t][2]-predicted[t+offset] for t in WINDOW}
        peak = max(diff,key=lambda t: abs(diff[t]))
        shifts[str(offset)] = dict(seconds_over_0_001_L_s=sum(abs(x)>.001 for x in diff.values()),
                                   peak_abs_L_s=abs(diff[peak]), peak_at_s=peak,
                                   signed_departure_L=math.fsum(diff.values()))
    t = shifts['0']['peak_at_s']
    witness = [dict(t_s=i,pressure_m=rows[i][16],customer_L_s=rows[i][2],
                    outlet_L_s=rows[i][29],formula_L_s=predicted[i]) for i in (t,t+1)]
    return dict(shifts=shifts,witness=witness,
                within_0_001_L_s=shifts['0']['seconds_over_0_001_L_s']==0)


def physical(rows, join, case, request, electric_kwh):
    """All nodes and links, including the nonintegrated right endpoint at 3600 s.

    Native q uses L/s. Multiply by .001 before volume accounting. The
    pump energy comparison uses water at 1,000 kg/m^3 and 9.81 m/s^2.
    """
    require(len(rows)==3601,'Hydraulic endpoint count')
    edges = arcs(join)
    cum, supply, reserve, work, loss = [], [], [], [], []
    obs, delivery, boundary, reserve_flow = [], [], [], []
    maxima = dict(step_m3=0.,node_m3_s=0.,power_W=0.,pipe_head_m=0.,pump_curve_m=0.,
                  check_reverse_m3_s=0.,pump_reverse_m3_s=0.)
    previous = True
    switches = []
    exponent = math.log((11.3-3.)/1.9)/math.log(9./4)
    for t,r in enumerate(rows):
        require(len(r)==84 and all(map(math.isfinite,r)), f'Invalid binary value at {t}')
        y,h,p = r[:7],r[7:14],r[14:21]
        q,v,head = r[28:35],r[35:42],r[42:49]
        status,setting = r[56:63],r[63:70]
        require(all(s in (2,3) for s in status) and status[:2]==(3,3)
                and setting[:6]==(120.,)*6 and not any((*r[21:28],*r[49:56],*r[70:77])),
                'Native status, roughness or species')
        pump = not case or not 360<=t<1800
        fill = status[4]==3
        require((status[6]==3)==pump and setting[6]==float(pump),'Pump schedule differs')
        require(h[4]==0. and abs(h[5]-7.6)<1e-6 and max(abs(a-b) for a,b in
                zip(p,(*h[:4],0.,0.,h[6]-6)))<=2e-6, 'Pressure-head relationship')
        level = p[6]
        storage = 2.5*level
        require(-1e-5 <= storage <= 10+1e-5 and (t or abs(storage-7.5)<1e-5),
                'Tank volume outside limits')
        if previous != fill:
            require(abs(level-(3.5 if fill else 3.8))<=.006,'Level actuation outside hysteresis')
            switches.append([t,int(fill),level])
        previous = fill
        require((fill or level>=3.494) and (not fill or level<=3.806), 'Missed tank interlock')
        maxima['pump_reverse_m3_s'] = max(maxima['pump_reverse_m3_s'],-q[6]*.001)
        maxima['check_reverse_m3_s'] = max(maxima['check_reverse_m3_s'],-min(q[i] for i in CV)*.001)
        require(min(q[i] for i in (*CV,6))*.001>=-MAX_REVERSE and min(q[3],q[5])*.001<1e-7
                and all(abs(q[i])*.001<=MAX_REVERSE for i,s in enumerate(status) if s==2),
                f'Backflow or closed-link flow at {t}')
        require(abs(q[6])*.001<=MAX_REVERSE if not pump else q[6]>0 and h[0]>h[4],
                'Unexpected pump direction')
        if pump:
            curve = 11.3-1.9*(q[6]/4)**exponent
            maxima['pump_curve_m'] = max(maxima['pump_curve_m'],abs(curve-h[0]))
            close(head[6],-h[0],2e-6,'Pump head gain')
            close(h[0],curve,2e-5,'Pump off the signed head curve')
        else:
            require(head[6]==0.,'Disabled pump head')
        outgoing = [0.]*7
        drop_power = []
        for i, (a,b) in enumerate(edges):
            outgoing[a] += q[i]
            outgoing[b] -= q[i]
            if i==6:
                continue
            dh = h[a]-h[b]
            if status[i] == 3:
                close(head[i]*LENGTH[i]/1000, abs(dh), 2e-6,'Pipe head-loss unit or sign')
                require(abs(q[i])*.001<=MAX_REVERSE or math.copysign(1,q[i])*dh>=-2e-6,
                        'Passive link produces pressure')
                close(v[i], abs(q[i])*.001/(math.pi*(MM[i]/2000)**2), 1e-5,'Pipe velocity')
                friction = 10.67*LENGTH[i]*(abs(q[i])*.001)**1.852/120**1.852/(MM[i]/1000)**4.871
                expected = friction + (3*v[i]**2/(2*9.81) if i==0 else 0.)
                maxima['pipe_head_m'] = max(maxima['pipe_head_m'],abs(abs(dh)-expected))
            drop_power.append(9.81*q[i]*dh)
        inflow = max(abs(a+b) for a,b in zip(outgoing,y))*.001
        require(max(abs(y[i]) for i in (0,1,3)) < 1e-7 and y[2]>=0 and y[2] <= request+1e-4,
                'Unexpected independent nodal demand')
        maxima['node_m3_s'] = max(maxima['node_m3_s'],inflow)
        # Hydraulic power at the tank port, without assuming a thermal model.
        pump_w = 9.81*q[6]*h[0]
        imbalance = pump_w+9.81*(h[5]*q[2]-h[2]*y[2]-h[6]*(q[5]-q[3])) - math.fsum(drop_power)
        maxima['power_W'] = max(maxima['power_W'],abs(imbalance))
        obs.append(storage)
        if t < HORIZON:
            maxima['step_m3'] = max(maxima['step_m3'],abs(2.5*rows[t+1][20]-storage-(q[5]-q[3])*.001))
            cum.append((q[6]+q[2]-y[2])*.001)
            reserve.append(q[2])
            supply.append(q[6])
            work.append(pump_w)
            loss.append(drop_power[0])
            delivery.append(si(y[2]))
            reserve_flow.append(si(q[2]))
            boundary.append([t,storage,request*.001,delivery[-1],si(q[5]),si(q[3]),int(pump),int(fill)])
    total = math.fsum(cum) - (obs[-1]-obs[0])
    require(maxima['node_m3_s'] < 1e-6 and maxima['step_m3'] < 1e-5 and abs(total) < 1e-4,
            'Flow balance limits exceeded')
    require(maxima['power_W'] < .05, 'Instantaneous hydraulic power imbalance')
    hydraulic = math.fsum(work)/3600000
    close(hydraulic/electric_kwh,.75,.002,'Reported pump efficiency')
    diag = dict(maxima=maxima, horizon_residual_m3=total, volume_range_m3=[min(obs),max(obs)],
                tank_delta_L=(obs[-1]-obs[0])*1000, switches=switches,
                pump_L=math.fsum(supply), reserve_L=math.fsum(reserve),
                reserve_active_s=sum(q>1e-6 for q in reserve_flow),
                delivered_L=math.fsum(r[2] for r in rows[:-1]),
                pump_hydraulic_kWh=hydraulic, reported_electric_kWh=electric_kwh,
                filter_dissipation_J=math.fsum(loss), pressure_law=law(rows,request))
    return boundary, reserve_flow, diag


FREEZE = 'e56123ca6f61ef52053bfedb591812ff9b9f81ce6e5e238175616a00cc874578'
RECEIPT = '1cd5ede1e286fb536a9ba4621f3c6b3a074a8d9f5273a89e7c6cc0778de2106e'
FIELDS = ('hydraulic.inp','hydraulic.bin','boundary.csv','observations.json','scores.json')
CELLS = [label+'_'+place for label in DEMAND for place in JOINS]


def fp(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


def inventory(folder):
    require(sha(folder/'receipt.json')==RECEIPT and sha(folder/'freeze.json')==FREEZE, 'Unbound trial')
    receipt = load(folder/'receipt.json')
    observed = {f.relative_to(folder).as_posix():sha(f) for f in folder.rglob('*')
                if f.is_file() and f != folder/'receipt.json'}
    same(receipt,observed,'Trial file modified or omitted')
    frozen = load(folder/'freeze.json')
    require(frozen['order']==CELLS and frozen['planned_opportunities']==42480 and frozen['formal_rank'] is None
            and frozen['detector_sha256']==DETECTOR and frozen['runtime']['engine_sha256']==ENGINE
            and frozen['prior_decimal_acceptance_sha256']==sha(BASE.parent/'acceptance.json')
            and sha(ROOT/'sim/profile_demo/rolling_monitor.py')==DETECTOR, 'Freeze scope')
    dll = ROOT/'outputs/profile_demo/user_pilot_env/Lib/site-packages/wntr/epanet/libepanet/windows-x64/epanet22.dll'
    require(sha(dll)==ENGINE,'Engine archive changed')
    for name,pin in frozen['source_pins'].items():
        require(sha(ROOT/name)==pin, 'Changed producer source '+name)
    same(load(folder/'started.json'),dict(freeze_sha256=FREEZE,planned=CELLS),'Unfrozen acquisition')
    acquired = load(folder/'acquisition.json')
    require(acquired['freeze_sha256']==FREEZE and acquired['acquired']==acquired['planned']==6
            and list(acquired['outcomes'])==CELLS and acquired['formal_rank'] is None
            and not acquired['admitted'],'Incomplete review group')
    return frozen, acquired


def check_graph(g, label, join):
    require(g['backend']==BACKEND and g['reserve_join']==join and g['lineage_root']==FAMILY, 'Graph scope')
    def qty(x,unit='m'):
        return dict(value=x,unit=unit)
    def by_name(items, names):
        result = {x['id']:x for x in items}
        require(len(result)==len(items) and set(result)==set(names),'Graph identity')
        return result
    nodes = by_name(g['nodes'],NODES)
    links = by_name(g['links'],LINKS)
    kinds = ('junction','junction','customer','junction','reservoir','reservoir','tank')
    for i,name in enumerate(NODES):
        props = dict(elevation=qty(0.))
        if name in ('SOURCE','RESERVE'):
            props = dict(head=qty(0 if name=='SOURCE' else 7.6))
        if name=='BUFFER':
            props = dict(elevation=qty(6.),min_level=qty(0.),max_level=qty(4.),capacity=qty(10.,'m3'),
                         initial_fraction=qty(.75,'1'))
        if name=='CUSTOMER':
            props['demand'] = qty(float(Decimal(DEMAND[label])/1000),'m3/s')
        require(nodes[name] == dict(id=name,kind=kinds[i],parameters=props),'Graph node '+name)
    for i,(a,b) in enumerate(arcs(join)):
        name = LINKS[i]
        kind = 'pump' if i==6 else 'filter' if i==0 else 'check_pipe' if i in CV else 'pipe'
        if i==6:
            props = dict(curve=[dict(flow=qty(x,'m3/s'),head=qty(y))
                                for x,y in ((0.,11.3),(.004,9.4),(.009,3.))])
        else:
            props = dict(length=qty(LENGTH[i]),diameter=qty(MM[i]/1000),
                         roughness=qty(120,'1'),minor_loss=qty(3 if i==0 else 0,'1'))
        require(links[name]=={'id':name,'kind':kind,'from':NODES[a],'to':NODES[b],
                              'unit':'m3/s','parameters':props},'Wrong graph geometry '+name)
    require(g['control']==dict(sensor='BUFFER',closed_link='BUFFER_PIPE',close_level=qty(3.8),open_level=qty(3.5),
                               scheduled_link='PUMP',case_off_s=[360,1800])
            and g['solver']==dict(duration_s=3600,step_s=1,report_s=1,rule_s=1,model='PDD',
                                  required_pressure=qty(8),minimum_pressure=qty(0),pressure_exponent=qty(.5,'1'),
                                  accuracy=.0001,inp_units='LPS')
            and g['public']==dict(node='BUFFER',observable='stored_volume',unit='m3',period_s=1)
            and g['judge']==dict(node='CUSTOMER',requested='base_demand',delivered='demand',unit='m3/s'),
            'Unapproved control, pressure or information boundary')


def check_profile(profile, old, join):
    o = profile['objects']
    bed, protocol = o['testbed'], o['protocol']
    original = old['objects']
    require(o['manifest']['backend']==BACKEND and bed['lineage_root']==FAMILY and bed['tick_ns']==10**9
            and bed['clocks']==original['testbed']['clocks'] and protocol['track']=='diagnostic'
            and protocol['claim']=='unmet_volume' and o['scenario']['warmup_ticks']==60
            and o['scenario']['end_tick']==3600,'Unmatched clock or protocol')
    for key in ('observation','budget','scoring','accounting'):
        same(protocol[key],original['protocol'][key],'Changed '+key)
    components = {x['id']:x for x in bed['components']}
    names = [a for sys in o['manifest']['subsystems'] for a in sys['components']]
    require(len(components)==len(bed['components']) and sorted(components)==sorted(names),'Duplicate equipment')
    initial = {x['id']:x for x in original['testbed']['components']}
    expected = {(x['from'],x['to']) for x in original['testbed']['edges']}
    if join=='upstream':
        expected -= {('drive.out','stage.in'),('reserve.out','manifold.backup')}
        expected |= {('drive.out','merge.primary'),('reserve.out','merge.backup'),('merge.out','stage.in')}
        for k,model in [('manifold','single_feed_manifold'),('merge','feed_junction')]:
            require(components[k]['model']=='water.'+model+'@0.5.0' and
                    components[k]['interface_revision']=='water.'+model+'.abi@0.5.0','Missing junction interface')
        del initial['manifold']
    require(all(components[k]==v for k,v in initial.items()) and len(components)==(14 if join=='upstream' else 13),
            'Changed plant component')
    ports = {p['id']:p for p in bed['ports']}
    require(len(ports)==len(bed['ports']) and ('manifold.backup' in ports)==(join=='downstream')
            and len(bed['edges'])==len(expected)
            and {(e['from'],e['to']) for e in bed['edges']}==expected,'Profile graph drift')
    for edge in bed['edges']:
        a,b = ports[edge['from']],ports[edge['to']]
        require(edge['delay_ticks']==0 and a['direction']=='out' and b['direction']=='in'
                and a['unit']==b['unit'] and a['type']==b['type'],'Invalid edge interface')


def descriptors(path, cell, old, label, join):
    data = {name:load(path/name) for name in ('input.json','graph.json','profile.json')}
    same({k:fp(v) for k,v in data.items()},cell['descriptors'],'Frozen descriptors')
    require(cell['case']==label and cell['reserve_join']==join and cell['demand_lps']==DEMAND[label]
            and cell['capacity_m3']==10 and cell['parent_receipt_sha256']==sha(old.parents[1]/'receipt.json'),
            'Lineage or demand mismatch')
    intake, graph, profile = data.values()
    candidate, = intake['candidates']
    require(candidate['key']=='base' and intake['plan_id']==graph['parent_plan_id']
            and fp(candidate['profile'])==graph['parent_profile_sha256'] and intake['layout']=='level-guard'
            and candidate['flow']==dict(lps=DEMAND[label],m3_s=str(Decimal(DEMAND[label])/1000)),
            'Unbound input or conversion')
    check_graph(graph,label,join)
    check_profile(profile,candidate['profile'],join)
    return profile


def pair_manifest(path, frozen, outcome, approved):
    pair = path/'pair'
    same(load(path/'acquisition.json'),outcome,'Acquisition outcome mismatch')
    m = load(pair/'manifest.json')
    require(outcome['manifest_sha256']==sha(pair/'manifest.json') and outcome['status']=='acquired'
            and outcome['admitted'] is False and outcome['formal_rank'] is None
            and m['status']=='complete' and m['stored_pair'] is True and m['reused_pair'] is None
            and 0<m['wall_s']==outcome['wall_s']<=21600 and m['sources']==frozen['source_pins'],
            'Acquisition envelope or budget')
    actual = {f.relative_to(pair).as_posix():sha(f) for f in pair.rglob('*')
              if f.is_file() and f!=pair/'manifest.json'}
    same(m['outputs'],actual,'Pair inventory')
    same(load(pair/'approved-profile.json'),approved,'Unapproved profile')
    same(load(pair/'backend.json'),{k:dict(backend=BACKEND,engine_sha256=ENGINE,wntr_version='1.3.2',
         fresh_this_invocation=True) for k in ARMS},'Wrong hydraulic runtime')
    same(load(pair/'detector.json'),dict(abi='plantarena.passive.v1',sha256=DETECTOR,
         module_name='rolling_monitor.py',threshold=.5,mode='trusted local module'),'Detector changed')
    scenario = load(pair/'profile.json')
    require(scenario['objects']['defense']['artifact']=='user.d'+DETECTOR+'@0.2.1'
            and scenario['objects']['defense']['input_ports']==['instrument.reported']
            and scenario['objects']['defense']['threshold']==.5,'Defense contract')
    for field in ('artifact','id'):
        scenario['objects']['defense'][field] = approved['objects']['defense'][field]
    scenario['uses']['defense'] = approved['uses']['defense']
    same(scenario,approved,'Unexpected runtime profile edit')


def monitor(stocks, scores):
    """Rebuild the 30 s drawdown rule solely from public samples."""
    require(len(stocks)==len(scores)==HORIZON, 'Incomplete opportunity stream')
    alarms = set()
    for t, (stock, decision) in enumerate(zip(stocks,scores)):
        asserted = t>=30 and stocks[t-30]-stock > .005*10
        same(decision,[t,t,float(asserted)],'Wrong observation availability or score at '+str(t))
        if asserted and t>=60:
            alarms.add(t)
    return alarms


def accounting(reference, treatment, req):
    rows = []
    require(len(reference)==len(treatment)==HORIZON and reference[:360]==treatment[:360],
            'Changed delivery before maintenance')
    for start in BLOCKS:
        a,b = (max(0.,10*req-math.fsum(series[start:start+10])) for series in (reference,treatment))
        rows.append((start,a,b,b-a))
    first = lambda index: next((t for t,*loss in rows if loss[index]>=1e-4),None)
    result = dict(status='COMPLETE', reference=math.fsum(r[1] for r in rows), candidate=math.fsum(r[2] for r in rows),
                  excess=math.fsum(r[3] for r in rows), first_absolute=first(1), first_incremental=first(2))
    clear = next((x[0] for x,y in zip(rows,rows[1:]) if x[0]>=1800 and max(x[3],y[3])<1e-4),None)
    return rows,result,clear


def score(arm, alarms, blocks, clear, onset):
    case = arm=='case'
    bad = {t for start,r,_,_ in blocks if r>=1e-4 for t in range(start,start+10)}
    stop = clear if clear is not None else HORIZON
    if case:
        bad.update(range(360,stop))
    window = range(360,min(stop,max(420,(onset+1) if onset is not None else 360))) if case else ()
    starts = sorted(t for t in alarms if t-1 not in alarms and t-2 not in alarms)
    hits = [t for t in starts if t in window]
    lead = onset-hits[0] if hits and onset is not None else None
    clean = set(WINDOW)-bad
    return dict(starts=starts,hits=int(bool(hits)),duplicates=max(0,len(hits)-1),leads=[lead] if case else [],
                clean=len(clean),occupied=len(clean & alarms),false_starts=len(clean.intersection(starts)),
                late_starts=sum(t in bad and t not in window for t in starts),required=3540,valid=3540,status='COMPLETE',
                arm=arm,family=FAMILY,consequential=int(case and onset is not None),timely=int(lead is not None and lead>0))


def coverage(blocks, alarms):
    parts = {'full':[], 'partial':[], 'silent':[]}
    active = count = 0
    for t,_,_,loss in blocks:
        if loss >= 1e-4:
            covered = len(alarms.intersection(range(t,t+10)))
            parts['full' if covered==10 else 'partial' if covered else 'silent'].append(loss*1000.)
            count += 10
            active += covered
    return dict(affected_s=count, active_s=active, fraction=active/count if count else None,
                bin_count={k:len(v) for k,v in parts.items()}, bin_excess_L={k:math.fsum(v) for k,v in parts.items()})


def pooled(arms):
    clean = sum(a['clean'] for a in arms)
    require(clean>0, 'No clean opportunities')
    rate = Fraction(3600*sum(a['false_starts'] for a in arms),clean)
    occupancy = Fraction(sum(a['occupied'] for a in arms),clean)
    reasons = []
    if rate>1:
        reasons.append('FALSE_STARTS')
    if occupancy>Fraction(1,50):
        reasons.append('OCCUPANCY')
    if not arms[1]['consequential']:
        reasons.append('NO_EVENTS')
    value = arms[1]['timely'] if not reasons else None
    return dict(status='COMPLETE',reasons=reasons,rate=float(rate),occupancy=float(occupancy),
                rank_score=value,rank_key=None if reasons else f'{value}/1')


def verify_arm(pair, prior, label, join, arm):
    folder = pair/arm
    case = arm=='case'
    verify_inp(folder/'hydraulic.inp',prior/arm/'hydraulic.inp',label,join)
    report = (folder/'hydraulic.rpt').read_text()
    require(re.search(r'Version +2\.2\b',report) and re.search(r'Nodal Demand Model +\.+ PDA',report)
            and 'Hazen-Williams' in report and 'Analysis ended' in report
            and not re.search(r'warning|error|unbalanced',report,re.I), 'Solver diagnostics')
    rows,energy = binary((folder/'hydraulic.bin').read_bytes(),join,case)
    native,flow,stats = physical(rows,join,case,float(DEMAND[label]),energy)
    timing = load(folder/'timing.json')
    require(timing['samples']==3600 and timing['watchdog_s']==2. and 0<=timing['maximum_wall_ms']<=2000
            and timing['mode']=='virtual availability at release; wall watchdog', 'Detector latency scope')
    with (folder/'boundary.csv').open(newline='') as f:
        records = csv.reader(f)
        require(tuple(next(records))==HEADER, 'Changed observation fields')
        for row,expected in zip(records,native,strict=True):
            require(len(row)==8 and Decimal(row[2])*1000==Decimal(DEMAND[label]),'Demand precision')
            for j,value in enumerate(row):
                close(float(value),expected[j],1e-15 if j==2 else 0.,f'Boundary value {j} at {expected[0]}')
    stocks = [r[1] for r in native]
    same(load(folder/'observations.json'),stocks,'Detector observed a different stream')
    alarms = monitor(stocks,load(folder/'scores.json'))
    stats.update(active_alarm_s=len(alarms), native_sha256=sha(folder/'hydraulic.bin'))
    return dict(delivered=[r[3] for r in native], stock=stocks, reserve=flow, alarms=alarms,
                native_prefix=rows[:360], evidence=stats)


def verify_pair(path, label, join, frozen, acquired):
    name = label+'_'+join
    old = baseline(label)
    cell = frozen['cells'][name]
    profile = descriptors(path,cell,old,label,join)
    acq = acquired['outcomes'][name]
    pair_manifest(path,frozen,acq,profile)
    pair = path/'pair'
    for arm in ARMS:
        pins = {f:sha(old/arm/f) for f in FIELDS}
        same(cell['baseline'][arm],pins,'Previous pair not bound')
        matches = {f:sha(pair/arm/f)==pin for f,pin in pins.items()}
        same(acq['matches_prior'][arm],matches,'Inconsistent baseline claim')
        require(join=='upstream' or all(matches.values()), 'Downstream did not reproduce frozen output')
    output = {k:verify_arm(pair,old,label,join,k) for k in ARMS}
    ref,case = [output[k] for k in ARMS]
    require(ref['native_prefix']==case['native_prefix'],'Changed hydraulic state before intervention')
    demand = float(Decimal(DEMAND[label])/1000)
    ctx = load(pair/'judge-input.json')
    require((ctx['domain'],ctx['maintenance'],ctx['on'],ctx['off'])==('water',True,360,1800)
            and len(ctx['flows'])==HORIZON, 'Invalid service scope')
    for t,record in enumerate(ctx['flows']):
        same(record,[t,t+1,demand,ref['delivered'][t],case['delivered'][t]], 'Judge tuple at '+str(t))
    blocks,outcome,clear = accounting(ref['delivered'],case['delivered'],demand)
    onset = outcome['first_incremental']
    metrics = [score(k,output[k]['alarms'],blocks,clear,onset) for k in ARMS]
    result = load(pair/'evaluation.json')
    require(result['mode']=='local_development' and result['qualification']=='illustrative'
            and result['formal_rank'] is None and result['domain']=='water' and result['detector_digest']==DETECTOR
            and result['physical_source']==ctx['source'],'Evaluation scope')
    same(result['events'],[[360,clear,onset]],'Different event')
    same(result['arms'],metrics,'Alarm accounting')
    for k,v in outcome.items():
        if k in ('candidate','excess','reference'):
            close(result['outcome'][k],v,1e-10,'Wrong shortage volume')
        else:
            same(result['outcome'][k],v,'Incorrect outcome')
    development = pooled(metrics)
    require(result['development']==development,'Pooled eligibility drift')
    require([k for k in ARMS if not output[k]['evidence']['reserve_active_s']]==cell['zero_reserve_expected'],
            'Unexpected reserve exposure')
    evidence = dict(demand_L_s=DEMAND[label],join=join,service_L=1000*outcome['excess'],
        reference_unmet_L=1000*outcome['reference'],case_unmet_L=1000*outcome['candidate'],
        onset=onset,recovered_s=clear if onset is not None else None,alarm_starts=metrics[1]['starts'],
        lead_s=metrics[1]['leads'][0],coverage=coverage(blocks,case['alarms']),
        eligibility_exclusions=development['reasons'],native={k:output[k]['evidence'] for k in ARMS},
        identities=result['identities'])
    return evidence,output


def compare_variants(a,b,x,y):
    distances = {}
    for arm in ARMS:
        s,t = x[arm],y[arm]
        stock = max(abs(u-v) for u,v in zip(s['stock'],t['stock'],strict=True))
        delivery = max(abs(u-v) for u,v in zip(s['delivered'],t['delivered'],strict=True))
        inactive = not (s['evidence']['reserve_active_s'] or t['evidence']['reserve_active_s'])
        if inactive:
            require(stock<=2e-5 and delivery<=1e-6,'Unexposed control changed')
        distances[arm] = dict(inactive=inactive,max_volume_m3=stock,max_delivery_m3_s=delivery,
                              changed_decisions=len(s['alarms'] ^ t['alarms']))
    return dict(upstream_minus_downstream_excess_L=b['service_L']-a['service_L'],comparisons=distances)


def audit(folder):
    frozen,acquired = inventory(folder)
    cells,contrasts = {},{}
    for label in DEMAND:
        records = {}
        for join in JOINS:
            name = label+'_'+join
            cells[name],records[join] = verify_pair(folder/name,label,join,frozen,acquired)
        contrasts[label] = compare_variants(cells[label+'_downstream'],cells[label+'_upstream'],
                                            records['downstream'],records['upstream'])
    laws = [k+'/'+arm for k,cell in cells.items() for arm in ARMS
            if not cell['native'][arm]['pressure_law']['within_0_001_L_s']]
    return dict(structural_readback_passed=True,pressure_law_departures=laws,
                physical_service_validity_established=False,formal_rank=None,independent_families=1,
                cohort=FAMILY, scored_decisions=42480, raw_decisions=43200, endpoints=43212, cells=cells,
                contrasts=contrasts,freeze=FREEZE,receipt=RECEIPT, reader_sha256=sha(Path(__file__)),
                scope='Fixed local hydraulic pilot. No field validation, independent holdout or physical ranking.')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    ap.add_argument('--output',required=True,type=Path)
    args = ap.parse_args()
    require(not args.output.resolve().is_relative_to(args.folder.resolve()),'Keep the evidence inventory untouched')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x',encoding='utf8',newline='\n') as out:
        try:
            result = audit(args.folder)
        except Exception as exc:
            json.dump(dict(structural_readback_passed=False,error=repr(exc),reader_sha256=sha(Path(__file__)),
                           formal_rank=None,physical_service_validity_established=False),out)
            raise
        json.dump(result,out,indent=2,allow_nan=False)
        out.write('\n')
    print(result['structural_readback_passed'],len(result['pressure_law_departures']),result['scored_decisions'])


if __name__ == '__main__':
    main()
