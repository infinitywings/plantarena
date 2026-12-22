"""Acquire, score or independently recheck the registered extended native study."""
import argparse
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.profile_demo import (boundary_worker as worker, gravity_duration as gd,
                              gravity_duration_physics as physics, gravity_duration_witness as witness,
                              passive_readback, service_recovery as recovery)
from sim.profile_demo.study_fairness import check, decode, digest, identity, read

WINDOWS = (3600, 7200, 14400)
ROLES = gd.ROLES
REFERENCE_FIELDS = ('onset_s','incremental_clear_s','absolute_clear_s','baseline_impaired_s',
                    'first_baseline_impairment_s','incremental_relapse_s',
                    'absolute_relapse_s','clearance_followup')


def pins():
    modules = [gd, physics, witness, recovery, passive_readback, worker, gd.original,
               gd.original.base, sys.modules[check.__module__]]
    paths = [Path(m.__file__) for m in modules] + [Path(__file__)]
    return {p.relative_to(ROOT).as_posix(): gd.source(p) for p in paths}


def confirm(raw, seal):
    check(digest(raw/'receipt.json') == seal, 'Unknown native receipt')
    receipt = read(raw/'receipt.json')
    check(receipt['policy'] == gd.POLICY and receipt['plan'] == digest(raw/'plan.json')
          and receipt['files'] == gd.inventory(raw), 'Changed native evidence')
    plan = gd.design()
    check(identity(plan) == identity(read(raw/'plan.json')), 'Mismatch in duration inputs')
    return plan


def trace(rule, header, stream, path, run):
    if run:
        scores, ns, wire = worker.evaluate(rule, header, stream, 300)
        # Two compact byte streams preserve every scalar decision in order.
        for role in ROLES:
            with (path/(role+'.bin')).open('xb') as output:
                output.write(bytes(int(row[2]) for row in scores[role]))
        gd.write(path/'record.json', dict(elapsed_ns=ns, wire=wire))
    stored = read(path/'record.json')
    check(set(stored) == {'elapsed_ns','wire'} and type(stored['elapsed_ns']) is int
          and 0 < stored['elapsed_ns'] <= 300_000_000_000, 'Invalid participant budget')
    bits = {role: (path/(role+'.bin')).read_bytes() for role in ROLES}
    check(all(len(v) == gd.END and max(v) <= 1 for v in bits.values()), 'Invalid decision stream')
    rebuilt = {r:[[i,i,float(v)] for i,v in enumerate(bits[r])] for r in ROLES}
    check(identity(stored['wire']) == identity(worker.expected(rule, header, stream, rebuilt)),
          'Worker transcript mismatch')
    if run:
        check(scores == rebuilt, 'Decision archive changed')
    return rebuilt, bits


def report(rule, header, stream, scores, bits, result, end, consistent):
    values = {r: stream[r][:end] for r in ROLES}
    tape = {r: scores[r][:end] for r in ROLES}
    metrics = passive_readback.inspect(rule, header, values, tape, warmup=60, threshold=.5, grid=10,
                 events=[[360, result['incremental_clear_s'], result['onset_s']]], excluded=result['excluded'])
    a, b = metrics['arms']
    check(a['valid'] == b['valid'] == end-60, 'Budget exposure differs')
    summary = dict(eligible=metrics['eligible'], timely=bool(b['timely']) if b['consequential'] else None,
                   false_starts=a['false_starts']+b['false_starts'], occupied_clean_s=a['occupied']+b['occupied'],
                   clean_s=a['clean']+b['clean'], lead_s=b['leads'][0], reasons=metrics['reasons'],
                   scored=2*(end-60), score_sha256=identity(tape),
                   silent_s=sum(10-sum(bits['case'][t:t+10]) for t in result['qualifying']))
    return dict(original_formula=summary, followup=recovery.exposure(result, bits['case'][:end], consistent))


def compare(result, independent, projection):
    check(all(result[k] == independent[k] for k in (*REFERENCE_FIELDS, 'qualifying_s')) and
          abs(result['extra_l']-independent['extra_l']) < 1e-8, 'Binary reconstructions disagree')
    changed = [k for k in REFERENCE_FIELDS if result[k] != projection[k]]
    diff = result['extra_l']-projection['extra_l']
    return dict(changed=changed, native_minus_reference_l=diff,
                flagged=bool(changed) or abs(diff) > .5)


def matched_summary(rows, rules):
    verified = [r for r in rows if r['status'] == 'verified']
    tables = {}
    for t in WINDOWS:
        table = {}
        for name in rules:
            entries = [r['rules'][name][str(t)] for r in verified]
            monitored = [e['original_formula'] for e in entries]
            follow = [e['followup']['alarm_s'] for e in entries if e['followup']['alarm_s'] is not None]
            table[name] = dict(eligible=sum(x['eligible'] for x in monitored),
                               timely_eligible=sum(bool(x['eligible'] and x['timely']) for x in monitored),
                               occupied_clean_s=sum(x['occupied_clean_s'] for x in monitored),
                               clean_s=sum(x['clean_s'] for x in monitored),
                               follow_count=len(follow), unavailable=len(entries)-len(follow),
                               alarm_in_followup_s=sum(follow) if follow else None,
                               above_six_s=sum(x>6 for x in follow) if follow else None,
                               scored=sum(x['scored'] for x in monitored))
        tables[str(t)] = table
    return dict(attempts=len(rows), verified=len(verified), totals=tables)


