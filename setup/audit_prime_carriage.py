"""Independent offline audit of the S1-B startup catch carriage.

Usage from the checkout: python -B setup/audit_prime_carriage.py <trial> --output <fresh.json>
Reads pinned wet evidence, an isolated USD scene and measured PhysX records.
No simulator, driver or wet controller modules are loaded. The only modeled
free surface is a planar, quasi-static estimate under lateral acceleration.
"""
import argparse
from collections import Counter
import hashlib
from itertools import islice
import json
import math
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
CONFIG = 'configs/design/s1_prime_carriage_v1.json'
PINS = {
    CONFIG: '3624dc8aad0f1d19374241aedfb755fc11d3de0391b79cf03df14cf0379599e6',
    'setup/run_s1_prime_carriage.py': '760021fbdce0c8cad62fc759548e534041837b938332a75e80c3fb222bd91420',
    'setup/launch_s1_prime_carriage.ps1': 'f707977fabc73e8ba1596740542772671b8ff3927c7bff36ea65f15a23e10c0c',
    'sim/materialflow/filling.py': '41c6d50a01f662ff7f4cf7bb00dbcb43242689e1df6d470b2b5c630abc097fb2',
}
V4 = 'configs/design/robot_packaging_native_line_hfix_s1_v4.json'
V4_PIN = 'bc3cd88045d9b1c901be61a2fc1373e60063954b556b5a729bbd06c6cbb8bfa6'
MANIFEST = '91a3b651a3c5a3f0398b6cc65e78015d9b94603c8a00e87c4b480103feb75dc0'
MOUNT = {
    'Post_B': [[3.15, -1.18, .76], [.052, .052, 1.52]],
    'Post_A': [[3.15, -.08, .76], [.052, .052, 1.52]],
    'Foot_B': [[3.15, -1.18, .053], [.16, .14, .106]],
    'Foot_A': [[3.15, -.08, .053], [.16, .14, .106]],
    'Beam': [[3.15, -.63, 1.535], [.064, 1.16, .064]],
    'Bracket': [[3.1985, -1.132, .92], [.097, .044, .032]],
    'Guide': [[3.235, -.885, .92], [.024, .450, .020]],
    'Plate_local': [[.0595, 0., 0.], [.027, .060, .032]],
}
BASE = [3.15, -1.02, .92]
COLLECT = [3.15, -.75, .92]
OUTER = [.092, .112, .050]
CAVITY = [.088, .108, .048]
TARE = .120
LIMIT = .350
RHO = 990
JOIN = 29318
HZ = 120
END = 2880
START, CUTOFF, CLEAR = 50, 140, 200
TRIPLE = ('transferredMass', 'transferredTracer', 'transferredEnthalpy')


def check(expression, message):
    if not expression:
        raise ValueError(message)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def unique(pairs):
    d = dict(pairs)
    check(len(d) == len(pairs), 'duplicate field')
    return d


def decode(text):
    return json.loads(text, object_pairs_hook=unique)


def read(path):
    return decode(path.read_bytes())


def lines(path):
    with path.open('rb') as stream:
        for line in stream:
            yield decode(line)


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def vector(x, n=3):
    return type(x) is list and len(x) == n and all(map(finite, x))


def near(a, b, eps, label):
    check(vector(a, len(b)) and all(abs(x-y) <= eps for x, y in zip(a, b)), label)


def native_ticks(path):
    """Read only the 241 relevant CSV endpoints. Inputs latch on the next observation."""
    keys = ['time', 'line[2].productDensity', 'applied[28]', 'line[2].effectiveFillB',
            'line[1].effectiveFillA', 'line[1].effectiveFillB', 'line[2].effectiveFillA']
    keys += ['line[2].fillB.'+k for k in TRIPLE]
    with path.open('rb') as src:
        header = next(src).decode().strip().split(',')
        columns = [header.index(k) for k in keys]
        for i, raw in enumerate(islice(src, JOIN, JOIN+241)):
            fields = raw.rstrip().split(b',')
            values = [float(fields[k]) for k in columns]
            check(all(map(finite, values)) and abs(values[0]-(JOIN+i)/10) < 1e-6, 'wet clock')
            grant = int(START < i <= CUTOFF)
            check(values[2:7] == [grant, grant, 0, 0, 0], 'head grant or wrong outlet')
            yield values[1], values[7:]


