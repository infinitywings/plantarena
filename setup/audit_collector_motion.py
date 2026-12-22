"""Offline S1 coupled collector motion, nozzle and waste custody audit.

    python -I -S -B setup/audit_collector_motion.py <recovery> [<matched>] --output <fresh.json>

One or both study folders can be read in any order. A paired comparison requires
both arms. The calculator reads the local evidence and independent readers only.
No simulation or controller imports. All summary ticks are relative to the join
unless marked absolute. Fluid vectors are [kg, marker kg, J].
"""
import argparse
from decimal import Decimal
import hashlib
from itertools import islice
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_carriage_clocks as clock
import audit_carriage_variants as travel
import audit_prime_carriage as rigid

ROOT, JOIN, HZ = rigid.ROOT, rigid.JOIN, rigid.HZ
read, digest, check, lines = rigid.read, rigid.digest, rigid.check, rigid.lines
encode = travel.encode
STUDY = ROOT/'configs/design/s1_collector_join_v1.json'
STUDY_PIN = '293e87d1f8759591be997772d31be8bb5e10fa0f45637801e76ed67182ee45a9'
SOURCE_PIN = '53c887e805c57deb41ca73f8e098c2a8e6125d5e478fa3d054575c528066ba77'
CLOCK_PIN = '934ecc3543380b007f37b5dabb5db4da10f6a105701a4376314e43a2fc4d57b5'
PGS = ROOT/'outputs/plantarena_diag_20261221/clocks01/fresh_PGS_position'
N = 420
STEPS = N*12
START = 230
TOL = (1e-12, 1e-12, 1e-6)
ZERO = [0., 0., 0.]
FILL = 'line[2].fillB'
HEADS = ('line[1].fillA', 'line[2].fillA', 'line[1].fillB', FILL)
KEYS = {'frame', 'time_s', 'steps', 'target_m', 'p', 'q', 'v', 'omega', 'mass_kg', 'transfer',
        'contents', 'withdrawal', 'withdrawal_shift_m', 'rate_target_m_s', 'drive_readback', 'pre_s', 'post_s'}
CUP, LINE = '/World/Catch_B', 'B-STARTUP-SUCTION'
RECEIVERS = ('WASTE-B-001', 'WASTE-B-002')


def fingerprint(obj):
    return hashlib.sha256(encode(obj)).hexdigest()


def close(v, expected, label, tol=TOL):
    check(rigid.vector(v) and all(abs(x-y) <= eps for x, y, eps in zip(v, expected, tol)), label)


def plus(*vectors):
    return [math.fsum(v) for v in zip(*vectors, strict=True)]


def minus(a, b):
    return [x-y for x, y in zip(a, b, strict=True)]


def quiet(row):
    return abs(row[FILL+'.massFlow']) < 1e-6 and abs(row[FILL+'.drive.position']) < 1e-4


def wet_rows(path):
    columns = ['time', 'water.pressure', 'stock.pressure', 'line[2].productDensity',
               FILL+'.massFlow', FILL+'.drive.position']
    for i, head in enumerate(HEADS, 25):
        columns.extend([f'applied[{i}]', head.replace('.fill', '.effectiveFill')])
        columns.extend(head+'.'+k for k in rigid.TRIPLE)
    with path.open('rb') as f:
        header = next(f).decode().strip().split(',')
        check(len(set(header)) == len(header), 'duplicate meter')
        indexes = [header.index(k) for k in columns]
        for i, raw in enumerate(islice(f, JOIN, None)):
            fields = raw.rstrip().split(b',')
            check(len(fields) == len(header) and i <= N, 'CSV width or horizon')
            row = {k: float(fields[n]) for k, n in zip(columns, indexes)}
            check(all(map(math.isfinite, row.values())) and abs(row['time']-(JOIN+i)/10) < 1e-6,
                  'wet endpoint')
            check(row['line[2].productDensity'] >= 990 and min(row['water.pressure'], row['stock.pressure']) > 0,
                  'wet pressure or density')
            yield row


