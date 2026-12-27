"""Native four-hour physical review, independent of the extended acquisition.

The instantaneous and integral laws below reproduce the original frozen
gravity_review.review. The new clock changes the duty and total pump seconds.
The archive still requires the original one-hour reader and source digests.
"""

import math
import re
import struct

from . import gravity_review as old
from .gravity_review import LOW, HIGH, DIRECT_LIMIT, BINARY_LIMIT, base, require, pipe_drop, _direct
from .gravity_duration import END, MARK, NEW, ROLES, original_bytes, sha
from .study_fairness import read


def residual(values, limit):
    require(len(values) == END + 1, 'Incomplete residual series')
    summary = base.residual(values, limit)
    summary['scored_outside'] = sum(x > limit for x in values[60:END])
    return summary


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
    test(energy['reported_pump_duty_pct'] == (90 if standby else 100) and
         len(kw) == (12960 if standby else 14400), 'PUMP_SCHEDULE')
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
        a = residual(toolkit[name], DIRECT_LIMIT+1e-12)
        b = residual(binary[name], BINARY_LIMIT)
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


def decode(data, before, g):
    # The original header and topology have already been validated. Only
    # duration and integrated pump statistics can change before the samples.
    baseline, warning, _, prefix = old.decode(before, g, False)
    require(not warning and baseline is not None, 'Primary solver warning')
    offset = g.offset
    require(len(data) == offset + (END+1) * g.width.size + 28, 'Wrong number of records')
    require(data[:56] == before[:56] and data[56:60] == struct.pack('<i', END)
            and data[60:offset-32] == before[60:offset-32], 'Changed binary model or clock')
    pump, on, eta, specific, kw, peak, cost, other = struct.unpack_from('<i7f', data, offset-32)
    require(pump == g.l and eta == 75 and 0. < on <= 100 and cost == other == 0
            and 0 < kw <= peak and specific > 0 and all(map(math.isfinite, (kw, peak, specific))),
            'Wrong pump energy block')
    count, flag, magic = struct.unpack_from('<3i', data, -12)
    require(count == END+1 and flag >= 0 and magic == base.MAGIC, 'Wrong footer')
    payload = memoryview(data)[offset:-28]
    primary = payload[:3601*g.width.size]
    require(primary == before[offset:-28], 'Different first-hour native observations')
    energy = dict(electric_kWh=on*.01*kw*END/3600, peak_kW=peak, specific_kWh_m3=specific,
                  reported_pump_duty_pct=on)
    return g.width.iter_unpack(payload), flag, energy, prefix, sha(primary)


def arm(folder, spec, prior, standby):
    g = old.Layout(spec)
    require({p.name for p in folder.iterdir()} == set(old.FILES), 'Wrong artifact set')
    raw = {name: (folder/name).read_bytes() for name in old.FILES}
    require(raw['hydraulic.inp'] == prior['hydraulic.inp'].replace(MARK, NEW), 'Model change')
    report = raw['hydraulic.rpt']
    require(len(re.findall(rb'(?m)^\s*Total Duration\s*\.+\s*240\.00 min\s*$', report)) == 1
            and report.count(b'240.00 min') == 1, 'Wrong extended report duration')
    # Keep every original header check after separately checking the new duration.
    warnings = old.report(report.replace(b'240.00 min', b'60.00 min'), g)
    periods, flag, energy, prefix, first_hour = decode(raw['hydraulic.bin'], prior['hydraulic.bin'], g)
    require(raw['observed.csv'].startswith(prior['observed.csv']), 'First-hour direct observations changed')
    direct = base.table(raw['observed.csv'], old.DIRECT)
    metrics, reasons, flows, values = review(g, periods, direct, standby, energy)
    if flag or warnings:
        reasons.add('SOLVER_WARNING')
    metrics.update(primary_payload_sha256=first_hour, primary_csv_sha256=sha(prior['observed.csv']),
                   pre_standby_sha256=prefix)
    return dict(metrics=metrics, reasons=sorted(reasons), flows=flows, volumes=values)


def read_pair(root, archive, key, spec, engine):
    folder = root/key
    info = read(folder/'acquisition.json')
    require(set(info) == set(ROLES), 'Missing role')
    arms, failed = {}, []
    for role in ROLES:
        record = info[role]
        if not record['complete']:
            failed.append(role+':INCOMPLETE')
            continue
        require(record['engine'] == engine and record['api'] == 20300 and
                type(record['elapsed_ns']) is int and record['elapsed_ns'] > 0,
                'Wrong engine or timing')
        prior = original_bytes(archive, key, role, spec)
        item = arm(folder/role, spec, prior, role == 'case')
        require(abs(item['metrics']['direct_peak_lps']-record['direct_peak_lps']) < 1e-12,
                'Inconsistent pressure residual')
        arms[role] = item
        failed.extend(role+':'+code for code in item['reasons'])
    if not failed:
        left, right = [arms[r] for r in ROLES]
        require(left['metrics']['pre_standby_sha256'] == right['metrics']['pre_standby_sha256']
                and left['volumes'][:361] == right['volumes'][:361], 'Unmatched pair')
    return arms, failed