def reconcile(ledger, wet):
    check(len(wet) == 241 and len(ledger) == 1502, 'wet horizon')
    check([i for i, r in enumerate(ledger) if 'cup' in r['recipients']] == list(range(START, CLEAR)),
          'additional or missing cup window')
    contents = [0., 0., 0.]
    packets = {}
    counts = Counter()
    for i, row in enumerate(ledger[:240]):
        tick = JOIN+i
        expected = ('absent' if i < 20 else 'high' if i < START else 'prime' if i < CUTOFF else
                    'settle' if i < CLEAR else 'clearance' if i < 230 else 'ready')
        counts[expected] += 1
        grant = START <= i < CUTOFF
        assigned = START <= i < CLEAR
        state = row['states'][1]
        check(row['tick'] == tick and row['phase'] == expected and row['present'] is (20 <= i < CLEAR)
              and row['high'] is (20 <= i < START) and row['requests'] == [0, int(grant)]
              and row['states'][0] == 1 and (state == 2 if grant else
                                            state in (1, 4) if assigned else state == 1)
              and row['recipients'] == [None, 'cup' if assigned else None], f'grant at {tick}')
        delta = [b-a for a, b in zip(wet[i][1], wet[i+1][1])]
        check(row['delta'][1] == delta and vector(delta), f'wet packet at {tick}')
        check(abs(row['reported_kg']-round(contents[0], 3)) < 1e-12, 'pre-command totalizer')
        if assigned:
            check((contents[0] < .2495) == grant, 'cutoff threshold')
            packets[(i+1)*12] = (tick, delta)
            contents = [x+y for x, y in zip(contents, delta)]
        else:
            check(all(abs(x) < limit for x, limit in zip(delta, (1e-9, 1e-14, 1e-5))),
                  'discharge without receiver')
    return packets, counts


def source(cfg):
    folder = ROOT/cfg['source']
    check(digest(folder/'audit02.json') == cfg['audit_sha256'], 'wet receipt')
    audit = read(folder/'audit02.json')
    check(audit['verified'] is audit['passed'] is True and audit['whole_testbed_qualified'] is
          audit['customer_release'] is False and audit['formal_rank'] is None, 'wet scope')
    prime = audit['prime']
    ledger = folder/'prime/ledger.jsonl'
    native = folder/'prime/native_line/line_res.csv'
    check(digest(ledger) == cfg['ledger_sha256'] == prime['files']['ledger.jsonl']
          and digest(native) == prime['files']['native_line/line_res.csv'], 'wet source changed')
    wet = list(native_ticks(native))
    density = min(rho for rho, _ in wet[START:CLEAR+1])
    check(density >= RHO, 'density assumption')
    packets, counts = reconcile(list(lines(ledger)), wet)
    original = prime['cup']['transfer']
    booked = [math.fsum(d[k] for _, d in packets.values()) for k in range(3)]
    tail = [math.fsum(d[k] for t, d in packets.values() if t >= JOIN+CUTOFF) for k in range(3)]
    for a, b in ((booked, original['delivered_kg_tracer_J']), (tail, original['post_close_kg_tracer_J']),
                 (booked, prime['receiver_totals']['cup'])):
        check(all(abs(x-y) < tol for x, y, tol in zip(a, b, (1e-12, 1e-17, 1e-8))), 'wet aggregate')
    return packets, dict(audit_sha256=cfg['audit_sha256'], ledger_sha256=cfg['ledger_sha256'],
                         csv_sha256=prime['files']['native_line/line_res.csv'], min_density_kg_m3=density,
                         phase_counts=dict(counts), grant_ticks=[JOIN+START, JOIN+CUTOFF],
                         transfer_ticks=[JOIN+START, JOIN+CLEAR], transfer_frames=[min(packets), max(packets)],
                         delivered_kg_marker_J=booked, post_cutoff_kg_marker_J=tail,
                         signed_negative_mass_rows=sum(d[0] < 0 for _, d in packets.values()))


