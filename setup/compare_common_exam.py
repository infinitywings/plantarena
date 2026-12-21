"""Compare two completed local submissions to the same externally pinned fixed exam.

Run audit_common_exam.py on both directories as a separate check of physical and
metric validity. This comparator checks exact reproducibility after excluding
two nondeterministic clocks. A second execution adds no physical sample.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unique(items):
    obj = dict(items)
    check(len(items) == len(obj), 'duplicate key')
    return obj


def read(data):
    obj = json.loads(data, object_pairs_hook=unique)
    check(type(obj) is dict, 'expected object')
    return obj


def encode(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()


def compare(first, repeat, pin):
    expected = pin.read_text('ascii').strip()
    check(not first.samefile(repeat), 'two separate folders required')
    for root in (first, repeat):
        check(not pin.resolve().is_relative_to(root.resolve()), 'external pin required')
        check(digest(root/'plan.json') == expected, 'plan binding')
    plan = read((first/'plan.json').read_bytes())
    models = {m['id']: m['sha256'] for m in plan['detectors']}
    pairs = {p['id']: p for p in plan['pairs']}
    check(plan['track'] == 'fixed' and len(models) == len(plan['detectors']) >= 2
          and len(pairs) == len(plan['pairs']) > 0
          and len({p['pair_id'] for p in pairs.values()}) == len(pairs)
          and all(re.fullmatch('[a-zA-Z0-9_]+', k) for k in (*models, *pairs)), 'invalid roster')
    counts = {m: 0 for m in models}
    signatures = {}
    clocks = []
    baseline = None
    for root in (first, repeat):
        check(digest(root/'protocol.md') == plan['protocol_sha256'], 'protocol')
        summary = read((root/'summary.json').read_bytes())
        check(summary['status'] == 'complete' and summary['plan_sha256'] == expected
              and summary['formal_rank'] is None and set(summary['detectors']) == set(models), 'summary')
        observed = {}
        for m, fingerprint in models.items():
            check(digest(root/'detectors'/(m+'.py')) == fingerprint, 'detector')
            totals = summary['detectors'][m]
            observed[m] = totals.pop('wall_s')
            check(type(observed[m]) in (int, float) and 0 <= observed[m] <= plan['wall_s']
                  and totals['episodes'] == 2*len(pairs) == plan['episodes_per_detector']
                  and totals['sim_ticks'] == plan['sim_ticks_per_detector']
                  and totals['scored'] == sum(2*(p['end']-p['warmup']) for p in pairs.values()), 'budget')
        clocks.append(observed)
        if baseline is None:
            baseline = encode(summary)
        check(baseline == encode(summary), 'different totals')
        expected_files = {root/'results'/m/k/f for m in models for k in pairs
                          for f in ('reference.jsonl', 'case.jsonl', 'report.json')}
        check(expected_files == {f for f in (root/'results').rglob('*') if f.is_file()}, 'unexpected result set')
    for m in models:
        for k, p in pairs.items():
            a, b = [r/'results'/m/k for r in (first, repeat)]
            check(not (a/'report.json').samefile(b/'report.json') and
                  digest(a/'report.json') == digest(b/'report.json'), 'different pair report')
            target = signatures[m+'/'+k] = {'report_sha256': digest(a/'report.json')}
            for arm in ('reference', 'case'):
                x, y = [path/(arm+'.jsonl') for path in (a,b)]
                check(not x.samefile(y), 'shared ledger')
                h = hashlib.sha256()
                with x.open('rb') as left, y.open('rb') as right:
                    for tick, u, v in zip(range(p['end']), left, right, strict=True):
                        l, r = read(u), read(v)
                        for row in (l, r):
                            ns = row.pop('elapsed_ns')
                            check(type(ns) is int and 0 <= ns <= plan['watchdog_s']*1e9, 'watchdog')
                            check(row['seq'] == tick+1 and row['tick'] == row['available_tick'] == tick,
                                  'sequence')
                        check(encode(l) == encode(r), f'decision drift {m} {k} {arm} {tick}')
                        h.update(encode(l)+b'\n')
                        counts[m] += 1
                target[arm+'_sha256'] = h.hexdigest()
    return dict(version='plantarena.repeat.v1', passed=True, plan_sha256=expected,
                omitted_from_equality=['elapsed_ns', 'wall_s'], wall_s=clocks, matched_opportunities=counts,
                identical_reports=len(signatures), deterministic_sha256=signatures,
                additional_physical_pairs=0, formal_rank=None)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('first', 'repeat', 'pin', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    receipt = compare(args.first, args.repeat, args.pin)
    with args.output.open('x', encoding='utf-8', newline='\n') as out:
        json.dump(receipt, out, indent=2, allow_nan=False)
        out.write('\n')
    print(receipt['matched_opportunities'], receipt['identical_reports'], digest(args.output))