def deposits(path, receipts):
    """Derive signed plateaus and commanded intervals from the current acquisition."""
    meter = list(wet_rows(path))
    check(len(meter) == N+1 and len(receipts) == N, 'wet interval count')
    # Use the archived clock convention only. Read this trial's native
    # cumulative meters independently a second time for the whole cup period.
    checked = list(rigid.native_ticks(path))
    check(len(checked) == 241, 'wet cross-check horizon')
    head = FILL+'.transferredMass'
    cutoff = next((n for n, row in enumerate(meter) if row[head]-meter[0][head] >= .2495), None)
    check(cutoff == 140, 'wet cutoff')
    packets, outside = {}, []
    for n, receipt in enumerate(receipts):
        left, right = meter[n:n+2]
        check(set(receipt) == {'tick', 'frame', 'signals', 'command', 'grant', 'delta', 'exchange'}
              and receipt['tick'] == JOIN+n and receipt['frame'] == 12*n, f'scan {n}')
        dose = 50 <= n < cutoff
        support = 50 <= n < cutoff+60
        if not support:
            check(quiet(left), f'unsupported open outlet {n}')
        cmd = receipt['command']
        grant = dict(wet_tick=JOIN+n, A=dict(batch=1, granted=False), B=dict(batch=1, granted=dose))
        check(encode(receipt['grant']) == encode(grant), f'grant identity {n}')
        check(cmd['dose'] == int(dose) and cmd['destination'] == int(support) and cmd['failure'] == 0
              and cmd['move'] == (1 if n < cutoff+60 else 2), f'wrong motion or collector destination {n}')
        for i, h in enumerate(HEADS, 25):
            check(right[f'applied[{i}]'] == right[h.replace('.fill', '.effectiveFill')] == int(dose and h == FILL),
                  f'head disagreement {n}')
            delta = [right[h+'.'+k]-left[h+'.'+k] for k in rigid.TRIPLE]
            if h == FILL:
                check(encode(delta) == encode(receipt['delta']), f'changed signed deposit at {n}')
            if h == FILL and support:
                check(delta == minus(checked[n+1][1], checked[n][1]) and
                      all(x >= -e for x, e in zip(delta, (1e-9, 1e-14, 1e-5))), 'outlet discrepancy')
                packets[(n+1)*12] = (JOIN+n, delta)
            else:
                outside.append(list(map(abs, delta)))
    unassigned = plus(*outside)
    close(unassigned, ZERO, 'unassigned material', (1e-8, 1e-12, .01))
    total = plus(*(v for _, v in packets.values()))
    tail = plus(*(v for t, v in packets.values() if t >= JOIN+cutoff))
    check(len(packets) == 150 and .25 <= total[0] < .300 and 0 < tail[0] < total[0]
          and quiet(meter[-1]), 'dose final inventory or valve')
    ranges = {k: [min(r[k] for r in meter), max(r[k] for r in meter)]
              for k in ('stock.pressure', 'water.pressure', 'line[2].productDensity', FILL+'.massFlow')}
    return packets, meter, dict(pressure_and_flow_ranges=ranges, delivered=total, tail=tail,
                               negative_roundoff_rows=sum(d[0] < 0 for _, d in packets.values()),
                               unassigned_absolute=unassigned, cutoff=cutoff,
                               first_quiet_after_close=next(k for k in range(cutoff, N+1) if quiet(meter[k])),
                               packet_count=len(packets), packets_sha256=fingerprint(packets))


def at(frame, location):
    return math.dist(frame['p'], location) <= .002 and math.hypot(*frame['v']) <= .005


def callback(row, n):
    expected = [] if n == 0 else [travel.f32(1/HZ)]
    check(row['pre_s'] == row['post_s'] == expected, f'missing or wrong physics callback {n}')
    check(type(row['frame']) is type(row['steps']) is int and row['frame'] == row['steps'] == n
          and rigid.finite(row['time_s']) and abs(row['time_s']-n/HZ) <= 1e-6, f'step clock {n}')


