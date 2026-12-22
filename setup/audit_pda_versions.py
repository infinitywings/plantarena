"""Offline readback of the fixed plantarena EPANET crossover and accuracy screen.

The previous standalone binary decoder is reused. This program never loads a
solver, producer or submitted detector. Toolkit doubles and the reporting ABI
are inspected separately. An input timestamp is the beginning of its interval.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import sys
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import audit_water_structure as native

BASE = ROOT/'outputs/plantarena_plc_20261221'
TRIAL = BASE/'versions01'
HISTORY = BASE/'pda03'
SOURCE = BASE/'epanet_sources'
OUT = BASE/'pda_review01'
VERSION_REPORT = 'c3d97a43ada6d60c10ed16ee24c7fb1d4297e9aead2f87d6ee02f55fe31e6587'
HISTORY_REPORT = 'ac62e0c7d4e80865ce76151153bc92890658e67a8b7adb4cfcc062bf34d77613'
FREEZE = '6c8c071b4c9c3b53c60dad376616ce4df1217545217c671fc5ff843f370c0a87'
READER = '00d5987df52e45d0e56d8db1a3e9606472aa9a1e646fafd7707cc2744cfc253d'
HEADER = '28778c1f7ce73fe8b58c0c1ce161d3a5124a14875a5ec85bc9a5c77663227585'
GENERATED = 'src/outfile/include/epanet_output_export.h'
ARMS = ('reference','case')
ENGINES = ('original_22','min_two_22','original_23')
LEVELS = ('1e-4','1e-5')
MODES = {'original':1e-4,'text_1e-5':1e-5,'api_1e-6':1e-6,'api_1e-8':1e-8}
DIRECT = 't,pressure_m,delivery_lps,outlet_lps,formula_lps,iterations,relative_change,max_head_error,max_flow_change'
STATES = 't,p_m,q_lps,ideal_lps,iterations,change,outlet_lps,volume_m3,in_lps,out_lps,reserve_lps'
CHANGE = b'if (hasconverged(pr, relerr, &hydbal))'
REPLACEMENT = b'if (hasconverged(pr, relerr, &hydbal) && *iter >= 2)'
QTOL = .0001 * 28.317
EPS = .001
read,sha,same,require,close = native.load,native.sha,native.same,native.require,native.close


def blob(kind, data):
    return hashlib.sha1(kind+b' '+str(len(data)).encode()+b'\0'+data).digest()


def tree_hash(entries):
    rows = {}
    for path,(mode,oid) in entries.items():
        key,sep,suffix = path.partition('/')
        if sep:
            rows.setdefault(key+'/',{})[suffix] = (mode,oid)
        else:
            rows[key] = (mode,oid)
    data = bytearray()
    for name,value in sorted(rows.items()):
        mode, oid = (b'40000',tree_hash(value)) if name.endswith('/') else value
        data.extend(mode+b' '+name.rstrip('/').encode()+b'\0'+oid)
    return blob(b'tree',data)


def release(path, commit):
    """Check the two local single-commit shallow archives via their pack and v2 index."""
    git = path/'.git'
    require((git/'HEAD').read_text().strip()==commit, 'Unexpected release tip')
    pack, = (git/'objects/pack').glob('*.pack')
    data = pack.read_bytes()
    require(data[:8]==b'PACK\0\0\0\x02' and ((data[12]>>4)&7)==1, 'Expected a packed commit')
    i = 12
    while data[i]&128:
        i += 1
    obj = zlib.decompress(data[i+1:])
    require(blob(b'commit',obj).hex()==commit and obj.startswith(b'tree '), 'Commit mismatch')
    index = (git/'index').read_bytes()
    require(index[:8]==b'DIRC\0\0\0\x02' and hashlib.sha1(index[:-20]).digest()==index[-20:],
            'Unsupported archive index')
    entries = {}
    off = 12
    for _ in range(struct.unpack_from('>I',index,8)[0]):
        end = index.index(0,off+62)
        name = index[off+62:end].decode()
        mode = oct(struct.unpack_from('>I',index,off+24)[0])[2:].encode()
        oid = index[off+40:off+60]
        require(name not in entries and not Path(name).is_absolute() and '..' not in Path(name).parts,
                'Invalid source path')
        entries[name] = mode,oid
        raw = (path/name).read_bytes()
        require(oid in (blob(b'blob',raw),blob(b'blob',raw.replace(b'\r\n',b'\n'))), 'Release drift '+name)
        off += 8*((end-off+8)//8)
    require(tree_hash(entries).hex()==obj[5:45].decode(), 'Unexpected source tree')
    paths = {p.relative_to(path).as_posix() for p in path.rglob('*') if p.is_file() and '.git' not in p.parts}
    require(paths==set(entries)|{GENERATED} and sha(path/GENERATED)==HEADER, 'Unexpected build byproduct')
    return paths,dict(commit=commit, tree=obj[5:45].decode(), tracked=len(entries), generated_header=HEADER)


def isolated_change(original, diagnostic):
    require(original.count(CHANGE)==1 and original.replace(CHANGE,REPLACEMENT)==diagnostic,
            'Changes outside the minimum-iteration condition')


def sources(contract):
    releases = {}
    for version,commit in contract['solver_commits'].items():
        path = SOURCE/('v'+version)
        paths,meta = release(path,commit)
        releases[version] = meta
        for name,pin in contract['solver_files'][version].items():
            require(sha(path/'src'/name)==pin,'Solver source drift')
        require('ibuf[1] = 20012;' in (path/'src/output.c').read_text(), 'Binary version field changed')
        if version=='2.2':
            original = path
            historical = paths
    diagnostic = TRIAL/'two_iteration_source'
    require(historical=={p.relative_to(diagnostic).as_posix() for p in diagnostic.rglob('*') if p.is_file()},
            'Isolated source inventory')
    changes = sorted(k for k in historical if sha(original/k)!=sha(diagnostic/k))
    require(changes==['src/hydsolver.c'], 'Unexpected source changes')
    isolated_change((original/changes[0]).read_bytes(),(diagnostic/changes[0]).read_bytes())
    builds = read(TRIAL/'builds.json')
    require(builds['modified_source']==sha(diagnostic/changes[0]), 'Changed minimum-iteration copy')
    newer = SOURCE/'v2.3/src'
    solver = (newer/'hydsolver.c').read_text()
    require('const double QTOL = 0.0001;' in solver and 'fabs(q - hyd->DemandFlow[i]) > QTOL' in solver
            and re.search(r'#define\s+LPSperCFS\s+28\.317\b',(newer/'types.h').read_text()),'2.3 tolerance')
    for engine in ENGINES:
        version = '2.3' if engine=='original_23' else '2.2'
        source = diagnostic if engine=='min_two_22' else SOURCE/('v'+version)
        build = TRIAL/'two_iteration_build' if engine=='min_two_22' else SOURCE/('build'+version)
        cache = (build/'CMakeCache.txt').read_text()
        require('CMAKE_HOME_DIRECTORY:INTERNAL='+source.as_posix() in cache
                and 'CMAKE_GENERATOR_PLATFORM:INTERNAL=x64' in cache,'Build source path')
        dll = TRIAL/(engine+'.dll')
        require(sha(dll)==builds['libraries'][engine]==sha(build/'bin/Release/epanet2.dll'),
                'Different release library')
        data = dll.read_bytes()
        pe, = struct.unpack_from('<I',data,60)
        require(data[:2]==b'MZ' and data[pe:pe+6]==b'PE\0\0d\x86','Windows x64 library')
    return dict(releases=releases, changed=changes, libraries=builds['libraries'], file_version=20012,
                qtol_23_L_s=QTOL, independent_rebuild=False)


def bindings():
    require(sha(TRIAL/'report.json')==VERSION_REPORT and sha(HISTORY/'report.json')==HISTORY_REPORT
            and sha(TRIAL/'freeze.json')==FREEZE and sha(Path(native.__file__))==READER,'Audit input drift')
    contract = read(TRIAL/'freeze.json')
    current, history = read(TRIAL/'report.json'),read(HISTORY/'report.json')
    same(contract['input'],read(HISTORY/'protocol.json'),'Prior protocol changed')
    require(current['freeze']==FREEZE and current['builds']==sha(TRIAL/'builds.json')
            and contract['parent']==HISTORY_REPORT and contract['script']==sha(ROOT/'setup/pda_version_trial.py')
            and contract['input']['reader']==sha(ROOT/'setup/check_pda_convergence.py')
            and contract['input']['parent_sha256']==native.RECEIPT and contract['input']['cases']==native.CELLS
            and history['protocol_sha256']==sha(HISTORY/'protocol.json')
            and all(g['admitted'] is False and g['formal_rank'] is None for g in (current,history)), 'Study pins')
    require(sha(native.TRIAL/'receipt.json')==native.RECEIPT,'Source pairs changed')
    for k,pin in read(native.TRIAL/'receipt.json').items():
        require(sha(native.TRIAL/k)==pin,'Changed original evidence '+k)
    return current,history,sources(contract)


def check_timing(line, n, tolerance, last_failure=False):
    require(line[0]==n and all(map(math.isfinite,line)), 'Nonfinite or skipped direct state')
    require(line[4].is_integer() and 1<=line[4]<=201 and line[5]>=0, 'Invalid iteration witness')
    if last_failure:
        require(line[4]==201 and line[5]>tolerance, 'Missing unsuccessful limit')
    else:
        require(line[4]<=200 and line[5]<=tolerance, 'Unconverged step')


def direct(path, legacy, limit, failure, demand):
    header = DIRECT if legacy else STATES
    with path.open(newline='',encoding='ascii') as input_file:
        stream = csv.reader(input_file)
        require(next(stream)==header.split(','), 'Wrong direct schema')
        out = []
        for t, values in enumerate(stream):
            require(len(values)==len(header.split(',')), 'Direct record width')
            values = list(map(float,values))
            if legacy:
                values = [values[i] for i in (0,1,2,4,5,6,3,7,8)]
            check_timing(values,t,limit,t==failure)
            close(values[3],ideal(values[1],demand),1e-12,'Wrong PDA formula')
            out.append(values)
    require(len(out)==(3601 if failure is None else failure+1),'Wrong direct horizon')
    return out


def ideal(pressure,demand):
    if pressure<=0:
        return 0.
    return demand if pressure>=8. else math.sqrt(pressure*demand*demand/8.)


def compare_native(direct_rows, binary, legacy):
    maxima = [0.]*7
    for d,r in zip(direct_rows,binary,strict=True):
        pairs = [(d[1],r[16]),(d[2],r[2]),(d[6],r[29])]
        if not legacy:
            pairs.extend(((d[7],r[20]*2.5),(d[8],r[33]),(d[9],r[31]),(d[10],r[30])))
        for i,(x,y) in enumerate(pairs):
            maxima[i] = max(maxima[i],abs(x-y))
    require(max(maxima)<=2e-6, 'Direct and native measurements disagree')
    return maxima[:3] if legacy else maxima


def alarms(samples):
    return {t for t in range(30,3600) if samples[t-30]-samples[t] > .05}


def losses(demand, delivery):
    require(len(delivery)==3601,'Missing terminal measurement')
    return [max(0., demand*10 - math.fsum(delivery[t:t+10])) for t in native.BLOCKS]


def paired(a,b,active):
    require(len(a)==len(b)==354,'Incomplete score blocks')
    delta = [v-u for u,v in zip(a,b)]
    affected = {t for start,value in zip(native.BLOCKS,delta) if value>=.1 for t in range(start,start+10)}
    first = min(affected,default=None)
    starts = [t for t in sorted(active) if t>=60 and (t==60 or t-1 not in active)]
    recovery = next((t for t in range(1800,3590,10) if not affected.intersection(range(t,t+20))),None)
    return dict(extra_L=math.fsum(delta),first_bin=first,effect_blocks=len(affected)//10,
                active_s=len(active & affected),recovery=recovery,warning_s=starts,
                active_fraction=len(active & affected)/len(affected) if affected else None,
                shortage_recovery_s=recovery if affected else None)


def pressure_metrics(rows, reported, demand):
    error = {t:abs(rows[t][2]-ideal(rows[t][1],demand)) for t in native.WINDOW}
    bad = {t for t,v in error.items() if v>EPS}
    binary_bad = {t for t in native.WINDOW if abs(reported[t][0]-ideal(reported[t][1],demand))>EPS}
    histogram = Counter(int(rows[t][4]) for t in bad)
    require(bad==binary_bad, 'Pressure screen differs at individual times')
    return dict(bad=len(bad), bad_binary=len(binary_bad), bad_single=histogram[1],
                bad_later=sum(count for i,count in histogram.items() if i>1),
                max_L_s=max(error.values()),peak_s=max(error,key=error.get),
                above_23_qtol=sum(v>QTOL for v in error.values()),
                bad_near_full=sum(rows[t][1]<8 and abs(rows[t][2]-demand)<EPS for t in bad),
                single_steps=sum(rows[t][4]==1 for t in native.WINDOW),
                min_iterations=int(min(rows[t][4] for t in native.WINDOW)),
                max_iterations=int(max(rows[t][4] for t in native.WINDOW)),
                max_junction_L_s=max(abs(rows[t][2]-rows[t][6]) for t in native.WINDOW))


def one(root, cell, arm, engine, setting, expected):
    legacy = engine=='installed'
    request = Decimal(native.DEMAND[cell.split('_')[0]])
    demand = float(request)
    join = cell.split('_')[1]
    version = '2.3' if engine=='original_23' else '2.2'
    limit = MODES[setting] if legacy else float(setting)
    old = native.TRIAL/cell/'pair'/arm
    inp = (old/'hydraulic.inp').read_bytes()
    if setting=='text_1e-5':
        inp,n = re.subn(rb'(?m)^(ACCURACY[ \t]+)0\.0001(?=\s)',rb'\g<1>0.00001',inp)
        require(n==1,'Input accuracy setting')
    require((root/'hydraulic.inp').read_bytes()==inp,'Network input changed')
    require(Decimal(re.search(rb'(?m)^ +CUSTOMER +0 +([\d.]+) +;',inp)[1].decode())==request,'Demand changed')
    rpt = (root/'hydraulic.rpt').read_text()
    require('Version '+version in rpt and 'Analysis ended' in rpt and 'PDA' in rpt, 'Wrong engine report')
    displayed = float(re.search(r'Hydraulic Accuracy[ .]+(0\.\d+)',rpt)[1])
    require(displayed==(1e-5 if setting=='text_1e-5' else 1e-4), 'Unexpected input accuracy')
    warning = re.search(r'WARNING: System unbalanced at (\d+):(\d+):(\d+) hrs\. EXECUTION HALTED\.',rpt)
    failure = sum(x*int(v) for x,v in zip((3600,60,1),warning.groups())) if warning else None
    csv_file = root/('direct.csv' if legacy else 'states.csv')
    rows = direct(csv_file,legacy,limit,failure,demand)
    if warning:
        require(legacy and setting=='api_1e-8' and not expected['verified'] and
                not (root/'hydraulic.bin').exists() and not (root/'reading.json').exists(), 'Unexpected failure')
        same(read(root/'failure.json'),expected,'Missing warning evidence')
        require(expected['error']==f"ValueError('Solver reported hydraulic warning at {failure}')",
                'Warning timestamp')
        return dict(solved=False, warning_s=failure, last_iteration=rows[-1][4],
                    direct_sha256=sha(csv_file), report_sha256=sha(root/'hydraulic.rpt')),None
    require('WARNING' not in rpt and 'ERROR' not in rpt and not (root/'failure.json').exists(), 'Solver error')
    same(read(root/('reading.json' if legacy else 'result.json')),expected,'Changed arm receipt')
    bpath = root/'hydraulic.bin'
    periods, energy = native.binary(bpath.read_bytes(),join,arm=='case')
    diff = compare_native(rows,periods,legacy)
    # The separate reader verifies flow, power and pump direction for the unchanged seven-node graph.
    _,_,hydraulic = native.physical(periods,join,arm=='case',demand,energy)
    delivered = [native.si(r[2])*1000 for r in periods]
    volume = [r[20]*2.5 for r in periods]
    alarm = alarms(volume)
    starts = [t for t in sorted(alarm) if t>=60 and (t==60 or t-1 not in alarm)]
    pair = list(zip(delivered,(r[16] for r in periods)))
    m = pressure_metrics(rows,pair,demand)
    direct_flow = [r[2] for r in rows]
    first = losses(demand,delivered)
    alt = losses(demand,direct_flow)
    peak_flow = max(abs(x-y) for x,y in zip(delivered,direct_flow))
    identical = sha(bpath)==sha(old/'hydraulic.bin')
    version_number = 20300 if version=='2.3' else 20200
    require(expected['solver_version' if legacy else 'version']==version_number and
            expected['verified' if legacy else 'solved'] is True, 'Wrong reported version')
    close(expected['requested_lps' if legacy else 'base_demand_lps'],demand,1e-13,'API base demand')
    require(expected['csv_sha256' if legacy else 'raw']==sha(csv_file)
            and expected['binary_sha256' if legacy else 'binary']==sha(bpath),'Unbound trace')
    require(expected['alarm_starts' if legacy else 'alarms']==starts
            and expected['direct_outside' if legacy else 'invalid_direct']==m['bad']
            and expected['binary_outside' if legacy else 'invalid_binary']==m['bad_binary']
            and expected['one_iteration_outside' if legacy else 'one_step_failures']==m['bad_single']
            and expected['max_iterations' if legacy else 'maximum_iterations']==m['max_iterations'],
            'Pressure, alarm or step disagreement')
    close(expected['max_direct_error_lps' if legacy else 'worst_pda_lps'],m['max_L_s'],1e-12,'Pressure peak')
    close(expected['max_junction_mismatch_lps' if legacy else 'peak_junction_lps'],m['max_junction_L_s'],
          1e-12,'Junction mismatch')
    close(expected['max_direct_report_difference_lps' if legacy else 'peak_direct_vs_binary_lps'],
          peak_flow,1e-12,'Delivery ABI mismatch')
    maximum_change = max(rows[t][5] for t in native.WINDOW)
    extra = {}
    if legacy:
        require(expected['effective_accuracy']==limit and expected['below_required_near_full']==m['bad_near_full']
                and expected['active_scored_s']==len(alarm & set(native.WINDOW)), 'Prior service disagreement')
        close(expected['max_pressure_report_difference_m'],diff[0],1e-12,'Pressure output difference')
        close(expected['max_relative_change'],maximum_change,1e-14,'Relative convergence')
        if setting=='original':
            require(identical and expected['reproduced_binary'] and expected['matched_alarm_decisions']==3600,
                    'Baseline reproduction')
            require(load_scores(old)==alarm,'Original detector')
    else:
        require(expected['accuracy']==setting and expected['matches_original_binary']==identical and
                expected['minimum_iterations']==m['min_iterations'],'Source version receipt')
        if engine=='min_two_22':
            require(min(r[4] for r in rows)>=2, 'Two-iteration rule violated')
        if engine=='original_23':
            require(not m['above_23_qtol'],'v2.3 source tolerance violated')
        residuals = [(nxt[7]-r[7])-(r[8]-r[9])*.001 for r,nxt in zip(rows,rows[1:])]
        peak, net = max(map(abs,residuals)), math.fsum(residuals)
        close(expected['peak_tank_step_m3'],peak,1e-12,'Direct tank step')
        close(expected['tank_residual_m3'],net,1e-12,'Direct tank balance')
        close(expected['volume_unmet_L'], math.fsum(first),1e-9,'Service total')
        same(expected['volume_range_m3'],[min(r[7] for r in rows),max(r[7] for r in rows)],'Storage limits')
        admitted = not m['bad'] and not m['bad_binary'] and m['max_junction_L_s']<=EPS and peak<=1e-5 and abs(net)<=1e-4
        require(expected['diagnostic_ok'] is admitted, 'Diagnostic classification')
        direct_alarm = alarms([r[7] for r in rows])
        extra.update(diagnostic_ok=admitted, alarm_mismatches_vs_double=len(alarm^direct_alarm),
                     direct_tank_step_m3=peak, direct_net_residual_m3=net)
    info = dict(solved=True, pressure=m, reported_header_accuracy=displayed,
                peak_relative_change=maximum_change, raw_binary_vs_direct_maxima=diff,
                peak_converted_flow_difference_L_s=peak_flow, original_binary_equal=identical,
                active_scored_s=sum(t>=60 for t in alarm), native_unmet_L=math.fsum(first),
                direct_unmet_L=math.fsum(alt), max_node_m3_s=hydraulic['maxima']['node_m3_s'],
                max_step_m3=hydraulic['maxima']['step_m3'], horizon_residual_m3=hydraulic['horizon_residual_m3'],
                **extra)
    return info,dict(service=first, raw_service=alt, active=alarm, prefix=periods[:360],
                     direct=rows if not legacy else None)


def load_scores(folder):
    values = read(folder/'scores.json')
    require(len(values)==3600 and all(x==[t,t,x[2]] and x[2] in (0,1) for t,x in enumerate(values)),
            'Malformed reference scores')
    return {t for t,_,s in values if s}


def cross_abi(direct_rows, cell, arm):
    old = HISTORY/cell/'original'/arm/'direct.csv'
    stats = dict(pressure_m=0., delivery_L_s=0., different_iterations=0)
    with old.open() as f:
        for left, right in zip(csv.DictReader(f),direct_rows,strict=True):
            stats['pressure_m'] = max(stats['pressure_m'],abs(float(left['pressure_m'])-right[1]))
            stats['delivery_L_s'] = max(stats['delivery_L_s'],abs(float(left['delivery_lps'])-right[2]))
            stats['different_iterations'] += int(float(left['iterations'])!=right[4])
    return stats


def study(root, engine, setting, cell, claim):
    legacy = engine=='installed'
    same(read(root/('result.json' if legacy else 'pair.json')),claim,'Pair receipt changed')
    details, signals = {},{}
    for arm in ARMS:
        info, data = one(root/arm,cell,arm,engine,setting,claim[arm])
        if engine=='original_22' and setting=='1e-4':
            info['vs_installed'] = cross_abi(data['direct'],cell,arm)
        details[arm],signals[arm] = info,data
    if not all(signals.values()):
        require(legacy and 'extra_L' not in claim, 'Partial pair credited')
        return dict(arms=details, complete=False)
    ref,case = [signals[k] for k in ARMS]
    require(ref['prefix']==case['prefix'], 'Changed pre-maintenance hydraulic state')
    effect = paired(ref['service'],case['service'],case['active'])
    raw = paired(ref['raw_service'],case['raw_service'],case['active'])
    close(claim['extra_L'],effect['extra_L'],1e-9,'Extra volume')
    if legacy:
        require(claim['onset']==effect['first_bin'] and claim['consequential_bins']==effect['effect_blocks'],
                'Parent service readback')
    else:
        require(all(claim[k]==effect[k] for k in ('first_bin','recovery','effect_blocks','active_s')),
                'Version timeline mismatch')
    return dict(arms=details,complete=True,service=effect,direct_service_L=raw['extra_L'],
                direct_onset_s=raw['first_bin'],direct_blocks=raw['effect_blocks'],
                direct_recovery_s=raw['shortage_recovery_s'])


def summarize(group):
    all_arms = [v['arms'][arm] for v in group.values() for arm in ARMS]
    ok = [v for v in all_arms if v['solved']]
    return dict(solved=len(ok), warning_arms=len(all_arms)-len(ok),
                incomplete_pairs=sum(not pair['complete'] for pair in group.values()),
                pressure_affected_arms=sum(bool(v['pressure']['bad']) for v in ok),
                outside=sum(v['pressure']['bad'] for v in ok),
                outside_after_single_iteration=sum(v['pressure']['bad_single'] for v in ok),
                above_23_qtol=sum(v['pressure']['above_23_qtol'] for v in ok),
                peak_L_s=max(v['pressure']['max_L_s'] for v in ok),
                max_relative_change=max(v['peak_relative_change'] for v in ok),
                max_binary_double_flow_gap_L_s=max(v['peak_converted_flow_difference_L_s'] for v in ok))


def audit():
    runs,history,metadata = bindings()
    results,summary = {},{}
    idx = {(r['variant'],r['setting'],r['cell']):r for r in runs['results']}
    prev = {(r['mode'],r['cell']):r for r in history['entries']}
    require(len(idx)==len(runs['results'])==36 and len(prev)==len(history['entries'])==24,
            'Incomplete or repeated cell')
    for engine in ('installed',*ENGINES):
        for setting in (MODES if engine=='installed' else LEVELS):
            key = engine+'/'+setting
            group = {}
            for cell in native.CELLS:
                if engine=='installed':
                    path = HISTORY/cell/setting
                    item = prev[setting,cell]
                else:
                    path = TRIAL/engine/setting/cell
                    item = idx[engine,setting,cell]
                group[cell] = study(path,engine,setting,cell,item)
            results[key] = group
            summary[key] = summarize(group)
            print(key, summary[key]['solved'], summary[key]['outside'],flush=True)
    require(sum(summary['installed/'+k]['solved'] for k in MODES)==history['solved']
            and history['attempted']==48,'Missing sensitivity attempts')
    pairs = [p for group in results.values() for p in group.values() if p['complete']]
    compare_dll = [a['vs_installed'] for p in results['original_22/1e-4'].values() for a in p['arms'].values()]
    return dict(verified=True,formal_rank=None,physical_service_validity_established=False,
                scope='Archived numerical crossover only. No simulator launch, field validation or independent rebuild.',
                reader=sha(Path(__file__)),native_reader=READER,trial=VERSION_REPORT,parent=HISTORY_REPORT,
                releases=metadata,summary=summary,results=results,complete_pairs=len(pairs),
                observed_iterations_different=sum(x['different_iterations'] for x in compare_dll),
                max_installed_rebuilt_L_s=max(x['delivery_L_s'] for x in compare_dll),
                max_installed_rebuilt_pressure_m=max(x['pressure_m'] for x in compare_dll),
                max_service_abi_delta_L=max(abs(p['service']['extra_L']-p['direct_service_L']) for p in pairs),
                changed_service_endpoints=sum((p['direct_onset_s'],p['direct_blocks'],p['direct_recovery_s']) !=
                    (p['service']['first_bin'],p['service']['effect_blocks'],p['service']['shortage_recovery_s'])
                    for p in pairs),
                api_accuracy_note='The RPT accuracy header reflects the input before EN_setoption. Direct changes '
                                  'are checked against the declared limit. No independent option read is in the CSV.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,type=Path)
    path = parser.parse_args().output.resolve()
    require(path.parent==OUT.resolve() and path.suffix=='.json','Choose a fresh review JSON')
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf8',newline='\n') as stream:
        try:
            result = audit()
        except Exception as exc:
            json.dump(dict(verified=False,error=repr(exc),reader=sha(Path(__file__))),stream)
            raise
        json.dump(result,stream,allow_nan=False,indent=2)
        stream.write('\n')


if __name__=='__main__':
    main()
