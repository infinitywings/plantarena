"""Independent active-pump and one-hour diagnostics on the archived S1 water structures.

Read only pinned files. No solver executable, dynamic library or participant code.
EPANET binaries in this panel are little-endian output format 20012 only.
"""
from __future__ import annotations

import argparse
import csv
import itertools
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reference_water_equilibrium as old
from reference_water_equilibrium import check, digest, pinned, read

LIMIT = old.POOL / 'limit01'
LIMIT_REPORT = 'e0851db94b38249b0af4f95464d01bd2762ca672639bb4840abb10ff26fd7526'
LIMIT_BUILD = '6c7a766d8e6a4c0cf9b95b52cee7e8ed11b89504af6f0532eb21901285beeafb'
STANDBY_READER = 'e4d37ca684e7fdd71b3c3917ece7b298d98ddbcbe961adae315d72a36a3edc4c'
SOURCES = {
    'v2.2': {
        'input2.c': '2e980c156213f54b7d4359138a2cf2ad36d6994b2d56b925cf036f9746b3f835',
        'input3.c': 'b4cb15f673aab39c266624f7489e2c5fc31f09dc91767ec3d1a9ff1a13f7e8a9',
        'output.c': 'f55d5ee5ddaf2cc94ce23016b44a1066ab8df184225fb48a72047951110b66a6'},
    'v2.3': {
        'validate.c': '9d3e97c9dd84d195d5644663d99ba8f8afd3381ce7206ace0d45ea5e6a4c7022',
        'output.c': '4ae3955b3d194f786ac6a5ca39cd8302deec8375ca28f84aa9e97cf454742ca5'}}
PUMP_CURVE = ((0., 11.3), (4., 9.4), (9., 3.))
HORIZON = 3600
ENGINES = (*old.ARMS, 'limit01')
ROLES = ('reference', 'case')

from dataclasses import dataclass
from functools import lru_cache
import struct
import math

N = old.N
INV = 1. / N
C = math.log((11.3-3.)/(11.3-9.4))/math.log(9./4.)
K = (11.3-9.4) / (4.**C)
STEP = old.DELTA_HEAD
SCREEN = old.SCREEN
HEAD_BAND = old.HEAD_BAND_M
STEPS = 55
# order: reserve / return / BUFFER_PIPE / CV_IN


@dataclass(frozen=True)
class PowerState:
    flow: float
    pressure: float
    pump: float
    supply: float
    net: float
    manifold: float
    pump_head: float
    bracket: float
    pwidth: float


@dataclass(frozen=True)
class Layout:
    net: old.Network
    filter: old.Pipe
    reserve: old.Pipe
    inlet: old.Pipe
    upstream: bool

    @lru_cache(maxsize=20000)
    def active(self, tank, switches):
        check(math.isfinite(tank) and 6 < tank < 10 and len(switches) == 4 and
              all(type(value) is bool for value in switches), 'Invalid tank or actuator state')
        # Pump output is the only unknown. A larger pump flow means less
        # available head, larger reserve inflow and smaller net tank charging.
        demand = self.net.demand
        fa, fb = self.filter.a, self.filter.b
        inlet, outlet = self.inlet.a, self.net.tank_return.a
        supply, drain, command, fill = switches
        allow = command and fill
        upstream = self.upstream
        a = self.net.outlet.a
        r = self.reserve.a
        source = self.net.head

        def supply_curve(x):
            y = 11.3 - K*x**C
            if upstream:
                z = ((source-y)/r)**INV if supply and y < source else 0.
                h = y - fa * (x+z)**N - fb * (x+z)**2
            else:
                h = y - fa*x**N - fb*x*x
                z = ((source-h)/r)**INV if supply and h < source else 0.
            if h > tank and allow:
                w = ((h-tank)/inlet)**INV
            elif h < tank and drain:
                w = -((tank-h)/outlet)**INV
            else:
                w = 0.
            return x + z - w, h, y, z, w

        left, right = 0., 9.
        for _ in range(STEPS):
            x = .5*(left+right)
            q, h, _, _, _ = supply_curve(x)
            if q <= 0 or (q < demand and h - a*q**N > 8*(q/demand)**2):
                left = x
            else:
                right = x
        x = .5*(left+right)
        q, h, y, z, w = supply_curve(x)
        q0, h1, _, _, _ = supply_curve(left)
        q1, h0, _, _, _ = supply_curve(right)
        # Near a stopped check valve, inverting the tiny head drop loses
        # significant digits. Refine customer flow on its smooth branch and
        # recover the tiny storage change by conservation. Check all residuals.
        check(q0 > 0 and q1 >= q0 and q1-q0 <= 1e-5, 'Pump root unresolved')
        if h >= 8 + a*demand**N:
            q = demand
        else:
            for _ in range(2):
                dh = 8*(q/demand)**2 + a*q**N - h
                q -= dh / (16*q/demand**2 + a*N*q**(N-1))
        w = (x+z-q) if ((allow and h>tank) or (drain and h<tank)) else 0.
        answer = PowerState(q, h-a*q**N, x, z, w, h, y, q1-q0, h1-h0 + a*(q1**N - q0**N))
        check(0 < x < 9 and 0 < q <= demand and y >= h > 0 and
              abs(q - old.law(answer.pressure, demand)) < 1e-10 and abs(q+w-x-z) < 1e-9,
              'Demand or node balance')
        if w:
            branch = self.inlet if w > 0 else self.net.tank_return
            check(abs(h-tank - math.copysign(branch(abs(w)), w)) < 1e-10, 'Tank branch energy')
        return answer