def pose_audit(frames, settings, packets, fixed):
    """Check every step including the full parked withdrawal phase."""
    check(len(frames) == STEPS+1, 'motion horizon')
    check(encode(settings) == encode(dict(author_hz=HZ, reported_dt=1/HZ, scene_dts=[1/HZ])), 'physics registry')
    clean, prefix_clock = clock.clocks(frames[:2881], settings)
    check(prefix_clock['clock_consistent'], 'invalid callback time')
    prior, gaps, shifts = {}, {}, []
    peak_speed = peak_stop = peak_mass_error = peak_park_acc = peak_stopped_speed = 0.
    previous = None
    for n, row in enumerate(frames):
        check(set(row) == KEYS, 'frame fields')
        callback(row, n)
        check(rigid.finite(row['target_m']) and abs(row['target_m']-rigid.reference(n)) < 1e-12
              and row['rate_target_m_s'] == 0. and row['drive_readback'] == [travel.f32(row['target_m']), 0.],
              f'unapproved drive target {n}')
        p, q, v, omega = (row[k] for k in ('p', 'q', 'v', 'omega'))
        check(all(map(rigid.vector, (p, v, omega))) and math.hypot(*omega) <= 1e-4
              and abs(p[0]-3.15) <= 2e-6 and abs(p[2]-.92) <= 2e-6 and math.hypot(v[0], v[2]) <= 1e-4
              and rigid.BASE[1]-2e-6 <= p[1] <= rigid.COLLECT[1]+2e-6, f'off rail {n}')
        collect = 240 <= n <= 2400
        prior = rigid.check_geometry(p, q, fixed, collect, prior, gaps)
        speed = math.hypot(*v)
        peak_speed = max(peak_speed, speed)
        check(speed <= .35 and rigid.vector(row['contents']) and rigid.finite(row['mass_kg'])
              and 0 <= row['contents'][0] <= .350, f'speed or capacity {n}')
        shift = row['withdrawal_shift_m']
        check(rigid.finite(shift) and 0 <= shift <= 1e-6
              and (row['withdrawal'] is not None or shift == 0), f'withdrawal shift {n}')
        shifts.append(shift)
        peak_mass_error = max(peak_mass_error, abs(row['mass_kg']-.120-row['contents'][0]))
        if n == 0:
            check(at(row, rigid.BASE), 'initial pose')
        if n:
            observed_speed = HZ*math.dist(p, frames[n-1]['p'])
            check(observed_speed <= .35, f'pose speed {n}')
            if 240 < n <= 2400 or n > 2760:
                check(observed_speed <= .005, f'pose still moving {n}')
                peak_stopped_speed = max(peak_stopped_speed, observed_speed)
        if collect or n >= 2760:
            pos = rigid.COLLECT if collect else rigid.BASE
            check(at(row, pos), f'undocked at {n}')
            peak_stop = max(peak_stop, math.dist(p, pos))
            peak_stopped_speed = max(peak_stopped_speed, speed)
        if n > 2760:
            prev = frames[n-1]
            fd = HZ*(p[1]-prev['p'][1])
            check(row['transfer'] is None, f'deposit after park {n}')
            if previous is not None:
                peak_park_acc = max(peak_park_acc, abs(fd-previous)*HZ, abs(v[1]-prev['v'][1])*HZ)
            previous = fd
    check(peak_mass_error <= 2e-6, 'mass mirror discrepancy')
    # The prior reader covers 24 s and assumes no withdrawal. Its first
    # 23 s are measured here. Verify the remaining second separately with
    # the independent withdrawal accounting, never substituting source data.
    projected = [{k: v for k, v in row.items() if k not in
                  ('drive_readback', 'rate_target_m_s', 'withdrawal', 'withdrawal_shift_m')} for row in clean]
    total = [0., 0., 0.]
    for n, item in enumerate(projected[:2761]):
        check(frames[n]['withdrawal'] is None, 'early withdrawal')
        total, shift = rigid.booked(item, packets.get(n), total)
        shifts.append(shift)
    timing = travel.consistency(frames)
    check(timing['velocity_passed'], 'velocity versus displacement')
    parked = travel.segment(frames, 2760, STEPS)
    check(max(parked['integral_error_m'], parked['trapezoid_error_m']) <= .002, 'parked velocity integral')
    ys = [r['p'][1] for r in frames]
    fd = [(b-a)*HZ for a, b in zip(ys, ys[1:])]
    speeds = [r['v'][1] for r in frames]
    loaded = [HZ*max(abs(fd[i]-fd[i-1]), abs(speeds[i+1]-speeds[i]))
              for i in range(612, STEPS)]
    peak_a = max(loaded)
    peak = max(r['contents'][0] for r in frames)
    margin = rigid.freeboard(peak, peak_a)
    check(margin > 0 and max(map(abs, fd)) <= .35 and peak_a*(peak+.120) <= 15, 'dynamic screening')
    return dict(frames=len(frames), steps=STEPS, callback_pairs=STEPS, manager_seconds=frames[-1]['time_s'],
                callback_seconds=math.fsum(r['post_s'][0] for r in frames[1:]),
                max_speed_m_s=peak_speed, max_pose_speed_m_s=max(map(abs, fd)), max_stopped_error_m=peak_stop,
                max_stopped_speed_m_s=peak_stopped_speed, mirror_shift_m=max(shifts), mirror_error_kg=peak_mass_error,
                peak_carried_kg=peak, loaded_peak_acceleration_m_s2=peak_a, dock_peak_acceleration_m_s2=peak_park_acc,
                quasi_static_margin_m=margin, rated_margin_same_acceleration_m=rigid.freeboard(.350, peak_a),
                gaps_m=gaps, velocity=timing, parked_integration=parked, measured_final_kg=frames[-1]['mass_kg'])



