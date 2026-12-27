"""Independent standard-library readback of the four frozen recovery-bench recordings.

Do not launch a process, use the controller, integrate sampled rates as if they
were exact, or extend a partial observation into a qualification claim.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import traceback

ROOT = Path(__file__).resolve().parents[1]
POOL = ROOT/'outputs/plantarena_recovery_20261222'
GATE = '12f4540682dcd154d997172266e1eb830e9ccfbd09c716ba99f31520e94509ea'
ORIGINAL = '34516cde6aabf915c2005bbdb06ca0f5d4eea28ec20df2f80700472ea78545dc'
V2 = '0cdd185197ee3559b6d1caa1b0ded378dd3fe51e30aa2bd6241863ca5a5dbd02'
CONTROL = '559e5c3d746f366e12ac74a946959fd7bfda3f97f085253fe6dd453ebc264bc5'
V2_HEADER = '46cce9764f180dd999d3e7a2de0b5f6878de8d625e0afb04d83a324da143c3a0'
HEADER = 'c681802951dbb671aac31578c9de1e505d7f6211dd05751ca0367afa5147448c'
ARMS = ('normal','refined','full','unheated')
FROZEN_FAILURES = {
    'bench01/compile.log':'2e36ce5864615e96164e6abf4bedb1e7c64f33f1482dfb95f5d4d3aca7102abb',
    'bench01/inputs.json':'3865a81354ca993b2b88581637955839982d97c0f20ec6a5a0d5162c7a60a451',
    'bench01/compile-exit.json':'95f34afc47406e836e302df89ae95769d3b010df1e4de7fdab67079541e12c1f',
    'bench02/build.json':'e1b9c534bbcc2a1ac52d24fe926c1b504aee589b74abf3c7352b435dc55aecae',
    'bench02/normal/trace.csv':'f238e3d67706d00c04999c289c3d618a99a8bbe568ca0fbbe205285098ec6230',
    'bench02/normal/simulation-exit.json':'71a14b7048bbeaaec7b72ad5e45c5122802c54337ae18139d95a7818760f1085',
    'bench02/normal/simulation.log':'1118f92d2da7873037942847aabc4bacb5612055e0f43855704bc166c2773792',
}
INTERRUPTION = '28429318bb08ff9d71adcab563114a2c6d98b3dbf87d1316381f28dffd309336'
GRID_EPS = 1e-7  # csv seconds vs nominal 200 ms scan, never used as a physical gate
PI_EPS = 2e-8    # difference between an interpolated public measurement and its sample
SCOPE = dict(whole_plant_qualified=False,admitted=False,formal_rank=None)


def require(test, why):
    if not test:
        raise ValueError(why)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def unique(pairs):
    obj = dict(pairs)
    require(len(pairs)==len(obj), 'Duplicate JSON field')
    return obj


def read(path):
    require(path.is_file() and not path.is_symlink(), 'Missing or indirect '+str(path))
    return json.loads(path.read_bytes(),object_pairs_hook=unique)


def prior_failures():
    for name,pin in FROZEN_FAILURES.items():
        require(sha(POOL/name)==pin, 'Historical record changed '+name)
    require('No viable alternative' in (POOL/'bench01/compile.log').read_text() and
            read(POOL/'bench02/normal/simulation-exit.json')['status']==255 and
            'recover_JacA.bin' in (POOL/'bench02/normal/simulation.log').read_text(), 'Missing failure evidence')
    path=ROOT/'docs/evidence/plantarena-recovery-20261222/bench03/normal/interrupted.json'
    require(sha(path)==INTERRUPTION,'Timeout evidence changed')
    record=read(path)
    native=POOL/record['attempt']
    require(not (native/'receipt.json').exists() and record['credit'] is False
            and all(sha(native/k)==h for k,h in record['original_logs'].items()),'Changed interrupted prefix')
    original=(native/'trace.csv').read_bytes()
    last,partial=original.rsplit(b'\n',2)[-2:]
    require(original.count(b'\n')-1==record['complete_data_rows'] and
            hashlib.sha256(partial).hexdigest()==record['partial_line_sha256'] and
            float(last.split(b',')[0])==record['last_complete_s'],'Changed final incomplete row')
    history = dict(bench01='Model parsing failed before a usable build',
                bench02='Missing sparse Jacobian pattern at runtime, exit 255, header only',
                bench03=dict(status=record['kind'],timeout_s=record['timeout_s'],credit=False,
                             interrupted_sha256=INTERRUPTION,raw_sha256=record['original_trace'],
                             last_complete_s=record['last_complete_s'],complete_rows=record['complete_data_rows'],
                             partial_bytes=len(partial),partial_sha256=record['partial_line_sha256']),
                sha256=FROZEN_FAILURES)
    return history


def bind(folder, expected):
    require(sha(folder/'build.json')==expected, 'Build pin mismatch')
    info = read(folder/'build.json')
    for field,file in [('binary','recover'),('init','recover_init.xml'),('jacobian','recover_JacA.bin'),
                       ('inputs','inputs.json'),('compile_log','compile.log')]:
        require(sha(folder/file)==info[field], 'Changed compiled artifact '+file)
    conf = read(folder/'inputs.json')
    if expected==V2:
        require(conf['sources']['recovery_control_v2.json']==CONTROL, 'Control revision')
    require(conf['spec']==sha(folder/'recovery_gate_v1.json')==GATE and
            conf['compiler']=='OpenModelica 1.27.1' and conf['script']==sha(folder/'build.mos'),
            'Acquisition or admission policy')
    for file,pin in conf['sources'].items():
        if file != 'Complex.mo':
            require(Path(file).name==file and sha(folder/file)==pin, 'Changed local input '+file)
    require(read(folder/'compile-exit.json')['status']==0 and info['equations']>0, 'Compile status')
    return info


def receipt(folder, job, build, jacobian, complete):
    control = dict(control=CONTROL) if build==V2 else {}
    require(read(folder/'plan.json')==dict(job,build=build,admitted=False,formal_rank=None,**control)
            and sha(folder/'recover_JacA.bin')==jacobian,'Arm preconditions')
    if not complete:
        return None
    pin = sha(folder/'receipt.json')
    hashes = read(folder/'receipt.json')
    names = {p.name for p in folder.iterdir() if p.name!='receipt.json'}
    require(names == set(hashes) and {'plan.json','trace.csv','simulation.log','simulation-exit.json',
            'recover_JacA.bin'} <= names and all(not (folder/n).is_symlink() and
            sha(folder/n)==hashes[n] for n in names), 'Run inventory or digest mismatch')
    cmd = ['../recover','-f=../recover_init.xml','-s=dassl','-noEventEmit','-r=trace.csv',
           '-maxStepSize='+str(job['max_step_s'])]
    if build==ORIGINAL:
        cmd.append('-lv=LOG_STATS')
    if job['overrides']:
        cmd.append('-override='+','.join(f'{name}={v}' for name,v in job['overrides'].items()))
    exit_record = read(folder/'simulation-exit.json')
    require(exit_record['command']==cmd and exit_record['status']==0 and
            'simulation finished successfully' in (folder/'simulation.log').read_text().lower(),
            'Missing successful native run')
    return pin


def records(path, through, evidence, *, v2=False):
    """Read every full raw line at the cut, including pre/post-event rows."""
    end = round(5*(7200 if through is None else through))
    require(0<=end<=36000 and (through is None or abs(end/5-through)<1e-10), 'Use a 200 ms cut')
    h = hashlib.sha256()
    with path.open('rb') as f:
        raw = f.readline()
        require(hashlib.sha256(raw.strip()).hexdigest()==(V2_HEADER if v2 else HEADER), 'Column contract')
        h.update(raw)
        fields = [field.removeprefix('rec.') for field in next(csv.reader([raw.decode('ascii')]))]
        require(len(fields)==len(set(fields))==(130 if v2 else 126), 'Ambiguous header')
        previous = -1
        next_seen = False
        groups = Counter()
        first = last = None
        for raw in f:
            if through is not None and raw.split(b',',1)[0].strip() and b',' in raw:
                if float(raw.split(b',',1)[0])>through+GRID_EPS:
                    next_seen=True
                    break
            require(raw.endswith(b'\n'), 'Truncated row')
            h.update(raw)
            row = dict(zip(fields, map(float,raw.rstrip().split(b',')),strict=True))
            t = row['time']
            require(all(map(math.isfinite,row.values())), 'Invalid numeric trace')
            tick = round(5*t)
            require(0<=tick<=end and abs(t-tick/5)<GRID_EPS and
                    tick in (previous, previous+1) and (last is None or t>=last-GRID_EPS),
                    f'Missing or out-of-order grid at {t}')
            if tick==previous and first is None:
                first = tick
            groups[tick]+=1
            previous,last=tick,t
            yield tick,row
        require(previous==end and (through is None or next_seen or
                (folder_complete(path) and end==36000)), 'Requested cut has no complete right edge')
    evidence.update(sha256=h.hexdigest(),raw_rows=sum(groups.values()),unique_grid=len(groups),
                    extra_rows=sum(groups.values())-len(groups),sample_multiplicities=dict(Counter(groups.values())),
                    first_repeated_s=None if first is None else first/5,through_s=previous/5)


def folder_complete(path):
    return (path.parent/'receipt.json').is_file()


def conserved(z):
    raw_energy = z['rawKg']*z['hOpening']
    return dict(
        mass_kg=math.fsum([z[k] for k in ('rawKg','evapTotal','condTotal','bKg','condensateKg',
                                         'stockKg','drawKg','rejectKg')]+[.010,.010]),
        energy_J=math.fsum([raw_energy,z['evapJ'],z['condJ'],z['bJ'],z['lineJ'],
                             z['condensateJ'],z['rejectJ'],z['stockJ'],z['drawJ'],z['hotE'],z['coldE'],
                             -z['shaftJ'],-z['ambientJ'],-z['sourceJ'],-z['utilityWork'],-z['mechanicalJ']]),
        marker_kg=math.fsum(z[k] for k in ('rawMarker','evMarker','bMarker','lineMarker',
                                         'rejectT','stockMarker','drawMarker')),
        hot_water_kg=z['hotKg'],cold_water_kg=z['coldKg'])


def residuals(z, initial):
    residual = {k:v-initial[k] for k,v in conserved(z).items()}
    transfer=math.fsum([z['hotJ'],z['coldJ'],z['bColdJ']])
    utility=math.fsum([z['hotE'],z['coldE'],transfer,-z['ambientJ'],-z['sourceJ'],
                       -z['utilityWork'],-z['mechanicalJ'],-16488200.])
    residual.update(
        utility_water_kg=residual['hot_water_kg']+residual['cold_water_kg'],
        raw_marker_kg=z['rawMarker']-1e-6*z['rawKg'],
        stock_mass_kg=z['stockKg']+z['drawKg']-100-z['acceptedKg'],
        stock_marker_kg=z['stockMarker']+z['drawMarker']-2e-4-z['acceptedT'],
        stock_energy_J=z['stockJ']+z['drawJ']-100*z['hOpening']-z['acceptedJ'],
        utility_energy_J=utility,
        recovery_energy_J=math.fsum([z['evapJ'],z['condJ'],z['bJ'],z['lineJ'],z['condensateJ'],
                         z['rejectJ'],z['acceptedJ'],z['rawKg']*z['hOpening'],-z['shaftJ'],-transfer,
                         -(initial['energy_J']-16488200.-100*z['hOpening'])]),
        recovery_marker_kg=math.fsum([z['rawMarker'],z['evMarker'],z['bMarker'],z['lineMarker'],
                                      z['rejectT'],z['acceptedT'],-8e-6]),
        hot_transfer_J=z['hotMeter']-z['hotJ'],cold_transfer_J=z['coldMeter']-z['coldJ'],
        b_transfer_J=z['bMeter']-z['bColdJ'],
        product_path_mass_kg=z['pumped[1]']+z['pumped[2]']+.025-z['bKg']-z['acceptedKg']-z['rejectKg'],
        condenser_mass_kg=z['condTotal']+z['condensateKg']-.9870626590572882-z['vaporKg'],
        evaporator_mass_kg=z['evapTotal']+z['vaporKg']+z['pumped[1]']+z['pumped[2]']-
                           .9836679803220729-(8-z['rawKg']))
    for i in (1,2):
        def q(k):
            return z[f'{k}[{i}]']
        inside = q('lineOrigin')+q('bOrigin')+q('rejectOrigin')
        delivered = q('stockOrigin')+q('drawOrigin')
        residual[f'origin_{i}_upstream_kg'] = inside+q('acceptedOrigin')-q('pumped')
        residual[f'origin_{i}_stock_kg'] = delivered-q('acceptedOrigin')
        residual[f'origin_{i}_whole_kg'] = inside+delivered-q('pumped')
    return residual


def bound(name,g):
    if 'origin_' in name:
        return g['origins_kg']
    if 'marker' in name:
        return g['marker_kg']
    if 'water_kg' in name:
        return g['utility_water_kg']
    if name.endswith('_J'):
        return g['energy_J']
    return g['absolute_mass_kg']


def transitions(row, clock, state, lot, since, trip):
    """Use only the observed sensor values and the sampled public state."""
    trip = trip or row['mP']>=40000 or row['mEv']<=.2 or row['mCond']<.3 or row['mB']>3.8
    age = clock-since
    ready = {0:clock>=200, 1:row['mEv']>=3., 2:row['analyzer']>=(2.085 if lot==1 else 2.015),
             3:age>=5, 4:row['mEv']<=.35,
             5:age>=8 and row['mBT']<=306.15 and 1.96<=row['bAnalyzer']<=2.08 and row['levelSignal']<99.80,
             6:row['mB']<=.055,7:age>=6}
    if trip:
        return 9,lot,True
    if ready.get(state,False):
        return (1,2,False) if state==7 and lot==1 else (state+1,lot,False)
    return state,lot,False

def clipped(value):
    return min(1.,max(0.,value))


def control(z, clock, prev, index=None):
    since = prev['since']
    if index is not None:
        # V2 uses integer scan indices for both first activation and dwell.
        clock = index/5
        if prev['state'] in (3,5,7):
            clock = (index-prev['entered'])/5
            since = 0.
    state,lot,trip = transitions(z,clock,prev['state'],prev['lot'],since,prev['trip'])
    if index is not None:
        clock = index/5
    valid = (state==6 and not trip and z['levelSignal']<99.80 and 1.96<=z['pipeAnalyzer']<=2.08
             and z['mOutletT']<=308.15 and 1.96<=z['bAnalyzer']<=2.08 and z['mBT']<=308.15)
    err = z['mP']-20000
    pi = clipped(prev['integral'] + .2e-6*err) if state==2 else 0.
    out = dict(state=state,lot=lot,trip=trip,since=clock if state!=prev['state'] else prev['since'],
                divert=not valid,integral=pi,steamDemand=clipped(pi+.0002*err) if state==2 else 0.)


    if index is not None:
        out.update(scanNumber=index,entered=index if state!=prev['state'] else prev['entered'],
                   measuredCond=z['mCond'],extracting=z['mCond']>1.02 if prev['extracting'] else z['mCond']>=1.16)
    return out


def image_matches(z, predicted):
    return all(abs(z[k]-v) <= (GRID_EPS if k=='since' else PI_EPS if k in ('integral','steamDemand','measuredCond') else 0.)
               for k,v in predicted.items())


def opening(z):
    for k,v,eps in [('stockKg',100.,1e-8),('stockMarker',2e-4,1e-13),('rawKg',8.,1e-8),
                    ('rawMarker',8e-6,1e-13),('evapTotal',.9836679803220729,1e-8),
                    ('condTotal',.9870626590572882,1e-8),('evapP',20000,1e-6),('condP',15000,1e-6),
                    ('evapVol',.001,1e-10),('condVol',.001,1e-10),
                    ('hOpening',104928.0675118963,1e-5),('lineJ',2098.4,1e-5),('bKg',.025,1e-9),
                    ('bJ',.025*z['hOpening'],1e-5),('hotKg',41.5,1e-8),('coldKg',32.5,1e-8),
                    ('stockJ',100*z['hOpening'],1e-4),('hotE',13089975.,1e-4),('coldE',3398225.,1e-4),
                    ('evapJ',308485.5181872741,1e-4),('condJ',278963.1803629891,1e-4)]:
        require(abs(z[k]-v)<=eps, 'Wrong initial '+k)
    zero = ['evMarker','bMarker','lineMarker','drawMarker','acceptedT','rejectT','condensateKg','condensateJ',
            'vaporKg','evaporatedJ','drawJ','drawKg','acceptedKg','acceptedJ','rejectKg','rejectJ',
            'hotJ','coldJ','bColdJ','sourceJ','ambientJ','utilityWork','mechanicalJ','shaftJ']
    zero += [k for k in z if 'Origin[' in k or 'pumped[' in k]
    require(all(z[k]==0. for k in zero), 'Preloaded recovery or shifted cumulative ledger')
    return conserved(z)


def check_row(z, arm, g, previous):
    """Independent algebraic checks for the printed physical channel identities."""
    require(all(z[k] in (0.,1.) for k in ('headroom','trip','divert','safeSource'))
            and z['state'] in range(10) and z['lot'] in (1,2), 'State code')
    for short, native in [('evapP','evap.p'),('condP','cond.p'),('evapVol','evap.V_l'),('condVol','cond.V_l'),
                          ('stockMassSignal','levelSignal'),('outH','returnLine.h'),
                          ('outOrigin[1]','returnLine.origin[1]'),('outOrigin[2]','returnLine.origin[2]')]:
        require(z[short]==z[native], 'Changed alias '+short)
    lo,hi = g['pressure_Pa']
    for label,size in [('evap',.005),('cond',.01)]:
        volume,pressure = z[label+'Vol'],z[label+'P']
        require(lo<pressure<hi and g['volume_margin_m3']<volume<size-g['volume_margin_m3']
                and 0<z[label+'Kg']<z[label+'Total'], 'Vacuum vessel domain')
    require(1<z['stockKg']<=100+1e-5 and .1<z['rawKg']<=8+1e-8 and .005<z['bKg']<4 and
            -1e-8<=z['condensateKg']<5 and -1e-8<=z['rejectKg']<4, 'Physical capacity')
    for ppm,marker,mass in [('evPPM','evMarker','evapKg'),('bPPM','bMarker','bKg')]:
        require(abs(z[ppm]*1e-6*z[mass]-z[marker])<=g['marker_kg'], 'Marker fraction '+ppm)
    require(abs(z['bH']*z['bKg']-z['bJ'])<1e-5 and z['headroom']==(z['levelSignal']<99.80)
            and z['safeSource']==(z['rawKg']>.2) and abs(z['stockPressure']-(1e5+9.81*z['stockKg']/.15))<1e-6,
            'Material or measured capacity signal')
    require(abs(z['hOpening']-104928.0675118963)<=1e-5 and z['noFlowBand']==1e-6 and
            abs(z['admittedPressure']-max(100000,z['stockPressure']))<=1e-6, 'Feed or pump reference')
    require(min(z[k] for k in ('feed','product','purge','transfer','accepted','rejected'))>=0 and
            abs(z['accepted']+z['rejected']-z['transfer'])<1e-12 and not (z['feed'] and z['product']),
            'Incompatible liquid routing')
    expect = z['transfer'] if not z['divert'] and z['headroom'] and not z['trip'] else 0.
    require(abs(expect-z['accepted'])<1e-12,'Incorrect acceptance')
    state = int(z['state'])
    valves = (int(state==2 and not z['trip'] and arm!='unheated'),
              int(2<=state<=5 or z['trip']),int(state in (4,5)))
    require([z[f'valve[{i}]'] for i in (1,2,3)]==list(valves)
            and z['wet[1]']==z['wet[2]']==1 and abs(z['wet[3]']-min(1.,z['bKg']/.5))<1e-10,
            'Incorrect thermal command or wetted fraction')
    if previous:
        for key in ('acceptedKg','rejectKg','condensateKg','drawKg','pumped[1]','pumped[2]','vaporKg',
                    'acceptedOrigin[1]','acceptedOrigin[2]','drawOrigin[1]','drawOrigin[2]','shaftJ'):
            require(z[key]>=previous[key]-1e-8,'Nonmonotonic '+key)
        require(z['rawKg']<=previous['rawKg']+1e-8,'Refill or reset')
        require(min(z['rawMarker'],z['lineMarker'],z['bMarker'],z['evMarker'],z['stockMarker'],
                    z['acceptedT'],z['rejectT'],z['drawMarker']) >= -g['marker_kg'], 'Negative chemical marker')
    for field,mass in [('lineOrigin',.02),('bOrigin',z['bKg']),('outOrigin',1.),
                       ('stockOrigin',z['stockKg']),('drawOrigin',z['drawKg']),
                       ('acceptedOrigin',z['acceptedKg']),('rejectOrigin',z['rejectKg'])]:
        a,b = z[field+'[1]'],z[field+'[2]']
        require(min(a,b)>=-g['origins_kg'] and a+b<=mass+g['origins_kg'], 'Origin range '+field)
    if z['lot']==1:
        require(abs(z['pumped[2]'])<=g['zero_flow_ceiling_kg'], 'Second lot issued early')
    if z['accepted']>0:
        require(g['recovered_ppm'][0]<=z['outPPM']<=g['recovered_ppm'][1] and
                z['outT']<=g['maximum_return_K'] and state==6, 'Actual return outside gate')
    if arm=='full':
        require(not z['headroom'] and not z['accepted'],'Delivery despite a full receiver')
    if arm=='unheated':
        require(not z['valve[1]'] and not z['accepted'],'Unheated control did not inhibit acceptance')
    # DASSL can print the pre-event value at the exact draw edge. The
    # cumulative amount, including all three withdrawals, is authoritative.
    t = z['time']
    intervals = [] if arm=='full' else [60,3400,6650]
    expected = .06*sum(min(100,max(0.,t-x)) for x in intervals)
    require(abs(z['drawKg']-expected)<=g['absolute_mass_kg'], 'Scheduled withdrawal')
    at_edge = any(abs(t-x)<GRID_EPS or abs(t-x-100)<GRID_EPS for x in intervals)
    if not at_edge:
        require(z['draw']==(.06 if any(x<t<x+100 for x in intervals) else 0.), 'Draw timing')


def lot_state():
    return dict(start=None,feed_kg=0.,accepted_kg=0.,accepted_marker_kg=0.,first_return_s=None,
                last_return_s=None,min_ppm=None,max_ppm=None,max_return_K=None,measured_flow_rows=0)


def update_lot(entry, z, prior, clock):
    entry['feed_kg']+=prior['rawKg']-z['rawKg']
    entry['accepted_kg']+=z['acceptedKg']-prior['acceptedKg']
    entry['accepted_marker_kg']+=z['acceptedT']-prior['acceptedT']
    if z['accepted']>0:
        if entry['first_return_s'] is None:
            entry['first_return_s']=clock
        entry['last_return_s']=clock
        entry['measured_flow_rows']+=1
        for name,field,combine in [('min_ppm','outPPM',min),('max_ppm','outPPM',max),
                                   ('max_return_K','outT',max)]:
            entry[name]=z[field] if entry[name] is None else combine(entry[name],z[field])


def check_limits(result, g, full):
    z=result['end']
    checks={'no_trip':not z['trip'], 'balances':all(v<=bound(k,g) for k,v in result['maxima'].items())}
    if not full:
        return checks
    role = result['arm']
    if role in ('normal','refined'):
        sequence = [(k,s) for k in (1,2) for s in range(1,8)]+[(2,8)]
        checks.update(
            two_cycles=[(e['lot'],e['state']) for e in result['transitions']]==sequence,
            each_feed=all(x['feed_kg']>=g['min_feed_kg_each'] for x in result['lots']),
            each_return=all(x['accepted_kg']>=g['min_return_kg_per_lot'] for x in result['lots']),
            each_origin_drawn=min(result['drawn_origins_kg'])>=g['both_origins_drawn_kg_min'],
            condensate=z['condensateKg']>=g['min_condensate_kg'],
            accepted_quality=all(x['measured_flow_rows'] and
                g['recovered_ppm'][0]<=x['mean_return_ppm']<=g['recovered_ppm'][1] for x in result['lots']))
    else:
        checks['no_delivery']=abs(z['acceptedKg'])<=g['zero_flow_ceiling_kg']
        if role=='full':
            checks['blocked_stock']=abs(z['drawKg'])<=g['zero_flow_ceiling_kg'] and not z['headroom']
    return checks

def arm_trace(source, name, g, full, v2, report):
    """Physical checks use every row. Replay a single scan per nominal grid point."""
    prior = None
    initial = None
    tick = -1
    clock = 0.
    pre = dict(state=0,lot=1,trip=False,divert=True,since=0.,integral=0.,steamDemand=0.)
    if v2:
        pre.update(scanNumber=-1,entered=0,extracting=False,measuredCond=1.)
    peak, peak_at = {}, {}
    lots = [lot_state(),lot_state()]
    recorded = []
    images = Counter()
    exposure = Counter()
    seen = set()
    raw_extraction = False
    ranges = {}
    changes = []
    previous_seq = -1
    report.update(arm=name,transitions=recorded,lots=lots,maxima=peak,peak_at_s=peak_at,
                  control_images=images,extraction_edges=changes,control_revision=2 if v2 else 1)
    for i,z in source:
        if initial is None:
            initial = opening(z)
            report['opening']=initial
        t = z['time']
        if i!=tick:
            if i:
                pre = post
                clock += .2
            tick = i
            post = control(z, clock, pre, i if v2 else None)
            if post['state'] != pre['state']:
                edge = dict(lot=post['lot'],state=post['state'],scan=i,entered_s=post['since'],
                            witness_s=None,raw_scan=None,physical_s=t)
                if post['state']==1:
                    lots[post['lot']-1]['start']=post['since']
                recorded.append(edge)
            if v2 and pre['extracting']!=post['extracting']:
                changes.append(dict(scan=i,measured_kg=z['mCond'],extracting=post['extracting']))
        check_row(z,name,g,prior)
        for field in ('evapP','condP','evapVol','condVol','stockKg','bKg','rawKg','condensateKg',
                      'rejectKg','hotSupply','coldSupply','accepted','purge','evPPM'):
            span=ranges.setdefault(field, [z[field],z[field]])
            span[0]=min(span[0],z[field])
            span[1]=max(span[1],z[field])
        if v2:
            seq = z['scanNumber']
            require(seq in (i-1,i) and seq>=previous_seq, 'Encoded scan order')
            seq=int(seq)
            seen.add(seq)
            previous_seq=seq
            expected = post if seq==i else pre
            require(image_matches(z,expected), f'Public v2 decision {i}, encoded {seq}')
            if raw_extraction!=z['extracting']:
                edge=next((e for e in changes if e['scan']==seq),None)
                require(edge is not None and 'witness_s' not in edge,'Unwitnessed condensate state change')
                edge.update(witness_s=t,raw_scan=seq,stamp_offset_s=t-seq/5,
                            sampled_cond_kg=z['measuredCond'])
                raw_extraction=z['extracting']
            mode='same' if seq==i else 'previous'
        else:
            require(image_matches(z,post) or image_matches(z,pre), f'Public v1 decision {i}')
            mode='same_or_indistinguishable' if image_matches(z,post) else 'previous'
        images[mode]+=1
        if prior is not None:
            if (z['mCond']>1.06)!=(prior['mCond']>1.06):
                exposure['condensate_threshold_crossings']+=1
            if (z['purge']>0)!=(prior['purge']>0):
                exposure['purge_flow_edges']+=1
            if z['state'] != prior['state']:
                match = [e for e in recorded if (e['lot'],e['state'])==(z['lot'],z['state'])]
                require(len(match)==1 and match[0]['witness_s'] is None and i-match[0]['scan'] in (0,1),
                        'Unmatched or repeated phase transition')
                edge=match[0]
                edge.update(witness_s=t,raw_scan=z.get('scanNumber'),native_since_s=z['since'],
                            stamp_offset_s=t-z['since'])
            if z['acceptedKg']-prior['acceptedKg']>g['zero_flow_ceiling_kg']:
                ppm = 1e6*(z['acceptedT']-prior['acceptedT'])/(z['acceptedKg']-prior['acceptedKg'])
                require(g['recovered_ppm'][0]<=ppm<=g['recovered_ppm'][1], 'Integrated acceptance quality')
            if z['lot']==2:
                require(abs(z['pumped[1]']-prior['pumped[1]'])<=g['zero_flow_ceiling_kg'],
                        'Lot one assigned after lot two')
            update_lot(lots[int(z['lot'])-1], z, prior, t)
        for key,value in residuals(z,initial).items():
            if key not in peak or abs(value)>peak[key]:
                peak[key]=abs(value)
                peak_at[key]=t
        prior=z
        report['last_checked_s']=t
    require(prior is not None,'No observations')
    if v2:
        absent = sorted(set(range(tick+1))-seen)
        report['scan_evidence']=dict(observed=len(seen-{-1}),missing=absent,final_encoded=previous_seq,
            initial_minus_one=-1 in seen,pending_terminal=(tick in absent),
            missing_interior=[i for i in absent if i!=tick])
    for entry in lots:
        m=entry['accepted_kg']
        entry['mean_return_ppm']=1e6*entry['accepted_marker_kg']/m if m>g['zero_flow_ceiling_kg'] else None
    report.update(ranges=ranges,end={k:prior[k] for k in ('time','state','lot','trip','headroom','stockKg','stockMarker','drawKg',
                         'rawKg','condensateKg','acceptedKg','rejectKg','evapP','condP','evapKg','condKg','bKg',
                         'lineMarker','lineJ','hotJ','coldJ','bColdJ','shaftJ','evPPM','analyzer','bPPM')},
                  accepted_origins_kg=[prior['acceptedOrigin[1]'],prior['acceptedOrigin[2]']],
                  pumped_origins_kg=[prior['pumped[1]'],prior['pumped[2]']],
                  drawn_origins_kg=[prior['drawOrigin[1]'],prior['drawOrigin[2]']],
                  retained_origins_kg={k:[prior[k+'[1]'],prior[k+'[2]']] for k in
                                       ('lineOrigin','bOrigin','rejectOrigin','stockOrigin')},
                  exposure=exposure, first_fill_offset_s=recorded[0]['entered_s']-200 if recorded else None)
    checks = check_limits(report,g,full)
    if v2:
        checks['scan_continuity']=not report['scan_evidence']['missing_interior']
    if full:
        checks.update(transitions_witnessed=all(x['witness_s'] is not None for x in recorded),
                      start_aligned=bool(recorded and abs(report['first_fill_offset_s'])<1e-7))
        if v2:
            checks['extraction_witnessed']=all('witness_s' in edge for edge in changes)
            checks['all_encoded_scans']=not absent
    report.update(checks=checks,observed_checks_passed=all(checks.values()),complete=full)
    return report


def refinement(normal, refined, g):
    a,b=normal['transitions'],refined['transitions']
    same=[(x['lot'],x['state']) for x in a]==[(x['lot'],x['state']) for x in b]
    elapsed = max((abs(x['entered_s']-y['entered_s']) for x,y in zip(a,b)),default=None) if same else None
    mass = abs(normal['end']['acceptedKg']-refined['end']['acceptedKg'])
    amounts = [abs(x-y) for x,y in zip(normal['accepted_origins_kg'],refined['accepted_origins_kg'])]
    return dict(sequence_equal=same,max_transition_delta_s=elapsed,total_return_delta_kg=mass,
                origin_return_delta_kg=amounts,passed=bool(same and elapsed is not None and
                elapsed<=g['maximum_refinement_transition_s'] and mass<=g['maximum_refinement_return_delta_kg']))


def review(folder, arm=None, through=None, result=None):
    if result is None:
        result={}
    require(folder.name in ('bench03','bench04'), 'Unregistered acquisition')
    v2=folder.name=='bench04'
    pin = V2 if v2 else ORIGINAL
    protocol=read(folder/'recovery_gate_v1.json')
    g=protocol['gates']
    require((arm is None and through is None) or (arm in ARMS and through is not None),
            'Specify both --arm and --through, or neither')
    result.update(**SCOPE,verified=False,bench_pass=False,source=folder.name,reader=sha(Path(__file__)),
                  build=pin,gate=GATE,control=CONTROL if v2 else None,prefix=arm is not None,
                  prior_failures=prior_failures(),arms={},failures={},
                  scope='Offline printed-sample and meter checks. No independent property solver, '
                        'between-sample peak bound, downstream package or plant admission.')
    info=bind(folder,pin)
    if not v2:
        require(arm=='normal' and through is not None and 0<=through<=1770.8,
                'The timed-out v1 trial permits only bounded normal prefixes through 1770.8 s')
    for job in protocol['runs']:
        name=job['name']
        if arm is not None and name!=arm:
            continue
        dest=folder/name
        trial = result['arms'][name] = dict(arm=name,complete=False,through=through)
        try:
            trial['receipt']=receipt(dest,job,pin,info['jacobian'],arm is None)
            trial['simulation_log_head']=(dest/'simulation.log').read_text(errors='replace')[:640]
            trial['trace']={}
            frames=records(dest/'trace.csv', through, trial['trace'], v2=v2)
            arm_trace(frames,name,g,arm is None,v2,trial)
            if arm is None:
                require(trial['trace']['sha256']==read(dest/'receipt.json')['trace.csv'] and
                        sha(dest/'receipt.json')==trial['receipt'], 'Trace changed during review')
            if not trial['observed_checks_passed']:
                result['failures'][name]=[k for k,v in trial['checks'].items() if not v]
        except Exception:
            result['failures'][name]=traceback.format_exc()
    if arm is None and all(result['arms'][k]['complete'] for k in ('normal','refined')):
        x=result['refinement']=refinement(result['arms']['normal'],result['arms']['refined'],g)
        if not x['passed']:
            result['failures']['refinement']='Unmatched transitions or return'
    result['verified']=not result['failures']
    result['bench_pass']=arm is None and result['verified'] and len(result['arms'])==4
    return result


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('folder',choices=('bench03','bench04'))
    cli.add_argument('--arm',choices=ARMS)
    cli.add_argument('--through',type=float)
    cli.add_argument('--output',required=True)
    a=cli.parse_args()
    require(re.fullmatch('[a-zA-Z0-9_-]+[.]json',a.output), 'Use a fresh audit basename')
    path=POOL/'audit'/a.output
    path.parent.mkdir(parents=True,exist_ok=True)
    result={}
    with path.open('x',encoding='utf8') as out:
        try:
            review(POOL/a.folder,a.arm,a.through,result)
        except Exception:
            result.update(verified=False,bench_pass=False,error=traceback.format_exc())
        json.dump(result,out,allow_nan=False,indent=2)
        out.write('\n')
    print(sha(path),result.get('verified'),result.get('bench_pass'),result.get('failures'),result.get('error'))
    if not result.get('verified'):
        raise SystemExit(1)


if __name__=='__main__':
    main()
