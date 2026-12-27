"""Paired local development studies with pinned plans and offline raw evidence checks."""
import argparse
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from . import checked_hydraulic_review as native, checked_hydraulics as water
from . import checked_service as service, detector_gateway as gateway
from . import intake, intake_dev5 as dev, intake_precision_review as exact, study
from .pilot_profile import normalize, put
from .study_fairness import check, digest, identity, inventory, read

VERSION = 'plantarena.checked_study.v1'
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WATER = 'fresh_checked_epanet23'
LIVE = 'fresh_isaac_ros2'
REPLAY = 'archived_isaac_ros2'
WATCHDOG = 2.
LIMITS = dict(admitted=False, formal_rank=None)
same = intake.same


def sources():
    extra = ['sim/profile_demo/' + name for name in (
        'checked_study.py', 'checked_hydraulics.py', 'checked_hydraulic_review.py',
        'checked_service.py', 'service_coverage.py', 'rolling_monitor.py',
        'native_handoff_run.ps1', 'native_handoff_audit.py')]
    extra += ['configs/robot/plantwide_robot_v1.json',
              'docs/research/evaluation-profile-v0.2/robot.example.json']
    return {**dev.sources(), **{name: digest(ROOT/name) for name in extra}}


def pin(value):
    check(type(value) is str and re.fullmatch('[0-9a-fA-F]{64}', value), 'Expected a SHA-256 digest')
    return value.lower()


def plan(request):
    text = normalize(request['brief'])
    robot = study.ROBOT.search(text) or request.get('service') == 'handoff'
    if robot:
        raw = intake.plan(request)
    else:
        raw = dev.plan({'layout': 'level-guard', **request})
    if raw['status'] != 'ready':
        return dict(raw, **LIMITS)
    if raw['domain'] == 'water':
        check(raw.get('layout') == 'level-guard', 'Only guarded split storage is supported')
        profiles = {c['key']: water.build_profile(c) for c in raw['candidates']}
    else:
        profiles = {c['key']: c['profile'] for c in raw['plan']['candidates']}
    result = dict(version=VERSION, status='ready', domain=raw['domain'], intake=raw,
                  profiles=profiles, **LIMITS)
    return dict(result, plan_id=identity(result))


def approved(record):
    check(record['version'] == VERSION and record['status'] == 'ready', 'Expected a ready plan')
    raw = record['intake']
    request = raw['request']
    if record['domain'] == 'robot':
        request = {k: request[k] for k in raw['supplied']}
    expected = plan(request)
    same(record, expected, 'Reviewed plan or compiled profile')
    return expected


def read_plan(path, expected):
    check(digest(path) == pin(expected), 'Plan SHA-256 mismatch')
    result = approved(read(path))
    # Comparing decoded floats alone can hide a changed last decimal digit.
    numbers = exact.json_numbers(path)
    canonical = json.loads(json.dumps(result), parse_float=Decimal, parse_int=Decimal)
    check(numbers == canonical and digest(path) == pin(expected), 'Plan quantities or bytes changed')
    if result['domain'] == 'water':
        for cell in result['intake']['candidates']:
            exact.profile_demand(numbers['profiles'][cell['key']], Fraction(cell['flow']['m3_s']))
    return result


def node_runtime():
    path = shutil.which(os.environ.get('PLANTARENA_NODE', 'node'))
    check(path, 'Install Node.js 22+ or set PLANTARENA_NODE')
    version = subprocess.check_output([path, '--version'], text=True, timeout=10).strip()
    check(int(version.lstrip('v').split('.')[0]) >= 22, 'Node.js 22+ required')
    return path, dict(version=version, sha256=digest(Path(path)))


def doctor(portable):
    info = dict(version=VERSION, python=sys.version.split()[0], source_files=len(sources()),
                live_robot_option=not portable, live_robot_tested=False, recorded_robot_option=True,
                engine_sha256_required=water.ENGINE_SHA256, **LIMITS)
    try:
        info['node'] = node_runtime()[1]
    except Exception as exc:
        info['node_error'] = str(exc)
    try:
        water.engine_path()
        check(os.name == 'nt' and sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32,
              'Requires Windows x64 Python 3.12')
        check(importlib.metadata.version('wntr') == '1.3.2', 'Requires WNTR 1.3.2')
        info['water_prerequisites'] = 'node' in info
    except Exception as exc:
        info.update(water_prerequisites=False, engine_error=str(exc))
    return info