def portion(initial, amount):
    """Uniform composition on an adiabatic inventory basis."""
    return [float(amount)*x/initial[0] for x in initial]


def runs(indices):
    return [[a, b+1] for a, b in zip(
        [i for i in indices if i-1 not in indices], [i for i in indices if i+1 not in indices], strict=True)]


def clearance_budget(initial_kg, actual_draws, first_permit):
    """Timing arithmetic only. No replay policy or actuator speed is changed."""
    amount = Decimal(str(initial_kg))-Decimal('.020')
    minimum = math.ceil(amount/Decimal('.0025'))
    check(actual_draws == minimum and first_permit >= START+minimum, 'suction budget inconsistent')
    allowance = 368-START-minimum
    paused = first_permit-START-minimum
    return dict(reference_scan=368, theoretical_draw_scans=minimum, earliest_contiguous_scan=START+minimum,
                available_pause_scans=allowance, observed_nonpumping_scans=paused,
                late_scans=max(0, paused-allowance), margin_if_one_scan_later_s=(allowance-paused-1)/10)


def waste_schedule(initial, recovery):
    """Closed-form at the scan level. No production substep code or measured
    withdrawal enters the prediction. Line fill precedes delivery to the tank.
    """
    check(.25 <= initial[0] < .300 and 0 <= initial[1] <= initial[0] and initial[2] > 0,
          'invalid dock inventory')
    supply = Decimal(str(initial[0])) - Decimal('.020')
    charge = [.430, 0., 43000.] if recovery else ZERO
    total = plus(initial, charge)
    line_limit, high = Decimal('.010'), Decimal('.450')
    draw = Decimal(0)
    delivered_at_exchange = Decimal(0)
    high_since = None
    sealed = ZERO
    receiver = charge
    tank_id = RECEIVERS[0]
    cup = initial
    for n in range(START, N):
        exchange = None
        if high_since is not None and n-high_since == 50:
            check(tank_id == RECEIVERS[0] and receiver[0] >= .450-1e-12, 'invalid exchange')
            exchange = dict(event='sealed_receiver_exchange', tick=JOIN+n, service_since=JOIN+high_since,
                            sealed_receiver_id=tank_id, recipient_id='sealed-storage', stock=receiver,
                            replacement_id=RECEIVERS[1])
            delivered_at_exchange = draw-line_limit
            sealed, receiver, charge = receiver, ZERO, ZERO
            tank_id, high_since = RECEIVERS[1], None
        maximum = min(supply, line_limit+delivered_at_exchange+high-Decimal(str(charge[0])))
        full = draw == maximum and draw < supply
        if full and high_since is None:
            high_since = n
        fault = recovery and 300 <= n < 310
        home = not (recovery and 230 <= n < 233)
        low = draw == supply
        switches = dict(parked=True, high=full, available=not full, low=low, fault=fault)
        drain = home and not full and not fault and not low
        if drain:
            draw = min(maximum, draw+Decimal('.0025'))
        held = min(draw, line_limit)
        cup_after = portion(initial, Decimal(str(initial[0]))-draw)
        line = portion(initial, held)
        receiver_after = plus(charge, portion(initial, draw-held-delivered_at_exchange))
        delta, received = minus(cup, cup_after), minus(receiver_after, receiver)
        residual = minus(plus(cup_after, line, receiver_after, sealed), total)
        close(residual, ZERO, f'independent balance at {n}')
        row = dict(event='waste_interval', tick=JOIN+n, end_tick=JOIN+n+1, drain=drain,
                   switches=switches, blocked=None, source=CUP, via=LINE, receiver_id=tank_id,
                   delta=delta, received=received, flow_kg_s=delta[0]*10, outlet_flow_kg_s=received[0]*10,
                   cup=cup_after, line=line, receiver=receiver_after, residual=residual)
        yield n, row, exchange, sealed
        cup, receiver = cup_after, receiver_after


