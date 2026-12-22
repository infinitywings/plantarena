"""Independent, offline guest study readback for four stored EPANET implementations.

No runner, user detector, simulator, WNTR or solver DLL is loaded. The
previous independent decoder supplies the seven-node layout and ABI rules.
"""
from __future__ import annotations

import argparse
import csv
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import audit_water_structure as base

POOL = ROOT/'outputs/plantarena_plc_20261221'
RUN = POOL/'guest_pda01'
OLD = ROOT/'outputs/plantarena_dev5_guest_20261221'
OUT = POOL/'guest_pda_review01'
CAP = {'capacity_m3_8':8, 'base':12, 'capacity_m3_16':16}
SOLVERS = ('wheel22','original_22','min_two_22','original_23')
ROLES = ('study2','clean')
PROTOCOL = 'e98869d24b41f1243c058438e82910947288ce1da48effdd62647888a24ea970'
REPORT = 'ce60cce9872850b2fd0873bfaaede4eb779cc518c852c305720b51aef0ee77c2'
DETECTOR = '88e909872aca0b4f503a35c6e89f3e11de464d8c8ead8ef730387ef0f7c499dc'
# Bind the actual builds receipt from the three-library comparison.
LIB_RECEIPT = 'd5eeb0ac866fe0bb8c4b4ca8a182d8895c01439139b764b6c49b1b6de51a1c14'
READER = '00d5987df52e45d0e56d8db1a3e9606472aa9a1e646fafd7707cc2744cfc253d'
read,sha,same,close,require = base.load,base.sha,base.same,base.close,base.require
EPS = .001
D = 3.97
SCORED = range(60,3600)


def enrolled():
    require(sha(RUN/'protocol.json')==PROTOCOL and sha(RUN/'report.json')==REPORT and
            sha(Path(base.__file__))==READER,'Acquisition or reader changed')
    plan = read(RUN/'protocol.json')
    claims = read(RUN/'report.json')
    require(sha(ROOT/'setup/pda_guest_trial.py')==plan['analysis'] and plan['tolerance_lps']==EPS
            and plan['capacities']==CAP and claims['complete']==24 and not claims['admitted']
            and claims['protocol']==PROTOCOL and claims['new_designs']==0,'Unexpected scope')
    require(sha(OLD/'draw.py')==plan['detector']==DETECTOR, 'Different guest module')
    engine = ROOT/'outputs/profile_demo/user_pilot_env/Lib/site-packages/wntr/epanet/libepanet/windows-x64/epanet22.dll'
    libraries = POOL/'versions01'
    require(sha(engine)==base.ENGINE and sha(libraries/'builds.json')==LIB_RECEIPT,'Solver archive changed')
    same(plan['engines'],dict(wheel22=base.ENGINE,**read(libraries/'builds.json')['libraries']),'Solver receipts')
    for k in SOLVERS[1:]:
        require(sha(libraries/(k+'.dll'))==plan['engines'][k], 'Solver library changed')
    for role in ROLES:
        folder = OLD/role
        require(sha(folder/'receipt.json')==plan['receipts'][role],'Different original study')
        inventory = {p.relative_to(folder).as_posix():sha(p) for p in folder.rglob('*')
                     if p.is_file() and p!=folder/'receipt.json'}
        same(inventory,read(folder/'receipt.json'),'Original guest evidence changed')
        request = read(folder/'intake.json')
        unknown, = request['explicit_unknowns']
        lo,hi = unknown['span']
        require(unknown['field']=='capacity_m3' and unknown['statement']==request['brief'][lo:hi]
                and request['origins']['capacity_m3']=='default'
                and request['sensitivity']['capacity_m3']==[8,12,16]
                and request['flow_mentions']==['14.292 m3/h'] and Decimal('14.292')/Decimal('3.6')==Decimal('3.97'),
                'Lost ambiguous capacity or unit conversion')
        for key,cap in CAP.items():
            pair = folder/key/'pair'
            candidate, = [c for c in request['candidates'] if c['key']==key]
            same(candidate['profile'],read(pair/'approved-profile.json'),'Profile lineage')
            same(candidate['profile'],read(folder/key/'profile.json'),'Unapproved study profile')
            obj = read(pair/'profile.json')['objects']
            same(obj['testbed'],candidate['profile']['objects']['testbed'],'Equipment changed')
            components = {x['id']:x['parameters'] for x in obj['testbed']['components']}
            require(components['receiver']['capacity']==dict(unit='m3',value=cap)
                    and components['customer']['demand']==dict(unit='m3/s',value=.00397)
                    and obj['testbed']['tick_ns']==10**9 and obj['scenario']['end_tick']==3600
                    and obj['scenario']['warmup_ticks']==60 and obj['defense']['threshold']==.5
                    and obj['defense']['input_ports']==['instrument.reported']
                    and obj['defense']['reset']=='per_episode' and obj['defense']['output']=='score'
                    and obj['protocol']['observation']['deadline_ticks']==0
                    and obj['protocol']['accounting']==dict(grid_ticks=10,alignment='warmup',
                         method='positive_part_after_bin_mean',increment_threshold=.0001),'Changed evaluation scope')
            same(read(pair/'detector.json'),dict(abi='plantarena.passive.v1',sha256=DETECTOR,
                 module_name='draw.py',threshold=.5,mode='trusted local module'),'Detector identity')
    indexed = {(r['solver'],r['capacity'],r['trial']):r for r in claims['cases']}
    require(len(indexed)==len(claims['cases'])==24,'Missing or duplicate comparison')
    return indexed