def layout(text, cell):
    net = old.read_graph(text, cell)
    def section(key):
        body = text.split('[' + key + ']')[1].split('[')[0]
        return [x for line in body.splitlines() if (x := line.split(';')[0].split())]
    points = section('CURVES')
    check(all(x[0] == 'PUMP_CURVE' for x in points) and
          tuple(tuple(map(float, row[1:])) for row in points) == PUMP_CURVE, 'Pump curve drift')
    pipes = {key: old.Pipe.convert(*map(float, row[2:6])) for key, *row in section('PIPES')}
    inlet = pipes['BUFFER_PIPE'] + pipes['CV_IN']
    upstream = cell.endswith('_upstream')
    reserve = pipes['RESERVE_PIPE']
    check(inlet == net.tank_return and reserve.b == 0 and net.reserve_pipe ==
          (reserve + pipes['FILTER'] if upstream else reserve), 'Active branch layout')
    return Layout(net, pipes['FILTER'], reserve, inlet, upstream)


def dossier():
    pinned(Path(old.__file__), STANDBY_READER)
    parent, plan, versions, _ = old.freeze()
    for version, files in SOURCES.items():
        for name, expected in files.items():
            pinned(old.SOURCES / version / 'src' / name, expected)
    limit = read(pinned(LIMIT / 'report.json', LIMIT_REPORT))
    protocol = read(pinned(LIMIT / 'protocol.json', limit['freeze']))
    check(protocol['source_panel'] == plan['input'] and protocol['source'] == plan['solver_commits']['2.3']
          and old.REPORT in protocol['comparisons'] and protocol['criterion_lps'] == SCREEN
          and not limit['admitted'] and limit['formal_rank'] is None, 'Incorrect diagnostic scope')
    build = read(pinned(LIMIT / 'build.json', LIMIT_BUILD))
    check(build['binary'] == limit['binary'], 'Local limit binary mismatch')
    # Read-only checks. The local diagnostic reuses the original_23 driver alias.
    pinned(LIMIT / 'original_23.dll', build['binary'])
    for name, expected in protocol['sources'].items():
        pinned(old.ROOT / 'setup' / name, expected)
    modified = pinned(LIMIT / 'diagnostic/src/hydsolver.c', build['modified'])
    orig = pinned(old.SOURCES / 'v2.3/src/hydsolver.c', protocol['original_file']).read_bytes()
    line = b'if (fabs(q - hyd->DemandFlow[i]) > QTOL)'
    check(orig.count(line) == 1 and modified.read_bytes() == orig.replace(
        line, b'if (fabs(q - hyd->DemandFlow[i]) > 1.0e-5)'), 'Unexpected diagnostic change')
    families = {}
    for cell in old.CELLS:
        texts = []
        for role in ROLES:
            filename = f'{cell}/pair/{role}/hydraulic.inp'
            texts.append(pinned(old.ORIGINAL / filename, parent[filename]).read_text(encoding='ascii'))
        check(texts[1].replace('Pump PUMP Closed AT TIME 0.1\nPump PUMP Open AT TIME 0.5\n', '') == texts[0],
              'Reference and case otherwise differ')
        families[cell] = layout(texts[1], cell)
    runs = {(r['variant'], r['setting'], r['cell']): r for r in versions['results']}
    for r in limit['graph']:
        k = ('limit01', r['setting'], r['cell'])
        check(k not in runs, 'Duplicate limit trial')
        runs[k] = r
    check(set(runs) == set(itertools.product(ENGINES, old.SETTINGS, old.CELLS)), 'Incomplete comparison')
    return families, runs, parent


