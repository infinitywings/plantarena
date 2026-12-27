"""Persistence and service coverage for guarded decimal v2 water evidence.

Read only saved files. The two existing v2 evidence checks and v1 service
definitions remain unchanged. No simulator launch or participant import.
Requires the checkout and its matching Python/WNTR verification environment.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import asdict
from decimal import Decimal, Inexact, localcontext
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.profile_demo import intake_precision as v2
from sim.profile_demo import intake_precision_review as exact
from sim.profile_demo import service_coverage as service
from sim.profile_demo.study_fairness import check, digest, equal, identity, inventory, read

VERSION = 'plantarena.guarded_decimal.coverage.v1'
SERVICE_SHA = '910b6e064a56b4320b067377f68cb2514c1e08abb601263c6d6f65e760e16adc'
SHA = re.compile('[0-9a-fA-F]{64}')
ARMS = ('reference', 'case')
TRACES = ('hydraulic.inp', 'hydraulic.bin', 'boundary.csv', 'observations.json', 'scores.json')
CUT = Decimal('0.0001')
ZERO = Decimal(0)


def pin(path, expected):
    check(type(expected) is str and SHA.fullmatch(expected) and path.is_file()
          and not path.is_symlink() and digest(path) == expected.lower(), 'Pin mismatch for ' + path.name)


def decimal(value):
    check(type(value) in (Decimal, str, int), 'Expected a decimal quantity')
    x = Decimal(value)
    check(x.is_finite(), 'Nonfinite decimal')
    return x


def inspect_input(folder, receipt):
    """Do not trust path names supplied by a receipt. Resolve the actual inventory first."""
    path = folder / 'receipt.json'
    pin(path, receipt)
    saved = read(path)
    check(saved == inventory(folder, 'receipt.json'), 'Study inventory differs from the approved receipt')
    plan = v2.load_plan(folder / 'intake.json')
    check(plan['layout'] == 'level-guard' and plan['service'] == 'delivery'
          and plan['version'] == v2.VERSION and plan['formal_rank'] is None
          and len(plan['candidates']) > 0, 'Requires guarded decimal v2 water delivery')
    expected = {'intake.json', 'execution.json', 'independent.json'}
    for c in plan['candidates']:
        key = c['key']
        check(re.fullmatch(r'[a-zA-Z0-9_.-]+', key) and key not in ('.', '..'), 'Invalid cell name')
        pair = key + '/pair/'
        expected.update([key + '/profile.json', key + '/readback.json'])
        expected.update(pair + name + '.json' for name in (
            'profile', 'approved-profile', 'backend', 'detector', 'evaluation', 'judge-input', 'manifest'))
        expected.update(pair + arm + '/' + name for arm in ARMS
                        for name in (*TRACES, 'timing.json', 'hydraulic.rpt'))
    check(expected == set(saved), 'Unexpected or missing native evidence')
    return plan, saved


def persistence(measured, active):
    """Follow the first new unmerged warning through the first recovery dwell.

    Never substitute the final alarm in the episode or extrapolate unavailable
    history. A sustained warning has no intervening silent observation.
    """
    start = measured['warning']['new_alarm_s']
    onset = measured['first_incremental_bin_s']
    end = measured['recovery_start_s']
    issued = None if onset is None else start is not None
    out = dict(new_warning=issued, warning_start_s=start, first_clear_s=None,
               at_shortage_onset=onset in active if onset is not None else None,
               sustained_until_recovery=None, clear_lead_s=None, clear_to_confirmation_s=None,
               reactivations_before_recovery=None, silent_before_recovery_s=None)
    if start is not None:
        spans = service.streaks(active)
        stop = next(b for a, b in spans if a == start)
        right_censored = stop == spans[-1][1] and measured['alarm_right_censored']
        if not right_censored:
            out['first_clear_s'] = stop
        if end is not None:
            out.update(sustained_until_recovery=stop >= end,
                       reactivations_before_recovery=sum(start < a < end for a, _ in spans))
            if not right_censored:
                out['clear_lead_s'] = max(0, end - stop)
                out['clear_to_confirmation_s'] = max(0, measured['recovery_confirmation_s'] - stop)
    if end is not None:
        out['silent_before_recovery_s'] = sum(t not in active for a, b in measured['qualifying_intervals_s']
                                              for t in range(a, min(b, end)))
    return out


def read_arm(folder, rate, capacity, rules, maintenance, flows, column):
    """Bind original decimal ledger tokens to the native decoder and private judge records."""
    delivery, on = service.native(folder, float(rate), capacity, rules, maintenance)
    inventory_series = exact.json_numbers(folder / 'observations.json')
    original = []
    with (folder / 'boundary.csv').open(newline='', encoding='ascii') as stream:
        rows = csv.DictReader(stream)
        check(rows.fieldnames == ['tick', 'storage_m3', 'demand_m3_s', 'delivery_m3_s',
                                  'fill_m3_s', 'return_m3_s', 'pump', 'fill_open'], 'Unexpected sensor columns')
        for t, row in zip(range(rules.end), rows, strict=True):
            check(None not in row and row['tick'] == str(t) and row['pump'] in ('0', '1') and
                  row['fill_open'] in ('0', '1') and int(row['pump']) == int(not (maintenance and 360 <= t < 1800)),
                  'Malformed controller state')
            v = decimal(row['delivery_m3_s'])
            check(decimal(row['demand_m3_s']) == rate == decimal(flows[t][2]) and
                  decimal(row['storage_m3']) == decimal(inventory_series[t]) and
                  v == decimal(flows[t][column]) == decimal(str(delivery[t])),
                  f'Decimal delivery or released storage mismatch at {t}')
            original.append(v)
    return delivery, on, original, min(map(decimal, inventory_series))


def decimal_blocks(series, rate, active, rules, service_result):
    """Recompute volumes from original CSV decimals. Reject ambiguous boundary classifications."""
    with localcontext() as ctx:
        ctx.prec = 80
        ctx.traps[Inexact] = True
        blocks = []
        for t, r in zip(range(rules.start, rules.end, rules.grid), service_result['ledger'], strict=True):
            ref, case = [max(ZERO, rate * rules.grid - sum(data[t:t+rules.grid], ZERO)) for data in series]
            delta = case - ref
            seconds = sum(i in active for i in range(t, t + rules.grid))
            check(t == r['start_s'] and r['reference_impaired'] == (ref >= CUT)
                  and r['case_impaired'] == (case >= CUT) and r['qualifying'] == (delta >= CUT)
                  and (not r['qualifying'] or seconds == r['active_s']), 'Decimal/native block classification')
            for key, x in [('reference_unmet_L', ref), ('case_unmet_L', case), ('excess_L', delta)]:
                check(abs(float(x*1000) - r[key]) < 1e-9, 'Native block magnitude differs')
            blocks.append((t, ref, case, delta, seconds))

        def liters(records, idx=3):
            return sum((r[idx] for r in records), ZERO) * 1000

        qualified = [r for r in blocks if r[3] >= CUT]
        silent = [r for r in blocks if r[4] == 0]
        values = dict(reference_unmet_L=liters(blocks, 1), case_unmet_L=liters(blocks, 2),
                      signed_excess_L=liters(blocks), qualifying_excess_L=liters(qualified),
                      fully_active_excess_L=liters(r for r in qualified if r[4] == rules.grid),
                      partly_active_excess_L=liters(r for r in qualified if 0 < r[4] < rules.grid),
                      wholly_silent_excess_L=liters(r for r in qualified if not r[4]))
        for key, x in values.items():
            check(abs(float(x) - service_result[key]) < 1e-8, 'Decimal/native disagreement for ' + key)
        values.update(silent_all_signed_L=liters(silent), silent_positive_L=liters(r for r in silent if r[3] > 0))
        check(values['qualifying_excess_L'] == sum(values[key] for key in (
            'fully_active_excess_L', 'partly_active_excess_L', 'wholly_silent_excess_L')),
            'Decimal partition incomplete')
        return {k: format(v, 'f') for k, v in values.items()}, blocks


def review_cell(folder, candidate, execution, verified):
    pair = folder / 'pair'
    key = candidate['key']
    approved = candidate['profile']
    threshold = candidate['threshold']
    rules = service.Rules.approved(approved, threshold)
    check(rules == service.Rules(60, 3600, 10, float(CUT), 20, threshold)
          and rules == service.Rules.approved(read(pair / 'profile.json'), threshold),
          'Unsupported sampling or scoring contract')
    params = {c['id']: c['parameters'] for c in approved['objects']['testbed']['components']}
    capacity = params['receiver']['capacity']['value']
    rate = decimal(candidate['flow']['m3_s'])
    check(rate * 1000 == decimal(candidate['flow']['lps']) and
          capacity == candidate['assumptions']['capacity_m3'][0] and
          params['receiver']['capacity']['unit'] == 'm3', 'Unexpected decimal or capacity binding')
    saved = read(folder / 'readback.json')
    report = read(pair / 'evaluation.json')
    judge = exact.json_numbers(pair / 'judge-input.json')
    maintenance = not execution['normal_control']
    event = (360, 1800) if maintenance else None
    check(judge['domain'] == 'water' and judge['source'] == 'fresh EPANET 2.2 with reviewed decimal demand'
          and judge['maintenance'] is maintenance
          and (judge['on'], judge['off']) == (360, 1800) and len(judge['flows']) == rules.end,
          'Unrecognized physical intervention')
    ref, ref_on, ref_dec, _ = read_arm(pair / 'reference', rate, capacity, rules, False, judge['flows'], 3)
    case, on, case_dec, least = read_arm(pair / 'case', rate, capacity, rules, maintenance, judge['flows'], 4)
    hashes = read(pair / 'manifest.json')['outputs']
    traces = {arm: {name: hashes[arm + '/' + name] for name in TRACES} for arm in ARMS}
    if not event:
        check(traces['reference'] == traces['case'] and ref_on == on, 'Changed neutral replay')
    result = service.service(ref, case, float(rate), on, rules, event)
    values, blocks = decimal_blocks((ref_dec, case_dec), rate, on, rules, result)
    outcome = verified['physical']
    check(saved['pair_id'] == verified['pair_id'] and saved['key'] == verified['key'] == key
          and saved['detector_sha256'] == execution['detector_sha256'] and
          report['formal_rank'] is saved['formal_rank'] is None and outcome['status'] == 'COMPLETE'
          and saved['ineligibility'] == report['development']['reasons'] and verified['decisions'] == 7080
          and verified['eligible'] is (not saved['ineligibility']), 'Original scope differs')
    check(outcome['first_absolute'] == result['case_first_impaired_bin_s']
          and outcome['first_incremental'] == result['first_incremental_bin_s']
          and abs(1000 * outcome['excess'] - result['signed_excess_L']) < 1e-8,
          'Unreconciled onset or shortage')
    expected = [[event[0], result['event_clear_s'], result['first_incremental_bin_s']]] if event else []
    check(report['events'] == expected, 'Recovery convention differs from original event')
    persistence_result = persistence(result, on)
    # Keep the compact summary and digest. Guest comparisons use the complete ledger in memory.
    ledger_sha = identity(result.pop('ledger'))
    cell = dict(key=key, pair_id=verified['pair_id'], capacity_m3=capacity, flow=candidate['flow'],
                maintenance=maintenance, rules=asdict(rules), original_eligible=verified['eligible'],
                original_ineligibility=saved['ineligibility'], original_timely=saved['timely'],
                original_alarm_counts=verified['alarms'], original_events=expected, decimals_L=values,
                minimum_case_storage_m3=format(least, 'f'), reference_alarm_s=len(ref_on),
                original_starts={arm['arm']: arm['starts'] for arm in report['arms']},
                original_leads={arm['arm']: arm['leads'] for arm in report['arms']},
                service=result, persistence=persistence_result, service_ledger_sha256=ledger_sha,
                input_sha256=traces)
    return cell, blocks


def review_study(folder, receipt):
    plan, files = inspect_input(folder, receipt)
    # These readers operate on stored profiles, hydraulic files and decisions.
    # Neither requires a participant module or a JavaScript adjudication process.
    verified = v2.verify(folder, receipt)
    execution = read(folder / 'execution.json')
    check(verified['status'] == 'verified' and verified['formal_rank'] is None
          and verified['admitted'] is False and execution['source'] == 'fresh_epanet',
          'Unverified study')
    cells, bins = {}, {}
    for candidate, original in zip(plan['candidates'], verified['cells'], strict=True):
        key = candidate['key']
        cell, rows = review_cell(folder / key, candidate, execution, original)
        check(key not in cells, 'Duplicate study key')
        cells[key], bins[key] = cell, rows
    pin(folder / 'receipt.json', receipt)
    check(inventory(folder, 'receipt.json') == files, 'Study changed during offline readback')
    return dict(receipt_sha256=receipt.lower(), plan_sha256=files['intake.json'], plan_id=plan['plan_id'],
                detector_sha256=execution['detector_sha256'], normal_control=execution['normal_control'],
                scored_decisions=sum(c['decisions'] for c in verified['cells']), cells=cells), bins


def compare_clean(study, clean):
    check(not study['normal_control'] and clean['normal_control'], 'Wrong control role')
    check(all(study[name] == clean[name] for name in ('plan_sha256', 'plan_id', 'detector_sha256'))
          and study['cells'].keys() == clean['cells'].keys(), 'Unmatched clean study')
    for key, row in study['cells'].items():
        other = clean['cells'][key]
        check(row['input_sha256']['reference'] == other['input_sha256']['reference']
              == other['input_sha256']['case'], 'Unmatched reference inputs, release or decisions')
    return dict(cells=len(study['cells']), matching_arm_files=list(TRACES),
                identical_reference_and_both_neutral_arms=True)


def guest_compare(path, expected, studies, ledgers):
    """Compare only stored guest calculations. Read no guest code or instructions."""
    pin(path, expected)
    corpus = {}
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        item = re.fullmatch(r'([a-f0-9]{64})  (.+)', line)
        check(item and item[2] not in corpus, 'Malformed or duplicate guest checksum entry')
        corpus[item[2]] = item[1]
    inputs = ('guest-check.json', 'guest-bins.csv')
    for name in inputs:
        pin(path.parent / name, corpus[name])
    check(set(studies) == set(ledgers) == {'study2', 'clean'}, 'Guest audit requires both studies')
    summary = read(path.parent / inputs[0])
    check(summary.keys() == studies.keys(), 'Unexpected guest studies')
    expected_bins = {}
    for label, study in studies.items():
        check(corpus[label + '/receipt.json'] == study['receipt_sha256'] and
              corpus['review.json'] == study['plan_sha256'] and corpus['draw.py'] == study['detector_sha256'],
              'Guest study, detector or reviewed plan pin differs')
        check(study['cells'].keys() == summary[label].keys(), 'Missing guest cell')
        for key, cell in study['cells'].items():
            guest = summary[label][key]
            r, liters = cell['service'], cell['decimals_L']
            physical = guest['physical']
            check(physical['first_incremental'] == r['first_incremental_bin_s']
                  and physical['first_absolute'] == r['case_first_impaired_bin_s']
                  and all(decimal(physical[x])*1000 == decimal(liters[y]) for x, y in (
                      ('reference', 'reference_unmet_L'), ('candidate', 'case_unmet_L'),
                      ('excess', 'signed_excess_L'))), 'Guest physical metrics')
            for x, y in [('alarms', 'original_alarm_counts'), ('starts', 'original_starts'),
                         ('leads', 'original_leads'), ('events', 'original_events'),
                         ('eligibility_reported', 'original_eligible')]:
                equal(guest[x], cell[y], 'Guest ' + x)
            check(guest['capacity_m3'] == cell['capacity_m3'] and decimal(guest['minimum_case_storage_m3']) ==
                  decimal(cell['minimum_case_storage_m3']), 'Guest tank state')
            end = r['alarm_intervals_s'][-1][1] if r['alarm_intervals_s'] else None
            delay = (r['alarm_intervals_s'][0][0] - 360 if cell['maintenance'] and r['alarm_intervals_s']
                     else None)
            for field, value in [('case_alarm_s', r['alarm_active_s']), ('alarm_end_exclusive_s', end),
                                 ('alarm_delay_s', delay), ('threshold_blocks', r['qualifying_bins']),
                                 ('silent_threshold_blocks', r['wholly_silent_bins'])]:
                equal(guest[field], value, 'Guest ' + field)
            for x, y in [('silent_threshold_L', 'wholly_silent_excess_L'),
                         ('silent_any_positive_L', 'silent_all_signed_L'), ('unmet_L', 'signed_excess_L')]:
                check(decimal(guest[x]) == decimal(liters[y]), 'Guest decimal volume ' + x)
            for t, ref, case, delta, seconds in ledgers[label][key]:
                k = (label, cell['capacity_m3'], t)
                check(k not in expected_bins and ref == 0 and delta != CUT, 'Guest comparison scope')
                expected_bins[k] = (ref, case, int(delta > CUT), seconds)
    count = len(expected_bins)
    with (path.parent / inputs[1]).open(newline='', encoding='utf-8-sig') as f:
        table = csv.reader(f)
        check(next(table) == ['trial', 'capacity_m3', 'start_s', 'reference_m3', 'case_m3',
                              'increment_over_0.1_L', 'alarm_seconds'], 'Guest CSV fields')
        for label, capacity, t, ref, case, affected, seconds in table:
            key = (label, decimal(capacity), int(t))
            check(expected_bins.pop(key, None) == (decimal(ref), decimal(case), int(affected), int(seconds)),
                  'Guest bin or coverage differs')
    check(not expected_bins, 'Missing guest bins')
    pin(path, expected)
    for name in inputs:
        pin(path.parent / name, corpus[name])
    return dict(checksums_sha256=expected.lower(), inputs={k: corpus[k] for k in inputs}, bins=count,
                exact_decimal_reconciliation=True, threshold_ties=0, guest_code_executed=False)


def run(study, receipt, *, clean=None, clean_receipt=None, guest_sums=None, guest_pin=None):
    check((clean is None) == (clean_receipt is None), 'Supply the clean directory and original receipt together')
    check((guest_sums is None) == (guest_pin is None) and (guest_sums is None or clean is not None),
          'Guest comparison requires both studies and pinned checksums')
    pin(Path(service.__file__), SERVICE_SHA)
    primary, rows = review_study(study, receipt)
    check(clean is None or not primary['normal_control'], 'Primary must contain maintenance when a control is given')
    paired = guest_report = neutral = None
    if clean is not None:
        neutral, neutral_rows = review_study(clean, clean_receipt)
        paired = compare_clean(primary, neutral)
        if guest_sums is not None:
            guest_report = guest_compare(guest_sums, guest_pin, dict(study2=primary, clean=neutral),
                                         dict(study2=rows, clean=neutral_rows))
    for root, trusted in ((study, receipt), (clean, clean_receipt)):
        if root is not None:
            pin(root / 'receipt.json', trusted)
            check(inventory(root, 'receipt.json') == read(root / 'receipt.json'),
                  'Evidence changed across paired comparison')
    return dict(version=VERSION, service_version=service.VERSION, input_version=v2.VERSION,
                scope='Retrospective guarded water service coverage in saved diagnostic studies.',
                verified=True, formal_rank=None, admitted=False, participant_code_executed=False,
                new_physical_pairs=0, reader_sha256=digest(Path(__file__)), service_sha256=SERVICE_SHA,
                study=primary, clean=neutral, reference_comparison=paired, guest_comparison=guest_report)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--study', required=True, type=Path)
    parser.add_argument('--receipt-sha256', required=True)
    parser.add_argument('--clean', type=Path)
    parser.add_argument('--clean-receipt-sha256')
    parser.add_argument('--guest-sums', type=Path, help='Optional original GUEST-SHA256SUMS for the two guest trials')
    parser.add_argument('--guest-sums-sha256')
    parser.add_argument('--output', required=True, type=Path, help='New JSON file outside both source directories')
    args = parser.parse_args()
    for folder in (args.study, args.clean):
        if folder:
            check(not args.output.resolve().is_relative_to(folder.resolve()), 'Output inside study')
    with args.output.open('x', encoding='utf8', newline='\n') as stream:
        try:
            result = run(args.study, args.receipt_sha256, clean=args.clean, clean_receipt=args.clean_receipt_sha256,
                         guest_sums=args.guest_sums, guest_pin=args.guest_sums_sha256)
        except Exception as exc:
            json.dump(dict(version=VERSION, verified=False, error=repr(exc), admitted=False,
                           formal_rank=None), stream, allow_nan=False, indent=2)
            stream.write('\n')
            raise
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    for key, row in result['study']['cells'].items():
        service_row = row['service']
        print(key, 'eligible', row['original_eligible'], 'covered', service_row['active_s'],
              'of', service_row['qualifying_s'], 'recovery', service_row['recovery_state'],
              'first-clear lead', row['persistence']['clear_lead_s'])


if __name__ == '__main__':
    main()
