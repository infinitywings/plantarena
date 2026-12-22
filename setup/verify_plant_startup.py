"""Standalone S1 V3 startup readback. Python 3.10+ standard library only.

The readback verifies the evidence, including the failed velocity check.
A successful exit is not a pass of the underlying physical motion test.
"""
import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / 'docs/evidence/plantarena-controller-20261221/first_packages'
INDEX = '2e06e030156713d0e042a52a60c19cc22feab9c460da210d82d1d480c1acbc72'
JOIN, COUNT, HZ = 29318, 1156, 120
ZERO = (0., 0., 0.)
TOL = (1e-9, 1e-14, 1e-5)  # kg, kg marker, J
BODY = struct.Struct('<11d')
BANKS = ('native', 'dry', 'wet', 'stations', 'collector_frames', 'collector_routes',
         'collector_drain', 'quality_events')


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(folder=EVIDENCE):
    raw = (folder / 'index.json').read_bytes()
    check(sha(raw) == INDEX, 'Evidence index changed')
    index = json.loads(raw)
    check(index['intervals'] == COUNT and index['join'] == JOIN and len(index['body_ids']) == 60,
          'Unexpected acquisition')
    blocks = {}
    for name, pin in index['files'].items():
        data = (folder / name).read_bytes()
        check(len(data) == pin['bytes'] and sha(data) == pin['sha256'], 'Evidence changed ' + name)
        blocks[name] = gzip.decompress(data)
    result = {key: list(map(json.loads, blocks[key + '.jsonl.gz'].splitlines())) for key in BANKS}
    poses = b''.join(blocks[f'poses-{k}.bin.gz'] for k in range(1, 5))
    check(len(poses) == BODY.size * 60 * COUNT, 'Body evidence length')
    result['poses'] = poses
    return index, result


def plus(a, b):
    return tuple(x + y for x, y in zip(a, b, strict=True))