NAMES = ('PUMP_OUT', 'MANIFOLD', 'CUSTOMER', 'ENTRY', 'SOURCE', 'RESERVE', 'BUFFER',
         'FILTER', 'OUTLET', 'RESERVE_PIPE', 'RETURN', 'BUFFER_PIPE', 'CV_IN', 'PUMP')
RECORD = struct.Struct('<84f')


def output_records(raw, upstream):
    """The 884-byte prolog precedes 32-byte names. Validate every link end and type."""
    check(len(raw) == 1556 + (HORIZON+1) * RECORD.size + 28 and
          struct.unpack_from('<15i', raw) == (516114521, 20012, 7, 3, 7, 1, 0, 0, 0, 5, 2, 0, 0, 1, HORIZON)
          and struct.unpack_from('<3i', raw, len(raw)-12) == (HORIZON+1, 0, 516114521), 'Hydraulic format')
    names = tuple(raw[k:k+32].split(b'\0')[0].decode('ascii') for k in range(884, 1332, 32))
    links = (1, 2, 6, 7, 2, 4, 5, 2, 3, 1 if upstream else 2, 2, 4, 7, 1, 1, 1, 0, 0, 1, 0, 2)
    check(names == NAMES and struct.unpack_from('<21i', raw, 1332) == links, 'Network ordering or topology')
    for t in range(HORIZON+1):
        b = RECORD.unpack_from(raw, 1556 + t * RECORD.size)
        check(all(map(math.isfinite, b)) and b[56:58] == (3., 3.) and
              set(b[58:63]) <= {2., 3.} and b[69] == int(b[62] == 3), 'Invalid link state')
        yield b


def control(previous, head, previous_delta):
    """One volume increment of threshold anticipation from prior tank demand."""
    if head >= 9.8 - abs(previous_delta):
        return False
    if head <= 9.5 + abs(previous_delta):
        return True
    return previous


def pumping(role, t):
    return role == 'reference' or not old.START <= t < old.END


def valve_bias(net, tank, observed, solution):
    """Head gaps if an observed closed branch would conduct under ideal directional flow."""
    supply, drain, command, fill = observed
    injection = solution.pump_head if net.upstream else solution.manifold
    return max(0., 7.6 - injection if not supply else 0.,
               tank - solution.manifold if not drain else 0.,
               solution.manifold - tank if command and not fill else 0.)


def predicted(net, role):
    """Independent propagation from the input level. No observed trajectory feedback."""
    head, gate, change = 9., True, 0.
    rows = []
    for t in range(HORIZON):
        gate = control(gate, head, change)
        if pumping(role, t):
            calc = net.active(head, (True, True, gate, True))
            flow, pressure, change = calc.flow, calc.pressure, calc.net * STEP
        else:
            calc = net.net.solve(head)
            old.inspect(net.net, calc, head)
            flow, pressure, change = calc.q, calc.pressure, -calc.tank * STEP
        rows.append((flow, pressure, head, gate))
        head += change
        check(6 < head < 10, 'Tank boundary reached')
    return rows, head


def bins(demand, values):
    check(len(values) == HORIZON, 'Incomplete demand series')
    return [max(0., 10*demand - math.fsum(values[t:t+10])) for t in range(60, HORIZON, 10)]


def metrics(demand, flows):
    ref, case = (bins(demand, flows[role]) for role in ROLES)
    delta = [b-a for a, b in zip(ref, case, strict=True)]
    effect = [i for i, d in enumerate(delta) if d >= .1]
    clear = next((60 + 10*i for i in range(174, len(delta)-1) if max(delta[i:i+2]) < .1), None)
    return dict(reference_L=math.fsum(ref), case_L=math.fsum(case), incremental_L=math.fsum(delta),
                onset_s=60+10*effect[0] if effect else None, affected_blocks=len(effect),
                recovery_s=clear if effect else None, event_clear_s=clear)


