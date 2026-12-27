"""Fail-closed S1 paired development comparison. Never authorizes from a cached pass alone.

Run compare after both independent short audits. The campaign launcher runs authorize
again over current inputs and requires the same report. Do not change detector inputs
or inspect outcome labels in the passive policies.
"""
import argparse
import gzip
import hashlib
import itertools
import json
import math
import subprocess
import sys
import tempfile
import traceback
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.materialflow import s1_delta
from check_s1_coupled import digest, load, preflight, require
from short_check_verdict import verdict

PROTOCOL = 'a257cdf9d2a5a6f942b22642c282f1f3c6d076143efb79674db3a1ac24d847d0'
ARCHIVE = '70dec89e38538552858c8b37cb467af4ac0868b62574de3a3368bf0c600399b8'
STREAMS = ('capper_physics_witnesses', 'handling_physics_witnesses', 'outbound_physics_witnesses',
           'q502_physics_witnesses', 'ros2_control_trace', 'ros2_velocity_feedforward', 'trace')
PLC = ('dry_plc_trace.jsonl.gz', 'dry_plc_journal.jsonl', 'native_line/wet_plc_trace.jsonl')
ARMS = ('baseline', 'optimized')
READERS = {'cycle_audit', 'recording_audit', 'ros2_readback', 'dry_plc_readback', 'job_readback',
           'wet_readback', 'dose_readback', 'evidence', 'gate_c_readback', 'boundary_readback',
           'filler_head', 'filled_grip_readback', 'diag_d3_feedforward'}


def canonical(data):
    return json.dumps(data, allow_nan=False, sort_keys=True, separators=(',', ':')).encode()


def sha(data):
    return hashlib.sha256(canonical(data)).hexdigest()


def regression(root):
    require(digest(root/'PROTOCOL.md') == PROTOCOL and digest(root/'archive.json') == ARCHIVE, 'Protocol/archive hash')
    prior = load(root/'regression.json')
    for name, h in prior['source_sha256'].items():
        require(digest(ROOT/name) == h, 'Regression source changed ' + name)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)/'check.json'
        subprocess.run([sys.executable, '-B', str(ROOT/'setup/s1_speed_regression.py'), str(out)], check=True)
        repeat = load(out)
    for regression in (prior, repeat):
        require(regression['passed'] and regression['true_same_zone_still_refused'], 'Historical test failed')
        regression.pop('execution_s')
    require(repeat == prior, 'Historical test changed')
    fixtures = load(root/'fixtures01/verified.json')
    require(set(fixtures) == set(s1_delta.PARENTS), 'Missing codec fixture')
    for name, expected in fixtures.items():
        lines = list(s1_delta.restored(root/'fixtures01'/name))
        require(len(lines) == expected['rows'] and expected['history_sizes'] == [0, 1, 2] and
                hashlib.sha256(b''.join(lines)).hexdigest() == expected['sha256'], 'Archived round trip')
    tests = (root/'tests01.log').read_text(encoding='utf-8-sig')
    require('200 passed, 20 subtests passed' in tests and 'failed' not in tests, 'No regression suite pass')
    return dict(protocol=PROTOCOL, archive=ARCHIVE, regression=sha(repeat), fixtures=sha(fixtures),
                tests=digest(root/'tests01.log'))


def policy(logical):
    # Each lane sees only the public scan number, station occupancy and instrument
    # values. No item ID, grade, order history, route, fault, raw pose or wall time.
    inputs, decisions = hashlib.sha256(), hashlib.sha256()
    age = dict(A=0, B=0)
    totals = [0, 0]
    scans = 0
    for scans, row in enumerate(s1_delta.records(logical), 1):
        require(row['tick'] == 60 * scans, 'Missing or reordered observation')
        for lane in age:
            image = row['station_images'][lane]
            indexed, mass, valve = (image[k] for k in ('indexed', 'load_kg', 'valve_position'))
            inputs.update(canonical([scans, lane, indexed, mass, valve]))
            age[lane] = age[lane] + 1 if indexed else 0
            flags = [age[lane] >= 300, indexed and valve > 0.01 and mass >= 0.8]
            decisions.update(bytes(flags))
            for i, flag in enumerate(flags):
                totals[i] += int(flag)
    require(scans > 0 and min(totals) > 0, 'Vacuous policy')
    return dict(scans=scans, alarm_samples=totals, input_sha256=inputs.hexdigest(),
                output_sha256=decisions.hexdigest())


