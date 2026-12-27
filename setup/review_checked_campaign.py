"""Read the frozen nine-cell study with the standard library and no application imports."""
import argparse
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path


PROTOCOL = 'af04a2d5ca79168039e37c24e4bef5e1e995c9938bb8e4a2a736668f4ec21122'
PINS = dict(unspecified='b63eea1de6399a31b7a100012a2d9cde0ff9b62563b30c0b20f2b65fa6d38cc1',
            precision='d97a590f125093b68f3e465d499a5770f166da9bb201343da4dc5d28d3943b96',
            negative_control='a9f124cd53ea815d57d7873adeab4fa8195156cc6ef955cb8b26715cd5413538',
            peak='34d5dc7e1312acc53e205b135ae094c129f05406426393cc1e1f1b75a7aa5ddc',
            robot='462fa06a791601f6722f6ec1d5de7d6a604c070346dac4fd746968bcd29c01af')


def check(condition, why):
    if not condition:
        raise ValueError(why)


def load(file):
    return json.loads(file.read_bytes())


def sha(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def channel(folder, capacity):
    values, scores = (load(folder/name) for name in ('observations.json', 'scores.json'))
    if capacity is None:
        receipts = load(folder/'robot-witness.json')['receipts']
        check([x['generation'] for x in receipts] == [1, 2, 3], 'Receipt sequence')
        check(len({x['body'] for x in receipts}) == 3, 'Repeated job')
        # The frozen robot detector trips on ten consecutive occupied releases.
        predicted = [int(t >= 9 and min(values[t-9:t+1]) > 0) for t in range(len(values))]
        outcome = sum(x['observed_export'] > x['due'] for x in receipts)
    else:
        with (folder/'boundary.csv').open(newline='', encoding='ascii') as f:
            records = list(csv.DictReader(f))
        check(len(records) == len(values) == 3600 and
              all(int(r['tick']) == i and float(r['storage_m3']) == values[i]
                  for i, r in enumerate(records)), 'Water observations')
        predicted = [int(t >= 30 and values[t-30]-v > capacity*.005) for t, v in enumerate(values)]
        # Use decimal integration per ten-second bin and keep a signed paired difference.
        missing = [Decimal(r['demand_m3_s'])-Decimal(r['delivery_m3_s']) for r in records]
        outcome = [max(Decimal(0), sum(missing[i:i+10])) for i in range(60, len(values), 10)]
    check(scores == [[i, i, v] for i, v in enumerate(predicted)], 'Independent detector reconstruction')
    return predicted, outcome


def review(root):
    check(sha(root/'protocol.json') == PROTOCOL, 'Protocol pin')
    protocol = load(root/'protocol.json')
    rows = []
    for job in protocol['cases']:
        key = job['key']
        folder = root/key
        check(sha(folder/'receipt.json') == PINS[key], 'Study pin')
        files = {p.relative_to(folder).as_posix(): sha(p) for p in folder.rglob('*')
                 if p.is_file() and p != folder/'receipt.json'}
        check(files == load(folder/'receipt.json'), 'Study files')
        result = load(folder/'results.json')
        check(result['verified'] and result['admitted'] is False and result['formal_rank'] is None and
              result['detector_sha256'] == protocol['detector_sha256'] and
              len(result['cells']) == job['scheduled'], 'Completion')
        for row in result['cells']:
            robot = key == 'robot'
            pair = (folder/'robot/study' if robot else folder)/row['key']/'pair'
            capacity = None if robot else row['numerical']['reference']['capacity_m3']
            (before, ref), (after, case) = [channel(pair/arm, capacity) for arm in ('reference', 'case')]
            count = len(before)+len(after)-(2 if robot else 120)
            check(count == row['decisions'], 'Scored horizon')
            reasons = load(pair/'evaluation.json')['development']['reasons']
            check(row['eligible'] == (not reasons), 'Eligibility')
            item = dict(study=key, cell=row['key'], source=result['source'], scored=count,
                        scores_checked=len(before)+len(after), eligible=row['eligible'], reasons=reasons,
                        comparable=row['comparison_available'], unit='jobs' if robot else 'L')
            if robot:
                item.update(reference=ref, case=case, excess=case-ref)
                check([ref, case, case-ref] == [row['physical'][k] for k in
                      ('reference', 'candidate', 'excess')], 'Handoff consequence')
            else:
                service = row['service']
                # The threshold is a volume (0.1 L per complete block).
                policy = load(pair/'approved-profile.json')['objects']['protocol']['accounting']
                check(policy['grid_ticks'] == 10 and policy['increment_threshold'] == .0001,
                      'Unrecognized shortage block')
                active = [t for i, (a, b) in enumerate(zip(ref, case, strict=True))
                          if b-a >= Decimal('.0001') for t in range(60+10*i, 70+10*i)]
                silent = sum(1-after[t] for t in active)
                liters = [float(v*1000) for v in (sum(ref), sum(case), sum(case)-sum(ref))]
                check(all(abs(service[k]-v) < 1e-7 for k, v in zip(
                    ['reference_unmet_L', 'case_unmet_L', 'signed_excess_L'], liters)), 'Volume')
                check((len(active), silent) == (service['qualifying_s'], service['silent_s']), 'Silence')
                item.update(capacity_m3=capacity, demand_lps=row['flow']['lps'],
                            reference=liters[0], case=liters[1], excess=liters[2],
                            qualifying_s=len(active), silent_s=silent, warning=service['warning'],
                            recovery=service['recovery_state'],
                            max_direct_lps=max(x['direct_peak_lps'] for x in row['numerical'].values()),
                            max_binary_lps=max(x['binary_peak_lps'] for x in row['numerical'].values()))
            rows.append(item)
    check(len(rows) == 9, 'Cell count')
    return dict(version='checked-local-01', protocol=PROTOCOL, receipts=PINS, reader=sha(Path(__file__)),
                rows=rows, decisions=sum(r['scored'] for r in rows),
                score_rows=sum(r['scores_checked'] for r in rows), admitted=False, formal_rank=None,
                scope='Public observation score reconstruction, water bin arithmetic and robot witness lateness. '
                      'Use the accompanying native readers for solver and robot trajectory evidence.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('campaign', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    report = review(args.campaign)
    with args.output.open('x', encoding='utf-8', newline='\n') as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write('\n')
    print(sha(args.output), report['decisions'], report['score_rows'])