def evidence(engine, setting, key, role, info, parent, model):
    folder = ((LIMIT / 'original_23') if engine == 'limit01' else (old.VERSIONS / engine)) / setting / key / role
    check(info['solved'] is True and info['base_demand_lps'] == model.net.demand and
          info['accuracy'] == setting and info['version'] ==
          (20300 if engine in ('original_23', 'limit01') else 20200), 'Incorrect trial')
    pinned(folder / 'hydraulic.inp', parent[f'{key}/pair/{role}/hydraulic.inp'])
    pinned(folder / 'states.csv', info['raw'])
    binary = pinned(folder / 'hydraulic.bin', info['binary'])
    rows = old.load_states(folder, model.net.demand)
    records = list(output_records(binary.read_bytes(), model.upstream))
    for t, (r, b) in enumerate(zip(rows, records, strict=True)):
        check(abs(b[20] - r['volume_m3']/2.5) < 2e-6 and all(abs(b[k]-r[field]) < 2e-6 for k,field in (
            (2, 'q_lps'), (16, 'p_m'), (29, 'outlet_lps'), (30, 'reserve_lps'), (31, 'out_lps'), (33, 'in_lps'))),
            f'Binary/state pairing {t}')
        check((b[62] == 3) == pumping(role, t), f'Unexpected pump state at {t}')
    return rows, records


def float32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def published(q_lps):
    # Original WNTR path multiplies a binary32 output by the factor for
    # litres/s in binary32. pda_version_trial then projects back to litres/s.
    return float32(q_lps * float32(.001)) * 1000.


def power_guard(model, state, tank, switches):
    reserve, drain, gate, check_in = switches
    origin = state.pump_head if model.upstream else state.manifold
    injected = state.pump + (state.supply if model.upstream else 0.)
    check(abs(state.pump_head - state.manifold - model.filter(injected)) <= 1e-10,
          'Filter drop disagrees')
    if state.supply:
        check(reserve and abs(7.6 - origin - model.reserve(state.supply)) <= 1e-10,
              'Reserve branch head loss')
    check(state.net <= 1e-9 or (gate and check_in), 'Inlet absent')
    check(state.net >= -1e-9 or drain, 'Return absent')
    check(abs(11.3 - K*state.pump**C - state.pump_head) <= 1e-10, 'Pump curve')
    return valve_bias(model, tank, switches, state)