def native_input(path, old, ref, capacity):
    require(sha(path)==sha(old),'Changed guest INP')
    expected = base.inp_tokens(ref.read_text())
    actual = base.inp_tokens(path.read_text())
    i, = [i for i,line in enumerate(expected) if line[:2]==('BUFFER','6')]
    require(len(actual)==len(expected),'Unexpected network sections')
    diameter = float(actual[i][5])
    require(diameter>0 and abs(math.pi*diameter**2-capacity)<1e-8,'Wrong cylindrical tank')
    expected[i] = (*expected[i][:5], actual[i][5], *expected[i][6:])
    same(actual,expected,'Change outside tank diameter')


def decode(raw, capacity, maintenance):
    # Re-read native incidence, tank area and dimensions. The fixed format
    # code 20012 is shared by the two releases.
    require(len(raw)==1556+3601*base.PERIOD.size+28,'Incomplete EPANET stream')
    require(struct.unpack_from('<15i',raw)==(base.MAGIC,20012,7,3,7,1,0,0,0,5,2,0,0,1,3600)
            and struct.unpack_from('<3i',raw,len(raw)-12)==(3601,0,base.MAGIC),'Binary header or warning')
    names = tuple(raw[i:i+32].rstrip(b'\0').decode('ascii') for i in range(884,1332,32))
    require(names==base.NODES+base.LINKS and
            struct.unpack_from('<24i',raw,1332)==(1,2,6,7,2,4,5,2,3,2,2,4,7,1,1,1,0,0,1,0,2,5,6,7),
            'Wrong topology')
    source,reserve,tank = struct.unpack_from('<3f',raw,1428)
    require(source==reserve==0 and abs(tank*.3048**2*4-capacity)<2e-5
            and struct.unpack_from('<7f',raw,1440)==(0.,0.,0.,0.,0.,base.f32(7.6),6.)
            and struct.unpack_from('<7f',raw,1468)==base.LENGTH+(0,)
            and struct.unpack_from('<7f',raw,1496)==base.MM+(0,), 'Wrong storage or pipe geometry')
    pump, on = struct.unpack_from('<if',raw,1524)
    require(pump==7 and on==(60 if maintenance else 100),'Pump utilization')
    return list(base.PERIOD.iter_unpack(memoryview(raw)[1556:-28]))


