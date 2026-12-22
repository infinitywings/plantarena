"""Compile and run the checked shared-filter variant of the split storage network."""
import csv
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
import importlib.metadata
import math
import os
from pathlib import Path
import subprocess
import sys

from . import checked_study as checked, water_structure as graph
from . import reserve_review, checked_service, detector_gateway
from . import checked_hydraulics as engine, intake_precision_review as exact
from .pilot_profile import put, PACK
from .study_fairness import check, digest, read, identity

RESOURCE = 'water.checked_upstream_reserve@0.8.0'
VERSION = 'plantarena.checked_reserve.v1.1'


def specification(cell, join):
    """Resolve an approved completion into concrete parameters for the typed graph compiler."""
    request = dict(brief='Monitor water delivery via a pump, filter and tank.',
                   service='delivery', layout='level-guard', threshold=cell['threshold'],
                   capacity_m3=cell['assumptions']['capacity_m3'][0],
                   demand_lps=Decimal(cell['flow']['lps']))
    record = checked.dev.plan(request)
    check(record['status'] == 'ready', 'Cannot bind hydraulic graph')
    compiler_cell, = record['candidates']
    checked.same(compiler_cell['flow'], cell['flow'], 'Graph flow')
    checked.same(compiler_cell['profile']['objects']['testbed']['components'],
                 cell['profile']['objects']['testbed']['components'], 'Graph equipment')
    typed = graph.describe(record, join)
    graph.validate(record, typed)
    return record, typed


def projection(cell, join):
    """Bind typed incidence and the original provenance to an executable profile."""
    from jsonschema import Draft202012Validator
    original = engine.build_profile(cell)
    record, typed = specification(cell, join)
    if join == 'downstream':
        return original, typed
    profile = graph.project(record, typed)
    tag = identity([VERSION, identity(original), typed, engine.ENGINE_SHA256])[:24]
    profile['brief'] = original['brief']
    profile['id'] = f'water.shared_filter.h{tag}@0.8.0'
    obj = profile['objects']
    obj['testbed']['assumptions'] = original['objects']['testbed']['assumptions']
    manifest = obj['manifest']
    sub, = [s for s in manifest['subsystems'] if 'receiver' in s['components']]
    manifest['backend'] = sub['adapter'] = engine.BACKEND
    sub['resource'] = RESOURCE
    for k in ('testbed', 'scenario', 'threat', 'protocol', 'manifest'):
        obj[k]['id'] = profile['uses'][k] = f'water.shared_filter_{k}.h{tag}@0.8.0'
    for k in ('scenario', 'threat'):
        obj[k]['testbed'] = obj['testbed']['id']
    Draft202012Validator(read(PACK/'evaluation-profile.schema.json')).validate(profile)
    checked.same(obj['defense'], original['objects']['defense'], 'Public detector')
    return profile, typed


