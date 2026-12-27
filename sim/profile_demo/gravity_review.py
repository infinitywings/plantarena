"""Independent EPANET 2.3 evidence reader for bounded gravity service layouts.

Only the four raw arm files are read. Inconsistent evidence raises ValueError.
A complete record outside physical or solver bounds is returned with explicit
vetoes. The calling verifier must check the external acquisition receipt and
engine pins. Neither a report banner nor a binary header proves DLL identity.
"""
from __future__ import annotations

import csv
from fractions import Fraction
import hashlib
import math
from pathlib import Path
import re
import struct

from . import checked_hydraulic_review as base

BACKEND = 'water.epanet23_gravity@0.1.0'
FILES = ('hydraulic.inp', 'hydraulic.bin', 'hydraulic.rpt', 'observed.csv')
DIRECT = 'tick,customer,pressure_m,delivery_lps,ideal_lps,iterations'
END = 3600
DIRECT_LIMIT = .00028317
BINARY_LIMIT = .001
LOW, HIGH = .15, 3.90
require = base.require


class Layout:
    """Expected layout in binary order, derived independently of the lowering."""
    def __init__(self, spec):
        require(type(spec) is dict and set(spec) == {
            'layout', 'outlets', 'capacity_m3', 'demand_lps', 'split'}, 'Unexpected gravity contract')
        count = spec['outlets']
        require(type(count) is int and count in (1, 2) and spec['split'] == 'equal',
                'Unsupported gravity service split')
        require(spec['layout'] == 'direct' or (spec['layout'] == 'trunk' and count == 2),
                'Unsupported gravity topology')
        self.trunk = spec['layout'] == 'trunk'
        self.capacity = spec['capacity_m3']
        require(type(self.capacity) is float and 10 <= self.capacity <= 16, 'Gravity tank capacity')
        rate = spec['demand_lps']
        require(type(rate) is str and len(rate) <= 8 and re.fullmatch(r'[0-9]+(?:\.[0-9]{0,6})?', rate),
                'Expected a decimal gravity demand, up to six decimal places')
        self.total = Fraction(rate)
        require(Fraction(15, 4) <= self.total <= 5, 'Gravity service demand out of range')
        self.request = self.total / count
        self.customers = ('CUSTOMER', 'CUSTOMER2')[:count]
        self.outlets = ('OUTLET', 'OUTLET2')[:count]
        self.header = ('HEADER',) if self.trunk else ()
        self.tap = 'HEADER' if self.trunk else 'BUFFER'
        self.nodes = ('PUMP_OUT', *self.header, *self.customers, 'SOURCE', 'BUFFER')
        self.coordinates = ('SOURCE', 'PUMP_OUT', 'BUFFER', *self.header, *self.customers)
        self.links = ('FILTER',) + (('TRUNK',) if self.trunk else ()) + self.outlets + ('PUMP',)
        self.n, self.l = len(self.nodes), len(self.links)
        self.index = {k: i for i, k in enumerate(self.nodes)}
        self.edge = {k: i for i, k in enumerate(self.links)}
        edges = [('PUMP_OUT', 'BUFFER')]
        if self.trunk:
            edges.append(('BUFFER', 'HEADER'))
        edges.extend((self.tap, k) for k in self.customers)
        edges.append(('SOURCE', 'PUMP_OUT'))
        self.incidence = tuple((self.index[u], self.index[v]) for u, v in edges)
        self.length = (15,) + ((45,) if self.trunk else ()) + (12,)*count + (0,)
        self.mm = (120,) + ((90,) if self.trunk else ()) + (120,)*count + (0,)
        self.elevation = (0.,)*(self.n-1) + (6.,)
        self.width = struct.Struct(f'<{4*self.n+8*self.l}f')
        # EPANET fixed header, IDs, incidence/type, two reservoir/tank rows,
        # elevations, lengths/diameters, pump energy block and demand charge.
        self.offset = 884+32*(self.n+self.l)+12*self.l+16+4*self.n+8*self.l+32