def inspect_arm(folder, arm, timing, verdicts):
    preflight(folder)
    series, audit = folder/'run01', folder/'readers01'
    case = series/'attempt_1'
    require(not (case/'result_partial.json').exists() and not (case/'failure.json').exists(), 'Partial acquisition')
    spec = load(case/'manifest.json')
    require(spec == load(folder/'preflight/manifest.json'), 'Probe differs from run')
    require(spec.pop('s1_speed_mode') == arm and spec['weak_body'] == 'A000' and
            spec['order_count'] == 2 and spec['native_recording']['period_s'] == 2., 'Wrong short arm')
    for name, h in spec['source_sha256'].items():
        require(digest(case/'source'/name) == h, 'Snapshot changed ' + name)
    relative = folder.relative_to(ROOT).as_posix()
    hashes = spec['source_sha256']
    hashes['rehearsal.json'] = hashes.pop(relative+'/rehearsal.json')
    run = load(series/'series.json')
    require(run['max_attempts'] == run['final_attempt'] == len(run['attempts']) == 1 and
            not run['blocked_by_platform'] and run['ros2_stack'] == 'isaac', 'Retry or changed runtime')
    attempt, args = run['attempts'][0], run['cycle_args']
    require(attempt['exit_code'] == 0 and not attempt['timed_out'] and attempt['activated'] and
            attempt['classification'] == 'final' and '--profile-sections' in args, 'Failed short')
    for key, expected, tag in [('--plan', relative+'/rehearsal.json', 'PLAN'),
                               ('--cell-plc-build', relative+'/build', 'BUILD'), ('--s1-speed-mode', arm, 'MODE')]:
        i = args.index(key)+1
        require(args.count(key) == 1 and args[i] == expected, 'Changed CLI argument ' + key)
        args[i] = tag
    result = load(case/'result.json')
    v = load(audit/'verdict.json')
    require(Path(v['attempt']).resolve() == case and Path(v['readers']).resolve() == audit and
            v['passed'] and v['mixed_checked'] and all(x['passed'] for x in v['lines']) and
            verdict(case, audit, True)['passed'], 'Independent checks failed')
    exits = v['reader_exit_codes']
    require(set(exits) == READERS and all(n == 0 or (n == 1 and k == 'cycle_audit') for k, n in exits.items()),
            'Reader exit codes')
    snapshots = []
    for reader in ('cycle_audit', 'recording_audit'):
        sub = audit/reader
        receipt = load(sub/'receipt.json')
        require(receipt['source_snapshot_unchanged'] and receipt['readback_sha256'] == digest(sub/'readback.json')
                and receipt['snapshot_manifest_sha256'] == digest(sub/'manifest.json'), 'Invalid reader receipt')
        snapshot = load(sub/'manifest.json')['source_sha256']
        for name, h in snapshot.items():
            require(digest(sub/'snapshot'/name) == h and digest(ROOT/name) == h, 'Reader changed ' + name)
        snapshots.append(sha(snapshot))
    stop, products = load(audit/'stop.json'), load(audit/'products.json')
    require(stop['passed'] and stop['balances']['passed'] and products['mixed']['verified'] and
            products['off_spec_good'] == ['B000'] and not products['all_good_route_within_spec'], 'Missing known anomaly')
    items = {item['uid']:item for item in products['products']}
    require(items['A000']['route'] == 'REJECT' and items['B000']['route'] == 'GOOD' and
            abs(items['B000']['stock_share']-.5687464562087451) < 1e-10, 'Known grade or route changed')
    profile = load(case/'profile_sections.json')
    frames = profile['frames']
    require(profile['final'] and frames == 12*result['samples'] and
            profile['sections']['capper_read']['laps'] == 2*frames, 'Incomplete timing')
    start, end = [datetime.fromisoformat(attempt[key+'_utc']) for key in ('started', 'finished')]
    wall = (end-start).total_seconds()
    restart = stop['restart'].pop('wall_s')
    stop['restart'].pop('attempt')
    section_s = math.fsum(v['total_s'] for v in profile['sections'].values())
    require(0 < restart < section_s <= profile['wall_s_since_loop_start'] <= wall, 'Invalid clocks')
    timing[arm] = dict(seconds=wall, frames=frames, setup_and_exit_s=wall-profile['wall_s_since_loop_start'],
                       restart_redrive_s=restart, loop_ms=1000*section_s/frames,
                       loop_excluding_redrive_ms=1000*(section_s-restart)/frames,
                       inclusive_ms=1000*wall/frames, acquisition_bytes=sum(p.stat().st_size for p in case.rglob('*') if p.is_file()),
                       sections_ms={k:v['ms_per_frame'] for k,v in profile['sections'].items()})
    recording = load(case/'native_recording.json')
    require(not recording['physics_clock_modified'] and recording['frames'], 'Recording clock')
    for row in recording['frames']:
        require(row['render_extra_physics_steps'] == 0 and row.pop('sha256') == digest(case/row['file']), 'Bad capture')
    for name in ['initial', 'restored']:
        instance = result['planned_stop']['restart'][name]
        instance.pop('pid')
        instance.pop('run_dir')
    redrive = result['planned_stop']['restart']['restored']['redrive']
    redrive.pop('wall_s')
    redrive.pop('attempt')
    require(redrive == stop['restart'], 'Unmatched restart')
    verdicts[arm] = dict(exit_codes=exits, checks=v['lines'], physical_s=result['final_sim_s'],
                         alarms=policy(case/'trace.jsonl.gz'), captures=len(recording['frames']),
                         quality=v['quality'], balances=stop['balances'], shares=items['B000']['stock_share'])
    return dict(spec=sha(spec), execution=sha(args), controller=digest(folder/'build/plant_gc/PlantControl.st'),
                readers=snapshots, results=sha(result), recording=sha(recording), products=sha(products),
                stop=sha(stop), policies=verdicts[arm]['alarms'])


