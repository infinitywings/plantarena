"""Independent service witness for one- and four-hour elevated EPANET pairs.

Uses binary outlet demand and direct toolkit readings only.  Engine identity,
model validation and physical admission are separate checks.  This witness
issues no qualification or ranking.  The closing sample is checked but supplies
no interval.  A missing or malformed direct reading fails the comparison.
"""
from __future__ import annotations

import csv
from fractions import Fraction
from hashlib import sha256
import io
import math
from pathlib import Path
import re
import struct

_MAGIC = 516114521
_FLOAT = struct.Struct('<f')
_CSV = ['tick', 'customer', 'pressure_m', 'delivery_lps', 'ideal_lps', 'iterations']
_LIMIT = .0001  # cubic metres per 10 seconds
_DIRECT_GAP = 2e-6  # L/s per outlet


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _f32(value):
    return _FLOAT.unpack(_FLOAT.pack(value))[0]


def _geometry(spec):
    _require(isinstance(spec, dict) and set(spec) == {
        'layout', 'outlets', 'capacity_m3', 'demand_lps', 'split'}, 'Missing or extra gravity field')
    count, rate = spec['outlets'], spec['demand_lps']
    _require(type(count) is int and count in (1, 2) and spec['split'] == 'equal'
             and (spec['layout'] == 'direct' or (spec['layout'] == 'trunk' and count == 2)),
             'Invalid service geometry')
    _require(type(spec['capacity_m3']) is float and 10 <= spec['capacity_m3'] <= 16
             and type(rate) is str and re.fullmatch(r'[0-9](?:\.[0-9]{0,6})?', rate)
             and Fraction(15, 4) <= Fraction(rate) <= 5, 'Unsupported supply request')
    return ('CUSTOMER', 'CUSTOMER2')[:count], Fraction(rate)/count


def _periods(data, spec, names, end):
    shared = spec['layout'] == 'trunk'
    nodes = ('PUMP_OUT',) + ('HEADER',)*shared + names + ('SOURCE', 'BUFFER')
    links = ('FILTER',) + ('TRUNK',)*shared + ('OUTLET', 'OUTLET2')[:len(names)] + ('PUMP',)
    n, m = len(nodes), len(links)
    size = struct.Struct(f'<{4*n + 8*m}f')
    # Locate periods from their tail count, independently of any storage reader.
    first = len(data) - 28 - (end+1)*size.size
    ids_end = 884 + 32*(n+m)
    _require(first == ids_end + 20*m + 16 + 4*n + 32, 'Incorrect report extent')
    _require(struct.unpack_from('<15i', data) ==
             (_MAGIC, 20012, n, 2, m, 1, 0, 0, 0, 5, 2, 0, 0, 1, end),
             'Unexpected hydraulic units, topology or clock')
    count, warning, magic = struct.unpack_from('<3i', data, -12)
    _require(count == end+1 and warning >= 0 and magic == _MAGIC, 'Bad report footer')
    ids = tuple(data[i:i+32].rstrip(b'\0').decode('ascii') for i in range(884, ids_end, 32))
    _require(ids == nodes+links, 'Unexpected report labels')
    area = struct.unpack_from('<f', data, ids_end + 12*m + 12)[0]
    _require(abs(area * .3048**2 * 4 - spec['capacity_m3']) < 2e-5, 'Tank mismatch')
    payload = memoryview(data)[first:-28]
    return (size.iter_unpack(payload), [nodes.index(k) for k in names], n, m,
            sha256(payload[:360*size.size]).hexdigest(), warning)


def _read(folder, name):
    path = folder / name
    _require(folder.is_dir() and not folder.is_symlink() and path.is_file() and not path.is_symlink(),
             f'Expected a local file for {name}')
    return path.read_bytes()