def network(data, g, standby):
    """Compare every effective input line, including empty sections and timing."""
    lines = [line for raw in data.decode('ascii').splitlines()
             if (line := ' '.join(raw.partition(';')[0].split()))]
    common = base.TEMPLATE.splitlines()
    expected = ['[TITLE]', '[JUNCTIONS]', 'PUMP_OUT 0 0']
    if g.trunk:
        expected.append('HEADER 0 0')
    for name in g.customers:
        value = lines[len(expected)].split()[-1]
        require(re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', value) and Fraction(value) == g.request,
                'Customer demand differs from exact share')
        expected.append(f'{name} 0 {value}')
    expected.extend(['[RESERVOIRS]', 'SOURCE 0', '[TANKS]'])
    diameter = lines[len(expected)].split()[5]
    require(re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', diameter) and float(diameter) > 0
            and abs(math.pi*float(diameter)**2-g.capacity) < 1e-8, 'Wrong gravity tank diameter')
    expected.extend([f'BUFFER 6 3 0 4 {diameter} 0', '[PIPES]',
                     'FILTER PUMP_OUT BUFFER 15 120 120 3 Open'])
    if g.trunk:
        expected.append('TRUNK BUFFER HEADER 45 90 120 0 Open')
    for pipe, name in zip(g.outlets, g.customers, strict=True):
        expected.append(f'{pipe} {g.tap} {name} 12 120 120 0 Open')
    expected.extend(common[common.index('[PUMPS]'):common.index('[CONTROLS]')+1])
    if standby:
        expected.extend(['Pump PUMP Closed AT TIME 0.1', 'Pump PUMP Open AT TIME 0.5'])
    expected.extend(common[common.index('[RULES]'):common.index('[COORDINATES]')+1])
    expected.extend(f'{name} 0.000000000 0.000000000' for name in g.coordinates)
    expected.extend(common[common.index('[VERTICES]'):])
    require(lines == expected, 'Unexpected gravity input model, units, control or time base')


def report(raw, g):
    warning = base.reports(raw)
    text = raw.decode('ascii')
    fields = {'Number of Junctions': str(g.n-2), 'Number of Reservoirs': '1', 'Number of Tanks': '1',
              'Number of Pipes': str(g.l-1), 'Number of Pumps': '1', 'Number of Valves': '0',
              'Maximum Trials': '200', 'Demand Multiplier': '1.00', 'Quality Analysis': 'None',
              'Hydraulic Timestep': '0.02 min', 'Total Duration': '60.00 min', 'Nodal Demand Model': 'PDA',
              'Headloss Formula': 'Hazen-Williams', 'Hydraulic Accuracy': '0.000100'}
    for label, value in fields.items():
        require(re.findall(r'^\s*'+label+r'\s*\.+\s*([^\n\r]+?)\s*$', text, re.M) == [value],
                'Unexpected report setting: '+label)
    return warning


def decode(data, g, standby):
    """Validate all variable-width native metadata before reading floating records."""
    n, l = g.n, g.l
    require(len(data) == g.offset+(END+1)*g.width.size+28, 'Binary sample count or width')
    require(struct.unpack_from('<15i', data) == (base.MAGIC, 20012, n, 2, l, 1, 0, 0, 0, 5, 2, 0, 0, 1, END)
            and data[300:560].partition(b'\0')[0] == b'hydraulic.inp', 'Binary units, quality or clock')
    count, warning, magic = struct.unpack_from('<3i', data, len(data)-12)
    require(count == END+1 and warning >= 0 and magic == base.MAGIC, 'Binary footer')
    pos = 884

    def take(fmt):
        nonlocal pos
        record = struct.Struct('<'+fmt)
        result = record.unpack_from(data, pos)
        pos += record.size
        return result

    names = tuple(take('32s')[0].rstrip(b'\0').decode('ascii') for _ in range(n+l))
    require(names == g.nodes+g.links, 'Changed equipment or binary order')
    starts, ends, kinds = (take(f'{l}i') for _ in range(3))
    require(tuple((x-1, y-1) for x, y in zip(starts, ends)) == g.incidence
            and kinds == (1,)*(l-1)+(2,) and take('2i') == (n-1, n), 'Wrong binary incidence or pipe type')
    reservoir, area = take('2f')
    require(reservoir == 0 and abs(area*.3048**2*4-g.capacity) < 2e-5, 'Changed reservoir or tank area')
    require(take(f'{n}f') == g.elevation and take(f'{l}f') == g.length
            and take(f'{l}f') == g.mm, 'Changed dimensions')
    pump, on, eta, specific, kw, peak, cost, other = take('i7f')
    require(pos == g.offset and pump == l and eta == 75 and 0. < on <= 100.
            and cost == other == 0 and 0 < kw <= peak and specific > 0
            and all(map(math.isfinite, (kw, peak, specific))), 'Pump energy block or duty')
    payload = memoryview(data)[g.offset:-28]
    prefix = hashlib.sha256(payload[:360*g.width.size]).hexdigest()
    energy = dict(electric_kWh=on*.01*kw, peak_kW=peak, specific_kWh_m3=specific,
                  reported_pump_duty_pct=on)
    return g.width.iter_unpack(payload), bool(warning), energy, prefix