def match_event(actual, expected, label):
    if expected is None:
        check(actual is None, label+' extra event')
        return
    check(type(actual) is dict and set(actual) == set(expected), label+' event shape')
    for k, v in expected.items():
        if k in ('delta', 'received', 'cup', 'line', 'receiver', 'stock', 'residual'):
            close(actual[k], v, label+' '+k)
        elif k in ('flow_kg_s', 'outlet_flow_kg_s'):
            check(rigid.finite(actual[k]) and abs(actual[k]-v) <= 1e-11, label+' '+k)
        else:
            check(encode(actual[k]) == encode(v), label+' '+k)


def switches(n, frame, wet, recovery, waste):
    pump_failed = recovery and 300 <= n < 310
    docked = at(frame, rigid.BASE)
    mass = frame['mass_kg'] - rigid.TARE
    return dict(indexed=at(frame, rigid.COLLECT), home=docked and not (recovery and 230 <= n < 233),
                up=True, high=(20 <= n < 50 or mass >= .300),
                available=True if waste is None else waste['switches']['available'],
                low=mass <= .020 if waste is None else waste['switches']['low'], fault=pump_failed,
                quiet=quiet(wet), clear=True)


def observability(frames, receipts, first_permit):
    """Report alternate *readings* on frozen data without changing controller decisions."""
    left = frames[0:-1:12]
    requested = range(START, N)
    mass = [row['mass_kg']-rigid.TARE for row in left]
    dock_low = [n for n in requested if receipts[n]['signals']['low']]
    exact = [n for n in requested if mass[n] <= .020]
    with_tolerance = [n for n in requested if mass[n] <= .020+2e-6]
    check(dock_low and first_permit == dock_low[0], 'first low and permission differ')
    return dict(
        measured_indexed_scans=runs([n for n, r in enumerate(left) if at(r, rigid.COLLECT)]),
        measured_parked_scans=runs([n for n, r in enumerate(left) if at(r, rigid.BASE)]),
        reported_home_scans=runs([n for n, r in enumerate(receipts) if r['signals']['home']]),
        high_inhibition_scans=runs([n for n, r in enumerate(receipts) if r['signals']['high']]),
        quiet_scans=runs([n for n, r in enumerate(receipts) if r['signals']['quiet']]),
        source='Ideal waste model switch on the dock. Rigid mass minus tare is a separate measurement.',
        dock_low_scans=runs(dock_low), first_permit_heel_kg=left[first_permit]['contents'][0],
        rigid_mirror_minus_heel_kg=mass[first_permit]-.020,
        final_stroke_kg=left[first_permit-1]['contents'][0]-left[first_permit]['contents'][0],
        rigid_only_low_scans=runs(exact), rigid_plus_2mg_allowance_low_scans=runs(with_tolerance),
        rigid_only_disagreements=len(set(exact)^set(dock_low)),
        rigid_with_allowance_disagreements=len(set(with_tolerance)^set(dock_low)))