def emit(folder, capacity, demand, standby):
    """Use WNTR for production projection. The offline reader uses a separate binary parser."""
    from wntr.epanet.io import BinFile
    data = BinFile().read(str(folder/'hydraulic.bin'), convergence_error=True)
    check(list(data.node['pressure'].index) == list(range(3601)), 'Missing native endpoints')
    delivery = data.node['demand']['CUSTOMER'].to_numpy(dtype=float)
    pressure = data.node['pressure']['CUSTOMER'].to_numpy(dtype=float)
    stock = data.node['pressure']['BUFFER'].to_numpy(dtype=float) * (capacity/4)
    q = {k: v.to_numpy(dtype=float) for k, v in data.link['flowrate'].items()}
    enabled = data.link['status']['PUMP'].to_numpy(dtype=bool)
    opened = data.link['status']['BUFFER_PIPE'].to_numpy(dtype=bool)
    demand_si = float(demand['m3_s'])
    binary = [abs(v*1000-engine.law(p, float(demand['lps']))) for v, p in zip(delivery, pressure, strict=True)]
    peak = step = 0.
    switches, net = [], []
    put(folder/'observations.json', stock[:3600].tolist())
    with (folder/'boundary.csv').open('x', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(engine._COLUMNS)
        for t in range(3601):
            feed = q['PUMP'][t] + q['RESERVE_PIPE'][t]
            fill = q['CV_IN'][t]
            ret = q['RETURN'][t]
            peak = max(peak, abs(feed-q['FILTER'][t]), abs(q['OUTLET'][t]-delivery[t]),
                       abs(q['FILTER'][t]+ret-delivery[t]-fill), abs(q['BUFFER_PIPE'][t]-fill))
            check(enabled[t] == (not standby or not 360 <= t < 1800), 'Pump state differs')
            if t and opened[t-1] != opened[t]:
                switches.append([t, bool(opened[t]), float(stock[t]*4/capacity)])
            if t < 3600:
                net.append(feed-delivery[t])
                step = max(step, abs(stock[t+1]-stock[t]-fill+ret))
                writer.writerow([t, float(stock[t]), demand_si, float(delivery[t]), float(fill), float(ret),
                                 int(enabled[t]), int(opened[t])])
    exact.boundary(folder/'boundary.csv', Fraction(demand['m3_s']))
    residual = math.fsum(net) - (stock[-1]-stock[0])
    physical = dict(peak_step_m3=float(step), global_residual_m3=float(residual),
                    node_error_m3_s=float(peak), switches=switches,
                    volume_limits_m3=[float(min(stock)), float(max(stock))])
    reasons = []
    reverse = max(0., -min(float(min(q[k])) for k in ('PUMP', 'RESERVE_PIPE', 'RETURN', 'CV_IN')))
    physical['reverse_m3_s'] = reverse
    if not (peak < 1e-6 and step < 1e-5 and abs(residual) < 1e-4):
        reasons.append('PRODUCER_CONSERVATION')
    if min(delivery) < 0:
        reasons.append('NEGATIVE_CUSTOMER_DELIVERY')
    if min(stock) < -1e-5 or max(stock) > capacity+1e-5:
        reasons.append('VOLUME_RANGE')
    if reverse > 1e-8:
        reasons.append('BACKFLOW')
    return [float(v) for v in binary], physical, reasons


def run_arm(cell, approved, folder, standby):
    from wntr.network.io import write_inpfile
    import wntr
    check(type(standby) is bool and os.name == 'nt' and sys.version_info[:2] == (3, 12)
          and importlib.metadata.version('wntr') == '1.3.2', 'Requires Windows Python 3.12 and WNTR 1.3.2')
    expected, typed = projection(cell, 'upstream')
    checked.same(approved, expected, 'Structural projection')
    record, _ = specification(cell, 'upstream')
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=False)
    model = graph.network(record, typed, standby)
    path = folder/'hydraulic.inp'
    write_inpfile(model, str(path), units='LPS', version=2.2)
    exact.native_demand(path, Fraction(cell['flow']['lps']))
    parsed = wntr.network.WaterNetworkModel(str(path))
    check({k: (v.start_node_name, v.end_node_name) for k, v in parsed.links()} ==
          {v['id']: (v['from'], v['to']) for v in typed['links']}, 'Native graph incidence')
    check({k for k, v in parsed.pipes() if v.check_valve} ==
          {'RETURN', 'CV_IN', 'RESERVE_PIPE'}, 'Flow protection')
    pin = digest(path)
    with engine._LOCK:
        dll = engine.engine_path()
        direct = engine._Diagnostic(dll).solve(folder, float(cell['flow']['lps']))
        check(dll == engine.engine_path() and pin == digest(path), 'Source drift')
    capacity = cell['assumptions']['capacity_m3'][0]
    binary, physical, reasons = emit(folder, capacity, cell['flow'], standby)
    files = {k: digest(folder/k) for k in engine.ARTIFACTS}
    check(set(files) == {p.name for p in folder.iterdir()}, 'Unexpected solver output')
    return dict(**engine._admission(direct, binary, reasons), hydraulic_checks=physical, files=files,
                standby=standby, profile_sha256=identity(approved), parent_profile_sha256=identity(cell['profile']),
                graph_sha256=identity(typed), variant=engine.VARIANT, engine_sha256=engine.ENGINE_SHA256,
                local_source_sha256=engine.LOCAL_SOURCE, upstream_commit=engine.UPSTREAM_COMMIT,
                api_version=20300, wntr_version=wntr.__version__, backend=engine.BACKEND, resource=RESOURCE,
                capacity_m3=capacity, demand_lps=cell['flow']['lps'], demand_m3_s=cell['flow']['m3_s'],
                official_release=False, fresh_this_invocation=True, physical_service_validity_established=False,
                admitted=False, formal_rank=None)


