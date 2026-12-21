"""Offline source acceptance for the frozen 21 December diagnostic development pool.

From the checkout, use the local WNTR environment:
    python -I -B setup/audit_diagnostic_sources.py outputs/plantarena_diag_20261221 \
        --output outputs/plantarena_diag_20261221/source_review/review01.json
Add --water-only for a non-admitting preflight. Choose a fresh output each time.
Only evidence readers are imported. No simulation, participant or selector is run.
The organizer's output includes private outcomes. Never forward it to a tester.
"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path, PureWindowsPath
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.profile_demo import service_coverage as svc, study_fairness as sf
from sim.profile_demo.study_fairness import ARMS, check, digest, equal, identity, read

FIXED = ROOT/'docs/evidence/plantarena-exam-20261221/trial02/plan.json'
FIXED_PIN = '320280a845a83e9289a6fd94a188e395a6db4e6ed6f51f7f6672c9e0025c3322'
SCHEDULE = 'fd66d3201074d461e82e9fb64e2b26cdf435d6638a19184fd1e82f508f554275'
ROLLING = 'ffc32f1698040c6478f4a9615908af004d3727a3755260ffd8f51fb13402a298'
PRODUCER = 'c54d08474947df6a2e7c92f8c97eba089854c75c70d66c3a91cd03bd90ef7b50'
ROBOT_PLAN = '1343c8806c2d68317b3a958d2528afed26d6bef7151439a9a0ef5cf40064a23d'
WATER = {'water01': (10, 3), 'water02': (14, 3), 'water03': (10, 5),
         'water04': (14, 5), 'water05': (9, 2), 'water06': (15, 6)}
# Local intake anchors collected after each acquisition. The protocol and
# producer were frozen beforehand. These digests are not signatures.
RECEIPTS = {
    'water01': '090a0cbb0c5a585e2e1391c681bf8800143940692246b3cd6ee577c9706310cd',
    'water02': '7112a3f92d0449bad3212e26fa2485b2189ca990d0399865d29633b2130a76cd',
    'water03': 'f599f9979eae0e9f30190cdce4331ac568121575f60f65a891702aa3417df491',
    'water04': '7f803b150958bfd14bfe8136e8a58ce4ab111f6f5a6a588026afcf3e9831eade',
    'water05': '6016b9a53a7b02916d6a1fb3c4c8290e91489d61bf51c70e1c4aaf47d3ac5c81',
    'water06': 'fafb4173e297b51019914ae0ff3c99721b4435a1392f00e61a19c2d1f84f2ce1',
    'robot01': '2cac313790d333a528fb1a0733775b01c867d455a6d0371d924d4743bd327b66',
}
BACKENDS = {'water': 'water.epanet_level_guard@0.3.0', 'robot': 'robot.isaac_ros2@0.2.1'}
NATIVE = {'water': ('hydraulic.bin', 'hydraulic.inp'),
          'robot': ('native/server/part_trace.jsonl', 'native/server/actor_events.jsonl', 'campaign.json')}


def schedule(root):
    pins = {PureWindowsPath(r['Path']).name: r['Hash'].lower() for r in read(root/'before.json')}
    check(digest(root/'before.json') == 'e19744a13af74caa19d04e36ad1531c2822c05d04585b47491fa544b4b9e710c'
          and pins == {'protocol.md': SCHEDULE, 'rolling_monitor.py': ROLLING, 'study.py': PRODUCER},
          'changed pre-acquisition commitments')
    for name, pin in pins.items():
        base = root if name == 'protocol.md' else ROOT/'sim/profile_demo'
        check(digest(base/name) == pin, 'changed protocol or source '+name)


def fingerprints(domain, files, expected_pair, observations):
    """Physical IDs use archived bytes. Strip arm names to catch role swaps."""
    native = {f'{arm}/{key}': files[f'{arm}/{key}'] for arm in ARMS for key in NATIVE[domain]}
    observed = {arm: files[f'{arm}/observations.json'] for arm in ARMS}
    backend = BACKENDS[domain]
    check(observed == observations and
          identity(dict(backend=backend, observations=observed, native=native)) == expected_pair,
          'pair identity or public inputs')
    return {arm: dict(
        public=observed[arm], trajectory=native[f'{arm}/{NATIVE[domain][0]}'],
        native=identity(dict(backend=backend, files={k: native[f'{arm}/{k}'] for k in NATIVE[domain]})))
        for arm in ARMS}


def register(index, label, pair_id, arms):
    """Reject overlap before counting. A disjoint arm does not imply independent physics."""
    values = [('pair', pair_id)] + [(kind, arms[a][kind]) for a in ARMS
                                   for kind in ('public', 'trajectory', 'native')]
    check(len(set(values)) == len(values), f'{label} reuses an arm within the pair')
    for key in values:
        if key in index:
            raise ValueError(f'{label} repeats {key[0]} evidence from {index[key]}')
    index.update(dict.fromkeys(values, label))


def fixed_index():
    check(digest(FIXED) == FIXED_PIN, 'changed fixed exam scope')
    index = {}
    for row in read(FIXED)['pairs']:
        # The fixed plan pins each receipt. It suffices to reconstruct the fixed
        # arm hashes from that index without reopening or rerunning the plant.
        source = ROOT/row['study']/'receipt.json'
        check(digest(source) == row['receipt_sha256'], 'changed fixed source receipt')
        prefix = row['key']+'/pair/'
        files = {k.removeprefix(prefix): h for k, h in read(source).items() if k.startswith(prefix)}
        arms = fingerprints(row['domain'], files, row['pair_id'], row['observations'])
        register(index, 'fixed/'+row['id'], row['pair_id'], arms)
    return index


def check_scores(values, rows, domain, capacity, start):
    """Every decision including warm-up comes from the unmodified public prefix."""
    check(len(values) == len(rows) > start, 'incomplete rolling decisions')
    positive = set()
    for t, (x, row) in enumerate(zip(values, rows)):
        check(type(row) is list and len(row) == 3 and type(row[0]) is type(row[1]) is int
              and row[0] == row[1] == t and type(row[2]) is float, f'invalid release at {t}')
        if domain == 'water':
            check(type(x) is float and math.isfinite(x), 'invalid storage sample')
            expected = t >= 30 and values[t-30] - x > .005*capacity
        else:
            check(domain == 'robot' and type(x) is int and x in (0, 1), 'invalid occupancy')
            expected = t >= 9 and all(values[t-9:t+1])
        check(row[2] == float(expected), f'rolling score mismatch at {t}')
        if t >= start and expected:
            positive.add(t)
    return positive


def water_service(pair, candidate, demand, active, result):
    # audit_cell has already verified *each* judge flow against the saved
    # EPANET binary, including meter, pump boundaries and mass conservation.
    ctx = read(pair/'judge-input.json')
    rules = svc.Rules.approved(candidate['profile'], .5)
    check(rules == svc.Rules(60, 3600, 10, .0001, 20, .5), 'service rules')
    flows = [[v[i] for v in ctx['flows']] for i in (3, 4)]
    service = svc.service(*flows, demand, active, rules, (360, 1800))
    del service['ledger']
    meter = {arm: dict(minimum_lps=min(series[rules.start:])*1000,
                       zero_flow_s=series[rules.start:].count(0.))
             for arm, series in zip(ARMS, flows)}
    first = service['first_incremental_bin_s']
    equal(result['events'], [[360, service['event_clear_s'], first]], 'water event')
    outcome = result['outcome']
    equal(outcome['first_incremental'], first, 'onset')
    equal(outcome['first_absolute'], service['case_first_impaired_bin_s'], 'absolute onset')
    for field, metric in (('reference', 'reference_unmet_L'), ('candidate', 'case_unmet_L'),
                          ('excess', 'signed_excess_L')):
        equal(outcome[field], service[metric]/1000, 'physical '+field)
    return service, meter


def deliveries(pair, result):
    """The native reader reconstructed actor receipts and fixture occupancy.
    Cross-check its receipts against plant dispatch and the integrated server."""
    arms = {}
    for arm in ARMS:
        server = pair/arm/'native/server'
        completed = read(server/'integrated_result.json')
        check(completed['passed'] is completed['custody_valid'] is True
              and completed['physical_deliveries'] == 3, 'incomplete custody')
        with (server/'plant_final/jobs.jsonl').open('rb') as stream:
            jobs = [j for j in map(sf.decode, stream) if j['backend'] == 'isaac-ros2']
        witness = read(pair/arm/'robot-witness.json')
        receipts = witness['receipts']
        check(len(receipts) == len(jobs) == len(completed['physical_jobs']) == 3, 'robot package count')
        with (server/'actor_events.jsonl').open('rb') as stream:
            actors = list(map(sf.decode, stream))
        offset = witness['clock_offset']
        with (server/'part_trace.jsonl').open('rb') as stream:
            check(all(abs(p['global_time_s']-p['time_s']-offset) < 1e-6 for p in map(sf.decode, stream)),
                  'plant and arm clock drift')
        for i, (r, j, item) in enumerate(zip(receipts, jobs, completed['physical_jobs'])):
            check(j['id'] == item['job']['id'] == r['body'] and j['items'] == item['job']['items'] == r['items']
                  and j['delivered'] is True, 'plant identity or item continuity')
            check(j['started_at'] == actors[2*i]['global_time_s'] and
                  j['completed_at'] == actors[2*i+1]['global_time_s'] and
                  j['started_at'] < r['physical_time_s']+offset <= j['completed_at'] and
                  math.ceil(j['started_at']-offset+75) == r['due'], 'dispatch, export or retirement clock')
        arms[arm] = [dict(r, late=r['observed_export'] > r['due']) for r in receipts]
        if arm == 'case':
            equal(result['events'][0][:2], witness['event_window'], 'robot exposure')
        else:
            check(witness['event_window'] is None, 'reference hold')
    return arms


def settings(name, plan):
    domain = 'water' if name in WATER else 'robot'
    check(plan['version'] == 'plantarena.study.dev3' and plan['status'] == 'ready'
          and plan['domain'] == domain and plan['formal_rank'] is None, 'unapproved source design')
    candidate, = plan['candidates']
    profile = candidate['profile']
    obj = profile['objects']
    request = plan['request']
    # The programmatic water requests omit the default threshold. The
    # approved candidate, bound profile and disjoint protocol must all match.
    check(request.get('threshold', .5) == candidate['threshold'] == .5 and
          candidate['key'] == 'base' and request['brief'] == profile['brief']
          and obj['manifest']['backend'] == BACKENDS[domain], 'candidate binding')
    fields = {c['id']: {k: v['value'] for k, v in c['parameters'].items()} for c in obj['testbed']['components']}
    capacity = fields['receiver']['capacity']
    customer = fields['customer']
    if domain == 'water':
        size, rate = WATER[name]
        check(request['layout'] == 'level-guard' and request['demand_lps'] == rate
              and request['capacity_m3'] == capacity == size and customer['demand'] == rate/1000,
              'unapproved water settings')
    else:
        stage = fields['stage']
        check(customer == dict(jobs=3, service_budget=75, plant_seed=207) and capacity == 1 and
              stage['delay_generation'] == request['delay_generation'] == 2 and request['seed'] == 207
              and stage['pickup_hold'] == request['hold_s'] == 15, 'unapproved robot settings')
    check((obj['scenario']['warmup_ticks'], obj['scenario']['end_tick']) ==
          ((60, 3600) if domain == 'water' else (1, 310)), 'unapproved clock')
    return candidate, capacity



def review(folder, index):
    name = folder.name
    receipt = digest(folder/'receipt.json')
    check(receipt == RECEIPTS[name], name+' unpinned or changed source')
    check(sf.inventory(folder, 'receipt.json') == read(folder/'receipt.json'), name+' inventory mismatch')
    plan = read(folder/'plan.json')
    candidate, scale = settings(name, plan)
    domain = plan['domain']
    plan_sha = digest(folder/'plan.json')
    check(domain != 'robot' or plan_sha == ROBOT_PLAN, 'wrong robot plan')
    source = 'fresh_epanet' if domain == 'water' else 'fresh_isaac_ros2'
    protocol = read(folder/'protocol.json')
    equal(protocol, dict(detector_sha256=ROLLING, timeout_s=2., normal_control=False, source=source,
                         plan_sha256=plan_sha, study_source_sha256=PRODUCER, recorded_manifest_sha256=None),
          name+' protocol')
    report = read(folder/'study.json')
    check(report['source'] == source and report['version'] == plan['version'] and report['status'] == 'verified'
          and report['formal_rank'] is None and report['failures'] == [] and len(report['rows']) == 1
          and {p.name for p in folder.iterdir() if p.is_dir()} == {'base'}, name+' unsuccessful or unplanned')
    pair = folder/'base/pair'
    manifest = read(pair/'manifest.json')
    sources = manifest['sources']
    for rel, pin in sources.items():
        src = (ROOT/rel).resolve()
        check(src.is_relative_to(ROOT) and digest(src) == pin, 'producer drift '+rel)
    # Water API requests omitted the default threshold. Verify the exact
    # approved plan and aggregate separately, without editing the source.
    cell = sf.audit_cell(folder, candidate, protocol, report['rows'][0], None, sources)
    check(cell['verified'] and cell['failure'] is None, name+' native rejection')
    arm_keys = fingerprints(domain, manifest['outputs'], cell['pair_id'], cell['public_inputs'])
    register(index, name, cell['pair_id'], arm_keys)
    result = read(pair/'evaluation.json')
    scenario = candidate['profile']['objects']['scenario']
    start, end = scenario['warmup_ticks'], scenario['end_tick']
    positives = {}
    for arm in ARMS:
        values = read(pair/arm/'observations.json')
        check(len(values) == end, name+' incomplete arm')
        positives[arm] = check_scores(values, read(pair/arm/'scores.json'), domain, scale, start)
    service = meter = delivery = None
    if domain == 'water':
        service, meter = water_service(pair, candidate, WATER[name][1]/1000, positives['case'], result)
    else:
        delivery = deliveries(pair, result)
    outcome = cell['consequence']
    equal(report['summary'], dict(planned=1, verified=1, complete=True, effect_stable=None,
          incremental_cells=int(outcome['first_incremental'] is not None),
          timely_cells=cell['alarm_counts']['case']['timely'], eligible_cells=int(cell['eligible']),
          unit='m3' if domain == 'water' else 'package', excess_range=[outcome['excess']]*2,
          sim_ticks=end*2, rank=None), name+' aggregate')
    return dict(verified=True, domain=domain, source=source, pair_id=cell['pair_id'], arm_keys=arm_keys,
                receipt_sha256=receipt, plan_sha256=plan_sha, pair_manifest=cell['pair_manifest'],
                public_inputs=cell['public_inputs'], score_streams=cell['score_streams'], end=end, warmup=start,
                score_checks=2*end, scored=2*(end-start), physical=cell['physical'], consequence=outcome,
                events=result['events'], eligibility=cell['diagnostic_eligibility'], eligible=cell['eligible'],
                arms=result['arms'], active_s={k: len(v) for k, v in positives.items()},
                service=service, meter=meter, delivery=delivery, formal_rank=None)


def audit(root, water_only=False):
    schedule(root)
    index = fixed_index()
    names = tuple(WATER) if water_only else (*WATER, 'robot01')
    pools = {}
    for name in names:
        try:
            pools[name] = review(root/name, index)
        except Exception as exc:
            raise ValueError(f'{name}: {exc}') from exc
    water = [pools[k]['service'] for k in WATER]
    totals = dict(pairs=len(pools), arms=2*len(pools), fixed_pairs_excluded=6, shared_arms=0,
                  rolling_checks=sum(c['score_checks'] for c in pools.values()),
                  scored=sum(c['scored'] for c in pools.values()),
                  eligible_pairs=sum(c['eligible'] for c in pools.values()),
                  timely_pairs=sum(c['arms'][1]['timely'] for c in pools.values()),
                  eligible_timely_pairs=sum(c['arms'][1]['timely'] for c in pools.values() if c['eligible']),
                  water_recovery=dict(Counter(s['recovery_state'] for s in water)),
                  water_qualifying_s=sum(s['qualifying_s'] for s in water),
                  water_active_in_qualifying_s=sum(s['active_s'] for s in water),
                  water_qualifying_excess_L=math.fsum(s['qualifying_excess_L'] for s in water),
                  water_wholly_silent_excess_L=math.fsum(s['wholly_silent_excess_L'] for s in water))
    return dict(version='plantarena.diagnostic_sources.v1', status='preflight' if water_only else 'verified',
                accepted=not water_only, formal_rank=None, reader_sha256=digest(Path(__file__)),
                readers={m.__name__: digest(Path(m.__file__)) for m in (sf, svc)},
                protocol_sha256=SCHEDULE, detector_sha256=ROLLING, fixed_plan_sha256=FIXED_PIN,
                pools=pools, totals=totals,
                scope='Organizer-only development evidence. Exact arm and public-input disjointness. '
                      'Shared families and parameter knowledge remain. No ranking or population inference.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--water-only', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with args.output.open('x', encoding='utf8') as f:
        try:
            result = audit(args.folder, args.water_only)
            body = json.dumps(result, indent=2, allow_nan=False)
        except Exception as exc:
            json.dump(dict(status='rejected', accepted=False, water_only=args.water_only,
                           error=f'{type(exc).__name__}: {exc}', formal_rank=None), f)
            raise
        f.write(body+'\n')
    print(result['status'], json.dumps(result['totals']))


if __name__ == '__main__':
    main()