def one_hour(model, role, data, records, projected, alternate):
    trajectory, terminal = projected
    gate, previous = True, 0.
    closed, ambiguous, active = [], [], 0
    bad, law, reserve, split = [], [], [], []
    step_errors, pda_only = [], []
    peaks = {}
    uncertainty = []
    reverse = 0
    cv_transitions = 0
    def peak(key, value):
        peaks[key] = max(peaks.get(key, 0.), abs(value))
    for t in range(HORIZON):
        b, row = records[t], data[t]
        enabled = pumping(role, t)
        head = 6 + row['volume_m3'] / 2.5
        state = tuple(x == 3 for x in b[58:62])
        gate = control(gate, head, previous)
        check(gate == state[2], 'Wrong tank level relay state')
        if not gate:
            closed.append(t)
        if trajectory[t][3] != gate:
            uncertainty.append(t)
        net = row['in_lps'] - row['out_lps']
        previous = net * STEP
        step_errors.append((data[t+1]['volume_m3']-row['volume_m3'])/2.5 - previous)
        peak('dynamic_level_m', head - trajectory[t][2])
        peak('dynamic_customer_lps', row['q_lps'] - trajectory[t][0])
        peak('junction_lps', b[34] + row['reserve_lps'] - net - row['outlet_lps'])
        peak('outlet_lps', row['outlet_lps'] - row['q_lps'])
        if not enabled:
            continue
        active += 1
        if t and pumping(role, t-1) and b[61] != records[t-1][61]:
            cv_transitions += 1
        if min(row['in_lps'], row['out_lps'], row['reserve_lps']) < 0:
            reverse += 1
            peak('reverse_lps', min(row['in_lps'], row['out_lps'], row['reserve_lps']))
        calc = model.active(head, state)
        bias = power_guard(model, calc, head, state)
        ideal = calc
        if bias:
            ambiguous.append(t)
            peak('closed_forward_gap_m', bias)
            ideal = model.active(head, (True, True, gate, True))
        other = alternate.active(head, (True, True, gate, True))
        peak('ideal_cv_customer_lps', ideal.flow-calc.flow)
        peak('ideal_cv_tank_lps', ideal.net-calc.net)
        peak('layout_customer_lps', ideal.flow-other.flow)
        peak('layout_reserve_lps', ideal.supply-other.supply)
        peak('layout_net_lps', ideal.net-other.net)
        peak('customer_bracket_lps', calc.bracket)
        peak('pressure_bracket_m', calc.pwidth)
        peak('customer_lps', row['q_lps']-calc.flow)
        peak('customer_pressure_m', row['p_m']-calc.pressure)
        peak('pump_lps', b[34]-calc.pump)
        peak('filter_lps', b[28]-calc.pump-(calc.supply if model.upstream else 0.))
        peak('pump_head_m', b[7]-calc.pump_head)
        peak('manifold_m', b[8]-calc.manifold)
        peak('reserve_lps', row['reserve_lps']-calc.supply)
        peak('tank_lps', net-calc.net)
        pda = abs(row['q_lps']-old.law(row['p_m'], model.net.demand))
        err = abs(row['q_lps']-calc.flow)
        if err > SCREEN:
            bad.append(t)
        if pda > SCREEN:
            law.append(t)
        if (err > SCREEN) != (pda > SCREEN):
            pda_only.append([t, err, pda, row['p_m']-calc.pressure])
        if abs(err-SCREEN) <= calc.bracket:
            raise ValueError('Flow screen within raw numerical bracket')
        if row['reserve_lps'] > SCREEN:
            reserve.append(t)
        if abs(net-calc.net) > SCREEN:
            split.append(t)
    peak('dynamic_level_m', terminal - 6 - data[-1]['volume_m3']/2.5)
    peak('level_step_m', max(map(abs, step_errors)))
    return dict(pump_on=active, negative_flow_s=reverse, inlet_cv_switches=cv_transitions,
                gate_closed=old.spans(closed), free_gate_difference_s=len(uncertainty),
                level_residual_m=math.fsum(step_errors), peak=peaks,
                customer_screen_s=len(bad), intervals=old.spans(bad), pda_screen_s=len(law),
                threshold_disagreements=pda_only, tank_screen_s=len(split),
                current_one_iteration_s=sum(int(data[t]['iterations'] == 1) for t in bad),
                active_reserve_s=len(reserve), closed_cv_forward_s=len(ambiguous),
                closed_cv_first_s=next(iter(ambiguous), None),
                cv_outside_head_band=peaks.get('closed_forward_gap_m', 0.) > HEAD_BAND)


def original_check(net, key, role, parent):
    """Compare the independently bound frozen WNTR exports to the same equations."""
    path = f'{key}/pair/{role}/'
    records = output_records(pinned(old.ORIGINAL / path / 'hydraulic.bin',
                                    parent[path+'hydraulic.bin']).read_bytes(), net.upstream)
    affected, deferred, delivered, peak_flow = [], [], [], 0.
    with pinned(old.ORIGINAL / path / 'boundary.csv', parent[path+'boundary.csv']).open(newline='') as f:
        for t, row in zip(range(HORIZON), csv.DictReader(f), strict=True):
            b = next(records)
            tank = 6 + float(row['storage_m3']) / 2.5
            measured = float(row['delivery_m3_s']) * 1000
            check(int(row['tick']) == t and (b[62] == 3) == bool(int(row['pump'])) == pumping(role, t)
                  and (b[60] == 3) == bool(int(row['fill_open'])) and abs(tank-6-b[20]) <= 1e-12
                  and abs(measured - published(b[2])) < 1e-10, 'Parent sensor or binary mismatch')
            delivered.append(measured)
            if pumping(role, t):
                pred = net.active(tank, tuple(x == 3 for x in b[58:62]))
                error = abs(pred.flow-measured)
                if error > SCREEN:
                    affected.append(t)
                peak_flow = max(peak_flow, error)
                if abs(error-SCREEN) <= pred.bracket:
                    deferred.append(t)
    return dict(customer_screen_s=len(affected), intervals=old.spans(affected),
                peak_customer_lps=peak_flow, unresolved_bracket_s=deferred), delivered