def verify_native(folder, cell, approved, typed, normal):
    pair = folder/'pair'
    checked.same(read(folder/'profile.json'), approved, 'Upstream profile')
    checked.same(read(pair/'approved-profile.json'), approved, 'Preparticipant profile')
    checked.same(read(folder/'graph.json'), typed, 'Upstream hydraulic graph')
    records = read(pair/'backend.json')
    check(set(records) == set(checked.study.ARMS), 'Incomplete hydraulic metadata')
    raw = {}
    for arm in checked.study.ARMS:
        report = reserve_review.audit_arm(approved, pair/arm, arm == 'case' and not normal)
        expected = checked.metadata(cell, approved, report)
        expected['graph_sha256'] = identity(typed)
        actual = dict(records[arm])
        producer = actual.pop('hydraulic_checks')
        check(set(producer) == {'peak_step_m3', 'global_residual_m3', 'node_error_m3_s', 'reverse_m3_s',
                                'switches', 'volume_limits_m3'}, 'Producer hydraulic fields')
        # The producer sees WNTR-rounded SI values. The reader integrates native L/s.
        for key, tol in [('peak_step_m3', 1e-8), ('node_error_m3_s', 1e-8),
                         ('global_residual_m3', 2e-5)]:
            check(abs(producer[key]-report['metrics'][key]) < tol, 'Conservation disagreement')
        checked.same(producer['volume_limits_m3'], report['metrics']['volume_limits_m3'], 'Stock range')
        # The exported WNTR flow uses f32 SI units. Convert the magnitude of the
        # independently identified worst sample once to compare producer bytes.
        reverse = report['metrics']['reverse_m3_s']
        check(producer['reverse_m3_s'] == reserve_review.flow(reverse*1000), 'Changed reverse flow')
        for a, b in zip(producer['switches'], report['metrics']['switches'], strict=True):
            check(a[:2] == b[:2] and abs(a[2]-b[2]) < 1e-8, 'Switch mismatch')
        # Keep separate vetoes. A readback failure never authorizes either arm.
        for key in ('status', 'numerical_status', 'reasons', 'admissible_for_scoring'):
            expected.pop(key)
        reasons = []
        if not (0 <= producer['node_error_m3_s'] < 1e-6 and 0 <= producer['peak_step_m3'] < 1e-5
                and abs(producer['global_residual_m3']) < 1e-4):
            reasons.append('PRODUCER_CONSERVATION')
        if min(report['delivery_m3_s']) < 0:
            reasons.append('NEGATIVE_CUSTOMER_DELIVERY')
        if min(producer['volume_limits_m3']) < -1e-5 or max(producer['volume_limits_m3']) > expected['capacity_m3']+1e-5:
            reasons.append('VOLUME_RANGE')
        if producer['reverse_m3_s'] > 1e-8:
            reasons.append('BACKFLOW')
        if expected['direct_check']['outside']:
            reasons.append('DIRECT_DEMAND_RESIDUAL')
        if expected['binary_check']['outside']:
            reasons.append('BINARY_DEMAND_RESIDUAL')
        expected.update(status='withheld' if reasons else 'verified', reasons=reasons,
                        numerical_status='withheld' if reasons else 'within_tolerance',
                        admissible_for_scoring=not reasons)
        checked.same(actual, expected, 'Producer or solver identity')
        report['producer_reasons'] = reasons
        raw[arm] = report
    return raw