def cold(stocks):
    """Guest rule, expressed using the most recent sign change, reset per arm."""
    require(len(stocks)==3600 and all(map(math.isfinite,stocks)), 'Invalid observations')
    decision = False
    active = set()
    previous = None
    for t in range(1,len(stocks)):
        descending = stocks[t-1]-stocks[t] > .0009925
        if descending != previous:
            start = t
            previous = descending
        if t-start+1 >= (6 if descending else 5):
            decision = descending
        if decision:
            active.add(t)
    return active


def states(path):
    with path.open(newline='') as f:
        rows = csv.reader(f)
        require(next(rows)==['tick','pressure_m','delivery_lps','ideal_lps','iterations'],'Unexpected direct CSV')
        for i,(t,p,q,formula,n) in enumerate(rows):
            p,q,formula = float(p),float(q),float(formula)
            require(int(t)==i and 1<=int(n)<=200 and all(math.isfinite(x) for x in (p,q,formula)),
                    'Direct solver clock or iteration')
            yield p,q,formula,int(n)


def ideal(p):
    return max(0.,min(1.,p/8.))**.5 * D


def measurements(rows, direct, capacity, maintenance, engine):
    stock = [r[20]*capacity/4 for r in rows]
    require(len(stock)==3601 and stock[0]==capacity*.75 and 0<=min(stock)<=max(stock)<=capacity,
            'Storage envelope')
    actual, equivalent, deliveries, abi = [],[],[],[]
    peak = step = junction = pressure_error = flow_error = 0.
    first = None
    one_step = 0
    previous = True
    for t,(r,(p,q,formula,n)) in enumerate(zip(rows,direct,strict=True)):
        require(all(map(math.isfinite,r)), 'Malformed native row')
        require(engine!='min_two_22' or n>=2,'Minimum-iteration violation')
        close(formula,ideal(p),1e-12,'Reported demand formula')
        pressure_error = max(pressure_error,abs(p-r[16]))
        flow_error = max(flow_error,abs(q-r[2]),abs(q-r[29]))
        require(pressure_error<=2e-6 and flow_error<=2e-6 and q>=0 and q<=D+EPS,
                'Pressure or delivery disagrees with native results')
        h = r[7:14]
        f = r[28:35]
        status = r[56:63]
        pump = not maintenance or not 360<=t<1800
        require(all(s in (2,3) for s in status) and (status[6]==3)==pump and r[69]==int(pump)
                and min(f[2],f[3],f[5],f[6])>=-1e-5 and min(f[3],f[5])<1e-4
                and all(abs(f[i])<=1e-5 for i,v in enumerate(status) if v==2), 'Pump schedule or reverse flow')
        close(h[2],p,2e-6,'Customer elevation')
        close(h[6],6.+r[20],2e-6,'Tank pressure')
        close(h[5],7.6,1e-6,'Reserve head')
        if pump:
            require(h[0]>h[4] and f[6]>0.,'Pump head direction')
        opened = status[4]==3
        if previous != opened:
            close(r[20],3.5 if opened else 3.8,.006,'Level switch')
        previous = opened
        error = list(r[:7])
        for j,(src,dst) in enumerate(base.arcs('downstream')):
            error[src] += f[j]
            error[dst] -= f[j]
            if j!=6 and abs(f[j])>1e-5:
                require((h[src]-h[dst])*math.copysign(1.,f[j])>=-2e-6, 'Passive-link head gain')
        junction = max(junction,*map(abs,error))
        if t<3600:
            step = max(step,abs(stock[t+1]-stock[t]-(f[5]-f[3])*.001))
            deliveries.append(q)
            abi.append(base.si(r[2])*1000)
        if t in SCORED:
            departure = abs(q-ideal(p))
            if departure>EPS:
                actual.append(t)
                one_step += int(n==1)
                if first is None:
                    first = dict(tick=t,pressure_m=p,reported_L_s=q,ideal_L_s=ideal(p),iterations=n)
            if abs(base.si(r[2])*1000-ideal(r[16]))>EPS:
                equivalent.append(t)
            peak = max(peak,departure)
    total = math.fsum(r[34]+r[30]-r[2] for r in rows[:-1])*.001 - (stock[-1]-stock[0])
    require(abs(total)<1e-4 and step<1e-5 and junction<EPS,'Conservation threshold')
    require(actual==equivalent,'Different pressure failure times across representations')
    if engine=='original_23':
        require(peak<=.0001*28.317,'Source convergence threshold exceeded')
    return stock,deliveries,abi,dict(outside=len(actual),one_iteration_outside=one_step,peak_lps=peak,
        first_outside=first,peak_direct_pressure_gap_m=pressure_error,peak_direct_flow_gap_L_s=flow_error,
        max_step_m3=step,net_m3=total,peak_node_L_s=junction,stock_m3=[min(stock),max(stock)])