def summarize(runs):
    details = [item[role] for item in runs for role in ROLES]
    totals = {k: sum(r[k] for r in details) for k in
              ('pump_on', 'negative_flow_s', 'inlet_cv_switches', 'customer_screen_s', 'pda_screen_s', 'tank_screen_s', 'current_one_iteration_s',
               'closed_cv_forward_s', 'free_gate_difference_s', 'cv_outside_head_band')}
    keys = {k for r in details for k in r['peak']}
    totals['peak'] = {k: max(v['peak'].get(k, 0.) for v in details) for k in sorted(keys)}
    totals['max_incremental_difference_L'] = max(abs(s['incremental_minus_ideal_L']) for s in runs)
    totals['max_arm_difference_L'] = max(abs(s['arm_minus_ideal_L'][key]) for key in ROLES for s in runs)
    totals['differences_from_local_screen'] = sum(len(s['threshold_disagreements']) for s in details)
    return totals


def audit():
    layouts, runs, parent = dossier()
    truth, native, details, summaries = {}, {}, [], {}
    models = {}
    for key, net in layouts.items():
        ideal, original = {}, {}
        native[key] = {}
        for role in ROLES:
            models[key, role] = projected = predicted(net, role)
            ideal[role] = [s[0] for s in projected[0]]
            native[key][role], original[role] = original_check(net, key, role, parent)
        truth[key] = metrics(net.net.demand, ideal)
        native[key]['published'] = metrics(net.net.demand, original)

    for engine, setting, key in itertools.product(ENGINES, old.SETTINGS, old.CELLS):
        net, info = layouts[key], runs[engine, setting, key]
        alternate = layouts[key.split('_')[0] + ('_downstream' if net.upstream else '_upstream')]
        row = dict(engine=engine, accuracy=setting, cell=key)
        direct, published_data = {}, {}
        for role in ROLES:
            data, records = evidence(engine, setting, key, role, info[role], parent, net)
            published_data[role] = [published(b[2]) for b in records[:-1]]
            direct[role] = [r['q_lps'] for r in data[:-1]]
            row[role] = one_hour(net, role, data, records, models[key, role], alternate)
        old_scores = metrics(net.net.demand, published_data)
        for field, source in [('reference_L', info['reference']['volume_unmet_L']),
                              ('case_L', info['case']['volume_unmet_L']), ('incremental_L', info['extra_L'])]:
            check(abs(old_scores[field] - source) < 1e-8, 'Published volume differs')
        check(old_scores['onset_s'] == info['first_bin'] and old_scores['affected_blocks'] == info['effect_blocks']
              and ('recovery' not in info or old_scores['event_clear_s'] == info['recovery']),
              'Published physical labels differ')
        row['published'] = old_scores
        current = row['direct'] = metrics(net.net.demand, direct)
        row['arm_minus_ideal_L'] = {role: current[role+'_L']-truth[key][role+'_L'] for role in ROLES}
        row['incremental_minus_ideal_L'] = current['incremental_L']-truth[key]['incremental_L']
        details.append(row)
    for engine in ENGINES:
        summaries[engine] = {s: summarize([r for r in details if r['engine'] == engine and r['accuracy'] == s])
                             for s in old.SETTINGS}
    return dict(version='plantarena.active_water.v1', scope='Diagnostic numerical comparison on frozen input '
                'states and independently propagated ideal directional controls. No new physical acquisition.',
                reader_sha256=digest(Path(__file__)), standby_reader=STANDBY_READER, source_pins=SOURCES,
                parent_sha256=old.PARENT, versions_sha256=old.REPORT, limit_sha256=LIMIT_REPORT,
                pump=dict(exponent=C, coefficient=K, points=PUMP_CURVE), customer_screen_lps=SCREEN,
                head_band_m=HEAD_BAND, float_flow_factor=float32(.001), ideal=truth, original=native,
                summaries=summaries, runs=details, admitted=False, formal_rank=None, new_physical_pairs=0)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--output', type=Path, required=True)
    out = cli.parse_args().output
    check(not any(out.resolve().is_relative_to(r.resolve()) for r in
                  (LIMIT, old.ORIGINAL, old.VERSIONS, old.SOURCES)), 'Save outside the original archives')
    with out.open('x', encoding='utf8', newline='\n') as f:
        try:
            result = audit()
        except Exception as exc:
            json.dump(dict(verified=False, reason=repr(exc)), f)
            raise
        json.dump(result, f, indent=2, allow_nan=False)
        f.write('\n')
    for engine, summaries in result['summaries'].items():
        for acc, record in summaries.items():
            print(engine, acc, record['pump_on'], record['customer_screen_s'], record['max_incremental_difference_L'])