def waste_check(frames, receipts, waste, summary, meter, recovery):
    check(len(waste) == N-START and len(receipts) == N, 'waste horizon')
    initial = frames[START*12]['contents']
    model = {n: (row, exchange, sealed) for n, row, exchange, sealed in waste_schedule(initial, recovery)}
    opening = plus(initial, [.43, 0., 43000.] if recovery else ZERO)
    exchanges, suction, outlet, permits, high, losses, faults = [], [], [], [], [], [], []
    peak = ZERO
    for n, receipt in enumerate(receipts):
        item, exchange, sealed = model.get(n, (None, None, ZERO))
        left = frames[n*12]
        expect = switches(n, left, meter[n], recovery, item)
        check(encode(receipt['signals']) == encode(expect), f'wrong measured switches {n}')
        match_event(receipt['exchange'], exchange, f'exchange {n}')
        if exchange:
            exchanges.append(receipt['exchange'])
        command = receipt['command']
        check(type(command['drain']) is int and type(command['permit']) is int and
              command['drain'] == int(item is not None and item['drain']), f'pump command {n}')
        permission = bool(item and expect['home'] and not expect['indexed'] and expect['low']
                          and not command['drain'] and expect['quiet'] and not expect['fault'])
        check(command['permit'] == int(permission), f'wrong physical clearance {n}')
        if permission:
            permits.append(n)
        if n < START:
            continue
        actual = waste[n-START]
        match_event(actual, item, f'waste scan {n}')
        if not expect['home']:
            losses.append(n)
        if expect['fault']:
            faults.append(n)
        if not expect['available']:
            high.append(n)
        if item['drain']:
            suction.append(n)
        if item['received'][0] > 0:
            outlet.append(n)
        verify = minus(plus(actual['cup'], actual['line'], actual['receiver'], sealed), opening)
        close(verify, ZERO, f'joint waste balance {n}')
        peak = [max(abs(x), y) for x, y in zip(verify, peak)]
        check(min(actual['delta']+actual['received']) >= 0
              and .020 <= actual['cup'][0] <= .350 and 0 <= actual['receiver'][0] <= .450
              and 0 <= actual['line'][0] <= .010, f'capacity or backflow {n}')
        right = 12*(n+1)
        for i in range(n*12+1, right+1):
            observed = frames[i]
            check(observed['transfer'] is None, f'simultaneous wet deposit {i}')
            if i == right and item['drain']:
                close(observed['withdrawal'], item['delta'], f'withdrawal at {i}')
                check(observed['withdrawal'] == actual['delta'] and observed['withdrawal'][0] > 0,
                      'source and mirror delta')
                close(minus(left['contents'], observed['contents']), observed['withdrawal'], 'cup debit')
                check(abs(left['mass_kg']-observed['mass_kg']-item['delta'][0]) <= 4e-6, 'rigid debit')
            else:
                check(observed['withdrawal'] is None and observed['contents'] == left['contents'],
                      f'unscheduled withdrawal {i}')
            if i == right:
                close(observed['contents'], item['cup'], f'cup stock at {i}')
                check(observed['contents'] == actual['cup'], f'mirror stock at {i}')
    final, _, exported = model[N-1]
    expected = dict(version='s1.startup_waste.v1', start_tick=JOIN+START, end_tick=JOIN+N,
                    hz=10, substeps=10, units=['kg', 'marker_kg', 'J'], source=CUP, via=LINE,
                    receiver_id=final['receiver_id'], exchanges=exchanges, flow_ticks=len(suction),
                    blocked_ticks=0, whole_testbed_qualified=False, customer_release=False)
    check(encode({k: summary[k] for k in expected}) == encode(expected), 'waste summary scope')
    stocks = dict(initial_total=opening, initial_cup=initial, exported=exported, cup=final['cup'],
                  line=final['line'], receiver=final['receiver'], residual=ZERO, max_abs_residual=ZERO)
    check(set(summary) == set(expected) | set(stocks), 'unexpected waste summary')
    for k, v in stocks.items():
        close(summary[k], v, 'waste summary '+k)
    check(permits and permits == list(range(permits[0], N)) and permits[0] == suction[-1]+1,
          'nonpersistent or mistimed permit')
    check(sum(r['delta'][0] > 0 for r in waste) == len(suction), 'unexpected pump output')
    return dict(permit_scan=permits[0], permit_after_join_s=permits[0]/10,
                readiness_margin_s=(368-permits[0])/10, ready_by_reference=permits[0] <= 368,
                time_budget=clearance_budget(initial[0], len(suction), permits[0]),
                observability=observability(frames, receipts, permits[0]),
                observed_permit_scans=len(permits), pump_intervals=runs(suction), outlet_intervals=runs(outlet),
                receiver_high_intervals=runs(high), suppressed_home_intervals=runs(losses),
                pump_unavailable_intervals=runs(faults), exchange_events=exchanges, pumping_scans=len(suction),
                delivered_to_boundary=plus(*(r['received'] for r in waste)),
                withdrawn=plus(*(r['delta'] for r in waste)), initial_cup=initial, initial_total=opening,
                final_cup=final['cup'], line_retained=final['line'], receiver=final['receiver'],
                previous_receiver_exported=exported, peak_balance_error=peak,
                residual_height_at_990_kg_m3=final['cup'][0]/(990*.088*.108))