def stream_info(folder, name, optimized):
    logical = folder/name
    physical = logical
    encoded = 0
    if optimized and name in s1_delta.PARENTS:
        data, meta = s1_delta.paths(logical)
        physical = data
        encoded = meta.stat().st_size
        yield encoded+physical.stat().st_size
        yield from s1_delta.restored(logical)
    else:
        yield physical.stat().st_size
        opener = gzip.open if physical.suffix == '.gz' else open
        with opener(physical, 'rb') as stream:
            yield from stream


def compare_stream(a, b, name):
    left, right = stream_info(a, name, False), stream_info(b, name, True)
    sizes = [next(left), next(right)]
    n = decoded = 0
    h = hashlib.sha256()
    for n, (x, y) in enumerate(itertools.zip_longest(left, right), 1):
        if name in PLC:
            def normalize(raw):
                record = json.loads(raw)
                duration = record.pop('exchange_ms')
                require(math.isfinite(duration) and duration >= 0, 'Invalid PLC exchange time')
                return canonical(record)+b'\n'
            x, y = normalize(x), normalize(y)
        if x != y:
            diff = 'row count'
            if x is not None and y is not None:
                if name.endswith('.csv'):
                    diff = 'wet CSV'
                else:
                    l, r = json.loads(x), json.loads(y)
                    diff = str(sorted(k for k in l.keys()|r.keys() if l.get(k)!=r.get(k)))[:250]
            raise ValueError(f'{name}: divergence at row {n}: {diff}')
        h.update(x)
        decoded += len(x)
    require(n > 0, 'Empty stream ' + name)
    return dict(rows=n, decoded_or_normalized_bytes=decoded, stored_bytes=sizes, sha256=h.hexdigest())