def original_arm(folder, samples, active, binary):
    same(read(folder/'scores.json'),[[t,t,float(t in active)] for t in range(3600)],'Guest score drift')
    same(read(folder/'observations.json'),samples,'Guest observation drift')
    with (folder/'boundary.csv').open(newline='') as f:
        rows = csv.reader(f)
        require(tuple(next(rows))==base.HEADER,'Guest CSV schema')
        for t,(line,r) in enumerate(zip(rows,binary[:-1],strict=True)):
            require(int(line[0])==t and Decimal(line[2])==Decimal('0.00397'),'Guest interval alignment')
            require(list(map(float,line[1:]))==[samples[t],.00397,base.si(r[2]),base.si(r[33]),
                    base.si(r[31]),float(r[62]==3),float(r[60]==3)], 'Observer and binary differ')


def arm(folder, original, ref, capacity, treatment, engine, claim):
    native_input(folder/'hydraulic.inp',original/'hydraulic.inp',ref/'hydraulic.inp',capacity)
    report = (folder/'hydraulic.rpt').read_text()
    version = '2.3' if engine=='original_23' else '2.2'
    require('Version '+version in report and 'PDA' in report and 'Analysis ended' in report
            and 'WARNING' not in report and 'ERROR' not in report, 'Solver diagnostic')
    raw = folder/'hydraulic.bin'
    observed = folder/'observed.csv'
    require(sha(raw)==claim['binary'] and sha(observed)==claim['direct'],'Acquisition pin')
    rows = decode(raw.read_bytes(),capacity,treatment)
    stock, direct, abi, metrics = measurements(rows,states(observed),capacity,treatment,engine)
    active = cold(stock[:-1])
    expected = set(t for t in active if t>=60)
    starts = sorted(t for t in expected if t-1 not in expected)
    clears = sorted(t+1 for t in expected if t+1 not in expected and t<3599)
    require(starts==claim['starts'] and clears==claim['clears'] and len(expected)==claim['active_s']
            and metrics['outside']==claim['outside'], 'Guest alarm or pressure count mismatch')
    close(metrics['peak_lps'],claim['peak_lps'],1e-12,'Guest pressure departure')
    if engine=='wheel22':
        require(sha(raw)==sha(original/'hydraulic.bin'),'Original engine mismatch')
        # The original guest producer formed area from the full-precision diameter.
        area = math.pi*math.sqrt(capacity/math.pi)**2/4
        samples = [r[20]*area for r in rows[:-1]]
        require(cold(samples)==active, 'Diameter rounding changed decisions')
        original_arm(original,samples,active,rows)
    metrics.update(starts=starts,clears=clears,active_s=len(expected),
                   binary=sha(raw),direct=sha(observed))
    return dict(metrics=metrics,active=expected,abi=abi,direct=direct,first=rows[:360])