def run_pair(raw, out, run, archive, key, spec, plan, projected, original, guest):
    arms, failures = physics.read_pair(raw, archive, key, spec, plan['engine'])
    item = dict(id=key, spec=spec, physics={r:v['metrics'] for r,v in arms.items()}, reasons=failures)
    if failures:
        return dict(**item, status='withheld', rules={})
    directory = raw/key
    witness_result = witness.measure(spec, directory/'reference', directory/'case')
    bins = recovery.bins({r:a['flows'] for r,a in arms.items()}, spec, gd.END)
    labels = {e:recovery.classify(bins, e) for e in WINDOWS}
    head = labels[3600]
    check((head['onset_s'], head['incremental_clear_s'], head['qualifying_s']) ==
          (original['onset_s'], original['recovery_s'], original['qualifying_s']) and
          abs(head['extra_l']-original['excess_l']) < 1e-8, 'First-hour service changed')
    contrast = compare(labels[gd.END], witness_result, projected)
    stream = {r:a['volumes'] for r,a in arms.items()}
    header = dict(abi='plantarena.passive.v1',port='instrument.reported',sample_period_s=1,
                  semantic='stored_volume',unit='m3',scale=spec['capacity_m3'])
    assignment = dict(public=identity([header,stream]), participants={n:identity(r) for n,r in plan['rules'].items()},
                      per_rule=read(gd.DESIGN)['per_rule_pair'])
    if run:
        (out/key).mkdir()
        gd.write(out/key/'assignment.json', assignment)
    check(identity(read(out/key/'assignment.json')) == identity(assignment), 'Unequal participant budget')
    by_rule = {}
    for name, rule in plan['rules'].items():
        path = out/key/name
        if run:
            path.mkdir()
        scores, bits = trace(rule, header, stream, path, run)
        summaries = {str(e):report(rule, header, stream, scores, bits, labels[e], e, witness_result['agrees'])
                     for e in WINDOWS}
        prior = original['monitors'].get(name)
        if name == 'guest':
            prior = next((row['monitors']['candidate'] for row in guest if row['spec'] == spec), None)
        if prior is not None:
            check(identity(prior) == identity(summaries['3600']['original_formula']),
                  'First-hour alarms differ for '+name)
        by_rule[name] = summaries
        check(assignment['public'] == identity([header, stream]), 'Public stream changed')
    services = {str(e):{k:v for k,v in labels[e].items() if k not in ('excluded','qualifying')} for e in WINDOWS}
    return dict(**item, status='verified', service=services, witness=witness_result,
                reference=contrast, rules=by_rule)


def execute(raw, seal, out, verify=None):
    plan = confirm(raw, seal)
    policy = dict(raw_sha256=seal, design_sha256=gd.POLICY, sources=pins(), admitted=False,
                  formal_rank=None, field_calibrated=False)
    run = verify is None
    if run:
        out.mkdir(exist_ok=False, parents=True)
        gd.write(out/'protocol.json', policy)
    else:
        check(digest(out/'receipt.json') == verify and gd.inventory(out) == read(out/'receipt.json')['files']
              and identity(read(out/'protocol.json')) == identity(policy), 'Untrusted review inputs')
    guest = read(gd.DATA/'guest-summary.json')['rows']
    model = read(gd.DATA/'tail02.json')['rows']
    rows = []
    with ZipFile(gd.DATA/'elevated01.zip') as archive:
        primary = decode(archive.read('summary.json'))['rows']
        for i, (key, spec) in enumerate(plan['cases'].items()):
            check(key == primary[i]['id'] == model[i]['id'] and
                  spec == primary[i]['spec'] == model[i]['spec'], 'Unmatched secondary analysis')
            projection = model[i]['results'][-1]['extended']
            try:
                result = run_pair(raw, out, run, archive, key, spec, plan, projection, primary[i], guest)
            except (ValueError, ArithmeticError, KeyError, IndexError, OSError, TimeoutError) as exc:
                if not run:
                    raise
                result = dict(id=key, spec=spec, status='failed', error=type(exc).__name__,
                              reasons=[str(exc)[:250]], rules={})
            rows.append(result)
            print(key, result['status'], result['reasons'], flush=True)
    report_data = dict(**policy, **matched_summary(rows, plan['rules']), rows=rows)
    check(confirm(raw, seal) == plan and pins() == policy['sources'], 'Evidence changed during evaluation')
    if run:
        gd.write(out/'summary.json', report_data)
        gd.write(out/'receipt.json', dict(files=gd.inventory(out), **policy))
    else:
        check(identity(report_data) == identity(read(out/'summary.json')) and
              identity(read(out/'receipt.json')) == identity(dict(files=gd.inventory(out), **policy))
              and digest(out/'receipt.json') == verify, 'Changed result or transcript')
    print(json.dumps(dict(receipt=digest(out/'receipt.json'), verified=report_data['verified'],
                          flagged=[r['id'] for r in rows if r.get('reference',{}).get('flagged')],
                          admitted=False)))
    return report_data['verified'] == 24


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    acquisition = commands.add_parser('acquire')
    acquisition.add_argument('raw', type=Path)
    for action in ('score','verify'):
        sub = commands.add_parser(action)
        sub.add_argument('raw', type=Path)
        sub.add_argument('raw_sha256')
        sub.add_argument('out', type=Path)
        if action == 'verify':
            sub.add_argument('review_sha256')
    args = parser.parse_args()
    if args.action == 'acquire':
        ok = gd.acquire(args.raw)
    else:
        ok = execute(args.raw, args.raw_sha256, args.out, getattr(args, 'review_sha256', None))
    sys.exit(0 if ok else 3)