def bind(folder):
    check(digest(STUDY) == STUDY_PIN and digest(Path(clock.__file__)) == CLOCK_PIN and
          digest(Path(travel.__file__)) == clock.READER and digest(Path(rigid.__file__)) == travel.PRIOR_READER,
          'changed limits or mechanical readers')
    protocol = read(folder/'protocol.json')
    check(fingerprint(protocol['sources']) == SOURCE_PIN and all(digest(ROOT/k) == h for k, h in
          protocol['sources'].items()), 'changed source set')
    arm = protocol['arm']
    check(arm in ('matched', 'recovery') and protocol['api'] == 's1.collector.v1'
          and encode(protocol['settings']) == encode(read(STUDY)) and protocol['whole_testbed_qualified'] is False,
          'unexpected protocol')
    carriage = dict(read(ROOT/rigid.CONFIG), end_frame=STEPS)
    check(encode(carriage) == encode(protocol['carriage']) and
          protocol['scene'] == travel.ORIGINAL_SCENE == digest(travel.ORIGINAL/'scene.usda'),
          'original model mismatch')
    result = read(folder/'result.json')
    check(result['status'] == 'complete' and result['arm'] == arm and result['live_wet'] is True
          and result['closed_loop'] is True and result['package_grants'] == 0 and
          result['whole_testbed_qualified'] is result['customer_release'] is result['assay'] is False and
          result['frames'] == STEPS+1 and result['physics_engine'] == 'physx' and
          result['solver_attribute'] == 'PGS' and result['return_start_frame'] == 2400, 'incomplete run or scope')
    files = ('clock.json', 'native_line/line_res.csv', 'native_line/join.json', 'native_line/result.json',
             'native_line/wet_plc_trace.jsonl', 'plc/runtime.log', 'plc/ready.json', 'plc/exit.json',
             'wet_transactions.jsonl', 'rpc_timing.jsonl', 'receipts.jsonl', 'waste.jsonl', 'waste_summary.json',
             'frames.jsonl', 'scene.usda', 'protocol.json')
    hashes = {k: digest(folder/k) for k in files}
    check(hashes == result['files'] and hashes['frames.jsonl'] == result['frames_sha256']
          and hashes['scene.usda'] == result['scene_sha256'], 'receipt inventory changed')
    check(read(folder/'native_line/result.json')['native_process_exit_code'] == 0 and
          read(folder/'plc/exit.json')['runtime_exit'] == 0, 'incomplete owner')
    log = folder.with_suffix('.log')
    raw = log.read_bytes()
    text = raw.decode('utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig')
    check('Simulation App Shutting Down' in text and
          [rigid.decode(s) for s in text.splitlines() if s.startswith('{"status":')] == [result], 'runtime log')
    check(digest(PGS/'result.json') == clock.RESULTS['fresh_PGS_position'] and
          hashes['clock.json'] == clock.CLOCKS['fresh'], 'clock reference')
    reference = read(PGS/'result.json')
    check(digest(PGS/'frames.jsonl') == reference['frames_sha256'] and
          hashes['scene.usda'] == reference['scene_sha256'], 'different PGS scene or historical frames')
    fixed = rigid.station(carriage)
    hardware = travel.hardware((folder/'scene.usda').read_text(encoding='utf8'),
                               (travel.ORIGINAL/'scene.usda').read_text(encoding='utf8'), 'PGS', fixed)
    hashes.update(result=digest(folder/'result.json'), launch_log=digest(log))
    return arm, result, hashes, fixed, hardware