def _direct(row, tick, name, request, pressure, delivery):
    require(row and len(row) == 6 and row[:2] == [str(tick), name],
            f'Missing or out-of-order direct sample for {name} at {tick}')
    dp, dq, ideal = map(float, row[2:5])
    require(row[5].isascii() and row[5].isdigit() and int(row[5]) >= 1, 'Invalid iteration count')
    require(all(map(math.isfinite, (dp, dq, ideal))) and abs(ideal-base.pda(dp, request)) <= 1e-12,
            'Incorrect direct pressure law')
    require(abs(dp-pressure) <= 2e-6 and abs(dq-delivery) <= 2e-6, 'Direct and binary samples disagree')
    return int(row[5]), dp, dq


def pipe_drop(flow_lps, length_m, diameter_mm, minor):
    """EPANET Hazen-Williams plus minor loss in native ft/cfs, converted back to m."""
    q, d = abs(flow_lps)/28.317, diameter_mm/304.8
    resistance = 4.727*(length_m/.3048)/(120**1.852*d**4.871)
    return .3048*(resistance*q**1.852 + .02517*minor*q*q/d**4)


def review(g, periods, direct, standby, energy):
    n, l = g.n, g.l
    tank, source, drive = (g.index[k] for k in ('BUFFER', 'SOURCE', 'PUMP_OUT'))
    tap = g.index[g.tap]
    pump, inlet = g.edge['PUMP'], g.edge['FILTER']
    outlets = tuple(g.edge[k] for k in g.outlets)
    customers = tuple(g.index[k] for k in g.customers)
    unloaded = (drive, tap) if g.trunk else (drive,)
    request = float(g.request)
    scale = g.capacity/4.
    exponent = math.log(8.3/1.9)/math.log(9./4.)
    peaks = dict(node_error_m3_s=0., pump_out_error_m3_s=0., header_error_m3_s=0.,
                 tank_node_error_m3_s=0., peak_step_m3=0., peak_head_step_m3=0.,
                 reverse_m3_s=0., off_filter_m3_s=0., pressure_head_m=0., pump_curve_m=0.,
                 passive_drop_m=0., pipe_law_m=0., power_W=0., velocity_m_s=0.,
                 pressure_symmetry_m=0., delivery_symmetry_m3_s=0., outlet_symmetry_m3_s=0.,
                 reported_pressure_gap_m=0., reported_delivery_gap_lps=0.)
    first = {}

    def test(ok, reason):
        if not ok:
            first.setdefault(reason, tick)

    def peak(field, delta):
        peaks[field] = max(peaks[field], abs(delta))

    stores, levels, heads, prior_net = [], [], [], None
    supplies, fills, uses, draws, work, kw, specific = [], [], [], [], [], [], []
    branches, common, iterations, transitions = [], [], [], []
    deliveries = {k: [] for k in g.customers}
    toolkit = {k: [] for k in g.customers}
    binary = {k: [] for k in g.customers}
    last = None
    for tick, row in zip(range(END+1), periods, strict=True):
        require(len(row) == 4*n+8*l and all(map(math.isfinite, row)), 'Missing or nonfinite binary value')
        y, h, p, chem = (row[i*n:(i+1)*n] for i in range(4))
        q, v, loss, quality, status, settings, reaction, friction = (
            row[4*n+i*l:4*n+(i+1)*l] for i in range(8))
        require(settings[:-1] == (120.,)*(l-1) and settings[pump] in (0., 1.) and
                not any((*chem, *quality, *reaction)), 'Unexpected roughness or quality model')
        test(h[source] == 0., 'SOURCE_HEAD')
        test(all(abs(y[i]) <= 1e-7 for i in unloaded), 'UNPLANNED_LOAD')
        for i in range(n):
            peak('pressure_head_m', h[i]-g.elevation[i]-p[i])

        count = None
        for name, i in zip(g.customers, customers):
            at, dp, dq = _direct(next(direct, None), tick, name, request, p[i], y[i])
            require(count is None or count == at, 'Inconsistent iteration count across taps')
            count = at
            peak('reported_pressure_gap_m', dp-p[i])
            peak('reported_delivery_gap_lps', dq-y[i])
            test(dq >= 0. and y[i] >= 0., 'NEGATIVE_CUSTOMER_DELIVERY')
            flow = base.flow(y[i])
            toolkit[name].append(abs(dq-base.pda(dp, request)))
            binary[name].append(abs(1000*flow-base.pda(p[i], request)))
            if tick < END:
                deliveries[name].append(flow)
        iterations.append(count)
        test(count <= 200, 'ITERATION_LIMIT')

        on = status[pump] == 3.
        if on != last:
            transitions.append([tick, on])
            last = on
        test(on == (not standby or tick < 360 or tick >= 1800) and settings[pump] == float(on)
             and status[pump] in (2., 3.), 'PUMP_SCHEDULE')
        test(all(s == 3. for s in status[:-1]), 'SERVICE_PIPE_STATUS')
        test(all(abs(q[i]) <= 1e-5 for i in range(l) if status[i] == 2.), 'FLOW_THROUGH_CLOSED_LINK')
        peak('reverse_m3_s', .001*min(0., min(q)))
        rise = h[drive]-h[source]
        if on:
            test(q[pump] > 0. and rise > 0. and abs(rise+loss[pump]) <= 2e-6, 'PUMP_HEAD_DIRECTION')
            peak('pump_curve_m', rise-(11.3-1.9*(max(0., q[pump])/4.)**exponent))
        else:
            peak('off_filter_m3_s', .001*q[inlet])
            test(loss[pump] == 0. and abs(q[inlet]) <= 1e-5, 'DISABLED_PUMP')

        nodal = list(y)
        dissipation = 0.
        for i, (u, w) in enumerate(g.incidence):
            nodal[u] += q[i]
            nodal[w] -= q[i]
            if i == pump:
                continue
            drop = h[u]-h[w]
            if status[i] == 3.:
                test(abs(q[i]) <= 1e-5 or math.copysign(1., q[i])*drop >= -2e-6, 'PASSIVE_HEAD_DIRECTION')
                peak('passive_drop_m', abs(drop)-loss[i]*g.length[i]*.001)
                peak('pipe_law_m', abs(drop)-pipe_drop(q[i], g.length[i], g.mm[i], 3 if i == inlet else 0))
                peak('velocity_m_s', abs(q[i])*.001/(math.pi*(g.mm[i]/2000)**2)-v[i])
            dissipation += 9.81*drop*q[i]
        peak('node_error_m3_s', .001*max(map(abs, nodal)))
        peak('pump_out_error_m3_s', .001*(q[pump]-q[inlet]))
        split_flow = math.fsum(q[i] for i in outlets)
        draw = q[g.edge['TRUNK']] if g.trunk else split_flow
        peak('header_error_m3_s', .001*(draw-split_flow))
        peak('tank_node_error_m3_s', .001*(y[tank]-q[inlet]+draw))
        if len(customers) == 2:
            a, b = customers
            peak('pressure_symmetry_m', p[a]-p[b])
            peak('delivery_symmetry_m3_s', .001*(y[a]-y[b]))
            peak('outlet_symmetry_m3_s', .001*(q[outlets[0]]-q[outlets[1]]))

        # Both outlet flows use the same instant tank head. For the header
        # layout the common trunk dissipates energy once, before the split.
        common.append(h[tank]-h[tap])
        branches.extend(h[tap]-h[i] for i in customers)
        power = 9.81*rise*q[pump]
        taps = math.fsum(h[i]*y[i] for i in customers)
        peak('power_W', power-dissipation-9.81*(taps+h[tank]*(q[inlet]-draw)))
        level = p[tank]
        volume = level*scale
        independent = (h[tank]-6.)*scale
        if prior_net is not None:
            peak('peak_step_m3', volume-stores[-1]-prior_net)
            peak('peak_head_step_m3', independent-heads[-1]-prior_net)
        levels.append(level)
        stores.append(volume)
        heads.append(independent)
        test(LOW <= level <= HIGH, 'BUFFER_LEVEL')
        test(-1e-5 <= volume <= g.capacity+1e-5, 'VOLUME_RANGE')
        if tick < END:
            if on:
                # EPANET reports duty-weighted electrical work and an online
                # mean of instantaneous kWh/m3, not a ratio of total volumes.
                power_kw = rise/.3048*(q[pump]/28.317)/8.814/.75*.7457
                kw.append(power_kw)
                specific.append(power_kw/q[pump]*1000/3600 if q[pump] > 0 else 0.)
            work.append(power)
            supplies.append(.001*q[pump])
            fills.append(.001*q[inlet])
            uses.append(.001*math.fsum(y[i] for i in customers))
            draws.append(.001*draw)
            prior_net = .001*(q[inlet]-draw)
    require(next(direct, None) is None, 'Extra direct sample')

    hydraulic = math.fsum(work)/3600000.
    electrical = math.fsum(kw)/3600.
    net = math.fsum(supplies)-math.fsum(uses)
    drift = net-(stores[-1]-stores[0])
    drift_head = net-(heads[-1]-heads[0])
    tank_drift = math.fsum(fills)-math.fsum(draws)-(stores[-1]-stores[0])
    test(abs(stores[0]-.75*g.capacity) <= 2e-5, 'INITIAL_VOLUME')
    test(energy['reported_pump_duty_pct'] == (60 if standby else 100) and
         len(kw) == (2160 if standby else 3600), 'PUMP_SCHEDULE')
    test(peaks['reverse_m3_s'] <= 1e-8, 'BACKFLOW')
    test(max(peaks['pressure_head_m'], peaks['passive_drop_m']) <= 2e-6, 'HEAD_BALANCE')
    test(peaks['pipe_law_m'] <= 2e-6, 'PIPE_LOSS_LAW')
    test(peaks['velocity_m_s'] <= 1e-5, 'VELOCITY')
    test(peaks['pump_curve_m'] <= 2e-5, 'PUMP_HEAD_CURVE')
    test(peaks['power_W'] < .05 and abs(hydraulic/energy['electric_kWh']-.75) <= .002, 'HYDRAULIC_POWER')
    test(kw and abs(electrical-energy['electric_kWh']) <= 1e-6
         and abs(max(kw)-energy['peak_kW']) <= 1e-6
         and abs(math.fsum(specific)/len(kw)-energy['specific_kWh_m3']) <= 1e-6, 'PUMP_ENERGY')
    test(peaks['node_error_m3_s'] < 1e-6, 'JUNCTION_BALANCE')
    test(peaks['pump_out_error_m3_s'] < 1e-6, 'PUMP_OUT_BALANCE')
    test(peaks['header_error_m3_s'] < 1e-6, 'HEADER_BALANCE')
    test(peaks['tank_node_error_m3_s'] < 1e-6, 'TANK_NODE_BALANCE')
    test(max(peaks['delivery_symmetry_m3_s'], peaks['outlet_symmetry_m3_s']) < 1e-6
         and peaks['pressure_symmetry_m'] <= 2e-6, 'CUSTOMER_SYMMETRY')
    test(max(peaks['peak_step_m3'], peaks['peak_head_step_m3']) < 1e-5, 'TANK_BALANCE')
    test(max(abs(drift), abs(drift_head), abs(tank_drift)) < 1e-4, 'GLOBAL_BALANCE')
    checks = {}
    for name in g.customers:
        a = base.residual(toolkit[name], DIRECT_LIMIT+1e-12)
        b = base.residual(binary[name], BINARY_LIMIT)
        checks[name] = dict(demand_lps=request, direct_check=a, binary_check=b)
        test(not a['outside'], 'DIRECT_DEMAND_RESIDUAL')
        test(not b['outside'], 'BINARY_DEMAND_RESIDUAL')
    metrics = dict(**peaks, **energy, endpoints=END+1, observations=END, scored_seconds=END-60,
                   node_count=n, link_count=l, capacity_m3=g.capacity, demand_lps=float(g.total),
                   layout='trunk' if g.trunk else 'direct', customers=checks,
                   direct_limit_lps=DIRECT_LIMIT, binary_limit_lps=BINARY_LIMIT,
                   direct_peak_lps=max(max(x) for x in toolkit.values()),
                   binary_peak_lps=max(max(x) for x in binary.values()),
                   iterations=[min(iterations), max(iterations)], global_residual_m3=drift,
                   head_global_residual_m3=drift_head, tank_residual_m3=tank_drift,
                   volume_limits_m3=[min(stores), max(stores)], level_limits_m=[min(levels), max(levels)],
                   level_outside=sum(not LOW <= x <= HIGH for x in levels),
                   first_level_outside_s=first.get('BUFFER_LEVEL'), pumped_seconds=len(kw),
                   pump_transitions=transitions, supply_m3=math.fsum(supplies), delivered_m3=math.fsum(uses),
                   fill_m3=math.fsum(fills), draw_m3=math.fsum(draws), hydraulic_kWh=hydraulic,
                   reconstructed_electric_kWh=electrical, storage_change_m3=stores[-1]-stores[0],
                   common_drop_m=[min(common), max(common)], branch_drop_m=[min(branches), max(branches)])
    return metrics, set(first), deliveries, stores[:-1]


