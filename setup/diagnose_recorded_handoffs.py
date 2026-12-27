"""Retrospective diagnostic on a closed seed-203 timing archive, Python 3.12+ stdlib.

From a clean checkout use python -I -S -B setup/diagnose_recorded_handoffs.py
with freeze, run, then verify. Artifact names are fresh basenames under
outputs/plantarena_epoch_20261222/secondary. Save the external plan and
receipt SHA-256 values. No detector is attached to the acquisition reader.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys
import time
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve()
ROOT = HERE.parents[1]
OUT = ROOT/'outputs/plantarena_epoch_20261222/secondary'
PORTABLE = ROOT/'docs/evidence/plantarena-epoch-20261222/controlled/portable'
DEMO = ROOT/'docs/evidence/plantarena-fixed-20261222/demo/plan.json'
PINS = {
    'setup/read_epoch_archive.py': 'f2c37f08ead954822f583a1f227fbaa25f6fdeda711bb22a2cbfe968a5becb8d',
    'setup/review_epoch_durations.py': 'aa2350cacb510d975c2dfd13f5a870ddddaf2264f95f9366a4a6cd9dc22b66fe',
    'sim/profile_demo/passive_rules.py': '2c6959c2dc3489d69f28809681064f725c09fb76459965d5cc18dd4f864e93d5',
    'sim/profile_demo/passive_readback.py': '368c03ebc417eb1e6c5b3e1a039f871cd3e404695b780941490cfe4fc697149b',
}
WATER = '2ee32c2f11b3c4b3cbf311763a1a9202d033d256b3373106536a64fa9441ef59'
RECEIPT = 'f395ca384ff8575d77edc8d35fed99623863da316d3a00081450c5b4a9a8294d'
ARCHIVE = '864a1172c57e322172cc042021ef6a02d954e5e13d4568e7e1ca1bf17969525e'
PROTOCOL = '4ef2bf0841336d0d8b9eae14b4ec5795afcaf56eb44c79fd393faeeba1d76649'
HEADER = dict(abi='plantarena.passive.v1', port='instrument.reported', sample_period_s=1,
              semantic='inspection_fixture_occupancy', unit='item', scale=1)
ORDER = ['a_sync_ref', 'a_sync_hold', 'a_ordinary_hold', 'a_ordinary_ref',
         'b_ordinary_ref', 'b_ordinary_hold', 'b_sync_hold', 'b_sync_ref']
PAIRS = ['a_sync', 'a_ordinary', 'b_ordinary', 'b_sync']
BUDGET = dict(episodes=8, sim_ticks=2408, scored=2400, model_calls=0, host_wall_s=300)
LIMITS = dict(retrospective=True, new_physical_runs=0, original_detector_invocations=0,
              fixed_exam_credit=False, production_credit=False, admitted=False, formal_rank=None,
              raw_controller_streams_verified=False, causal_effect_established=False)
SCOPE = ('Known seed 203. Only the 91-member physical subset is verified. The original timing trial '
         'had no detector. This separate replay checks clean alarms and consistency. No hidden split, '
         'live latency, controller audit, causal inference, ranking, or cross-domain performance claim.')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def identity(value):
    return sha(json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                          separators=(',', ':')).encode())


def check_sources():
    for name, expected in PINS.items():
        path = ROOT/name
        require(not path.is_symlink() and sha(path.read_bytes().replace(b'\r\n', b'\n')) == expected,
                'Changed reader '+name)
    return dict(PINS, **{HERE.relative_to(ROOT).as_posix(): sha(HERE.read_bytes().replace(b'\r\n', b'\n'))})


def load(name):
    path = ROOT/name
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check_sources()
epoch = load('setup/read_epoch_archive.py')
rules = load('sim/profile_demo/passive_rules.py')
readback = load('sim/profile_demo/passive_readback.py')


def put(path, obj):
    data = (json.dumps(obj, allow_nan=False, indent=2)+'\n').encode()
    with path.open('xb') as out:
        out.write(data)
        out.flush()
    return sha(data)


def source():
    archive = PORTABLE/'timing.zip'
    require(epoch.d.sha(archive) == ARCHIVE, 'Changed timing ZIP')
    with ZipFile(archive) as z:
        registered = epoch.d.decode(z.read('protocol.json'))
    require(registered['detector_invocations'] == 0 and registered['order'] == ORDER
            and registered['registered_arms'] == 8 and registered['ticks_per_second'] == 60,
            'Wrong timing registration')
    review = epoch.verify(PORTABLE, RECEIPT)
    require(review['status'] == 'verified_subset' and review['archive_sha256'] == ARCHIVE
            and review['protocol_sha256'] == PROTOCOL and review['reviewed'] == review['registered'] == 8
            and review['members'] == 91 and list(review['arms']) == ORDER
            and epoch.d.sha(archive) == ARCHIVE and epoch.d.sha(PORTABLE/'receipt.json') == RECEIPT,
            'Final portable physical evidence required')
    return review


def signal(seconds):
    require(all(type(t) is int and 0 <= t < 301 for t in seconds)
            and seconds == sorted(set(seconds)), 'Invalid occupancy ticks')
    result = [0]*301
    for t in seconds:
        result[t] = 1
    return result


def ledger(arm):
    jobs = []
    for job in arm['jobs']:
        due = (job['born']+4500+59)//60
        observed = (job['exported']+59)//60
        jobs.append(dict(birth_tick=job['born'], stable_export_tick=job['exported'],
                         observed_due_s=due, observed_export_s=observed, late=observed > due))
    require(len(jobs) == 3, 'Expected three stable exports')
    return jobs


def submissions(candidate):
    baseline, other = epoch.d.read(DEMO, WATER)['submissions']
    require([baseline['id'], other['id']] == ['rolling', 'candidate'], 'Unexpected demo rules')
    if candidate is not None:
        parsed = rules.parse(candidate)
        other = dict(id='candidate', rule_sha256=identity(parsed), rule=parsed)
    for item in (baseline, other):
        encoded = json.dumps(item['rule'], separators=(',', ':'), allow_nan=False).encode()
        require(identity(rules.parse(encoded)) == item['rule_sha256'], 'Changed monitor')
    require(baseline['rule_sha256'] != other['rule_sha256'], 'Duplicate monitor')
    return [dict(item, fixture_sha256=identity(item['rule']['rules'][rules.ROBOT]))
            for item in (baseline, other)]


def design(candidate=None):
    """Reproject all physical evidence and fix the private adjudication labels before scoring."""
    monitors = submissions(candidate)
    evidence = source()
    arms = evidence['arms']
    released = {tag: signal(arms[tag]['occupied_seconds']) for tag in ORDER}
    histories = {tag: dict(public_sha256=identity(released[tag]), jobs=ledger(arms[tag]))
                 for tag in ORDER}
    groups, contrasts = {}, {}
    for key in PAIRS:
        ref, held = key+'_ref', key+'_hold'
        release = identity([HEADER, dict(reference=released[ref], case=released[held])])
        first = groups.setdefault(release, key)
        jobs = histories[held]['jobs']
        target = arms[held]['jobs'][1]
        require(360 <= target['hold'] < 420 and target['inspected'] == arms[held]['inspection_tick']
                and arms[ref]['measured_hold_ticks'] == 0, 'Changed intervention')
        require(not any(j['late'] for name in (ref, held) for j in histories[name]['jobs']),
                'This diagnostic is restricted to the known no-primary-miss recordings')
        original = evidence['comparisons'][key]
        contrasts[key] = dict(reference=ref, case=held, released_pair_sha256=release,
            representative=first, hold_start_tick=target['inspected'], hold_ticks=target['hold'],
            case_window_s=[target['inspected']//60, jobs[1]['observed_export_s']+1],
            first_incremental_s=None, prehold_cut_tick=original['cut_tick'],
            prehold_occupancy_differences=original['prehold_occupancy_differences'],
            supplementary_fixed_calendars=original['fixed_calendars'])
    streams = len({h['public_sha256'] for h in histories.values()})
    require(streams == 6 and list(groups.values()) == PAIRS[:3]
            and contrasts['b_sync']['representative'] == 'a_sync', 'Unexpected release grouping')
    plan = dict(version='plantarena.secondary_handoff.v1', scope=SCOPE, **LIMITS,
        source_sha256_lf=check_sources(), demo_plan_sha256=WATER, original_receipt_sha256=RECEIPT,
        timing_zip_sha256=ARCHIVE, timing_protocol_sha256=PROTOCOL, physical_members=91,
        candidate_source='user_json' if candidate is not None else 'demo', submissions=monitors,
        same_fixture_rule=monitors[0]['fixture_sha256'] == monitors[1]['fixture_sha256'],
        selection='All eight completed arms in acquisition order, no retries, tuning or new arms. '
                  'Pair by block and HOME mode. Zero-hold reference contrasts add no exposures.',
        arm_order=ORDER, pair_order=PAIRS, header=HEADER, per_monitor=BUDGET,
        physical_arms=8, distinct_public_streams=streams, distinct_released_pairs=len(groups),
        representatives=list(groups.values()),
        accounting='Charge all raw arms. For each identical ordered pair of releases count only the '
                   'first pair in the distinct-input summary. Other observations test repeatability.',
        policy=dict(warmup_s=1, grid_s=1, threshold=.5, reset='per_arm', feedback='none',
            disclosure='Only one integer per second. No labels, clocks, order or scenario metadata.',
            timing='No time shifts. At seconds 0 through 300 use the latest pose at or before 60*t ticks. '
                   'Empty history means zero. Warmup updates state. Score and delivery share tick t.',
            labels='Round birth+4500 ticks and stable export up to seconds. Only strictly later is late. '
                   'Held job two window is [floor(inspection/60), ceil(export/60)+1). '
                   'No primary misses. A window start does not earn timely credit. Fixed calendars '
                   'are descriptive only. Prehold comparison ends before the earlier inspection.',
            clean='Exclude the case window. Merge starts across a one-second gap. Per pair allow at '
                  'most one false start per clean hour and 2 percent occupied clean seconds. '
                  'NO_EVENTS precludes eligibility regardless of clean performance.',
            charge='Reserve all eight arms before the first step. Host timing is descriptive, not attested.'),
        histories=histories, contrasts=contrasts)
    return plan, released


ARCHIVED = {
    '25a2585d8b6d0c6ab4e6652ea7e4b20b03c3fccea2771bb9ea58f11ae9f5c020':
        '19f0f171362b9f8ca63cfb58dade6a68bc14b6486f61975d968329d1040c37b9',
    '9a318044f3a3ae5c07cf61f21bd3a46d7cd005e97ee57056758bdeaba106fba4':
        '3662b381dda3ec7b3b5f6794468fe4ed38b96948e78ea173c1952a3358751ef3',
}


def resolve(path, pin, *, previous_receipt=None):
    plan = epoch.d.read(path, pin)
    candidate = None
    if plan['candidate_source'] == 'user_json':
        candidate = json.dumps(plan['submissions'][1]['rule'], separators=(',', ':')).encode()
    rebuilt, signals = design(candidate)
    if previous_receipt is not None and pin in ARCHIVED:
        # Allow only the two original pairs of external digests and only for
        # verification. All rules, study events and grants are still rebuilt.
        require(previous_receipt==ARCHIVED[pin], 'Not an archived result')
        old = '32b16b4446b57091012e80ecd090f2492d32a4b2450e387afa4db883ad748db6'
        rebuilt['source_sha256_lf']['setup/diagnose_recorded_handoffs.py'] = old
    require(identity(plan) == identity(rebuilt) and epoch.d.sha(path) == pin, 'Changed diagnostic plan')
    return rebuilt, signals


def host_metrics(rows, window):
    """Forward alarm accounting for this no-miss panel. Verify uses a separate set-based reader."""
    totals = []
    for role in ('reference', 'case'):
        start, stop = window if role == 'case' else (0, 0)
        active = clean = false = inside = 0
        last_active = -2
        starts = []
        for t in range(1, 301):
            inside_window = start <= t < stop
            clean += int(not inside_window)
            if rows[role][t][2] > .5:
                active += int(not inside_window)
                if t-last_active > 2:
                    starts.append(t)
                    false += int(not inside_window)
                    inside += int(inside_window)
                last_active = t
        totals.append(dict(arm=role, starts=starts, clean=clean, occupied=active, false_starts=false,
                           hits=int(inside > 0), duplicates=max(inside-1, 0)))
    reasons = []
    clean = sum(x['clean'] for x in totals)
    if sum(x['false_starts'] for x in totals)*3600 > clean:
        reasons.append('FALSE_STARTS')
    if sum(x['occupied'] for x in totals)*50 > clean:
        reasons.append('OCCUPANCY')
    return totals, reasons+['NO_EVENTS']


def pair_metrics(pair, rule, values, rows, independent):
    window = pair['case_window_s']
    if independent:
        checked = readback.inspect(rule, HEADER, values, rows, warmup=1, threshold=.5,
                                   events=[[*window, None]], excluded=[], grid=1)
        fields = ('arm', 'starts', 'clean', 'occupied', 'false_starts', 'hits', 'duplicates')
        arms = [{k: row[k] for k in fields} for row in checked['arms']]
        reasons = checked['reasons']
        require(not checked['eligible'] and not checked['arms'][1]['consequential'], 'Wrong event class')
    else:
        arms, reasons = host_metrics(rows, window)
    left, right = rows['reference'], rows['case']
    prefix = next((t for t in range(301) if values['reference'][t] != values['case'][t]), 301)
    require(left[:prefix] == right[:prefix], 'Scores diverged on a common prefix')
    pre = [t for t in range(1, 301) if 60*t < pair['prehold_cut_tick'] and left[t] != right[t]]
    early = [t for t in arms[1]['starts'] if t >= window[0] and t*60 < pair['hold_start_tick']]
    return dict(arms=arms, eligible=False, reasons=reasons, timely_and_eligible=False,
                identical_prefix_s=prefix, prehold_score_differences=pre,
                starts_in_floor_second_before_physical_hold=early,
                clean_s=sum(x['clean'] for x in arms), occupied_clean_s=sum(x['occupied'] for x in arms),
                false_starts=sum(x['false_starts'] for x in arms), case_window_hit=arms[1]['hits'])


def summarize(plan, released, item, scores, independent):
    require(list(scores) == ORDER, 'Missing, extra or reordered episode')
    repeated = {}
    for tag in ORDER:
        token = plan['histories'][tag]['public_sha256']
        require(repeated.setdefault(token, scores[tag]) == scores[tag], 'Identical signal scored differently')
    results = {}
    for key, pair in plan['contrasts'].items():
        def roles(data):
            return {role: data[pair[role]] for role in ('reference', 'case')}
        results[key] = pair_metrics(pair, item['rule'], roles(released), roles(scores), independent)
    def total(keys):
        return dict(pairs=len(keys), affected=0, eligible=0, timely_rate=None,
                    **{name: sum(results[k][name] for k in keys)
                       for name in ('false_starts', 'clean_s', 'occupied_clean_s', 'case_window_hit')})
    return dict(rule_sha256=item['rule_sha256'], scores_sha256=identity(scores), pairs=results,
                all_recorded=total(PAIRS), distinct_inputs=total(plan['representatives']))


def reservation(pin, item):
    return dict(plan_sha256=pin, rule_sha256=item['rule_sha256'], order=ORDER, charged=BUDGET)


def evaluate(plan, released, pin, folder, files=None):
    verify = files is not None
    results = {}
    for item in plan['submissions']:
        name = item['id']
        names = [name+'-'+field+'.json' for field in ('reservation', 'scores', 'cost')]
        reserved = reservation(pin, item)
        if verify:
            ticket, scores, cost = [epoch.d.read(folder/k, files[k]) for k in names]
            require(identity(ticket) == identity(reserved), 'Charge or order mismatch')
            require(set(cost) == {'elapsed_ns'} and type(cost['elapsed_ns']) is int
                    and 0 < cost['elapsed_ns'] <= BUDGET['host_wall_s']*10**9, 'Missing or late response')
        else:
            put(folder/names[0], reserved)
            scores = {}
            # On CPython 3.12 on Windows, monotonic_ns can have a 15.625 ms
            # quantum. Measure sub-quantum passes on the performance counter.
            start = time.perf_counter_ns()
            for tag in ORDER:
                machine = rules.Monitor(item['rule'], HEADER)
                scores[tag] = [[t, t, machine.step(x)] for t, x in enumerate(released[tag])]
            elapsed = time.perf_counter_ns()-start
            put(folder/names[2], dict(elapsed_ns=elapsed))
            require(elapsed>0, 'Host clock did not advance')
            require(elapsed <= BUDGET['host_wall_s']*10**9, 'Host wall budget exceeded')
            put(folder/names[1], scores)
        results[name] = summarize(plan, released, item, scores, verify)
    return dict(plan_sha256=pin, scope=SCOPE, **LIMITS, participants=results)


FILES = {'report.json'} | {name+'-'+k+'.json' for name in ('rolling', 'candidate')
                           for k in ('reservation', 'scores', 'cost')}


def run(plan_path, pin, folder):
    plan, signals = resolve(plan_path, pin)
    folder.mkdir(exist_ok=False)
    try:
        result = evaluate(plan, signals, pin, folder)
        require(epoch.d.sha(plan_path) == pin, 'Plan changed during run')
        put(folder/'report.json', result)
        require({f.name for f in folder.iterdir()} == FILES, 'Unexpected output')
        return put(folder/'receipt.json', {k: epoch.d.sha(folder/k) for k in sorted(FILES)})
    except Exception as exc:
        put(folder/'incomplete.json', dict(plan_sha256=pin, status='incomplete',
                                           reason=type(exc).__name__, **LIMITS))
        raise


def verify(plan_path, pin, folder, receipt):
    plan, signals = resolve(plan_path, pin, previous_receipt=receipt)
    require(folder.is_dir() and not folder.is_symlink() and not folder.is_junction(), 'Indirect run')
    hashes = epoch.d.read(folder/'receipt.json', receipt)
    require(set(hashes) == FILES and {f.name for f in folder.iterdir()} == FILES | {'receipt.json'}
            and all(type(v) is str and re.fullmatch('[0-9a-f]{64}', v) for v in hashes.values()),
            'Unexpected inventory')
    rebuilt = evaluate(plan, signals, pin, folder, hashes)
    saved = epoch.d.read(folder/'report.json', hashes['report.json'])
    require(identity(rebuilt) == identity(saved), 'Independent alarm arithmetic disagrees')
    require(epoch.d.sha(folder/'receipt.json') == receipt and epoch.d.sha(plan_path) == pin
            and all(epoch.d.sha(folder/k) == h for k, h in hashes.items()), 'Evidence changed during review')
    return dict(verified=True, receipt_sha256=receipt, method='independent passive rule and alarm readback',
                **rebuilt)


def artifact(name, *, directory=False):
    suffix = '' if directory else r'[.]json'
    require(re.fullmatch(r'[A-Za-z0-9_-]{1,64}'+suffix, name) and not re.fullmatch(
        r'(?i)(?:con|nul|aux|prn|com[1-9]|lpt[1-9])'+suffix, name), 'Use a simple artifact basename')
    return OUT/name


class Once(argparse.Action):
    def __call__(self, parser, args, value, option_string=None):
        if getattr(args, self.dest) is not None:
            parser.error('Duplicate argument '+option_string)
        setattr(args, self.dest, value)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = cli.add_subparsers(dest='mode', required=True)
    for mode in ('freeze', 'run', 'verify'):
        cmd = modes.add_parser(mode, allow_abbrev=False)
        cmd.add_argument('--output', required=True, action=Once)
        if mode == 'freeze':
            cmd.add_argument('--candidate', type=Path, action=Once)
        else:
            cmd.add_argument('--plan', required=True, action=Once)
            cmd.add_argument('--plan-sha256', required=True, action=Once)
        if mode == 'verify':
            cmd.add_argument('--run', required=True, action=Once)
            cmd.add_argument('--receipt-sha256', required=True, action=Once)
    args = cli.parse_args()
    try:
        require(sys.version_info >= (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
                and sys.flags.no_site, 'Use Python 3.12+ with -I -S -B')
        OUT.mkdir(parents=True, exist_ok=True)
        require(not OUT.is_symlink() and not OUT.is_junction() and OUT.resolve().is_relative_to(ROOT),
                'Indirect output path')
        out = artifact(args.output, directory=args.mode == 'run')
        require(not out.exists(), 'Use a fresh output name')
        if args.mode == 'freeze':
            raw = None
            if args.candidate is not None:
                path = args.candidate
                require(path.suffix.lower() == '.json' and path.is_file() and not path.is_symlink()
                        and 0 < path.stat().st_size <= 8192, 'Expected a bounded JSON file')
                raw = path.read_bytes()
            plan, _ = design(raw)
            status = dict(plan_sha256=put(out, plan), reserved_per_monitor=BUDGET)
        elif args.mode == 'run':
            status = dict(receipt_sha256=run(artifact(args.plan), args.plan_sha256, out))
        else:
            result = verify(artifact(args.plan), args.plan_sha256, artifact(args.run, directory=True),
                            args.receipt_sha256)
            status = dict(verified=True, review_sha256=put(out, result),
                          distinct_inputs={k: v['distinct_inputs'] for k, v in result['participants'].items()})
        print(json.dumps(dict(output=args.output, **status, **LIMITS), allow_nan=False))
    except (TypeError, KeyError, ValueError, OSError, BadZipFile, IndexError) as exc:
        cli.error(str(exc))


if __name__ == '__main__':
    main()