def station(cfg):
    path = ROOT/cfg['geometry']
    check(digest(path) == cfg['geometry_sha256'] and digest(path.parent/'manifest.json') == MANIFEST
          and digest(ROOT/V4) == V4_PIN, 'S1 station geometry pin')
    mechanisms = read(path)
    manifest = read(path.parent/'manifest.json')
    driver = 'sim/materialflow/native_robot_cycle.py'
    check(digest(ROOT/driver) == manifest['source_sha256'][driver], 'native station source')
    v4 = read(ROOT/V4)
    for k in ('roller_radius_m', 'roller_length_m', 'jaw_open_center_offset_m', 'drive_force_limit_N',
              'drive_stiffness_N_m', 'drive_damping_N_s_m'):
        check(manifest['plan'][k] == v4[k], 'station parameter '+k)
    zone, = (r for r in manifest['zones'] if r['id'] == 'FILL_B')
    fixed = {k: v for k, v in MOUNT.items() if k != 'Plate_local'}
    for item, sign in [('JawMinus_B', -1), ('JawPlus_B', 1), ('Nozzle_B', 0)]:
        pos = mechanisms[item]['reference_m']
        near(pos, [zone['stop_x'], zone['y']+sign*v4['jaw_open_center_offset_m'], .83 if sign else .98],
             1e-10, 'world reference '+item)
        size = [v4['roller_length_m'], 2*v4['roller_radius_m'], 2*v4['roller_radius_m']] if sign else [.008, .008, .04]
        fixed[item] = [pos, size]
    return fixed


def shell():
    """Five non-overlapping solids, independent of the massless plate."""
    solids = {'Floor': [[0, 0, -.024], [.092, .112, .002]]}
    for name, s in [('Minus', -1), ('Plus', 1)]:
        solids['X'+name] = [[s*.045, 0, .001], [.002, .112, .048]]
        solids['Y'+name] = [[0, s*.055, .001], [.088, .002, .048]]
    return solids


def dry_inertia():
    # Difference of two uniform boxes translated to their common center of mass.
    solid, void = math.prod(OUTER), math.prod(CAVITY)
    scale = TARE/(solid-void)
    cz = -.001*void/(solid-void)
    def moment(size, z, i):
        return math.prod(size)*scale*(sum(v*v for j, v in enumerate(size) if i != j)/12
                                      + ((z-cz)**2 if i != 2 else 0))
    return [0., 0., cz], [moment(OUTER, 0., i)-moment(CAVITY, .001, i) for i in range(3)]