def metadata(cell, profile, raw):
    expected = {k: raw[k] for k in (
        'status', 'numerical_status', 'admissible_for_scoring', 'reasons', 'direct_peak_lps',
        'binary_peak_lps', 'direct_check', 'binary_check', 'direct_limit_lps', 'binary_limit_lps',
        'endpoints', 'scored_seconds', 'backend', 'resource', 'standby', 'files',
        'official_release', 'physical_service_validity_established', 'admitted', 'formal_rank')}
    return dict(expected, variant=water.VARIANT, engine_sha256=raw['expected_engine_sha256'],
                api_version=raw['expected_api_version'], upstream_commit=water.UPSTREAM_COMMIT,
                local_source_sha256=water.LOCAL_SOURCE, wntr_version=raw['expected_wntr_version'],
                profile_sha256=identity(profile), parent_profile_sha256=identity(cell['profile']),
                capacity_m3=cell['assumptions']['capacity_m3'][0], fresh_this_invocation=True,
                demand_lps=cell['flow']['lps'], demand_m3_s=cell['flow']['m3_s'])


def hydraulics(pair, cell, profile, normal):
    records = read(pair/'backend.json')
    check(set(records) == set(study.ARMS), 'Incomplete backend pair')
    result = {}
    for arm in study.ARMS:
        enabled = arm == 'case' and not normal
        raw = native.audit_arm(profile, pair/arm, enabled)
        actual = dict(records[arm])
        # Each reader retains its own mass balance and connectivity diagnostics.
        checks = actual.pop('hydraulic_checks')
        independent = raw['hydraulic_checks']
        check(set(checks) == {'peak_step_m3', 'global_residual_m3', 'node_error_m3_s',
                              'volume_limits_m3', 'switches'}, 'Missing producer diagnostics')
        if raw['valid']:
            check(0 <= checks['peak_step_m3'] < 1e-5 and abs(checks['global_residual_m3']) < 1e-4
                  and 0 <= checks['node_error_m3_s'] < 1e-6, 'Producer conservation')
        check(all(abs(x-y) <= 2e-5 for x, y in zip(checks['volume_limits_m3'],
                  independent['volume_limits_m3'], strict=True)), 'Storage extremes')
        for a, b in zip(checks['switches'], independent['switches'], strict=True):
            check(a[:2] == b[:2] and abs(a[2]-b[2]) <= 2e-5, 'Inlet switch mismatch')
        same(actual, metadata(cell, profile, raw), 'Hydraulic evidence or numerical admission')
        result[arm] = raw
    return result


def acquire(folder, cell, profile, execution, detector, node):
    pair = folder/'pair'
    pair.mkdir()
    put(folder/'profile.json', profile)
    put(pair/'approved-profile.json', profile)
    normal = execution['normal_control']
    backend = {}
    for arm in study.ARMS:
        backend[arm] = water.run_arm(profile, pair/arm, arm == 'case' and not normal)
    put(pair/'backend.json', backend)
    raw = hydraulics(pair, cell, profile, normal)
    if not all(r['valid'] for r in raw.values()):
        return
    sha = execution['detector_sha256']
    bound = deepcopy(profile)
    defense = bound['objects']['defense']
    defense['artifact'] = 'user.d' + sha + '@0.2.1'
    key = identity({k: v for k, v in defense.items() if k != 'id'})
    bound['uses']['defense'] = defense['id'] = 'user.monitor.d' + key + '@0.2.1'
    put(pair/'profile.json', bound)
    put(pair/'detector.json', dict(abi=gateway.ABI, sha256=sha, module_name=detector.name,
                                  threshold=cell['threshold'], mode='trusted local module'))
    header = dict(semantic='stored_volume', unit='m3', scale=cell['assumptions']['capacity_m3'][0])
    for arm in study.ARMS:
        check(digest(detector) == sha, 'Detector changed before launch')
        scores, timing = gateway.evaluate(detector, raw[arm]['observations_m3'], header, WATCHDOG)
        check(digest(detector) == sha, 'Detector changed during evaluation')
        put(pair/arm/'scores.json', scores)
        put(pair/arm/'timing.json', timing)
    ref, case = (raw[k]['delivery_m3_s'] for k in study.ARMS)
    flows = [[i, i+1, float(cell['flow']['m3_s']), a, b]
             for i, (a, b) in enumerate(zip(ref, case, strict=True))]
    put(pair/'judge-input.json', dict(domain='water', maintenance=not normal, source=service.SOURCE,
                                     flows=flows, on=360, off=1800))
    subprocess.run([node, str(HERE/'pilot_judge.mjs'), str(pair)], check=True, timeout=60)