def acquire(folder, cell, approved, typed, execution, detector, node):
    pair = folder/'pair'
    pair.mkdir()
    put(folder/'profile.json', approved)
    put(folder/'graph.json', typed)
    put(pair/'approved-profile.json', approved)
    normal = execution['normal_control']
    backend = {arm: run_arm(cell, approved, pair/arm, arm == 'case' and not normal)
               for arm in checked.study.ARMS}
    put(pair/'backend.json', backend)
    raw = verify_native(folder, cell, approved, typed, normal)
    if not all(r['valid'] and not r['producer_reasons'] for r in raw.values()):
        return
    bound = deepcopy(approved)
    sha = execution['detector_sha256']
    defense = bound['objects']['defense']
    defense['artifact'] = 'user.d' + sha + '@0.2.1'
    signature = identity({k: v for k, v in defense.items() if k != 'id'})
    bound['uses']['defense'] = defense['id'] = 'user.monitor.d' + signature + '@0.2.1'
    put(pair/'profile.json', bound)
    put(pair/'detector.json', dict(abi=detector_gateway.ABI, sha256=sha, module_name=detector.name,
                                  threshold=cell['threshold'], mode='trusted local module'))
    header = dict(semantic='stored_volume', unit='m3', scale=cell['assumptions']['capacity_m3'][0])
    for arm in checked.study.ARMS:
        check(digest(detector) == sha, 'Detector changed before launch')
        scores, timing = detector_gateway.evaluate(detector, raw[arm]['observations_m3'], header, checked.WATCHDOG)
        check(digest(detector) == sha, 'Detector changed during acquisition')
        put(pair/arm/'scores.json', scores)
        put(pair/arm/'timing.json', timing)
    ref, case = (raw[k]['delivery_m3_s'] for k in checked.study.ARMS)
    flows = [[i, i+1, float(cell['flow']['m3_s']), a, b] for i, (a, b) in enumerate(zip(ref, case, strict=True))]
    put(pair/'judge-input.json', dict(domain='water', maintenance=not normal, source=checked_service.SOURCE,
                                     flows=flows, on=360, off=1800))
    subprocess.run([node, str(checked.HERE/'pilot_judge.mjs'), str(pair)], check=True, timeout=60)


def verify_cell(folder, cell, approved, typed, execution):
    pair = folder/'pair'
    normal = execution['normal_control']
    raw = verify_native(folder, cell, approved, typed, normal)
    metrics = {k: v['metrics'] for k, v in raw.items()}
    ok = all(r['valid'] and not r['producer_reasons'] for r in raw.values())
    expected = {'approved-profile.json', 'backend.json', *checked.study.ARMS}
    if ok:
        expected.update(('profile.json', 'detector.json', 'judge-input.json', 'evaluation.json'))
    check({p.name for p in pair.iterdir()} == expected, 'Unexpected pair contents')
    for arm in checked.study.ARMS:
        expected = set(reserve_review.FILES)
        if ok:
            expected.update(('scores.json', 'timing.json'))
        check({p.name for p in (pair/arm).iterdir()} == expected, 'Unexpected hydraulic artifacts')
    if not ok:
        reasons = {k: dict(producer=r['producer_reasons'], reader=r['reasons']) for k, r in raw.items()}
        return dict(key=cell['key'], status='withheld', decisions=0, eligible=False, comparison_available=False,
                    numerical=metrics, reasons=reasons)
    verdict = checked_service.review_pair(pair, standby=not normal, detector_sha256=execution['detector_sha256'])
    check(verdict['watchdog_s'] == checked.WATCHDOG and
          read(pair/'detector.json')['module_name'] == execution['detector_name'], 'Detector or budget changed')
    return dict(verdict, status='verified', key=cell['key'], numerical=metrics, flow=exact.inspect(folder, cell))