def _arm(folder, spec, names, request, end, standby):
    raw = _read(folder, 'hydraulic.bin')
    periods, taps, n, m, prefix, warning = _periods(raw, spec, names, end)
    rows = csv.reader(io.StringIO(_read(folder, 'observed.csv').decode('ascii')), strict=True)
    _require(next(rows, None) == _CSV, 'Unexpected observation columns')
    native, direct, envelope = {}, {}, {}
    target = 10 * float(request / 1000)
    scale = _f32(.001)
    for t, frame in enumerate(periods):
        if t % 10 == 0:
            binary_values, direct_values = [[] for _ in taps], [[] for _ in taps]
            rounding_l = 0.
        on = not standby or not (360 <= t < 1800)
        _require(frame[4*n + 5*m - 1] == (3. if on else 2.)
                 and frame[4*n + 6*m - 1] == float(on), f'Wrong pump state at {t}')
        for j, pos in enumerate(taps):
            row = next(rows, None)
            _require(row and len(row) == 6 and row[:2] == [str(t), names[j]]
                     and row[5].isdigit() and int(row[5]) >= 1, f'Invalid outlet or clock at {t}')
            pressure, actual, ideal = map(float, row[2:5])
            expected = float(request) * math.sqrt(max(0., min(1., pressure/8)))
            delivered = frame[pos]
            _require(all(map(math.isfinite, (pressure, actual, ideal, delivered)))
                     and min(delivered, actual) >= 0 and abs(ideal-expected) <= 1e-12
                     and abs(pressure-frame[2*n+pos]) <= 2e-6
                     and abs(actual-delivered) <= _DIRECT_GAP,
                     f'Inconsistent outlet measurements at {t}')
            # Preserve the public binary32 m³/s conversion on just the native path.
            converted = _f32(delivered * scale)
            binary_values[j].append(converted)
            direct_values[j].append(actual/1000)
            rounding_l += abs(1000*converted - delivered)
        if t >= 60 and t % 10 == 9:
            # Each tap is integrated before clipping. Cross-tap surplus cannot offset loss.
            native[t-9] = math.fsum(max(0., target-math.fsum(xs)) for xs in binary_values)
            direct[t-9] = math.fsum(max(0., target-math.fsum(xs)) for xs in direct_values)
            envelope[t-9] = rounding_l + 10*len(taps)*_DIRECT_GAP
    _require(next(rows, None) is None, 'Extra direct samples')
    return native, direct, envelope, prefix, warning


def _resolve(reference, case, end):
    times = range(60, end, 10)
    delta = {t: case[t]-reference[t] for t in times}
    onset = next((t for t in times if delta[t] >= _LIMIT), None)
    impaired = [t for t in times if reference[t] >= _LIMIT]

    def clearance(loss):
        if onset is None:
            return None, []
        pending = None
        for t in range(max(1800, onset), end, 10):
            if loss[t] >= _LIMIT:
                pending = None
            elif pending is None:
                pending = t
            else:
                return pending, [i for i in range(t+10, end, 10) if loss[i] >= _LIMIT]
        return None, []

    incremental, relapse = clearance(delta)
    absolute, absolute_relapse = clearance(case)
    follow = 'not_observed'
    if incremental is not None and incremental+300 <= end:
        impaired_window = any(reference[t] >= _LIMIT or case[t] >= _LIMIT
                              for t in range(incremental, incremental+300, 10))
        follow = 'impaired' if impaired_window else 'complete_clean'
    return dict(onset_s=onset, incremental_clear_s=incremental, absolute_clear_s=absolute,
                baseline_impaired_s=10*len(impaired),
                first_baseline_impairment_s=impaired[0] if impaired else None,
                clearance_followup=follow, extra_l=1000*math.fsum(delta.values()),
                incremental_relapse_s=relapse, absolute_relapse_s=absolute_relapse,
                qualifying_s=sum(10 for value in delta.values() if value >= _LIMIT),
                case_last_shortage_l=1000*case[end-10],
                reference_last_shortage_l=1000*reference[end-10])


def _compare(a, b, end):
    native, direct = _resolve(a[0], b[0], end), _resolve(a[1], b[1], end)
    peak = dict(reference=0., case=0., incremental=0.)
    near, different = [], []
    for t in range(60, end, 10):
        for field, binary, csv_value, band in (
            ('reference', a[0][t], a[1][t], a[2][t]),
            ('case', b[0][t], b[1][t], b[2][t]),
            ('incremental', b[0][t]-a[0][t], b[1][t]-a[1][t], a[2][t]+b[2][t])
        ):
            peak[field] = max(peak[field], 1000*abs(binary-csv_value))
            change = (binary >= _LIMIT) != (csv_value >= _LIMIT)
            # Per-bin worst case from direct measurement tolerance plus the
            # observed float32 conversion. This is a precision check only.
            if change or 1000*min(abs(binary-_LIMIT), abs(csv_value-_LIMIT)) <= band:
                record = dict(start_s=t, field=field, binary_l=1000*binary,
                              csv_l=1000*csv_value, tolerance_l=band)
                near.append(record)
                if change:
                    different.append(record)
    return dict(**native, csv=direct, peak_gap_l=peak, near_threshold=near, disagreements=different,
                agrees=not different, compared_bins=(end-60)//10,
                binary_warnings=dict(reference=a[4], case=b[4]))


def measure(spec: dict, reference: Path, case: Path, duration: int = 14400) -> dict:
    """Return binary service decisions, direct CSV decisions and bin discrepancies.

    The caller must separately validate model, physics, solver warnings and
    file integrity. The CSV and binary are two exports of the same solver.
    """
    _require(type(duration) is int and duration in (3600, 14400), 'Unsupported observation horizon')
    names, request = _geometry(spec)
    try:
        a = _arm(Path(reference), spec, names, request, duration, False)
        b = _arm(Path(case), spec, names, request, duration, True)
        _require(a[3] == b[3], 'Mismatched pre-standby period')
        return _compare(a, b, duration)
    except (OSError, csv.Error, struct.error) as exc:
        raise ValueError('Cannot reconstruct service observations') from exc