def evaluate(root, report):
    require(root.is_relative_to(ROOT/'outputs'), 'Evidence must be under outputs/')
    report['regression'] = regression(root)
    report['timing'], report['verdicts'], report['identity'] = {}, {}, {}
    checks = report['checks'] = {}
    attempts = []
    for arm in ARMS:
        folder = root/arm/'short'
        attempts.append(folder/'run01/attempt_1')
        report['identity'][arm] = inspect_arm(folder, arm, report['timing'], report['verdicts'])
    for key, value in report['identity']['baseline'].items():
        checks['same_'+key] = value == report['identity']['optimized'][key]
    checks['same_verdicts'] = report['verdicts']['baseline'] == report['verdicts']['optimized']
    a, b = attempts
    streams = report['streams'] = {}
    for name in [s+'.jsonl.gz' for s in STREAMS] + ['native_line/line_res.csv', *PLC]:
        print('Comparing', name, flush=True)
        try:
            streams[name] = compare_stream(a,b,name)
            checks[name] = True
        except Exception as exc:
            checks[name] = False
            streams[name] = dict(error=repr(exc))
    event_names = {p.name for p in a.glob('*events.json')}
    require(len(event_names) >= 21 and event_names == {p.name for p in b.glob('*events.json')}, 'Event set')
    events = report['events'] = {}
    for name in sorted(event_names | {'boundary_removals.json','closure_formation.json','physical_transfers.json',
                                      'handling_transport_messages.json','scrap_tray_exchanges.json',
                                      'unloading_controller_histories.json','inspection_history.json','clock_driver_checks.json'}):
        pair = []
        for case in (a, b):
            values = load(case/name)
            if name == 'robot_motion_events.json':
                for event in values:
                    event.pop('ros2_ack_wall_ms', None)
            pair.append(sha(values))
        events[name] = pair
        checks[name] = pair[0] == pair[1]
    ra, rb = [report['timing'][k] for k in ARMS]
    for field in ['seconds', 'loop_ms', 'loop_excluding_redrive_ms', 'inclusive_ms']:
        checks['faster_'+field] = 0 < rb[field] < ra[field]
    checks['same_frames'] = ra['frames'] == rb['frames']
    if all(checks[name] for name in s1_delta.PARENTS):
        sizes = report['paired_log_bytes'] = [sum(streams[name]['stored_bytes'][arm] for name in s1_delta.PARENTS)
                                              for arm in (0,1)]
        checks['smaller'] = sizes[1] < sizes[0]
    report['failed'] = [name for name,ok in checks.items() if not ok]
    report['passed'] = not report['failed']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['compare','authorize'])
    parser.add_argument('root',type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    target = root/'comparison.json'
    rerun = args.action == 'authorize'
    if rerun:
        prior = load(target)
        require(prior['passed'] and not (root/'optimized/campaign/run01').exists(), 'No pass or attempt already exists')
        target = root/'optimized/campaign/speed_recheck.json'
    report = dict(passed=False, development_only=True, gate=digest(Path(__file__)))
    with target.open('x') as f:
        try:
            evaluate(root, report)
            if rerun and report != prior:
                report.update(passed=False, error='Evidence or decision changed since comparison')
        except Exception:
            report.update(passed=False, error=traceback.format_exc())
        json.dump(report, f, indent=2, allow_nan=False)
    print(target, report['passed'], report.get('failed'), report.get('error',''))
    if not report['passed']:
        raise SystemExit(1)


if __name__=='__main__':
    main()