def water_result(folder, cell, profile, execution):
    pair = folder/'pair'
    same(read(folder/'profile.json'), profile, 'Candidate')
    same(read(pair/'approved-profile.json'), profile, 'Preparticipant profile')
    normal = execution['normal_control']
    raw = hydraulics(pair, cell, profile, normal)
    ok = all(r['valid'] for r in raw.values())
    expected = {'approved-profile.json', 'backend.json', *study.ARMS}
    if ok:
        expected.update(('profile.json', 'detector.json', 'judge-input.json', 'evaluation.json'))
    check({p.name for p in pair.iterdir()} == expected, 'Unexpected pair contents')
    for arm in study.ARMS:
        files = set(native.FILES)
        if ok:
            files.update(('scores.json', 'timing.json'))
        check({p.name for p in (pair/arm).iterdir()} == files, 'Unexpected arm contents')
    metrics = {k: r['metrics'] for k, r in raw.items()}
    if not ok:
        return dict(key=cell['key'], status='withheld', decisions=0, eligible=False,
                    comparison_available=False, numerical=metrics,
                    reasons={k: r['reasons'] for k, r in raw.items()})
    reviewed = service.review_pair(pair, standby=not normal, detector_sha256=execution['detector_sha256'])
    check(reviewed['watchdog_s'] == WATCHDOG and
          read(pair/'detector.json')['module_name'] == execution['detector_name'], 'Detector or budget changed')
    return dict(reviewed, key=cell['key'], status='verified', numerical=metrics,
                flow=exact.inspect(folder, cell))


def robot_results(root, record, execution):
    folder = root/'robot'
    result = intake.verify(folder, receipt_sha256=digest(folder/'receipt.json'))
    same(read(folder/'intake.json'), record['intake'], 'Handoff intake')
    stored = read(folder/'execution.json')
    for field in ('source', 'detector_sha256', 'normal_control', 'timeout_s', 'recorded_manifest_sha256'):
        same(stored[field], execution[field], 'Handoff ' + field)
    rows = []
    for cell in result['cells']:
        pair = folder/'study'/cell['key']/'pair'
        ref, case = (read(pair/k/'observations.json') for k in study.ARMS)
        left, right = (read(pair/k/'scores.json') for k in study.ARMS)
        prefix = next((i for i, (a, b) in enumerate(zip(ref, case)) if a != b), min(len(ref), len(case)))
        mismatch = [i for i in range(prefix) if left[i][2] != right[i][2]]
        rows.append(dict(cell, status='verified', identical_observation_prefix_s=prefix,
                         prefix_score_mismatch_s=mismatch, comparison_available=not mismatch))
    return rows


def cells_for(root, record, execution):
    same(execution['sources'], sources(), 'Study software')
    check(execution['plan_sha256'] == digest(root/'plan.json') and execution['timeout_s'] == WATCHDOG
          and type(execution['normal_control']) is bool, 'Unexpected execution protocol')
    pin(execution['detector_sha256'])
    previous = execution['recorded_manifest_sha256']
    if record['domain'] == 'robot':
        check(execution['source'] == (REPLAY if previous else LIVE), 'Robot evidence origin')
        if previous:
            pin(previous)
        return robot_results(root, record, execution)
    check(execution['source'] == WATER and previous is None, 'Water evidence origin')
    rows = []
    for cell in record['intake']['candidates']:
        path = root/cell['key']
        if (path/'failure.json').exists():
            rows.append(dict(key=cell['key'], status='incomplete', error=read(path/'failure.json'),
                             eligible=False, decisions=0, comparison_available=False))
        else:
            rows.append(water_result(path, cell, record['profiles'][cell['key']], execution))
    return rows