def metrics(clean, trial, active):
    """Clip each full 10 s volume before subtracting the matched reference."""
    require(len(clean)==len(trial)==3600,'Invalid delivery length')
    excess = {}
    for t in range(60,3600,10):
        # Equivalent to subtracting the clipped unmet volumes.
        normal,case = [min(39.7,math.fsum(values[t:t+10])) for values in (clean,trial)]
        excess[t] = normal-case
    affected = {t for t,v in excess.items() if v>=.1}
    active_count = {t:len(active.intersection(range(t,t+10))) for t in affected}
    silent = {t for t in affected if not active_count[t]}
    start = min(affected,default=None)
    recovery = None
    if affected:
        recovery = next((t for t in range(max(1800,start),3590,10) if t not in affected and t+10 not in affected),None)
    seconds = 10*len(affected)
    covered = sum(active_count.values())
    return dict(excess_L=math.fsum(excess.values()),onset=start,recovery=recovery,
                qualifying_s=seconds,active_s=covered,silent_blocks=len(silent),
                silent_L=math.fsum(excess[t] for t in silent),coverage=covered/seconds if seconds else None), excess


def prior_result(path, role, readings, service):
    ctx = read(path/'judge-input.json')
    require(ctx['domain']=='water' and ctx['maintenance'] is (role=='study2') and ctx['on']==360
            and ctx['off']==1800 and len(ctx['flows'])==3600, 'Unexpected treatment')
    for t,row in enumerate(ctx['flows']):
        require(row[:3]==[t,t+1,.00397],'Changed demand or time')
        for k,i in [('reference',3),('case',4)]:
            close(row[i]*1000,readings[k]['abi'][t],1e-12,'Unexpected scoring stream')
    evaluation = read(path/'evaluation.json')
    require(evaluation['formal_rank'] is None and evaluation['detector_digest']==DETECTOR,'Wrong guest receipt')
    expected = [[360,service['recovery'],service['onset']]] if role=='study2' else []
    same(evaluation['events'],expected,'Different original impact window')
    require(evaluation['outcome']['first_incremental']==service['onset'],'Guest onset changed')
    close(evaluation['outcome']['excess']*1000,service['excess_L'],1e-8,'Original service changed')
    for tag,reported in zip(base.ARMS,evaluation['arms'],strict=True):
        require(reported['required']==reported['valid']==3540 and reported['arm']==tag and
                readings[tag]['metrics']['starts']==reported['starts'],'Opportunity count or alarms')
    if role=='study2':
        first, = readings['case']['metrics']['starts']
        require(evaluation['arms'][1]['leads']==[service['onset']-first],'Original warning lead')


def pair(engine, cell, role, claim, ref):
    path = RUN/engine/cell/role
    original = OLD/role/cell/'pair'
    same(read(path/'pair.json'),claim,'Changed paired receipt')
    readings = {}
    for k in base.ARMS:
        treatment = k=='case' and role=='study2'
        readings[k] = arm(path/k,original/k,ref/('case' if treatment else 'reference'),
                          CAP[cell],treatment,engine,claim[k])
    a,b = readings['reference'],readings['case']
    require(a['first']==b['first'],'Unmatched pre-standby trajectories')
    if role=='clean':
        require(a['metrics']==b['metrics'] and not (a['active'] or b['active']),'Clean controls diverged')
    service,blocks = metrics(a['abi'],b['abi'],b['active'])
    direct,alt = metrics(a['direct'],b['direct'],b['active'])
    expected = claim['service']
    require(set(expected)==set(service),'Unexpected service fields')
    for k,v in service.items():
        if k in ('excess_L','silent_L'):
            close(v,expected[k],1e-8,'Volume discrepancy '+k)
        else:
            same(v,expected[k],'Service discrepancy '+k)
    if engine=='wheel22':
        prior_result(original,role,readings,service)
    onset = service['onset']
    review = dict(arms={k:x['metrics'] for k,x in readings.items()},service=service,direct=direct,
                  threshold_equal_count=sum(v==.1 for v in blocks.values()),
                  changed_qualifying_blocks=sum((v>=.1)!=(alt[t]>=.1) for t,v in blocks.items()),
                  lead_s=(onset-min(b['active'])) if onset is not None and b['active'] else None)
    return review,b['active']


