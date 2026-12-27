"""Offline, independent standby equations for the frozen two reserve layouts.

Only read input files and recorded states. No shared libraries or EPANET
model calls. All results are numerical diagnostics on these particular runs.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import itertools
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / 'outputs/plantarena_structure_20261221/trial01'
POOL = ROOT / 'outputs/plantarena_plc_20261221'
VERSIONS = POOL / 'versions01'
SOURCES = POOL / 'epanet_sources'

REPORT = 'c3d97a43ada6d60c10ed16ee24c7fb1d4297e9aead2f87d6ee02f55fe31e6587'
PARENT = '1cd5ede1e286fb536a9ba4621f3c6b3a074a8d9f5273a89e7c6cc0778de2106e'
ADDITIONAL = {
    '2.2': {
        'types.h': '48d8395f36cd0e0699d02e0aa70850cda13c6120ce0f8eeaefbe16b5593e1bc2',
        'input1.c': '7488473ebec04cf0db2ac51554140f3957a760f5a1ffd7ada0279eecf64eac68',
        'hydstatus.c': 'ca19cbbd07e737034f06646ffd039073879a2129d0e4f0da8db5b112feb35898',
        'epanet.c': 'd1962ad503cbd732cee8f536b3233d24b083e3482ad573566cddcc66229e93aa'},
    '2.3': {
        'types.h': '6b4b1c0c82bd0692e3a27757aac8d5af93bbe952d67fb46827719f6977ee7a8f',
        'input1.c': '5bc0c914069a3b0c9f88159e8bca5564d02f5f222a9646f19dc7658874cb7a97',
        'hydstatus.c': '0bb5faeb4a30e53d40992a8807e10773bc43e4da05fdd1aa4bd36bb9f1111a2f',
        'epanet.c': 'df31cbf8c40a90f6a94247093cf887612d119c7989f5c80cef0fe734691317be'}}
ARMS = ('original_22', 'min_two_22', 'original_23')
SETTINGS = ('1e-4', '1e-5')
DEMANDS = {'lower': '2.0000000001', 'litres': '3.97', 'upper': '5.9999999999'}
JOINS = ('downstream', 'upstream')
CELLS = tuple(a + '_' + b for a, b in itertools.product(DEMANDS, JOINS))
START, END = 360, 1800
DIAMETER = 1.7841241162
AREA = math.pi * DIAMETER**2 / 4
CSV_FIELDS = ['t', 'p_m', 'q_lps', 'ideal_lps', 'iterations', 'change', 'outlet_lps',
              'volume_m3', 'in_lps', 'out_lps', 'reserve_lps']


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(file):
    with file.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def pinned(file, expected):
    check(file.is_file() and not file.is_symlink() and digest(file) == expected, 'Evidence drift ' + file.name)
    return file


def read(file):
    return json.loads(file.read_bytes())


N = 1.852
FT_M = .3048
CFS_LPS = 28.317
HEAD_BAND_M = .0005 * FT_M
FLOW_BAND_LPS = .0001 * CFS_LPS
SCREEN = .001
STEPS = 48
# Each one-second state advances the tank in internal ft and ft^3/s.
DELTA_HEAD = FT_M**3 / (CFS_LPS * AREA)

@dataclass(frozen=True)
class Pipe:
    a: float
    b: float

    @classmethod
    def convert(cls, length_m, diameter_mm, roughness, minor):
        d = diameter_mm / (1000 * FT_M)
        a = 4.727 * length_m / roughness**N / d**4.871 / CFS_LPS**N
        b = .02517 * FT_M * minor / d**4 / CFS_LPS**2
        return cls(a, b)

    def __call__(self, q):
        return self.a * q**N + self.b * q*q

    def __add__(self, other):
        return Pipe(self.a + other.a, self.b + other.b)


@dataclass(frozen=True)
class Result:
    q: float
    pressure: float
    reserve: float
    tank: float
    manifold: float
    closed_tee: float
    q_width: float
    p_width: float


@dataclass(frozen=True)
class Network:
    demand: float
    tank_return: Pipe
    reserve_pipe: Pipe
    outlet: Pipe
    head: float = 7.6

    def solve(self, tank_head, *, hold_closed=False):
        check(math.isfinite(tank_head) and 6. < tank_head < 10., 'Requires an interior tank level')
        # First test whether the tank alone can serve full demand.
        demand, to_m, outlet = self.demand, self.tank_return, self.outlet
        a = to_m.a + outlet.a
        if tank_head >= 8. + a * demand**N:
            p = tank_head - a * demand**N
            h = tank_head - to_m.a * demand**N
            return Result(demand, p, 0., demand, h, h, 0., 0.)
        # Partly served. First close the reserve, then check the head at the tee.
        lo, hi = 0., demand
        for _ in range(STEPS):
            q = (lo + hi)/2
            if tank_head - a * q**N > 8*(q/demand)**2:
                lo = q
            else:
                hi = q
        q0 = (lo + hi)/2
        h0 = tank_head - to_m.a * q0**N
        if h0 >= self.head or hold_closed:
            check(h0 >= self.head - HEAD_BAND_M, 'Closed alternative outside the check-valve head band')
            return Result(q0, tank_head - a * q0**N, 0., q0, h0, h0,
                          hi-lo, a * (hi**N-lo**N))
        # Reserve supplies the tee in addition to the tank. At fixed reserve
        # flow, both the tee head and the positive tank flow are known.
        def split(s):
            h = self.head - self.reserve_pipe(s)
            t = (max(0., tank_head - h) / to_m.a)**(1/N)
            return s + t, h, t

        lo, hi = 0., demand
        check(self.head - self.reserve_pipe(hi) > 0, 'Reserve branch outside this graph')
        for _ in range(STEPS):
            s = (lo + hi)/2
            q, h, _ = split(s)
            if h - outlet.a * q**N > 8*(q/demand)**2:
                lo = s
            else:
                hi = s
        s = (lo + hi)/2
        q, h, t = split(s)
        qlo, hhi, tlo = split(lo)
        qhi, hlo, _ = split(hi)
        check(tlo > 0 and qhi < demand and 0 < hlo <= hhi <= self.head,
              'Equilibrium outside the discharging tank regime')
        return Result(q, h - outlet.a * q**N, s, t, h, h0, qhi - qlo,
                      hhi - hlo + outlet.a * (qhi**N - qlo**N))


def read_graph(text, name):
    """Admit only the exact pump-standby topology and one-customer hydraulic regime."""
    parts = {}
    section = None
    for line in text.splitlines():
        data = line.split(';', 1)[0].strip()
        if not data:
            continue
        if data.startswith('['):
            section = data.strip('[]')
            check(section not in parts, 'Repeated input section')
            parts[section] = []
        else:
            parts[section].append(data.split())
    check(name in CELLS, 'Unknown topology')
    group, join = name.split('_')
    demands = {k: (Decimal(z), Decimal(q)) for k, z, q in parts['JUNCTIONS']}
    nominal = Decimal(DEMANDS[group])
    check(len(parts['JUNCTIONS']) == 4 and demands == {
        'PUMP_OUT': (0, 0), 'MANIFOLD': (0, 0), 'CUSTOMER': (0, nominal), 'ENTRY': (0, 0)},
        'Demand, elevation or junction differs')
    check(parts['RESERVOIRS'] == [['SOURCE', '0'], ['RESERVE', '7.6']] and
          parts['TANKS'] == [['BUFFER', '6', '3', '0', '4', '1.7841241162', '0']],
          'Unrecognized head or storage')
    check(not any(parts[k] for k in ('DEMANDS', 'EMITTERS', 'STATUS', 'RULES', 'VALVES', 'PATTERNS'))
          and parts['PUMPS'] == [['PUMP', 'SOURCE', 'PUMP_OUT', 'HEAD', 'PUMP_CURVE']],
          'Extra devices or water paths')
    check(['HYDRAULIC', 'TIMESTEP', '00:00:01'] in parts['TIMES'] and
          ['DURATION', '01:00:00'] in parts['TIMES'], 'Wrong hydraulic timing')
    options = {' '.join(row[:-1]): row[-1] for row in parts['OPTIONS']}
    expected = {'HEADLOSS': 'H-W', 'UNITS': 'LPS', 'SPECIFIC GRAVITY': '1', 'DEMAND MULTIPLIER': '1',
                'DEMAND MODEL': 'PDA', 'MINIMUM PRESSURE': '0.00', 'REQUIRED PRESSURE': '8.00',
                'PRESSURE EXPONENT': '0.5'}
    check(len(options) == len(parts['OPTIONS']) and all(options[k] == v for k, v in expected.items()),
          'Pressure or pipe law differs')
    check([' '.join(r) for r in parts['CONTROLS']] == [
        'Pump PUMP Closed AT TIME 0.1', 'Pump PUMP Open AT TIME 0.5',
        'Pipe BUFFER_PIPE Closed IF Tank BUFFER above 3.8', 'Pipe BUFFER_PIPE Open IF Tank BUFFER below 3.5'],
        'Schedule changed')
    endpoints = {'FILTER': ('PUMP_OUT', 'MANIFOLD', 'Open'),
                 'RESERVE_PIPE': ('RESERVE', 'PUMP_OUT' if join == 'upstream' else 'MANIFOLD', 'CV'),
                 'OUTLET': ('MANIFOLD', 'CUSTOMER', 'Open'), 'RETURN': ('BUFFER', 'MANIFOLD', 'CV'),
                 'CV_IN': ('ENTRY', 'BUFFER', 'CV'), 'BUFFER_PIPE': ('MANIFOLD', 'ENTRY', 'Open')}
    pipes = {}
    for key, left, right, length, diameter, roughness, minor, status in parts['PIPES']:
        check(key not in pipes and (left, right, status) == endpoints.get(key), 'Unexpected pipe')
        values = [float(x) for x in (length, diameter, roughness, minor)]
        check(all(math.isfinite(v) for v in values) and min(values[:3]) > 0 and values[3] >= 0,
              'Invalid pipe coefficient')
        pipes[key] = Pipe.convert(*values)
    check(pipes.keys() == endpoints.keys() and pipes['OUTLET'].b == pipes['RETURN'].b == 0,
          'Require complete network and no secondary minor losses')
    reserve = pipes['RESERVE_PIPE']
    if join == 'upstream':
        reserve += pipes['FILTER']
    return Network(float(nominal), pipes['RETURN'], reserve, pipes['OUTLET'])


def freeze():
    parent = read(pinned(ORIGINAL / 'receipt.json', PARENT))
    original = read(pinned(ORIGINAL / 'freeze.json', parent['freeze.json']))
    report = read(pinned(VERSIONS / 'report.json', REPORT))
    check(report['admitted'] is False and report['formal_rank'] is None, 'Unexpected promotion')
    plan = read(pinned(VERSIONS / 'freeze.json', report['freeze']))
    builds = read(pinned(VERSIONS / 'builds.json', report['builds']))
    pinned(ROOT / 'setup/pda_version_trial.py', plan['script'])
    check(plan['input']['parent_sha256'] == PARENT and tuple(plan['input']['cases']) == CELLS and
          tuple(plan['engines']) == ARMS and tuple(plan['accuracy']) == SETTINGS and
          original['controls']['case_off_half_open_s'] == plan['input']['standby'] == [START, END]
          and plan['limits']['pda_lps'] == plan['input']['pda_screen_lps'] == SCREEN,
          'Unexpected prior scope')
    for tag in ('2.2', '2.3'):
        for name, value in {**plan['solver_files'][tag], **ADDITIONAL[tag]}.items():
            pinned(SOURCES / ('v' + tag) / 'src' / name, value)
    altered = pinned(VERSIONS / 'two_iteration_source/src/hydsolver.c', builds['modified_source'])
    source = (SOURCES / 'v2.2/src/hydsolver.c').read_bytes()
    condition = b'if (hasconverged(pr, relerr, &hydbal))'
    check(source.count(condition) == 1 and altered.read_bytes() == source.replace(
        condition, b'if (hasconverged(pr, relerr, &hydbal) && *iter >= 2)'), 'Modified scope')
    graphs = {}
    for name in CELLS:
        path = name + '/pair/case/hydraulic.inp'
        model = pinned(ORIGINAL / path, parent[path])
        graphs[name] = read_graph(model.read_text(encoding='ascii'), name)
        check(Decimal(original['cells'][name]['demand_lps']) == Decimal(DEMANDS[name.split('_')[0]])
              and original['cells'][name]['reserve_join'] == name.split('_')[1], 'Parent plan drift')
    check([(r['variant'], r['setting'], r['cell']) for r in report['results']] ==
          list(itertools.product(ARMS, SETTINGS, CELLS)), 'Run selection')
    for result in report['results']:
        name, variant, setting = result['cell'], result['variant'], result['setting']
        folder = VERSIONS / variant / setting / name
        for arm in ('reference', 'case'):
            saved = result[arm]
            path = name + '/pair/' + arm + '/hydraulic.inp'
            check(saved['solved'] is True and saved['accuracy'] == setting and
                  saved['base_demand_lps'] == graphs[name].demand and
                  saved['version'] == (20300 if variant == 'original_23' else 20200), 'Study condition')
            pinned(folder / arm / 'hydraulic.inp', parent[path])
            pinned(folder / arm / 'states.csv', saved['raw'])
            pinned(folder / arm / 'hydraulic.bin', saved['binary'])
    return parent, plan, report, graphs


def spans(seconds):
    runs = []
    for t in seconds:
        if runs and runs[-1][1] == t:
            runs[-1][1] += 1
        else:
            runs.append([t, t + 1])
    return runs


def boundary_limits(net):
    """Upper bounds for a closed check valve held just inside the source head band.

    With the reserve admitted, the tee head increases from H_closed by at
    most HTOL. The customer head increase cannot exceed that increment as
    outlet friction is nondecreasing in delivered flow.
    """
    pmin = net.head - HEAD_BAND_M - net.outlet(net.demand)
    check(0 < pmin < 8, 'Invalid pressure derivative bound')
    return dict(pressure_m=HEAD_BAND_M, customer_lps=HEAD_BAND_M*net.demand/(2*math.sqrt(8*pmin)),
                reserve_lps=(HEAD_BAND_M/net.reserve_pipe.a)**(1/N))


def law(pressure, demand):
    return demand * math.sqrt(max(0., min(1., pressure/8.)))


def inspect(net, state, head):
    residuals = [abs(state.q - state.tank - state.reserve),
                 abs(state.q - law(state.pressure, net.demand)),
                 abs(head - net.tank_return(state.tank) - state.manifold),
                 abs(state.manifold - net.outlet(state.q) - state.pressure)]
    if state.reserve:
        residuals.append(abs(net.head - net.reserve_pipe(state.reserve) - state.manifold))
    else:
        check(state.manifold >= net.head, 'Missed reserve pressure')
    check(state.tank > 0 and state.pressure > 0 and 0 < state.q <= net.demand
          and 0 <= state.q_width < 1e-8 and 0 <= state.p_width < 1e-8
          and max(residuals) < 1e-8, 'Equilibrium branch or numerical precision')
    return max(residuals)


def load_states(folder, demand):
    with (folder / 'states.csv').open(encoding='ascii', newline='') as f:
        src = csv.DictReader(f)
        check(src.fieldnames == CSV_FIELDS, 'Changed states schema')
        result = []
        for t, row in zip(range(3601), src, strict=True):
            check(None not in row and row['t'] == str(t) and int(row['iterations']) > 0, 'States clock')
            values = {k: float(v) for k, v in row.items()}
            check(all(map(math.isfinite, values.values())) and
                  abs(values['ideal_lps'] - law(values['p_m'], demand)) < 1e-12, 'Invalid state or PDA comparator')
            result.append(values)
    return result


def closure(samples):
    """Compare recorded pressure, junction continuity and one-step mass in native units."""
    indices = range(START, END)
    stock = []
    junction = []
    outlet = []
    for t in indices:
        r = samples[t]
        check(0 < r['volume_m3'] < 10 and r['in_lps'] == 0. and r['out_lps'] > 0
              and r['reserve_lps'] >= 0., 'Non-discharging tank or reverse supply')
        level_change = (samples[t+1]['volume_m3'] - r['volume_m3'])/2.5
        stock.append(level_change + r['out_lps']*DELTA_HEAD)
        junction.append(r['reserve_lps'] + r['out_lps'] - r['outlet_lps'])
        outlet.append(r['outlet_lps'] - r['q_lps'])
    return dict(max_step_level_residual_m=max(map(abs, stock)), cumulative_level_residual_m=math.fsum(stock),
                max_tee_residual_lps=max(map(abs, junction)), max_outlet_residual_lps=max(map(abs, outlet)),
                minimum_recorded_out_lps=min(samples[t]['out_lps'] for t in indices))


def loss(rate, flow):
    check(len(flow) == END - START, 'Incomplete diagnostic window')
    return math.fsum(max(0., 10*rate - math.fsum(flow[t:t+10])) for t in range(0, len(flow), 10))


def compare(net, alternate, samples, upstream):
    mass = closure(samples)
    off, band, mismatch, local_law, reserve_diff, peak = [], [], [], [], [], {}
    recorded, fixed, initial, snapshots = [], [], [], []
    start = 6 + samples[START]['volume_m3']/2.5
    level = start
    split_peak = customer_peak = head_peak = 0.
    active = one_step = bad_prior = observed_prior = pressure_sensitive = 0
    limits = boundary_limits(net)
    first = None
    outflow = []

    def observe(key, error, tick):
        if key not in peak or abs(error) > peak[key][0]:
            peak[key] = [abs(error), tick]

    for t in range(START, END):
        row = samples[t]
        head = 6 + row['volume_m3']/2.5
        static = net.solve(head)
        shifted = alternate.solve(head)
        dynamic = net.solve(level)
        for network, answer, h in ((net, static, head), (alternate, shifted, head), (net, dynamic, level)):
            observe('equation_residual', inspect(network, answer, h), t)
            observe('q_bracket_lps', answer.q_width, t)
            observe('p_bracket_m', answer.p_width, t)
        for k, val in (('customer_lps', row['q_lps']-static.q), ('pressure_m', row['p_m']-static.pressure),
                       ('reserve_lps', row['reserve_lps']-static.reserve), ('tank_lps', row['out_lps']-static.tank),
                       ('free_level_m', head-level), ('free_flow_lps', row['q_lps']-dynamic.q)):
            observe(k, val, t)
        if abs(row['q_lps'] - law(row['p_m'], net.demand)) > SCREEN:
            local_law.append(t)
        if static.pressure < 8:
            pressure_sensitive += 1
        if abs(row['q_lps'] - static.q) > SCREEN:
            off.append(t)
            one_step += int(row['iterations'] == 1)
            bad_prior += int(static.reserve == 0)
            if first is None:
                first = dict(t=t, recorded_lps=row['q_lps'], equilibrium_lps=static.q,
                             recorded_pressure_m=row['p_m'], equilibrium_pressure_m=static.pressure)
        if row['reserve_lps'] > 0 and not observed_prior:
            observed_prior = t
        if static.reserve > 0 and not active:
            active = t
        if abs(row['reserve_lps'] - static.reserve) > SCREEN:
            reserve_diff.append(t)
        if bool(row['reserve_lps']) != bool(static.reserve):
            mismatch.append(t)
        if abs(static.closed_tee - net.head) <= HEAD_BAND_M:
            band.append(t)
            closed = net.solve(head, hold_closed=True)
            check(abs(closed.q - static.q) <= limits['customer_lps'] and
                  abs(closed.pressure - static.pressure) <= limits['pressure_m'] and
                  static.reserve <= limits['reserve_lps'], 'CV sensitivity bound')
            snapshots.append(dict(t=t, valve_head_m=net.head-static.closed_tee,
                                  ideal_reserve_lps=static.reserve, observed_reserve_lps=row['reserve_lps'],
                                  ideal_customer_lps=static.q, closed_customer_lps=closed.q,
                                  native_customer_lps=row['q_lps']))
        # Compare the two frozen reserve paths with one and the same observed
        # head. This is a static contrast. It does not reset the dynamic run.
        down, up = (shifted, static) if upstream else (static, shifted)
        check(down.reserve + 1e-9 >= up.reserve and down.q + 1e-9 >= up.q,
              'Reserve restriction increased delivery at the same head')
        split_peak = max(split_peak, down.reserve-up.reserve)
        customer_peak = max(customer_peak, down.q-up.q)
        head_peak = max(head_peak, down.pressure-up.pressure)
        recorded.append(row['q_lps'])
        fixed.append(static.q)
        initial.append(dynamic.q)
        outflow.append(dynamic.tank)
        level -= DELTA_HEAD * dynamic.tank
    check(6 < level < 10 and abs(start - level - DELTA_HEAD*math.fsum(outflow)) < 1e-9, 'Tank propagation')
    measured = loss(net.demand, recorded)
    predicted = loss(net.demand, initial)
    return dict(samples=END-START, mass=mass, pressure_sensitive_s=pressure_sensitive,
                observed_reserve_start_s=observed_prior or None, ideal_reserve_start_s=active or None,
                one_iteration_screen_s=one_step, customer_screen_s=len(off),
                screen_while_reserve_shut_s=bad_prior, customer_intervals=spans(off),
                pressure_law_intervals=spans(local_law), first_customer_disagreement=first,
                reserve_split_over_screen_s=reserve_diff, reserve_flow_presence_difference_s=mismatch,
                within_cv_head_band_s=band, band_examples=snapshots,
                peak_absolute_and_time=peak,
                same_head_downstream_minus_upstream_max=dict(reserve_lps=split_peak, customer_lps=customer_peak,
                                                            pressure_m=head_peak),
                conditional_signed_delivery_error_L=math.fsum(a-b for a,b in zip(recorded, fixed, strict=True)),
                from_initial_head=dict(start_m=start, predicted_end_m=level,
                                       observed_end_m=6+samples[END]['volume_m3']/2.5,
                                       measured_unmet_L=measured, reference_unmet_L=predicted,
                                       reference_minus_measured_L=predicted-measured))


def compare_original(net, original, baseline):
    """Use the archived single precision projections as an additional baseline."""
    with original.open(encoding='ascii', newline='') as f:
        src = csv.DictReader(f)
        rows = []
        for t, r in zip(range(3600), src, strict=True):
            check(r['tick'] == str(t) and int(r['pump']) == int(not START <= t < END),
                  'Frozen pump schedule')
            if START <= t < END:
                check(Decimal(r['demand_m3_s'])*1000 == Decimal(str(net.demand))
                      and float(r['fill_m3_s']) == 0., 'Original demand or tank inlet changed')
                h = 6 + float(r['storage_m3'])/2.5
                native = float(r['delivery_m3_s'])*1000
                selected = net.solve(h)
                inspect(net, selected, h)
                rows.append((t, native - selected.q, native - baseline[t]['q_lps'],
                             h-6-baseline[t]['volume_m3']/2.5))
    failed = [t for t, error, _, _ in rows if abs(error) > SCREEN]
    return dict(standby_samples=len(rows), customer_screen_s=len(failed), intervals=spans(failed),
                peak_customer_lps=max(abs(r[1]) for r in rows),
                max_baseline_delivery_difference_lps=max(abs(r[2]) for r in rows),
                max_baseline_level_difference_m=max(abs(r[3]) for r in rows))


def aggregate(rows):
    return dict(standby_samples=sum(r['samples'] for r in rows),
                customer_screen_s=sum(r['customer_screen_s'] for r in rows),
                one_step_screen_s=sum(r['one_iteration_screen_s'] for r in rows),
                reserve_closed_screen_s=sum(r['screen_while_reserve_shut_s'] for r in rows),
                law_and_equilibrium_same=all(r['pressure_law_intervals'] == r['customer_intervals'] for r in rows),
                max_customer_error_lps=max(r['peak_absolute_and_time']['customer_lps'][0] for r in rows),
                max_pressure_error_m=max(r['peak_absolute_and_time']['pressure_m'][0] for r in rows),
                max_tank_step_residual_m=max(r['mass']['max_step_level_residual_m'] for r in rows),
                max_tee_residual_lps=max(r['mass']['max_tee_residual_lps'] for r in rows),
                max_head_bracket_m=max(r['peak_absolute_and_time']['p_bracket_m'][0] for r in rows),
                max_customer_bracket_lps=max(r['peak_absolute_and_time']['q_bracket_lps'][0] for r in rows),
                reserve_ambiguities=sum(len(r['reserve_flow_presence_difference_s']) for r in rows),
                ambiguities_outside_band=sum(len(set(r['reserve_flow_presence_difference_s']) - set(r['within_cv_head_band_s']))
                                             for r in rows))


def audit():
    original, plan, report, graphs = freeze()
    records, parent = [], {}
    for row in report['results']:
        variant, setting, key = row['variant'], row['setting'], row['cell']
        path = VERSIONS / variant / setting / key / 'case'
        network = graphs[key]
        upstream = key.endswith('_upstream')
        alternate = key.split('_')[0] + ('_downstream' if upstream else '_upstream')
        samples = load_states(path, network.demand)
        result = compare(network, graphs[alternate], samples, upstream)
        records.append(dict(variant=variant, setting=setting, cell=key, states_sha256=row['case']['raw'],
                            demand_lps=network.demand, **result))
        if variant == 'original_22' and setting == '1e-4':
            rel = key + '/pair/case/boundary.csv'
            parent[key] = compare_original(network, pinned(ORIGINAL / rel, original[rel]), samples)
    comparators = {variant: aggregate([r for r in records if r['variant'] == variant]) for variant in ARMS}
    return dict(version='plantarena.standby_equilibrium.v1', scope='Recorded 360..1799 s pump standby. '
                'Check valve sensitivity and an independent tank trajectory. No adjustment of saved flows.',
                interval_s=[START, END], receipt_sha256=PARENT, versions_sha256=REPORT,
                script_sha256=digest(Path(__file__)), source_commits=plan['solver_commits'],
                source_pins=ADDITIONAL, prior_screen_lps=SCREEN, new_hydraulic_runs=0,
                coefficients=dict(ft_to_m=FT_M, cfs_to_lps=CFS_LPS, tank_area_m2=AREA,
                                  level_change_m_per_L_s_step=DELTA_HEAD, height_band_m=HEAD_BAND_M,
                                  flow_tolerance_lps=FLOW_BAND_LPS, bisection_steps=STEPS),
                band_bounds={key: boundary_limits(net) for key, net in graphs.items()},
                original_structure=parent, comparisons=comparators, runs=records,
                admitted=False, formal_rank=None, formal_grade=None)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    check(not any(args.output.resolve().is_relative_to(d.resolve()) for d in (VERSIONS, ORIGINAL, SOURCES)),
          'Save outside the historical inputs')
    with args.output.open('x', encoding='utf8', newline='\n') as out:
        try:
            results = audit()
        except Exception as exc:
            json.dump(dict(verified=False, admitted=False, error=repr(exc)), out)
            raise
        json.dump(results, out, allow_nan=False, indent=2)
        out.write('\n')
    print(json.dumps(results['comparisons'], indent=2))