def summary(record, execution, rows):
    same([row['key'] for row in rows], list(record['profiles']), 'Candidate coverage')
    complete = all(r['status'] == 'verified' for r in rows)
    state = 'incomplete' if any(r['status'] == 'incomplete' for r in rows) else (
        'verified' if complete else 'withheld')
    return dict(version=VERSION, status=state, verified=complete, domain=record['domain'],
                source=execution['source'], normal_control=execution['normal_control'],
                plan_id=record['plan_id'], detector_sha256=execution['detector_sha256'],
                scheduled=len(rows), completed=sum(r['status'] == 'verified' for r in rows),
                all_eligible=complete and all(r['eligible'] for r in rows),
                comparison_available=complete and all(r['comparison_available'] for r in rows),
                cells=rows, **LIMITS)


def verify(root, receipt_sha256):
    """Read sealed data only. No solver, Node, detector or original recording is needed."""
    root = Path(root).resolve(strict=True)
    receipt = root/'receipt.json'
    check(digest(receipt) == pin(receipt_sha256), 'External receipt mismatch')
    files = read(receipt)
    same(files, inventory(root, 'receipt.json'), 'Evidence inventory')
    record = read_plan(root/'plan.json', files['plan.json'])
    execution = read(root/'execution.json')
    rows = cells_for(root, record, execution)
    result = summary(record, execution, rows)
    same(result, read(root/'results.json'), 'Independent results')
    return dict(result, receipt_sha256=pin(receipt_sha256))


def failure(exc):
    return dict(error=type(exc).__name__, detail=str(exc), status='incomplete', **LIMITS)


def evaluate(record, detector, output, *, normal=False, recorded=None, recorded_sha256=None,
             live_robot=False, portable=False):
    record = approved(record)
    robot = record['domain'] == 'robot'
    check(type(normal) is bool, 'Invalid control mode')
    check((recorded is None) == (recorded_sha256 is None), 'A recording and its external pin are required together')
    if robot:
        check((recorded is not None) != live_robot, 'Choose a pinned --recorded-pair or explicitly opt into --live-robot')
        check(not (portable and live_robot), 'Live Isaac requires the full native checkout')
    else:
        check(recorded is None and not live_robot, 'Recording and live robot options require a handoff brief')
    detector = Path(detector).resolve(strict=True)
    check(detector.is_file() and detector.suffix == '.py', 'Select a trusted local .py detector')
    previous = None
    if recorded is not None:
        recorded = Path(recorded).resolve(strict=True)
        previous = pin(recorded_sha256)
        check(digest(recorded/'manifest.json') == previous, 'Recording manifest SHA-256 mismatch')
        for cell in record['intake']['plan']['candidates']:
            check(study.archive_identity(recorded, cell, normal) == previous, 'Changed recording')
        check(not Path(output).resolve().is_relative_to(recorded), 'Keep outputs outside source evidence')
    root = Path(output).resolve()
    root.mkdir(parents=True, exist_ok=False)
    put(root/'plan.json', record)
    try:
        node, runtime = node_runtime()
        execution = dict(source=(REPLAY if recorded else LIVE) if robot else WATER,
                         recorded_manifest_sha256=previous, detector_sha256=digest(detector),
                         detector_name=detector.name, normal_control=normal, timeout_s=WATCHDOG,
                         node=runtime, sources=sources(), plan_sha256=digest(root/'plan.json'))
        put(root/'execution.json', execution)
        if robot:
            result = intake.evaluate(record['intake'], detector, root/'robot', normal=normal,
                                     recorded=recorded, timeout=WATCHDOG)
            check(result['status'] == 'verified', 'Native study incomplete. See the retained robot evidence.')
        else:
            for cell in record['intake']['candidates']:
                path = root/cell['key']
                path.mkdir()
                try:
                    profile = record['profiles'][cell['key']]
                    acquire(path, cell, profile, execution, detector, node)
                except Exception as exc:
                    put(path/'failure.json', failure(exc))
        check(digest(detector) == execution['detector_sha256'], 'Changed participant module')
        check(digest(Path(node)) == runtime['sha256'], 'Node runtime changed')
        result = summary(record, execution, cells_for(root, record, execution))
        put(root/'results.json', result)
        put(root/'receipt.json', inventory(root, 'receipt.json'))
        return dict(result, receipt_sha256=digest(root/'receipt.json'))
    except Exception as exc:
        error = failure(exc)
        put(root/'failure.json', error)
        return error


