"""Recompute S1 carriage motion with integer sums from both recorded Y traces.

Use Python 3.11 or later. No simulator, package installation or prior output tree.
Only motion and frame coverage are tested here.
"""
import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1] / 'docs/evidence/plantarena-band-20261222/closed01'
DIGEST = 'dbcd54efb759d8fcc899fb3ea541ba01909d559c32a691b1e55492c73bab30a9'
SOURCE = {
    'plant02': '11bcfa269ad9c08800236dcf200156395c9cf5f729995cd8185e4e8a99c4215a',
    'plant03': 'be4371dbf667b276d2b1bd57dcdf9ae5930079a07863c7c548862a153176473a',
}
WINDOWS = [('initial', 0, 12), ('index', 12, 252), ('filled_hold', 252, 2052),
           ('retract', 2052, 2412), ('drain', 2412, 3552), ('cleared_hold', 3552, 81504)]
HZ = 120
SCALE = 1 << 149  # Every finite binary32 value is an integer multiple of this reciprocal.


def check(ok, message):
    if not ok:
        raise ValueError(message)


def units(x):
    check(type(x) in (int, float) and math.isfinite(x), 'Non-finite or malformed coordinate')
    n, d = x.as_integer_ratio()
    check(SCALE % d == 0, 'Coordinate outside exact scale')
    return n * (SCALE // d)


def read_stream(z, key):
    content = hashlib.sha256()
    y, v, targets = [], [], []
    with z.open(key + '/collector_frames.jsonl') as raw:
        for frame, line in enumerate(raw):
            content.update(line)
            row = json.loads(line)
            check(row['frame'] == row['steps'] == frame and abs(row['time_s'] - frame / HZ) < 1e-9,
                  'Unaligned physical step')
            y.append(units(row['p'][1]))
            v.append(units(row['v'][1]))
            targets.append(units(row['target']))
    check(len(y) == 81505 and content.hexdigest() == SOURCE[key], 'Original frame stream changed')
    return y, v, targets


def segment(y, v, start, end):
    check(0 <= start < end < len(y) == len(v), 'Incomplete window')
    # Right integration is sum(v[1:]) / Hz. Trapezoids differ only at the endpoints.
    denominator = 2 * HZ * SCALE
    total = peak = gap = 0
    first = None
    for i in range(start + 1, end + 1):
        total += v[i]
        right = 2 * total
        trap = right + v[start] - v[i]
        position = (y[i] - y[start]) * 2 * HZ
        peak = max(peak, abs(right - position), abs(trap - position))
        gap = max(gap, abs((y[i] - y[i-1]) * HZ - v[i]))
        # Exactly 2 mm and 5 mm/s are allowed. Test every prefix before rounding.
        if first is None and (peak * 500 > denominator or gap * 200 > SCALE):
            first = i
    return dict(increments=end - start, displacement_m=position / denominator,
                right_integral_m=right / denominator, trapezoid_m=trap / denominator,
                worst_prefix_m=peak / denominator, worst_speed_gap_m_s=gap / SCALE,
                first_breach=first, passed=first is None)


def audit():
    archive = ROOT / 'motion.zip'
    check(hashlib.sha256(archive.read_bytes()).hexdigest() == DIGEST, 'Different archive')
    result = {}
    with ZipFile(archive) as z:
        check(z.namelist() == [k + '/collector_frames.jsonl' for k in SOURCE], 'Unexpected inputs')
        for key in SOURCE:
            y, v, targets = read_stream(z, key)
            if key == 'plant02':
                original = targets
            else:
                check(targets == original, 'Actuator targets differ')
            result[key] = {name: segment(y, v, lo, hi) for name, lo, hi in WINDOWS}
    failed = [(k, label) for k in result for label, val in result[k].items() if not val['passed']]
    check(failed == [('plant02', 'cleared_hold')] and
          result['plant02']['cleared_hold']['first_breach'] == 5393, 'Unexpected history')
    check(all(v['cleared_hold']['displacement_m'] == 0 for v in result.values()), 'Dock moved')
    return dict(recording_sha256=SOURCE, targets_match=True, reproduced=True, traces=result,
                whole_testbed_qualified=False, formal_rank=None, customer_release=False)


if __name__ == '__main__':
    data = audit()
    print(json.dumps(data, indent=2, allow_nan=False))
