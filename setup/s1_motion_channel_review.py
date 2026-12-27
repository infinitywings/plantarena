"""Bounded, offline S1 motion-channel review of the archived 56-order run.

Run from the checkout with python -I -B setup/s1_motion_channel_review.py --output NEW.json.
Uses no simulator or producer modules. Prefixes are pinned as decompressed bytes
including line endings. The rest of each large stream is deliberately unexamined.
"""
import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path
import statistics


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = Path('outputs/s1_speed_20261213/optimized/campaign/run02/attempt_1')
HZ = 120
FILES = {
    'manifest.json': '225c607fa2065d4e0e66d221e3e54bde02de3bae7204f8d3ca25e373c23301a0',
    'packaging.usda': '50c31f630166cfa47c6da0cbd57b0e4a9dedf46d6314c6d17d157be88825eebe',
    'clock_driver_checks.json': '88354a0688096f312eec506e755e54e57b77c06e09a67c4212f6ca4349c8c6c0',
    'q502_hardware.json': '1170cec9d120d34cb710e2e5cca16412686411d69074686084740b6cd0af4cd5',
    'inspection_history.json': '33817642cf490cbd25aadbdc69f32c2b5c9f827df73d55e7dd1cb8c9676353b0',
    'retainer_events.json': '92aab1a9f0b52e8cc2f65766af75c0b2fa615c11a0252a6574e6b052b0f2c14d',
    'lid_events.json': '11e0f90fcce2354d0b63adc66dcea6f5d60f18a5f87bc87b912d270b91ed991f',
    'robot_motion_events.json': '4307fa9d014621c6b1d58cda626bd2d9bc2ae4f025e69cc6bbe2b83e0601d95c',
    'result.json': '39be3004e6afe3f6be3cb70d72391457eec5b3ce8c0dead22f674d8c6b030f23',
}
PREFIX = {
    'q502_physics_witnesses': (48930, '96c0f694f1496c53f533e37849921a1935cce059769e68e1d97ded8925c03486'),
    'capper_physics_witnesses': (26156, 'd18b24fa54b258b0ae74a05c296df248d30e1d67c678ae19649deb4da690d268'),
    'handling_physics_witnesses.delta': (24852, '136bad060dd410ab878c74cd50ed9c58c8f107d91f980e2d2f09cc0a25f7a3bc'),
    'trace.delta': (100, '9d75a1a1582b217ab1ecfe6d9de85aaa383a8ffebffb1d5ea99cc7528601cc0c'),
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def prefix(path, count, digest):
    h = hashlib.sha256()
    with gzip.open(path, 'rb') as stream:
        for i in range(1, count+1):
            row = stream.readline()
            require(row.endswith(b'\n'), f'Truncated prefix {path.name} line {i}')
            h.update(row)
            yield i, row
    require(h.hexdigest() == digest, f'Changed prefix {path.name}')


def samples(folder, name, windows):
    """Decode only selected inclusive windows. The delta marker touches order history only."""
    result = {}
    for line, data in prefix(folder/(name+'.jsonl.gz'), *PREFIX[name]):
        frame = line
        if name == 'capper_physics_witnesses':
            if line % 2 == 0:
                continue
            frame = (line+1)//2
        if not any(a <= frame <= b for a, b in windows):
            continue
        row = json.loads(data)
        if name.endswith('.delta'):
            require(row[0] == line-1, 'Delta ordinal')
            row = row[3]
        expected = frame*12 if name == 'trace.delta' else frame
        require(abs(row['sim_s']-expected/HZ) < 1e-7, 'Manager timestamp')
        if name != 'trace.delta':
            require(row['frame'] == expected, 'Frame discontinuity')
        if name in ('trace.delta', 'q502_physics_witnesses'):
            require(row['tick'] == 5*expected, 'Wrong PLC timebase')
        if name == 'capper_physics_witnesses':
            require(row['lane'] == 'A', 'Lid lane mismatch')
        if name == 'q502_physics_witnesses':
            require(row['raw']['frame'] == frame, 'Stale proof state')
            # Discard the large contact matrices immediately after decoding.
            axes = row['raw']['axis_states']
            result[frame] = dict(axes=axes, enc=row['raw']['encoders_m'], image=row['image'],
                                 pull=row['raw']['lid_pull_N'], rate=row['raw']['fine_velocity_m_s'],
                                 solver=row['raw']['fine_solver_relative_velocity_m_s'])
        elif name == 'handling_physics_witnesses.delta':
            require(row['robot']['frame'] == frame, 'Stale arm state')
            result[frame] = row['robot']
        else:
            result[frame] = row
    require(set(result) == {f for a, b in windows for f in range(a, b+1)}, 'Incomplete interval')
    return result


def motion(rows, a, b, measure, unit='mm', stride=1):
    """Integrate vector components before taking norms. Positions and velocities in SI."""
    require(a < b and stride in (1, 12), 'Invalid time interval')
    values = [measure(rows[k]) for k in range(a, b+1)]
    positions, speeds = zip(*values)
    n = len(positions[0])
    require(n > 0 and all(len(x) == n and all(math.isfinite(v) for v in x)
                         for x in (*positions, *speeds)), 'Invalid coordinate')
    delta = [1000*(y-x) for x, y in zip(positions[0], positions[-1])]
    right = [1000*stride*math.fsum(v)/HZ for v in zip(*speeds[1:])]
    trap = [s+500*stride*(x-y)/HZ for s, x, y in zip(right, speeds[0], speeds[-1])]
    return dict(frames=[a*stride, b*stride], seconds=[a*stride/HZ, b*stride/HZ],
                intervals=b-a, unit=unit, pose_delta=delta, right=right, trapezoid=trap,
                pose_norm=math.hypot(*delta), trapezoid_norm=math.hypot(*trap),
                right_residual_norm=math.dist(delta, right), trapezoid_residual_norm=math.dist(delta, trap))


def belt(rows, mass):
    out = {}
    for lane in 'AB':
        uid = lane+'008'
        ratios = []
        for r in rows.values():
            obj = r['items'][uid]
            require(r['contents']['items'][uid][0] == 0 and not obj['mechanism_contact_forces_N']
                    and not obj['handling_contact_forces_N'] and math.hypot(*obj['velocity'][:3]) < .0002,
                    'Non-isolated tare control')
            ratios.append(sum(x[2] for x in obj['support_forces_N'].values())/(mass*9.81))
        def read(r):
            body = r['items'][lane+'000']
            return body['position_world_m'][:1], body['velocity'][:1]
        out[uid] = dict(seconds=[.1, 10], samples=len(ratios), tare_kg=mass,
                         support_over_mg=[min(ratios), statistics.median(ratios), max(ratios)])
        out[lane+'000'] = motion(rows, 5, 50, read, stride=12)
    return out


def cap(rows, docs):
    start, end = docs['lid_events.json']['A'][:2]
    event = docs['retainer_events.json']['A'][0]
    require(start['lid_id'] == end['lid_id'] == event['lid_id'] == 'LA000'
            and event['body_id'] == 'A000' and event['event'] == 'physical_retention_engaged',
            'Lid identity')
    def lid(r):
        item = r['lid_states']['LA000']
        return item['p'], item['v']
    def pair(f):
        return rows[f]['pairs']['A000:LA000']
    def offset(f):
        r = pair(f)
        return [x-y for x, y in zip(r['lid']['p'], r['body']['p'])]
    last = event['frame']
    before = last-event['compression_frames']
    pose, solver = [], []
    for f in range(before+1, last+1):
        p = pair(f)
        pose.append(math.dist(offset(f), offset(f-1))*HZ)
        solver.append(math.dist(p['lid']['v'], p['body']['v']))
        require(abs(solver[-1]-p['geometry']['relative_speed_m_s']) < 1e-10, 'Lid speed binding')
    return dict(transit=motion(rows, start['frame'], end['frame'], lid),
                pre_engagement=motion(rows, before, last, lid),
                relative_speed_mm_s=dict(strict_limit=20, intervals=len(pose),
                    max_pose=1000*max(pose), max_solver=1000*max(solver),
                    at_engagement_pose=1000*pose[-1], at_engagement_solver=1000*solver[-1],
                    disagreements=sum((x < .02) != (y < .02) for x, y in zip(pose, solver))))


def robot(rows, docs):
    times = docs['robot_motion_events.json'][1:9]
    tol = docs['manifest.json']['robot_transfer_plan']['joint_velocity_tolerance_rad_s']
    for f, r in rows.items():
        require(r['settling_velocity_sensor'] == 'encoder_difference', 'Unexpected settlement channel')
        if f > times[0]['frame']:
            encoder = [(x-y)*HZ for x, y in zip(r['joints'], rows[f-1]['joints'])]
            require(math.dist(encoder, r['joint_encoder_velocities_rad_s']) < 1e-9, 'Joint encoder binding')
    segments = {}
    for start, end in zip(times, times[1:]):
        a, b = start['frame'], end['frame']
        require(start['token'].endswith(':A000'), 'Motion ID')
        segments[start['token']] = dict(
            joints=motion(rows, a, b, lambda r: (r['joints'], r['joint_velocities']), 'mrad'),
            flange=motion(rows, a, b, lambda r: (r['flange']['p'], r['flange']['v'])),
            carrier=motion(rows, a, b, lambda r: (r['tool']['carrier']['p'], r['tool']['carrier']['v'])))
    return dict(segments=segments, settlement_limit_rad_s=tol, encoder_intervals=len(rows)-1)


def axis(row, key, axes):
    desc = axes[key]
    parent = desc['parent']
    dim = 'XYZ'.index(desc['axis'])
    def component(field):
        r = row['axes']
        return r[key][field][dim]-(r[parent][field][dim] if parent else 0.)
    return [component('p')], [component('v')]


def proof_hold(rows, a, b, axes):
    require(a % 6 == 0 and b-a == HZ, 'Proof duration or phase')
    force, image_force, rates, solver = [], [], [], []
    for f in range(a, b+1):
        r = rows[f]
        point, speed = axis(r, 'FineZ', axes)
        prev = axis(rows[f-1], 'FineZ', axes)[0][0]
        rate = (point[0]-prev)*HZ
        require(abs(rate-r['rate']) < 1e-8 and abs(speed[0]-r['solver']) < 1e-8, 'FineZ rate binding')
        force.append(r['pull'])
        rates.append(abs(rate))
        solver.append(abs(speed[0]))
        if f % 6 == 0:
            image = r['image']
            require(image['body_tag'] == 'B000' and image['lid_tag'] == 'LB000'
                    and image['lid_pull_N'] == r['pull'] and image['fine_velocity_m_s'] == r['rate'],
                    'Proof image binding')
            image_force.append(r['pull'])
    return dict(fine_z=motion(rows, a, b, lambda r: axis(r, 'FineZ', axes)),
                physics_samples=len(force), force_range_N=[min(force), max(force)],
                pulls_inside_band=sum(abs(p-2) <= .15 for p in force),
                plc_images=len(image_force), plc_force_range_N=[min(image_force), max(image_force)],
                speed_limit_mm_s=1, max_encoder_mm_s=max(rates)*1000, max_solver_mm_s=max(solver)*1000,
                encoder_inside_speed_limit_at_scans=sum(v <= .001 for v in rates[::6]),
                solver_inside_speed_limit_at_scans=sum(v <= .001 for v in solver[::6]))


def proof(rows, docs):
    history, axes = docs['inspection_history.json'], docs['q502_hardware.json']['axes']
    moves = dict(CLAMP='ClampPlus', DOCK='GantryY', LOWER='CoarseZ', HOOK='HookMinus',
                 SEEK='FineZ', PROOF='FineZ', SCRAP_LIFT='CoarseZ', RAISE='CoarseZ')
    report = {}
    for uid in ('A000', 'B000'):
        phases = [e for e in history[uid]['events'] if 'to' in e]
        summary = history[uid]['summary']
        data = {}
        for start, end in zip(phases, phases[1:]):
            name = start['to']
            if name in moves:
                a, b = start['tick']//5, end['tick']//5
                key = moves[name]
                data[name] = dict(axis=key, **motion(rows, a, b, lambda r: axis(r, key, axes)))
        report[uid] = dict(recorded_verdict=summary['verdict'], recorded_reason=summary['reason'], phases=data)
        if uid == 'B000':
            hold = proof_hold(rows, summary['qualified_since_tick']//5, data['PROOF']['frames'][1], axes)
            require(hold['plc_images'] == summary['hold_samples'] and
                    hold['plc_force_range_N'] == summary['measured_force_range_N'], 'Proof summary')
            report[uid]['qualified_hold'] = hold
    return report


# Paths and line numbers refer to the campaign snapshot under attempt_1/source.
GATES = {
    'manager': 'native_robot_cycle.py:499,663-667,726-732,967-970,1171-1177 creates a fresh '
               'stage and checks manager time, render count and wet alignment. No raw callback dt.',
    'belt': 'native_robot_cycle.py:908,934 uses dt-scaled contacts and solver body speed for '
            'stopped indications. The static tare and 10 Hz travel comparisons are diagnostics.',
    'cap': 'frame_fastpath.py:135-136 and capping.py:110-124 use solver relative speed <20 mm/s '
           'at armed, seated unload. The preceding 49 intervals are a comparison window only.',
    'robot': 'native_robot_loading.py:257-275 uses encoder difference plus pose and dwell for '
             'motion completion. Flange and carrier integrals are diagnostic. Body speed is separate '
             'for pickup and Q502 stop indications at lines 320,330,342.',
    'proof': 'native_q502.py:337,343-375,408 and cell_plc.py:274-280 bind FineZ encoder rate '
             'to damping and the PLC. RobotCellControl.st:610-651 uses position for travel and '
             'a 600 tick proof hold with 2 +/- 0.15 N pull, |FineVel| <=1 mm/s and body speed '
             '<=10 mm/s. Other checks include identity, support, displacement and gap. The solver '
             'rate comparison is hypothetical. No replacement of the actual PLC input.',
}


def review(folder):
    docs = {}
    for name, expected in FILES.items():
        data = (folder/name).read_bytes()
        require(sha(data) == expected, f'Changed metadata {name}')
        docs[name] = json.loads(data) if name.endswith('.json') else data.decode('utf-8')
    m = docs['manifest.json']
    sources = {}
    for path in ['sim/materialflow/'+k+'.py' for k in (
            'native_robot_cycle', 'native_robot_loading', 'native_q502', 'cell_plc', 'frame_fastpath',
            'capping', 'joint_encoder', 's1_fast_read', 's1_delta')] + ['plc/robot_cell/RobotCellControl.st']:
        sources[path] = sha((folder/'source'/path).read_bytes())
        require(sources[path] == m['source_sha256'][path], f'Archived code drift {path}')
    stage = docs['packaging.usda']
    require(m['order_count'] == 56 and m['plan']['physics_dt_s'] == 1/HZ
            and m['actual_PLC_cell_control'] is True and stage.count('def PhysicsScene ') == 1
            and 'physxScene:timeStepsPerSecond = 120' in stage and 'physxScene:solverType' not in stage,
            'Unexpected archived scene')
    report = dict(scope='Selected historical intervals in the original S1 campaign. '
                        'No solver identification, physical clock certification, new simulation or re-adjudication.',
                  archive=ARCHIVE.as_posix(), whole_testbed_qualified=False, formal_rank=None,
                  method='Inclusive frame endpoints. Right and trapezoid integrate velocity components '
                         'in the recorded coordinates using manager time. Residuals are norms of vector '
                         'differences. Q502 uses child minus parent on the joint axis. Time in seconds.',
                  evidence=dict(reader_sha256=sha(Path(__file__).read_bytes()), whole_file_sha256=FILES,
                                archived_source_sha256=sources, decompressed_prefixes={
                                    k+'.jsonl.gz': dict(first_line=1, last_line=n, sha256=digest)
                                    for k, (n, digest) in PREFIX.items()}),
                  gates=GATES, clock=dict(authored_hz=HZ, physics_callback_dt_s=None,
                    registered_scene_dt_s=None, solver_type=None, driver_checks=docs['clock_driver_checks.json']),
                  interpretation='Contact support and transport in the opening interval are coarse time '
                                 'checks only. Solver velocity and pose may disagree by different amounts '
                                 'across joints. This does not identify the physical step duration.')
    report['belt'] = belt(samples(folder, 'trace.delta', [(1, 100)]), m['body_tare_kg'])
    report['cap'] = cap(samples(folder, 'capper_physics_witnesses', [(11612, 13078)]), docs)
    report['robot'] = robot(samples(folder, 'handling_physics_witnesses.delta', [(19614, 24852)]), docs)
    report['proof'] = proof(samples(folder, 'q502_physics_witnesses', [(25614, 31074), (44724, 48930)]), docs)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    target = parser.parse_args().output.resolve()
    require(not target.is_relative_to((ROOT/ARCHIVE).resolve()), 'Keep the archive read-only')
    require(not target.exists(), 'Use a fresh output file')
    report = review(ROOT/ARCHIVE)
    text = json.dumps(report, indent=2, allow_nan=False)+'\n'
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('x', encoding='utf-8', newline='\n') as out:
        out.write(text)
    print('Bounded review written to', target)


if __name__ == '__main__':
    main()