def scene(text, fixed):
    """Read the narrow exported ASCII physics subset without loading USD plugins."""
    check(text.startswith('#usda 1.0') and 'metersPerUnit = 1\n' in text and 'upAxis = "Z"' in text,
          'USD units or axis')
    check('def "World"\n' in text, 'missing world')
    world = text.split('def "World"\n')[-1]
    # The accepted export is a flat, non-referenced world plus the cup children.
    pattern = r'^([ ]*)def (\w+) "(\w+)" \(\n(.*?)\n\1\)\n\1\{\n(.*?)\n\1\}'
    prims = {}
    for top in re.finditer(pattern, world, re.M | re.S):
        for match in (top, *re.finditer(pattern, top[5], re.M | re.S)):
            indent, kind, name, metadata, body = match.groups()
            check(name not in prims, 'duplicate prim')
            if len(indent) == 8:
                check(top[3] == 'Catch_B' and name in (*shell(), 'Plate'), 'unexpected moving primitive')
            elif name != 'PhysicsScene':
                check(len(indent) == 4 and name not in (*shell(), 'Plate'), 'unexpected fixed primitive')
            attrs = {}
            for line in body.splitlines():
                if line.strip().startswith('def '):
                    break
                if ' = ' in line:
                    left, value = line.split(' = ', 1)
                    key = left.split()[-1]
                    check(key not in attrs, 'duplicate USD attribute')
                    if value.startswith('('):
                        value = '['+value[1:-1]+']'
                    attrs[key] = value if value.startswith('<') else decode(value)
            prims[name] = (kind, metadata, attrs)
    solids = shell() | {'Plate': MOUNT['Plate_local']}
    check(set(prims) == {*fixed, *solids, 'Catch_B', 'Rail_B', 'PhysicsScene'} and
          len(re.findall(r'^\s*def ', world, re.M)) == len(prims), 'unexpected scene topology')
    for name, (expected, size) in (fixed | solids).items():
        kind, meta, attrs = prims[name]
        check('"PhysicsCollisionAPI"' in meta and 'RigidBody' not in meta, name+' missing collider')
        near(attrs['xformOp:translate'], expected, 1e-7, name+' translation')
        if name.startswith('Jaw'):
            check(kind == 'Cylinder' and attrs['axis'] == 'X' and attrs['height'] == size[0]
                  and attrs['radius'] == size[1]/2 and attrs['xformOpOrder'] == ['xformOp:translate'],
                  name+' cylinder')
        else:
            check(kind == 'Cube' and attrs['size'] == 1 and attrs['physxCollision:contactOffset'] == .001
                  and attrs['physxCollision:restOffset'] == 0
                  and attrs['xformOpOrder'] == ['xformOp:translate', 'xformOp:scale'], name+' box')
            near(attrs['xformOp:scale'], size, 1e-8, name+' size')
    kind, meta, body = prims['Catch_B']
    check(kind == 'Xform' and all(k in meta for k in ('PhysicsRigidBodyAPI', 'PhysicsMassAPI',
          'PhysicsFilteredPairsAPI')) and body['physics:mass'] == TARE and body['xformOp:translate'] == BASE
          and body['xformOpOrder'] == ['xformOp:translate'] and body['physics:filteredPairs'] == '</World/Guide>'
          and world.count('physics:filteredPairs') == 1 and 'physics:kinematicEnabled' not in world
          and not any(x in world for x in ('physics:collisionEnabled', 'physics:rigidBodyEnabled',
                                          'physics:jointEnabled', 'timeSamples', 'references =')),
          'rigid body or collision filter')
    com, inertia = dry_inertia()
    near(body['physics:centerOfMass'], com, 1e-8, 'dry center of mass')
    near(body['physics:diagonalInertia'], inertia, 1e-9, 'dry moment of inertia')
    kind, meta, joint = prims['Rail_B']
    check(kind == 'PhysicsPrismaticJoint' and 'PhysicsDriveAPI:linear' in meta and
          joint['physics:body1'] == '</World/Catch_B>' and 'physics:body0' not in joint and
          joint['physics:axis'] == 'Y' and joint['physics:localPos0'] == BASE and
          joint['physics:localPos1'] == [0, 0, 0] and joint['physics:lowerLimit'] == 0
          and joint['physics:upperLimit'] == .27, 'joint axis, attachment or travel')
    for k, v in dict(type='force', maxForce=15, damping=100, stiffness=5000, targetPosition=0).items():
        check(joint['drive:linear:physics:'+k] == v, 'drive '+k)
    kind, meta, physics = prims['PhysicsScene']
    check(kind == 'PhysicsScene' and 'PhysxSceneAPI' in meta and
          physics['physxScene:timeStepsPerSecond'] == HZ and physics['physxScene:enableGPUDynamics'] == 0,
          'physics scene')
    return dict(rigid_body='Catch_B', joint='Rail_B', axis='Y', drive='force', physics_hz=HZ,
                dry_com_m=com, dry_diagonal_inertia_kg_m2=inertia, massless_plate=True,
                filtered_body='Guide', fixed_colliders=len(fixed), moving_colliders=len(solids))


def reference(n):
    u = min(n/216, 1.) if n <= 2400 else max(0., (2712-n)/312)
    return .27*(10*u**3-15*u**4+6*u**5)


def freeboard(kg, peak_a):
    """Quasi-static rise at a Y end, including a dry-end triangular regime."""
    width, length, depth = CAVITY
    average = kg/(RHO*width*length)
    rise = length*peak_a/(2*9.81)
    highest = average+rise if average >= rise else 2*math.sqrt(average*rise)
    return depth-highest


