"""Isolated S1 carriage trial on the CPU TGS solver. See S1_RAIL_FORCE_DESIGN_20261221_EN.

register and review are offline operations. Acquire one arm per native
process, with both arms under the existing exclusive runtime lock.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_carriage_clocks as witness
import run_s1_carriage_clock as legacy

base = legacy.base
reader = witness.baseline
compare = witness.prior
check, read, write, digest = base.require, base.read, base.write, base.digest
ROOT = base.ROOT
ORIGINAL = legacy.ORIGINAL
PREVIOUS = ORIGINAL.parent / 'clocks01/fresh_TGS_position'
DESIGN = ROOT / 'docs/scenarios/S1_RAIL_FORCE_DESIGN_20261221_EN.md'
API = 'f9d5863e2cf4b9f4746831e0f26e4f346046a107fa6f96bc8dbe16e058cd50eb'
ARMS = ('joint', 'point')
DT = 1 / 120
K, D, CAP = 5000., 100., 15.
MIN_Y = compare.f32(-1.02)
INTERIOR = .002
MAX_RESIDUAL_N = .001
PINS = {
    'setup/run_s1_carriage_clock.py': '5747d49909ff8fba93dedb0cb9e09cc01ca0acfa78af2ba44fc43e6b9fb56b70',
    'setup/audit_carriage_clocks.py': '934ecc3543380b007f37b5dabb5db4da10f6a105701a4376314e43a2fc4d57b5',
    'setup/audit_carriage_variants.py': '65ec7eda50e8ed30f8e2b0dd874dd4012e245418a27b6d085d2614c3d79ce40c',
    'setup/audit_prime_carriage.py': '95a5464fffd4b41c4fe5078d26429d1d1e04942e98ac5bab04be641dfd7759fc',
}


def spring(y, speed, mass, target):
    """Backward-Euler spring with a zero velocity target. Position is in world Y."""
    check(all(reader.finite(x) for x in (y, speed, mass, target)) and mass > 0
          and 0 <= target <= compare.f32(.27), 'Invalid actuator image')
    lag = D + K * DT
    free = (K * (target - (y - MIN_Y)) - lag * speed) / (1 + DT * lag / mass)
    return free, compare.f32(max(-CAP, min(CAP, free)))


def point(p, q, com):
    """Transform a measured body-local COM to a world-space application point."""
    check(reader.vector(p) and reader.vector(q, 4) and reader.vector(com)
          and abs(math.hypot(*q)-1.) < 1e-6, 'Bad COM or body transform')
    w, x, y, z = q
    a, b, c = com
    u, v, t = 2*(y*c-z*b), 2*(z*a-x*c), 2*(x*b-y*a)
    return [compare.f32(p[0]+a+w*u+y*t-z*v), compare.f32(p[1]+b+w*v+z*u-x*t),
            compare.f32(p[2]+c+w*t+x*v-y*u)]


def station(cfg):
    """Bind the original station source archived with the geometry.

    The active integrated driver has evolved since acquisition. Use the
    contemporaneous source in that run, keeping the historical pins.
    """
    path = ROOT / cfg['geometry']
    manifest = read(path.parent/'manifest.json')
    driver = 'sim/materialflow/native_robot_cycle.py'
    check(digest(path) == cfg['geometry_sha256'] and digest(path.parent/'manifest.json') == reader.MANIFEST
          and digest(path.parent/'source'/driver) == manifest['source_sha256'][driver]
          and digest(ROOT/reader.V4) == reader.V4_PIN, 'Original station evidence changed')
    v4 = read(ROOT/reader.V4)
    geom = read(path)
    zone, = (x for x in manifest['zones'] if x['id'] == 'FILL_B')
    fixed = {k: v for k, v in reader.MOUNT.items() if k != 'Plate_local'}
    for name, sign in [('JawMinus_B', -1), ('JawPlus_B', 1), ('Nozzle_B', 0)]:
        pos = geom[name]['reference_m']
        reader.near(pos, [zone['stop_x'], zone['y']+sign*v4['jaw_open_center_offset_m'],
                          .83 if sign else .98], 1e-10, name)
        size = [v4['roller_length_m'], 2*v4['roller_radius_m'], 2*v4['roller_radius_m']] if sign else [.008,.008,.04]
        fixed[name] = [pos, size]
    return fixed


def registration():
    for name, pin in (PINS | reader.PINS).items():
        check(digest(ROOT/name) == pin, 'Changed reference '+name)
    check(digest(ORIGINAL/'scene.usda') == legacy.APPROVED_SCENE
          and digest(ORIGINAL/'protocol.json') == compare.ORIGINAL_PROTOCOL
          and digest(ORIGINAL/'result.json') == compare.ORIGINAL_RESULT
          and digest(ORIGINAL/'frames.jsonl') == read(ORIGINAL/'result.json')['frames_sha256'],
          'Frozen source changed')
    check(digest(PREVIOUS/'result.json') == witness.RESULTS[PREVIOUS.name]
          and all(digest(PREVIOUS/name) == read(PREVIOUS/'result.json')[key]
                  for name, key in [('scene.usda','scene_sha256'), ('frames.jsonl','frames_sha256')]),
          'Previous TGS evidence changed')
    cfg, _, packets = base.sources()
    fixed = station(cfg)
    compare.hardware((PREVIOUS/'scene.usda').read_text(), (ORIGINAL/'scene.usda').read_text(), 'TGS', fixed)
    protocol = dict(version=1, arms=list(ARMS), solver='TGS', dt_s=DT, physics='PhysX CPU',
                    spring_N_m=K, damping_N_s_m=D, force_limit_N=CAP, interior_m=INTERIOR,
                    max_interior_residual_N=MAX_RESIDUAL_N, limits=compare.LIMITS, config=cfg,
                    application='measured world COM, global Y', law='backward Euler, zero velocity target',
                    mass_updates=len(packets), prior=compare.ORIGINAL_RESULT,
                    baseline=witness.RESULTS[PREVIOUS.name], rigid_api=API,
                    driver=digest(Path(__file__)), design=digest(DESIGN), reference=PINS | reader.PINS,
                    live_wet=False, whole_testbed_qualified=False, formal_rank=None)
    return protocol, packets


def force_run(dest, cfg, packets, app):
    """Run the force arm with the original bodies, travel limits and timing."""
    import inspect
    import carb.settings
    import omni.timeline
    from isaacsim.core.experimental.prims import RigidPrim
    from isaacsim.core.simulation_manager import SimulationManager as sm, SimulationEvent
    import isaacsim.core.experimental.utils.stage as stages
    from pxr import UsdPhysics, PhysxSchema, Sdf

    check(digest(Path(inspect.getfile(RigidPrim))) == API, 'Unreviewed force API')
    timeline = omni.timeline.get_timeline_interface()
    stage = stages.create_new_stage()
    stages.set_stage_units(meters_per_unit=1)
    layer = Sdf.Layer.FindOrOpen(str(ORIGINAL/'scene.usda'))
    check(Sdf.CopySpec(layer, '/World', stage.GetRootLayer(), '/World'), 'Frozen assembly')
    UsdPhysics.Scene.Define(stage, '/PhysicsScene')
    scene = PhysxSchema.PhysxSceneAPI.Apply(stage.GetPrimAtPath('/PhysicsScene'))
    scene.CreateSolverTypeAttr('TGS').Set('TGS')
    drive = UsdPhysics.DriveAPI.Get(stage.GetPrimAtPath('/World/Rail_B'), 'linear')
    pos = drive.GetTargetPositionAttr()
    vel = drive.CreateTargetVelocityAttr(0.)
    stiffness = drive.GetStiffnessAttr()
    damping = drive.GetDampingAttr()
    check([stiffness.Get(), damping.Get(), drive.GetMaxForceAttr().Get()] == [K, D, CAP],
          'Wrong actuator')
    stiffness.Set(0.)
    damping.Set(0.)
    body = RigidPrim(['/World/Catch_B'])
    sm.setup_simulation(dt=DT, device='cpu')
    scene.CreateTimeStepsPerSecondAttr(120).Set(120)
    stage.GetRootLayer().Export(str(dest/'scene.usda'))
    timeline.play()
    for _ in range(8):
        app.update()
    carb.settings.get_settings().set_bool('/app/player/playSimulations', False)
    check(sm.get_active_physics_engine() == 'physx' and scene.GetSolverTypeAttr().Get() == 'TGS'
          and body.is_physics_tensor_entity_valid(), 'Tensor or solver mismatch')
    pre, post = [], []
    sm.register_callback(lambda step, ctx: pre.append(float(step)), SimulationEvent.PHYSICS_PRE_STEP)
    sm.register_callback(lambda step, ctx: post.append(float(step)), SimulationEvent.PHYSICS_POST_STEP)
    clocks = dict(reported_dt=sm.get_physics_dt(), scene_dts=[obj.get_dt() for obj in sm.get_physics_scenes()],
                  author_hz=scene.GetTimeStepsPerSecondAttr().Get())
    write(dest/'clock.json', clocks)
    check(clocks == dict(reported_dt=DT, scene_dts=[DT], author_hz=120), 'Scene registration')
    origin, first = sm.get_simulation_time(), sm.get_num_physics_steps()
    vec = lambda a: a.numpy()[0].astype(float).tolist()
    mass = lambda: float(body.get_masses().numpy().reshape(-1)[0])
    content = [0., 0., 0.]
    with (dest/'frames.jsonl').open('x', buffering=1, encoding='utf8', newline='\n') as frames, \
            (dest/'forces.jsonl').open('x', buffering=1, encoding='utf8', newline='\n') as commands:
        for n in range(cfg['end_frame']+1):
            pre.clear()
            post.clear()
            target = base.displacement(cfg, n)
            if n:
                pos.Set(target)
                vel.Set(0.)
                check(pos.Get() == compare.f32(target) and vel.Get() == stiffness.Get() == damping.Get() == 0.,
                      'Second actuator or target drift')
                # A mass mirror can shift the numerical COM. Read the new
                # transform at the application edge, after the last mirror.
                start, orientation = map(vec, body.get_world_poses())
                linear = vec(body.get_velocities()[0])
                local = vec(body.get_coms()[0])
                location = point(start, orientation, local)
                free, force = spring(start[1], linear[1], actual, pos.Get())
                call = dict(frame=n, p=start, q=orientation, v=linear, com_local=local,
                            world=location, free_N=free, force_N=force)
                commands.write(json.dumps(call, allow_nan=False)+'\n')
                body.apply_forces_and_torques_at_pos(forces=[[0., force, 0.]], positions=[location],
                                                     indices=[0], local_frame=False)
                sm.step()
            when = sm.get_simulation_time()-origin
            steps = sm.get_num_physics_steps()-first
            p, q = map(vec, body.get_world_poses())
            v, omega = map(vec, body.get_velocities())
            check(steps == n and abs(when - n*DT) <= 1e-6 and pre == post == ([compare.f32(DT)] if n else []),
                  'Clock drift')
            if 240 <= n <= 2400 or n >= 2760:
                expected = [3.15, -.75 if n <= 2400 else -1.02, .92]
                check(math.dist(p, expected) <= .002 and math.hypot(*v) <= .005, 'Unconfirmed seat')
            transfer = None
            if n in packets:
                tick, delta, rho = packets[n]
                content = [x+y for x,y in zip(content, delta, strict=True)]
                check(0 <= content[0] <= cfg['capacity_kg'], 'Capacity')
                m, com, inertia = base.body_properties(cfg['outer_m'], cfg['wall_m'], cfg['tare_kg'], content[0], rho)
                body.set_masses([[m]], indices=[0])
                body.set_coms([com], indices=[0])
                body.set_inertias([inertia], indices=[0])
                shift = max(abs(x-y) for x,y in zip(vec(body.get_world_poses()[0]), p, strict=True))
                check(shift <= 1e-6, 'Mass mirror shifted pose')
                transfer = dict(tick=tick, delta=delta, mirror_shift_m=shift)
            actual = mass()
            row = dict(frame=n, time_s=when, steps=steps, target_m=target, p=p, q=q, v=v, omega=omega,
                       mass_kg=actual, transfer=transfer, contents=content, rate_target_m_s=0.,
                       drive_readback=[pos.Get(), vel.Get()], pre_s=pre, post_s=post)
            frames.write(json.dumps(row, separators=(',', ':'), allow_nan=False)+'\n')
            check(abs(actual - cfg['tare_kg'] - content[0]) <= 2e-6 and math.hypot(*v) <= .35, 'Physical limits')
    timeline.pause()
    return dict(frames=cfg['end_frame']+1, solver_attribute='TGS', physics_engine='physx', contents=content,
                frames_sha256=digest(dest/'frames.jsonl'), forces_sha256=digest(dest/'forces.jsonl'),
                scene_sha256=digest(dest/'scene.usda'))


def check_forces(raw, rows, cfg, packets):
    """Recompute acceleration by solving for end velocity, independently of spring()."""
    residuals = {'outbound': [], 'loaded_return': []}
    peaks = []
    clipped = 0
    rho = 1000.
    for n, (cmd, prev, cur) in enumerate(zip(raw, rows[:-1], rows[1:], strict=True), 1):
        check(set(cmd) == {'frame','p','q','v','com_local','world','free_N','force_N'} and type(cmd['frame']) is int
              and cmd['frame'] == n and reader.finite(cmd['free_N']) and reader.finite(cmd['force_N'])
              and reader.vector(cmd['world']) and reader.vector(cmd['com_local']), 'Malformed force trace')
        check(reader.vector(cmd['p']) and reader.vector(cmd['v']) and cmd['q'] == prev['q']
              and math.dist(cmd['p'], prev['p']) <= (1e-6 if n-1 in packets else 0.)
              and cmd['v'] == prev['v'], 'Unexpected actuator-edge state change')
        if n-1 in packets:
            rho = packets[n-1][2]
        _, expected, _ = base.body_properties(cfg['outer_m'], cfg['wall_m'], cfg['tare_kg'],
                                               prev['contents'][0], rho)
        check(math.dist(cmd['com_local'], expected) <= 1e-6, 'Measured COM disagrees with the load')
        expected_world = [compare.f32(p+sum(a*b for a,b in zip(axis, cmd['com_local'])))
                          for p,axis in zip(cmd['p'], reader.rotation(cmd['q']))]
        check(expected_world == cmd['world'], 'Force not at observed COM')
        m = prev['mass_kg']
        start = prev['v'][1]
        goal = cur['drive_readback'][0] + MIN_Y - cmd['p'][1]
        end = (m*start + DT*K*goal) / (m + DT*D + DT*DT*K)
        free = m*(end-start) / DT
        check(abs(cmd['free_N'] - free) < 1e-10 and abs(cmd['force_N']) <= CAP
              and cmd['force_N'] == compare.f32(max(-CAP, min(CAP, cmd['free_N']))),
              'Unexpected force request')
        clipped += int(abs(free) > CAP)
        peaks.append(abs(cmd['force_N']))
        # Exclude intervals at either hard stop, where the rail can supply an impulse.
        if all(INTERIOR < r['p'][1]-MIN_Y < .27-INTERIOR for r in (prev, cur)):
            leg = 'outbound' if n <= 240 else 'loaded_return'
            residuals[leg].append(abs(m*(cur['v'][1]-start)/DT - cmd['force_N']))
    check(all(residuals.values()), 'Insufficient freely moving intervals')
    return dict(max_request_N=max(peaks), clipped=clipped,
                interior_scans={k: len(v) for k,v in residuals.items()},
                max_residual_N={k: max(v) for k,v in residuals.items()},
                impulse_passed=all(max(v) <= MAX_RESIDUAL_N for v in residuals.values()))


def scene(arm):
    expected = (PREVIOUS/'scene.usda').read_text(encoding='utf8')
    if arm == 'point':
        for key, value in [('stiffness', 5000), ('damping', 100)]:
            field = 'float drive:linear:physics:'+key+' = '
            check(expected.count(field+str(value)+'\n') == 1, 'Original drive spec')
            expected = expected.replace(field+str(value)+'\n', field+'0\n')
    return expected


def audit_arm(dest, arm, cfg, packets, fixed):
    check((dest/'scene.usda').read_text(encoding='utf8') == scene(arm), 'Unapproved stage difference')
    rows = list(reader.lines(dest/'frames.jsonl'))
    cleaned, clock = witness.clocks(rows, reader.read(dest/'clock.json'))
    check(clock['clock_consistent'], 'Physics callbacks or step rate')
    original = list(reader.lines(ORIGINAL/'frames.jsonl'))
    projected, commands = compare.commands(cleaned, original, False)
    metrics = reader.trajectory(projected, packets, fixed)
    timing = compare.consistency(projected)
    result = dict(clocks=clock, commands=commands, metrics=metrics, velocity=timing)
    if arm == 'point':
        result['forces'] = check_forces(reader.lines(dest/'forces.jsonl'), rows, cfg, packets)
    else:
        check(not (dest/'forces.jsonl').exists(), 'Unexpected point forces in baseline')
        expected = list(reader.lines(PREVIOUS/'frames.jsonl'))
        result['baseline_matches'] = compare.encode(rows) == compare.encode(expected)
    return result


def audit(folder, protocol):
    cfg = protocol['config']
    fixed = station(cfg)
    _, _, packets = base.sources()
    independent, load = reader.source(cfg)
    check({k:v[:2] for k,v in packets.items()} == independent, 'Wet evidence disagreement')
    reports = {}
    for arm in ARMS:
        dest = folder/arm
        receipt = reader.read(dest/'result.json')
        check(receipt['arm'] == arm and receipt['status'] == 'complete'
              and receipt['registration'] == digest(folder/'protocol.json')
              and receipt['frames'] == 2881 and receipt['physics_engine'] == 'physx'
              and receipt['solver_attribute'] == 'TGS' and receipt['rigid_api'] == API
              and receipt['whole_testbed_qualified'] is False, 'Wrong arm or incomplete acquisition')
        for f in ('clock','frames','scene') + (('forces',) if arm == 'point' else ()):
            ext = {'clock':'.json', 'scene':'.usda'}.get(f, '.jsonl')
            check(digest(dest/(f+ext)) == receipt[f+'_sha256'], 'Changed acquisition '+f)
        reports[arm] = audit_arm(dest, arm, cfg, packets, fixed)
        reports[arm]['receipt'] = digest(dest/'result.json')
    a, b = reports.values()
    check(a['commands'] == b['commands'], 'Unequal command or load trace')
    baseline_reproduced = a['baseline_matches'] and not a['velocity']['velocity_passed']
    compatible = baseline_reproduced and b['velocity']['velocity_passed'] and b['forces']['impulse_passed']
    return dict(verified=True, registration=digest(folder/'protocol.json'), source=load, arms=reports,
                baseline_reproduced=baseline_reproduced, component_candidate=compatible,
                whole_testbed_qualified=False, live_wet=False, customer_release=False, formal_rank=None)


def acquire(folder, arm, protocol, packets):
    """Called only by the operator under the shared runtime lock."""
    check(os.environ.get('S1_RAIL_LOCK_HELD') == '1', 'Use the locked launch command in the design note')
    dest = folder/arm
    dest.mkdir()
    app = None
    result = dict(arm=arm, status='failed', registration=digest(folder/'protocol.json'),
                  whole_testbed_qualified=False, customer_release=False, live_wet=False, formal_rank=None)
    ok = False
    try:
        os.environ.update(OMNI_KIT_ACCEPT_EULA='YES', KMP_DUPLICATE_LIB_OK='TRUE')
        from isaacsim import SimulationApp
        app = SimulationApp({'headless': True, 'renderer': 'RayTracedLighting', 'width': 640,
                             'height': 480, 'enable_crashreporter': False, 'fast_shutdown': True})
        import inspect
        from isaacsim.core.experimental.prims import RigidPrim
        result['rigid_api'] = digest(Path(inspect.getfile(RigidPrim)))
        check(result['rigid_api'] == API, 'Changed RigidPrim implementation')
        if arm == 'joint':
            result.update(legacy.run(dest, protocol['config'], packets, PREVIOUS.name, app))
        else:
            result.update(force_run(dest, protocol['config'], packets, app))
        result['clock_sha256'] = digest(dest/'clock.json')
        result['status'] = 'complete'
        ok = True
    except BaseException as exc:
        result['error'] = repr(exc)
        traceback.print_exc()
    finally:
        write(dest/'result.json', result)
        print(json.dumps(result, allow_nan=False), flush=True)
        if app is not None:
            app.close(exit_code=0 if ok else 1)
    if not ok:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('register','acquire','review'))
    parser.add_argument('folder', type=Path)
    parser.add_argument('arm', choices=ARMS, nargs='?')
    args = parser.parse_args()
    check(bool(args.arm) == (args.operation == 'acquire'), 'Provide one arm only for acquisition')
    root = args.folder.resolve()
    check(root.is_relative_to(ROOT/'outputs') and root.parent != ROOT, 'Use a dedicated folder under outputs')
    protocol, packets = registration()
    if args.operation == 'register':
        root.mkdir()
        write(root/'protocol.json', protocol)
        print('Two TGS arms registered', digest(root/'protocol.json'))
        return
    check(reader.read(root/'protocol.json') == protocol, 'Protocol changed after registration')
    if args.operation == 'acquire':
        acquire(root, args.arm, protocol, packets)
    else:
        with (root/'review.json').open('x', encoding='utf8', newline='\n') as stream:
            try:
                result = audit(root, protocol)
            except Exception as exc:
                json.dump(dict(verified=False, error=repr(exc), whole_testbed_qualified=False), stream)
                raise
            json.dump(result, stream, allow_nan=False, indent=2)
            stream.write('\n')
        print(json.dumps({k:result[k] for k in ('verified','baseline_reproduced','component_candidate')}))


if __name__ == '__main__':
    main()