def audit(folder):
    arm, result, hashes, fixed, hardware = bind(folder)
    receipts = list(lines(folder/'receipts.jsonl'))
    packets, wet, wet_review = deposits(folder/'native_line/line_res.csv', receipts)
    frames = list(lines(folder/'frames.jsonl'))
    motion = pose_audit(frames, read(folder/'clock.json'), packets, fixed)
    waste = waste_check(frames, receipts, list(lines(folder/'waste.jsonl')), read(folder/'waste_summary.json'),
                        wet, arm == 'recovery')
    close(waste['initial_cup'], wet_review['delivered'], 'wet-to-waste join')
    check(result['permit_at'] == waste['permit_scan'] and result['contents'] == frames[-1]['contents']
          and result['maximum'] == dict(speed=motion['max_speed_m_s'], stopped_error=motion['max_stopped_error_m'],
                                        mirror_shift=motion['mirror_shift_m']), 'result summary')
    # Compare only after all current physical rows and deposits have passed.
    reference = list(lines(PGS/'frames.jsonl'))
    comparison = travel.compare(frames[:2761], reference[:2761])
    check(comparison['max_abs_position_difference_m'] <= .002 and
          comparison['max_abs_velocity_difference_m_s'] <= .005, 'divergence from commissioned trajectory')
    comparison.update(last_common_frame=2760, reference_frames_sha256=digest(PGS/'frames.jsonl'),
                      exact_through_park=all({k: row[k] for k in ref} == ref
                                             for row, ref in zip(frames[:2761], reference[:2761])))
    return dict(arm=arm, folder=folder.name, verified=True, files=hashes,
                before_waste_sha256=fingerprint(frames[:2761]), wet=wet_review, hardware=hardware,
                motion=motion, waste=waste, commissioned_reference=comparison)


def pair(recovery, matched):
    check(recovery['arm'] == 'recovery' and matched['arm'] == 'matched', 'unmatched arm identities')
    check(recovery['files']['scene.usda'] == matched['files']['scene.usda'] and
          recovery['wet']['packets_sha256'] == matched['wet']['packets_sha256']
          and recovery['before_waste_sha256'] == matched['before_waste_sha256'],
          'unmatched physical prefix')
    a, b = recovery['waste'], matched['waste']
    for key in ('initial_cup', 'withdrawn', 'delivered_to_boundary', 'line_retained', 'final_cup'):
        close(a[key], b[key], 'different '+key)
    return dict(same_measured_prefix_through_frame=2760, same_150_signed_packets=True,
                same_wet_csv=recovery['files']['native_line/line_res.csv'] == matched['files']['native_line/line_res.csv'],
                permit_shift_s=(a['permit_scan']-b['permit_scan'])/10,
                recovery_margin_s=a['readiness_margin_s'], matched_margin_s=b['readiness_margin_s'],
                readiness_changed=a['ready_by_reference'] != b['ready_by_reference'],
                attribution='Composite intervention. Individual effects are unresolved.')


def report(folders):
    check(1 <= len(folders) <= 2, 'expected one or two source folders')
    arms = {}
    for folder in folders:
        row = audit(folder)
        check(row['arm'] not in arms, 'duplicate arm')
        arms[row['arm']] = row
    contrast = pair(arms['recovery'], arms['matched']) if len(arms) == 2 else None
    return dict(version='s1.collector.motion_review.v1', verified=True, reader_sha256=digest(Path(__file__)),
                paired=bool(contrast), arms=arms, contrast=contrast, protocol_sha256=STUDY_PIN,
                common_source_pin=SOURCE_PIN, clock_reader=digest(Path(clock.__file__)),
                previous_readers={m.__name__: digest(Path(m.__file__)) for m in (rigid, travel)},
                whole_testbed_qualified=False, customer_release=False, formal_rank=None,
                limitations=[
                    'Station-clear is supplied as true. The raised nozzle is fixed. No package was present.',
                    'Water and stock pressures are upstream. No nozzle pressure sensor is recorded.',
                    'A permit is compared with a historical request at 36.8 s. No actual delivery is scored.',
                    'The pump, held line volume and sealed exchange use constitutive assumptions.',
                    'Low-switch sensitivity reinterprets archived readings. No alternative control was executed.',
                    'Freeboard is a quasi-static estimate. No splash or dynamic fluid model is validated.',
                    'Mass is measured. Shift is a driver reading without an independent post-update pose.',
                    'Callback and scene records support consistency. They do not authenticate execution.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders', nargs='+', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    check(not any(args.output.resolve().is_relative_to(f.resolve()) for f in args.folders),
          'output inside acquisition')
    with args.output.open('x', encoding='utf8') as sink:
        try:
            result = report(args.folders)
            text = json.dumps(result, allow_nan=False, indent=2)
        except Exception as error:
            json.dump(dict(verified=False, error=repr(error), folders=[p.name for p in args.folders],
                           reader_sha256=digest(Path(__file__)), whole_testbed_qualified=False), sink)
            raise
        sink.write(text+'\n')
    print('Motion and custody verified. Permit scans',
          {arm: row['waste']['permit_scan'] for arm, row in result['arms'].items()})


if __name__ == '__main__':
    main()