def rotation(quat):
    check(vector(quat, 4) and abs(math.hypot(*quat)-1) <= 1e-6 and math.hypot(*quat[1:]) < 1e-6,
          'rotation inconsistent with prismatic joint')
    w, x, y, z = quat
    return [[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
            [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
            [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]


def envelope(p, rot, local):
    center, size = local
    bounds = []
    for row, pos in zip(rot, p):
        c = pos+sum(x*y for x, y in zip(row, center))
        r = sum(abs(x)*y for x, y in zip(row, size))/2
        bounds.append((c-r, c+r))
    return bounds


def sweep(bounds, last):
    return [(min(a, c), max(b, d)) for (a, b), (c, d) in zip(bounds, last)]


def check_geometry(p, q, fixed, collecting, prior, gaps):
    rot = rotation(q)
    current = {}
    for body, local in [('cup', ([0, 0, 0], OUTER)), ('plate', MOUNT['Plate_local'])]:
        bounds = current[body] = envelope(p, rot, local)
        swept = sweep(bounds, prior.get(body, bounds))
        for name, (center, size) in fixed.items():
            # Positive separation in any axis proves the enclosing boxes
            # do not overlap. Cylinders are bounded by full rectangular boxes.
            distances = [max(lo-c-s/2, c-s/2-hi) for (lo, hi), c, s in zip(swept, center, size)]
            if name == 'Guide' and body == 'plate':
                # Inspect even the filtered joint. Faces must touch to within
                # 1 µm, and the plate must remain fully on the slide in Y.
                check(abs(bounds[0][1]-(center[0]-size[0]/2)) <= 1e-6
                      and center[1]-size[1]/2 <= bounds[1][0] < bounds[1][1] <= center[1]+size[1]/2
                      and bounds[2][0] < center[2]-size[2]/2 < center[2]+size[2]/2 < bounds[2][1],
                      'disconnected or intersecting slide interface')
                continue
            gap = max(distances)
            check(gap > 0, 'swept overlap '+body+'/'+name)
            key = body+'/'+name
            gaps[key] = min(gaps.get(key, math.inf), gap)
    if collecting:
        pos, size = fixed['Nozzle_B']
        tip = [pos[0], pos[1], pos[2]-size[2]/2]
        u, v, z = [sum((a-b)*r for a, b, r in zip(tip, p, column)) for column in zip(*rot)]
        check(abs(u) < .044-.004 and abs(v) < .054-.004 and .025 <= z < .175,
              'outside nozzle recipient aperture')
    return current


def booked(row, packet, totals):
    update = row['transfer']
    check((update is None) == (packet is None), 'missing or extra transfer')
    shift = 0.
    if packet is not None:
        tick, delta = packet
        check(set(update) == {'tick', 'delta', 'mirror_shift_m'} and type(update['tick']) is int
              and update['tick'] == tick and vector(update['delta']) and update['delta'] == delta,
              'changed transfer or wet timestamp')
        shift = update['mirror_shift_m']
        check(finite(shift) and 0 <= shift <= 1e-6, 'mass mirror movement')
        totals = [a+b for a, b in zip(totals, delta)]
    check(vector(row['contents']) and row['contents'] == totals and 0 <= totals[0] <= LIMIT, 'liquid accounting')
    check(finite(row['mass_kg']) and abs(row['mass_kg']-TARE-totals[0]) <= 2e-6, 'measured mass')
    return totals, shift


def velocity_comparison(rows, first, last):
    """Check net travel within the declared 2 mm endpoint position tolerance.

    This is a retrospective consistency diagnostic, not a new predeclared rule.
    """
    measured = rows[last]['p'][1]-rows[first]['p'][1]
    speeds = [r['v'][1] for r in rows[first:last+1]]
    integral = (math.fsum(speeds)-(speeds[0]+speeds[-1])/2)/HZ
    return dict(frames=[first, last], displacement_m=measured, trapezoidal_velocity_integral_m=integral,
                absolute_error_m=abs(measured-integral), consistent_within_2mm=abs(measured-integral) <= .002)


def trajectory(rows, packets, fixed):
    """Consume frame dicts in acquisition order, independently checking position and velocity."""
    rows = list(rows)
    check(len(rows) == END+1 and set(packets) == set(range(612, 2401, 12)), 'incomplete horizon')
    peak_speed = peak_pose_speed = peak_drift = peak_shift = peak_mass_error = peak_tracking = 0.
    peak_stopped_speed = peak_pose_acc = peak_channel_acc = peak_force = peak_contents = 0.
    peak_loaded_a = peak_clock = 0.
    peak_disagreement = [0., 0]
    totals = [0., 0., 0.]
    gaps, bounds = {}, {}
    moving_frames = [0, 0]
    keys = {'frame', 'steps', 'time_s', 'target_m', 'p', 'q', 'v', 'omega', 'mass_kg', 'transfer', 'contents'}
    previous_fd = None
    for n, row in enumerate(rows):
        check(set(row) == keys and type(row['frame']) is type(row['steps']) is int
              and row['frame'] == row['steps'] == n, f'frame or step {n}')
        check(finite(row['time_s']) and abs(row['time_s']-n/HZ) <= 1e-6, f'physics clock {n}')
        peak_clock = max(peak_clock, abs(row['time_s']-n/HZ))
        check(finite(row['target_m']) and abs(row['target_m']-reference(n)) <= 1e-12, f'quintic target {n}')
        p, v, q, omega = (row[k] for k in ('p', 'v', 'q', 'omega'))
        check(vector(p) and vector(v) and vector(omega) and math.hypot(*omega) < 1e-4,
              f'invalid motion channels {n}')
        collecting = 240 <= n <= 2400
        stopped = collecting or n == 0 or n >= 2760
        bounds = check_geometry(p, q, fixed, collecting, bounds, gaps)
        check(abs(p[0]-BASE[0]) <= 2e-6 and abs(p[2]-BASE[2]) <= 2e-6 and
              BASE[1]-2e-6 <= p[1] <= COLLECT[1]+2e-6 and math.hypot(v[0], v[2]) < 1e-4,
              f'off prismatic axis {n}')
        speed = math.hypot(*v)
        peak_speed = max(peak_speed, speed)
        peak_tracking = max(peak_tracking, abs(p[1]-BASE[1]-row['target_m']))
        if stopped:
            drift = math.dist(p, COLLECT if collecting else BASE)
            peak_stopped_speed = max(peak_stopped_speed, speed)
            if n:
                peak_drift = max(peak_drift, drift)
            check(drift <= .002 and speed <= .005, f'stationary allowance {n}')
        if n:
            prior = rows[n-1]
            fd = HZ*(p[1]-prior['p'][1])
            pose_speed = HZ*math.dist(p, prior['p'])
            peak_pose_speed = max(peak_pose_speed, pose_speed)
            peak_disagreement = max(peak_disagreement, [abs(fd-v[1]), n])
            if 240 < n <= 2400 or n > 2760:
                peak_stopped_speed = max(peak_stopped_speed, pose_speed)
                check(pose_speed <= .005, f'stationary pose-derived speed {n}')
            if 0 < n <= 240 or 2400 < n <= 2760:
                direction = 1 if n <= 240 else -1
                check(direction*v[1] >= -.005 and direction*fd >= -.005, 'wrong direction')
                if direction*v[1] > .005 and direction*fd > .005:
                    moving_frames[int(n > 2400)] += 1
            a_channel = HZ*abs(v[1]-prior['v'][1])
            a_pose = HZ*abs(fd-previous_fd) if previous_fd is not None else 0.
            previous_fd = fd
            accel = max(a_channel, a_pose)
            peak_channel_acc = max(peak_channel_acc, a_channel)
            peak_pose_acc = max(peak_pose_acc, a_pose)
            peak_force = max(peak_force, accel*prior['mass_kg'])
            if prior['contents'][0] > 0:
                peak_loaded_a = max(peak_loaded_a, accel)
        totals, shift = booked(row, packets.get(n), totals)
        peak_shift = max(peak_shift, shift)
        peak_contents = max(peak_contents, totals[0])
        peak_mass_error = max(peak_mass_error, abs(row['mass_kg']-(TARE+totals[0])))
    check(min(moving_frames) > 0, 'missing physical velocity or travel')
    check(max(peak_pose_speed, peak_speed) <= .35, 'travel speed')
    check(peak_force <= 15, 'inertial demand exceeds nominal drive force')
    check(freeboard(peak_contents, peak_loaded_a) > 0, 'quasi-static overflow')
    legs = dict(outbound=velocity_comparison(rows, 0, 240), loaded_return=velocity_comparison(rows, 2400, 2760))
    agreement = all(c['consistent_within_2mm'] for c in legs.values())
    return dict(
        frames=len(rows), steps=END, clock_peak_error_s=peak_clock, contents=totals,
        max_speed_m_s=peak_speed, max_stopped_error_m=peak_drift, peak_shift_m=peak_shift,
        pose_peak_speed_m_s=peak_pose_speed, max_stopped_speed_either_m_s=peak_stopped_speed,
        max_moving_target_error_m=peak_tracking, max_mass_error_kg=peak_mass_error,
        final_measured_mass_kg=rows[-1]['mass_kg'], transfer_count=len(packets),
        peak_pose_acceleration_m_s2=peak_pose_acc, peak_velocity_acceleration_m_s2=peak_channel_acc,
        loaded_peak_either_acceleration_m_s2=peak_loaded_a, peak_inertial_demand_N=peak_force,
        max_speed_disagreement_m_s=peak_disagreement[0], max_speed_disagreement_frame=peak_disagreement[1],
        travel=legs, velocity_consistent=agreement, gaps_m=dict(sorted(gaps.items())),
        freeboard=dict(min_density_kg_m3=RHO, capacity_at_rim_kg=math.prod(CAVITY)*RHO,
                       rated_limit_kg=LIMIT, peak_load_kg=peak_contents, reserved_kg=LIMIT-peak_contents,
                       level_margin_m=freeboard(peak_contents, 0.),
                       quasi_static_margin_m=freeboard(peak_contents, peak_loaded_a),
                       hypothetical_rated_margin_same_acceleration_m=freeboard(LIMIT, peak_loaded_a)))


def audit(folder):
    protocol = read(folder/'protocol.json')
    cfg = read(ROOT/CONFIG)
    check(protocol == dict(config=cfg, mount=MOUNT, sources=PINS), 'trial settings or source drift')
    check(all(digest(ROOT/k) == h for k, h in PINS.items()), 'driver or configuration changed')
    result = read(folder/'result.json')
    check(result['status'] == 'complete' and result['physics_engine'] == 'physx' and all(
          result[k] is False for k in ('customer_release', 'whole_testbed_qualified', 'closed_loop', 'live_wet')),
          'unsuccessful or unsupported execution')
    files = {name: digest(folder/name) for name in ('protocol.json', 'frames.jsonl', 'scene.usda', 'result.json')}
    check(files['frames.jsonl'] == result['frames_sha256'] and files['scene.usda'] == result['scene_sha256'],
          'changed result evidence')
    log = folder.with_suffix('.log')
    raw = log.read_bytes()
    text = raw.decode('utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig')
    check('Simulation App Shutting Down' in text and
          [decode(s) for s in text.splitlines() if s.startswith('{"status":')] == [result],
          'runtime output differs from result')
    packets, wet = source(cfg)
    fixed = station(cfg)
    setup = scene((folder/'scene.usda').read_text(encoding='utf8'), fixed)
    metrics = trajectory(lines(folder/'frames.jsonl'), packets, fixed)
    for key in ('frames', 'contents', 'max_speed_m_s', 'max_stopped_error_m', 'peak_shift_m'):
        check(result[key] == metrics[key], 'result mismatch '+key)
    return dict(version='s1.prime_carriage.review.v1', reader_sha256=digest(Path(__file__)),
                scope='Isolated carriage with prerecorded wet increments', verified=True,
                motion_and_loading_passed=True, velocity_integral_consistent=metrics['velocity_consistent'],
                closed_loop=False, live_wet=False, whole_testbed_qualified=False, customer_release=False,
                formal_rank=None, files=files, runtime_log_sha256=digest(log), result_sha256=files['result.json'],
                v4_sha256=V4_PIN, mechanism_sha256=cfg['geometry_sha256'], station_manifest_sha256=MANIFEST,
                scene=setup, wet=wet, trajectory=metrics,
                limitations=[
                    'Passive replay. Switches and grants belong to the wet acquisition.',
                    'Only the raised nozzle, open rollers and listed supports are screened.',
                    'The slide filter applies to the rigid assembly. The shell is checked against the guide.',
                    'The drive plate has no independent mass. The trace measures total mass only.',
                    'Mirror shift is a driver reading. No independent post-update pose is recorded.',
                    'Velocity integration against travel is a retrospective 2 mm consistency diagnostic.',
                    'Inertial demand excludes reactions and drive losses. No actuator force was measured.',
                    'Quasi-static headroom is a screening calculation. Slosh, impact and splash are unmodeled.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    check(not args.output.resolve().is_relative_to(args.folder.resolve()), 'output inside source evidence')
    with args.output.open('x', encoding='utf-8') as sink:
        try:
            report = audit(args.folder)
            text = json.dumps(report, indent=2, allow_nan=False)
        except Exception as exc:
            json.dump(dict(verified=False, error=f'{type(exc).__name__}: {exc}'), sink)
            raise
        sink.write(text+'\n')
    print('Verified motion and loading. Velocity integral consistent:', report['velocity_integral_consistent'])


if __name__ == '__main__':
    main()