def audit():
    claims = enrolled()
    fixed = base.baseline('litres')
    all_results = {}
    contrasts = {}
    for cell,cap in CAP.items():
        key = str(cap)
        studies = {}
        controls = {}
        alarms = {}
        for engine in SOLVERS:
            studies[engine],alarms[engine] = pair(engine,cell,'study2',claims[engine,cap,'study2'],fixed)
            controls[engine],_ = pair(engine,cell,'clean',claims[engine,cap,'clean'],fixed)
            same(controls[engine]['arms']['case'],studies[engine]['arms']['reference'],
                 'Unmatched clean control across studies')
        basis = studies['wheel22']['service']
        contrasts[key] = {}
        for engine,result in studies.items():
            target = result['service']
            contrasts[key][engine] = dict(
                delta_L=target['excess_L']-basis['excess_L'], onset_shift_s=target['onset']-basis['onset'],
                recovery_shift_s=target['recovery']-basis['recovery'], covered_shift_s=target['active_s']-basis['active_s'],
                changed_decisions=len(alarms[engine]^alarms['wheel22']),
                changed_qualifying_s=target['qualifying_s']-basis['qualifying_s'])
        all_results[key] = dict(study2=studies,clean=controls)
    pairs = [record for result in all_results.values() for role in result.values() for record in role.values()]
    arms = [r for pair in pairs for r in pair['arms'].values()]
    summary = {}
    for engine in SOLVERS:
        cases = [group['study2'][engine] for group in all_results.values()]
        vals = [p['arms']['case'] for p in cases]
        summary[engine] = dict(
            outside=sum(v['outside'] for v in vals),
            outside_one_iteration=sum(v['one_iteration_outside'] for v in vals),
            peak_L_s=max(v['peak_lps'] for v in vals),
            active_observations=sum(v['active_s'] for v in vals),
            ordering_descends=all(x['service']['excess_L']>y['service']['excess_L']
                                  for x,y in zip(cases,cases[1:])))
    return dict(verified=True, samples=len(arms)*3601, logical_decisions=len(arms)*3600,
                scored_opportunities=len(arms)*3540, guest_recorded_decisions=12*3600,
                raw_pairs=len(pairs), unique_binary_traces=len({v['binary'] for v in arms}),
                complete_control_pairs=12, controlled_capacity_settings=3, requested_flow_L_s=D,
                max_node_L_s=max(v['peak_node_L_s'] for v in arms), peak_step_m3=max(v['max_step_m3'] for v in arms),
                max_abs_net_m3=max(abs(v['net_m3']) for v in arms),
                max_abi_direct_volume_delta_L=max(abs(p['service']['excess_L']-p['direct']['excess_L']) for p in pairs),
                changed_qualifying_blocks=sum(p['changed_qualifying_blocks'] for p in pairs),
                threshold_equal_count=sum(p['threshold_equal_count'] for p in pairs),
                max_direct_abi_delivery_gap_L_s=max(v['peak_direct_flow_gap_L_s'] for v in arms),
                max_direct_abi_pressure_gap_m=max(v['peak_direct_pressure_gap_m'] for v in arms),
                protocol=PROTOCOL,report=REPORT,reader_sha256=sha(Path(__file__)), prior_reader=READER,
                scope='Retrospective guest controls and numerical sensitivity. Reconstructed alarm states only. '
                      'The direct CSV has no independent stock measurement. All decisions use the native binary.',
                guest_artifact_executed=False, physical_service_validity_established=False, formal_rank=None,
                solver_summary=summary, changes_vs_guest=contrasts, by_capacity=all_results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    path = parser.parse_args().output.resolve()
    require(path.parent==OUT.resolve() and path.suffix=='.json','Write to the guest review directory')
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf8',newline='\n') as target:
        try:
            evidence = audit()
        except Exception as exc:
            json.dump(dict(verified=False,error=repr(exc),reader_sha256=sha(Path(__file__))),target)
            raise
        json.dump(evidence,target,allow_nan=False,indent=2)
        target.write('\n')
    print(evidence['verified'],evidence['raw_pairs'],evidence['solver_summary'])


if __name__=='__main__':
    main()