def decimal_option(value):
    check(intake.NUMERIC.fullmatch(value), 'Expected a finite decimal number')
    return Decimal(value)


def parser(portable):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = cli.add_subparsers(dest='cmd', required=True)
    commands.add_parser('doctor')
    example = commands.add_parser('example')
    example.add_argument('--output', required=True, type=Path)
    verify_cmd = commands.add_parser('verify', allow_abbrev=False)
    verify_cmd.add_argument('study', type=Path)
    verify_cmd.add_argument('--receipt-sha256', required=True)
    for name in ('plan', 'evaluate'):
        sub = commands.add_parser(name, allow_abbrev=False)
        req = sub.add_mutually_exclusive_group(required=True)
        req.add_argument('--brief')
        req.add_argument('--brief-file', type=Path)
        sub.add_argument('--service', choices=['delivery', 'handoff', 'quality'])
        sub.add_argument('--alternatives', action='store_true', default=None)
        for k in intake.FLOATS + intake.INTEGERS:
            sub.add_argument('--'+k.replace('_', '-'), type=int if k in intake.INTEGERS else decimal_option)
        sub.add_argument('--output', required=True, type=Path)
        if name == 'evaluate':
            req.add_argument('--plan', type=Path)
            sub.add_argument('--plan-sha256')
            sub.add_argument('--detector', type=Path, required=True)
            sub.add_argument('--normal-control', action='store_true')
            sub.add_argument('--recorded-pair', type=Path)
            sub.add_argument('--recorded-sha256')
            if not portable:
                sub.add_argument('--live-robot', action='store_true')
    return cli


def command(args, portable):
    if args.cmd == 'doctor':
        return doctor(portable)
    if args.cmd == 'example':
        check(args.output.suffix == '.py', 'Example filename must end in .py')
        with args.output.open('xb') as out:
            out.write((HERE/'rolling_monitor.py').read_bytes())
        return dict(detector_sha256=digest(args.output))
    if args.cmd == 'verify':
        return verify(args.study, args.receipt_sha256)
    opts = {k: v for k, v in vars(args).items() if k in intake.FIELDS and v is not None}
    if getattr(args, 'plan', None) is not None:
        check(not opts and args.plan_sha256, 'Use the plan with its SHA-256 and no profile overrides')
        record = read_plan(args.plan, args.plan_sha256)
    else:
        check(getattr(args, 'plan_sha256', None) is None, 'Missing --plan')
        if args.brief_file is not None:
            opts['brief'] = args.brief_file.read_text(encoding='utf-8-sig')
        record = plan(opts)
    if args.cmd == 'plan':
        put(args.output, record)
        if record['status'] == 'ready':
            return dict(status='ready', domain=record['domain'], plan_id=record['plan_id'],
                        plan_sha256=digest(args.output), candidates=list(record['profiles']), **LIMITS)
    if record['status'] != 'ready':
        return record
    return evaluate(record, args.detector, args.output, normal=args.normal_control,
                    recorded=args.recorded_pair, recorded_sha256=args.recorded_sha256,
                    live_robot=getattr(args, 'live_robot', False), portable=portable)


def main(argv=None, *, portable=False):
    try:
        result = command(parser(portable).parse_args(argv), portable)
        code = {'needs_input': 3, 'unsupported': 4, 'incomplete': 5, 'withheld': 5}.get(result.get('status'), 0)
    except Exception as exc:
        result = dict(status='invalid', error=type(exc).__name__, detail=str(exc), **LIMITS)
        code = 2
    print(json.dumps(result, allow_nan=False))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