def readback(spec, data, standby):
    require(type(standby) is bool, 'Specify reference or standby')
    g = Layout(spec)
    network(data['hydraulic.inp'], g, standby)
    warnings = report(data['hydraulic.rpt'], g)
    periods, flag, energy, prefix = decode(data['hydraulic.bin'], g, standby)
    direct = base.table(data['observed.csv'], DIRECT)
    metrics, reasons, deliveries, observations = review(g, periods, direct, standby, energy)
    metrics['pre_standby_sha256'] = prefix
    if warnings or flag:
        reasons.add('SOLVER_WARNING')
    return dict(valid=not reasons, reasons=sorted(reasons), metrics=metrics, observations_m3=observations,
                delivery_m3_s=deliveries, files={k: hashlib.sha256(data[k]).hexdigest() for k in FILES},
                status='withheld' if reasons else 'verified', standby=standby, backend=BACKEND,
                expected_engine_sha256=base.ENGINE_SHA256, expected_wntr_version='1.3.2',
                expected_api_version=20300, admitted=False, official_release=False,
                physical_service_validity_established=False, formal_rank=None)


def audit_arm(spec: dict, folder: Path, standby: bool) -> dict:
    """Read direct observations, native binary, input model and report only."""
    try:
        root = Path(folder)
        require(root.is_dir() and not root.is_symlink(), 'Missing or indirect arm directory')
        data = {}
        for name in FILES:
            path = root/name
            require(path.is_file() and not path.is_symlink() and path.resolve().parent == root.resolve(),
                    'Missing or indirect raw witness '+name)
            data[name] = path.read_bytes()
        return readback(spec, data, standby)
    except (OSError, ArithmeticError, KeyError, IndexError, TypeError, struct.error, csv.Error) as exc:
        raise ValueError('Malformed gravity evidence: '+str(exc)) from exc