def minus(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


def close(a, b):
    return all(abs(d) <= t for d, t in zip(minus(a, b), TOL, strict=True))


def tag(code, lane):
    if not code:
        return None
    ordinal = code - (1001 if lane == 'A' else 2001)
    check(0 <= ordinal < 30, 'Dry body code')
    return f'{lane}{ordinal:03d}'


def openings(bodies, nozzles, size, wall):
    """Project each nozzle tip into every body using the inverse rigid rotation."""
    result = []
    for x, y, z in nozzles:
        found = []
        for label, sample in bodies.items():
            px, py, pz, w, i, j, k = sample[:7]
            dx, dy, dz = x - px, y - py, z - .020 - pz
            # A rotation preserves radius. This rejects only impossible matches.
            if dx * dx + dy * dy + dz * dz >= .25 ** 2:
                continue
            ax = dx * (1 - 2 * (j*j + k*k)) + 2 * (dy * (i*j + w*k) + dz * (i*k - w*j))
            ay = dy * (1 - 2 * (i*i + k*k)) + 2 * (dx * (i*j - w*k) + dz * (j*k + w*i))
            up = 1 - 2 * (i*i + j*j)
            az = dz * up + 2 * (dx * (i*k + w*j) + dy * (j*k - w*i))
            if (abs(ax) < size[0]/2 - wall - .004 and abs(ay) < size[1]/2 - wall - .004
                    and size[2]/2 <= az < size[2]/2 + .15 and up > .999):
                found.append(label)
        check(len(found) <= 1, 'Two body apertures under a nozzle')
        result.append(found[0] if found else None)
    return result


def cup_sample(row, frame, load):
    check(row['frame'] == row['steps'] == frame and abs(row['time_s'] - frame/HZ) <= 1e-6 and
          all(len(row[name]) == int(frame > 0) and all(abs(v - 1/HZ) <= 1e-8 for v in row[name])
              for name in ('pre', 'post')), 'Carriage step or callback clock')
    p, v, nozzle = row['p'], row['v'], row['nozzle']
    check(abs(row['mass_kg'] - .12 - load) <= 2e-6 and abs(row['q'][0]) > .9999
          and math.hypot(*v) <= .35, 'Carriage load, orientation or speed')
    stopped = math.hypot(*v) <= .005
    parked = stopped and math.dist(p, (3.15, -1.02, .92)) <= .002
    indexed = stopped and math.dist(p, (3.15, -.75, .92)) <= .002
    up = abs(nozzle[2] - .98) < .003
    check(parked or (up and nozzle[2] - .02 - p[2] >= .035), 'Tip clearance')
    check(not indexed or (abs(nozzle[0]-p[0]) < .04 and abs(nozzle[1]-p[1]) < .05),
          'Collector nozzle projection')
    return parked, indexed, up


def measure_motion(frames, first, last):
    check(first < last, 'Motion window')
    rows = frames[first:last+1]
    pos = [r['p'][1] for r in rows]
    vel = [r['v'][1] for r in rows]
    travel = pos[-1] - pos[0]
    right = math.fsum(vel[1:]) / HZ
    trap = math.fsum(.5 * (a + b) for a, b in zip(vel, vel[1:])) / HZ
    residual = [abs((b - a) * HZ - speed) for a, b, speed in zip(pos, pos[1:], vel[1:])]
    return dict(frames=[first, last], travel_m=travel, right_m=right, trapezoid_m=trap,
                peak_gap_frame=first + 1 + residual.index(max(residual)), max_gap_m_s=max(residual),
                passed=(abs(travel - right) <= .002 and abs(travel - trap) <= .002 and max(residual) <= .005))


def commands(d, wet, station, lo, hi, n):
    f, t = 12 * n, JOIN + n - 1
    frame, tick, seq, inputs, ack, outputs, echo, command = d
    check((frame, tick, seq, echo, ack) == (f, 60*n, 5*n, 60*n, [5*n, 3, 0, 0]) and
          station['tick'] == tick and abs(station['sim_s'] - n/10) < 1e-7 and
          command / 2**40 == station['command'], 'Dry image timing or belt command')
    check(station['present'] == ([tag(inputs[1], 'B')] if inputs[1] else []), 'Station occupancy')
    for k, lane in enumerate('AB'):
        feed = bool(outputs[k + 4] & 16)
        check(float(feed) == station['feed'][lane], 'Dry feed image')
        if feed:
            check(inputs[k] == outputs[k + 2] != 0 and inputs[k + 2] & 23 == 23 and outputs[k] == 4,
                  'Dry feed without physical switches')
    wet_tick, sequence, words, q, ql = wet
    check(wet_tick == sequence == q[0] == ql[0] == words[0] == words[14] == q[47] == t
          and len(words) == 108 and len(q) == 122 and len(ql) == 21
          and words[16:20] == [0, 0, 0, t] and q[1:4] == [0, 1, 0] and q[31] == 0 and q[46] == n,
          'Wet time, acknowledgement or interlock')
    check(len(lo) == len(hi) == 11 and all(math.isfinite(v) for v in lo + hi)
          and abs(lo[0] - t/10) < 1e-6 and abs(hi[0] - (t+1)/10) < 1e-6,
          'Native endpoint times')
    check(hi[9:11] == [q[25]/1000, q[42]/1000], 'Native valve application')
    return q, words, outputs


def verify(index, data):
    ids, size = index['body_ids'], index['size_m']
    wall, tare, limits = index['wall_m'], index['tare_kg'], index['limits']
    frames, native, waste = data['collector_frames'], data['native'], data['collector_drain']
    check(len(frames) == 12 * COUNT + 1 and len(native) == COUNT + 1 and
          all(len(data[k]) == COUNT for k in ('wet', 'dry', 'stations', 'collector_routes')),
          'Incomplete prefix')
    phases = []
    departure = first_move = clear = retract = first_pump = None
    cup = collected = pipe = tank = unassigned = ZERO
    strokes = connected = 0
    b_origin = None
    largest_shift = max_pre_velocity = max_error = 0.
    minimum_support = math.inf
    prior = [1, 1, 0, 0, 0, 0, 0, 0]
    inventory = dict.fromkeys(ids, ZERO)
    tail = dict.fromkeys(ids, 0.)
    residual = dict.fromkeys(ids, 0.)
    claims, exits, grants = {}, {}, []
    ended = set()
    withdrawn = 0.
    prior_clear = True
    first = {}
    checks = [cup_sample(frames[0], 0, 0.)]
    for n in range(1, COUNT + 1):
        t, f = JOIN + n - 1, n * 12
        s, r = data['stations'][n-1], data['collector_routes'][n-1]
        lo, hi = native[n-1:n+1]
        q, words, current = commands(data['dry'][n-1], data['wet'][n-1], s, lo, hi, n)
        check((r['frame'], r['tick']) == (f, t), 'Collector record clock')
        expected_cmd = dict(zip(('phase', 'move', 'dose', 'drain', 'permit', 'failure', 'destination',
                                 'cup_doses', 'blocked', 'age', 'echo'),
                                (q[k] for k in (15, 27, 28, 29, 30, 31, 43, 44, 45, 46, 47)), strict=True))
        check(r['command'] == expected_cmd, 'Collector outputs differ from routing record')
        if not phases or q[15] != phases[-1][1]:
            phases.append([n, q[15]])
        bodies = {uid: BODY.unpack_from(data['poses'], BODY.size * ((n-1) * len(ids) + i))
                  for i, uid in enumerate(ids)}
        check(all(all(map(math.isfinite, body)) and abs(math.hypot(*body[3:7]) - 1) < 1e-5
                  for body in bodies.values()), 'Invalid body state')
        b = bodies['B000'][:3]
        if b_origin is None:
            b_origin = b
        displacement = math.dist(b, b_origin)
        speed = math.hypot(*s['velocity'][1][:3])
        if departure is None:
            support = s['support'][1].get('EXT_B', ZERO)[2]
            minimum_support = min(minimum_support, support)
            largest_shift, max_pre_velocity = max(largest_shift, displacement), max(max_pre_velocity, speed)
            check(support > .25*tare*9.81 and s['speed'] == 0. and displacement <= .002 and speed <= .005,
                  'B moved or lost support before dispatch')
            if s['command']:
                check(s['command'] > 0. and q[30] == 1, 'Early B belt command')
                departure = f
        if first_move is None and displacement > .0001:
            check(departure and f > departure and b[0] < b_origin[0] and s['velocity'][1][0] < 0
                  and s['speed'] > 0, 'B motion without preceding command')
            first_move = f

        checks = [checks[-1]] + [cup_sample(frames[i], i, cup[0]) for i in range(f-11, f+1)]
        check(math.dist(frames[f]['nozzle'], s['nozzles'][1]) <= 1e-6, 'B nozzle traces differ')
        park, indexed, up = checks[0]
        left_mass = frames[0]['mass_kg'] if n == 1 else data['collector_routes'][n-2]['mass_kg']
        switches = [1+2*indexed+4*park, max(0, round((left_mass-.12)*1000)), round(round(withdrawn*1e9)/1e6),
                    up, left_mass-.12 >= .30, tank[0] < .45, cup[0] <= .020+1e-12, 0,
                    abs(lo[7]) < 1e-6 and abs(lo[8]) < 1e-4, t, prior_clear]
        check(words[5:16] == switches, 'Collector switches or gram indications')
        prior_clear = not s['present']
        if n == 1:
            check(q[27] == 1 and all(point[0] for point in checks), 'Invalid initial dispatch')
        if q[27] == 2 and retract is None:
            check(switches[8] and all(point[1] for point in checks), 'Early collector withdrawal')
            retract = f
        check(q[27] == (2 if retract else 1) and not (q[28] and q[29]), 'Conflicting collector commands')
        opening = openings(bodies, s['nozzles'], size, wall)
        if checks[-1][1]:
            check(opening[1] is None, 'Cup and package overlap')
            opening[1] = 'CUP_B'
        for k, lane in enumerate('AB'):
            state = q[66 + k * 25]
            actual = opening[k]
            item = tag(prior[k+2], lane)
            request = bool(prior[k+4] & 16)
            served = state == 2
            prime = k == 1 and q[43] == 1
            dose = minus(hi[1+3*k:4+3*k], lo[1+3*k:4+3*k])
            check(actual == r['measured'][lane] and list(dose) == r['packets'][lane], 'Geometry or CSV mismatch')
            check(q[25+17*k] == 1000 * served and served == bool(request or (k == 1 and q[28])),
                  'Prior S command disagrees with wet grant')
            receipt = r['routed']['receipts'][lane]
            check(receipt['aperture'] == actual and receipt['collector_grant'] == (prime and served)
                  and receipt['package_grant'] == (served and not prime)
                  and receipt['tail'] == (not served and not close(dose, ZERO))
                  and r['routed']['wet'][lane]['granted'] == (served and not prime)
                  and (close(dose, ZERO) or receipt['owner'] == actual), 'Recipient evidence')
            if prime:
                check(not request and item is None and not retract and not q[30] and not q[29]
                      and all(point[1] and point[2] for point in checks) and actual == 'CUP_B',
                      'Unsupported prime')
                collected = plus(collected, dose)
                cup = plus(cup, dose)
                check(0 <= cup[0] < .30, 'Cup capacity')
                continue
            if k:
                check(not q[28] and q[43] == (2 if q[30] and state in (2, 4) else 0),
                      'Unexpected B routing')
            if served:
                check(item and actual == item and item not in ended and (not k or q[30]),
                      'Package grant lacks a recipient')
                batch = q[50 + k*24]
                if item not in claims:
                    claims[item] = (n, batch)
                    first.setdefault(lane, item)
                    grants.append(dict(event='grant', tick=60*n, item_id=item, lane=lane, batch=batch,
                                       first=first[lane] == item, wet_tick=t, recipe=('R1', 'R2')[k]))
                check(claims[item][1] == batch == 1, 'Release changed')
            elif item in claims:
                ended.add(item)
            if close(dose, ZERO) and (min(dose) < 0 or actual != item or item not in claims):
                unassigned = plus(unassigned, dose)
            elif not close(dose, ZERO) or dose[0] > 0:
                check(actual == item and item in claims and min(dose) >= 0, 'Unassigned outlet')
                if item == lane + '000' and dose[0] > 1e-10:
                    check(s['support'][k].get('FILL_' + lane, ZERO)[2] > .25*tare*9.81 and
                          math.hypot(*s['velocity'][k][:3]) <= .005, 'Unstable receiving body')
                inventory[item] = plus(inventory[item], dose)
                if not served:
                    tail[item] += dose[0]
                if state == 1:
                    residual[item] += dose[0]
            if item in claims and tag(current[k+2], lane) != item:
                check(item in ended and current[k+6] == 1, 'Exit before closure')
                exits[item] = f

        if retract and park:
            check(all(row[0] for row in checks), 'Unstable carriage dock')
            w = waste[connected]
            connected += 1
            check(w['tick'] == t and w['end_tick'] == t+1 and w['receiver_id'] == 'WASTE-B-001'
                  and w['drain'] == bool(q[29]) and not w['blocked'], 'Waste chronology')
            draw = min(.0025, max(0., cup[0] - .020)) if q[29] else 0.
            if q[29]:
                first_pump = first_pump or f
                strokes += 1
            withdrawn += draw
            def portion(kg):
                return tuple(v * (kg / collected[0]) for v in collected)
            cup = portion(collected[0] - withdrawn)
            pipe = portion(min(.010, withdrawn))
            tank = portion(max(0., withdrawn - .010))
            check(close(w['cup'], cup) and close(w['line'], pipe) and close(w['receiver'], tank)
                  and close(w['delta'], portion(draw)) and abs(w['flow_kg_s'] - draw*10) < 1e-10,
                  'Drain mass or composition')
        else:
            check(not connected and not q[29], 'Drain disconnected')
        check(close(cup, r['cup']) and abs(r['mass_kg'] - .12 - cup[0]) <= 2e-6, 'Cup state')
        if q[30]:
            check(park and strokes and not q[29] and abs(cup[0] - .020) < 1e-9 and q[15] == 6,
                  'Clearance before heel')
            clear = clear or f
        else:
            check(clear is None and current[5] == 0, 'Unauthorized B work')
        for uid, body in bodies.items():
            error = abs(body[7] - tare - inventory[uid][0])
            max_error = max(error, max_error)
            check(error < 1e-6 and close(body[8:], inventory[uid]), 'Body load or inventory changed ' + uid)
        prior = current

    check([p[1] for p in phases] == [1, 2, 3, 4, 5, 6], 'Collector sequence')
    check(connected == len(waste) and close(collected, plus(cup, plus(pipe, tank))), 'Waste closure')
    liquid = plus(collected, unassigned)
    for dose in inventory.values():
        liquid = plus(liquid, dose)
    native_total = plus(minus(native[-1][1:4], native[0][1:4]), minus(native[-1][4:7], native[0][4:7]))
    check(close(liquid, native_total) and abs(unassigned[0]) <= limits['unassigned_kg'], 'Outlet accounting')
    check(grants == data['quality_events'] and first == dict(A='A000', B='B000') and
          set(exits) == set(first.values()), 'First-package identity or exit')
    check(departure == clear and first_move and first_move > departure and strokes == 95,
          'Missing B transition')
    windows = dict(index=(12, 12+240), filling=(12+240, retract),
                   retract=(retract, retract+360), draining=(retract+360, clear))
    motion = {k: measure_motion(frames, *span) for k, span in windows.items()}
    check(abs(motion['index']['travel_m']-.27) < .002 and abs(motion['retract']['travel_m']+.27) < .002,
          'Incomplete carriage displacement')
    packages = {}
    for lane, label in first.items():
        kg, marker, energy = inventory[label]
        low, high = limits['share'][lane]
        fraction = marker / (limits['marker_per_stock_kg'] * kg)
        packages[label] = dict(kg=kg, marker_kg=marker, enthalpy_J=energy, stock_fraction=fraction,
                               candidate_pass=limits['kg'][0] <= kg <= limits['kg'][1] and low <= fraction <= high,
                               wet_grant_tick=JOIN+claims[label][0]-1, grant_frame=12*claims[label][0],
                               fill_station_exit_frame=exits[label], after_close_kg=tail[label],
                               after_idle_kg=residual[label])
    return dict(verified=True, evidence_index=INDEX, scope='Recorded startup prefix through both first station exits.',
                intervals=COUNT, physical_frames=COUNT * 12, body_observations=len(ids)*COUNT,
                phase_changes=phases, clearance_frame=clear, first_ext_b_command_frame=departure,
                b000_first_motion_frame=first_move, b000_max_precommand_shift_m=largest_shift,
                b000_max_precommand_speed_m_s=max_pre_velocity, b000_min_precommand_support_N=minimum_support,
                max_body_mass_error_kg=max_error, opening_cup_kg=collected[0], retained_cup_kg=cup[0],
                pipe_kg=pipe[0], waste_kg=tank[0], first_pump_frame=first_pump, strokes=strokes,
                unassigned_kg_kg_J=list(unassigned), packages=packages, in_progress_at_cut=sorted(set(claims)-set(exits)),
                motion=motion, velocity_consistent=all(s['passed'] for s in motion.values()),
                fresh_physical_pairs=0, formal_rank=None, whole_testbed_qualified=False, customer_release=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', default=EVIDENCE, type=Path)
    parser.add_argument('--output', type=Path, help='Save to a new JSON file')
    options = parser.parse_args()
    result = verify(*read(options.folder))
    text = json.dumps(result, indent=2, allow_nan=False)
    if options.output:
        with options.output.open('x', encoding='utf8', newline='\n') as f:
            f.write(text + '\n')
    print(text)


if __name__ == '__main__':
    main()
