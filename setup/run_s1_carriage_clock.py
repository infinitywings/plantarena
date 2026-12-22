"""Compare whole-layer import with world-only composition and fresh physics scene registration."""
import argparse
import json
import math
import os
from pathlib import Path
import sys
import traceback

import run_s1_prime_carriage as base

ROOT = base.ROOT
require,sha,read,write = base.require,base.digest,base.read,base.write
APPROVED_SCENE = 'bacc5a4aacaa271e19233a50e1ec46967ac56cc3083e9704552130b1cb65e3a3'
ORIGINAL = ROOT/'outputs/plantarena_diag_20261221/carriage01'
OPTIONS = ['import_PGS_position','fresh_PGS_position','fresh_TGS_position','fresh_TGS_feedforward']
LIMITS = dict(max_integral_error_m=.002,max_trapezoid_error_m=.002,max_speed_gap_m_s=.005)


def reference_rate(cfg,f):
    """Analytic target derivative at the right-hand clock point."""
    duration = cfg['arrival_frame']
    u = f/duration
    sign = 1
    if f>cfg['return_start_frame']:
        duration = cfg['return_end_frame']-cfg['return_start_frame']
        u = (f-cfg['return_start_frame'])/duration
        sign = -1
    return 0. if not 0.<u<1. else sign*cfg['physics_hz']*cfg['stroke_m']*30*u*u*(1-u)**2/duration


def run(dest,cfg,packets,variant,app):
    import numpy as np
    import carb.settings
    import omni.timeline
    from isaacsim.core.experimental.prims import RigidPrim
    from isaacsim.core.simulation_manager import SimulationManager as sm
    import isaacsim.core.experimental.utils.stage as stages
    from pxr import UsdPhysics,PhysxSchema,Sdf
    from isaacsim.core.simulation_manager import SimulationEvent

    load,solver,mode = variant.split('_')
    timeline = omni.timeline.get_timeline_interface()
    stage = stages.create_new_stage()
    if load=='import':
        require(stage.GetRootLayer().ImportFromString((ORIGINAL/'scene.usda').read_text(encoding='utf8')),
                'Failed to load frozen carriage assets')
    else:
        stages.set_stage_units(meters_per_unit=1)
        layer = Sdf.Layer.FindOrOpen(str(ORIGINAL/'scene.usda'))
        require(Sdf.CopySpec(layer,'/World',stage.GetRootLayer(),'/World'),'Failed to copy frozen World')
        UsdPhysics.Scene.Define(stage,'/PhysicsScene')
    physics = stage.GetPrimAtPath('/PhysicsScene')
    require(physics.IsValid(),'Missing physics scene')
    scene = PhysxSchema.PhysxSceneAPI.Apply(physics)
    scene.CreateSolverTypeAttr(solver).Set(solver)
    drive = UsdPhysics.DriveAPI.Get(stage.GetPrimAtPath('/World/Rail_B'),'linear')
    position = drive.GetTargetPositionAttr()
    velocity = drive.CreateTargetVelocityAttr(0.)
    require(drive.GetMaxForceAttr().Get()==cfg['force_limit_N'] and position.Get()==0.,'Original actuator missing')
    body = RigidPrim(['/World/Catch_B'])
    dt = 1/cfg['physics_hz']
    sm.setup_simulation(dt=dt,device='cpu')
    require(sm.get_active_physics_engine()=='physx' and scene.GetSolverTypeAttr().Get()==solver,'Solver selection')
    scene.CreateTimeStepsPerSecondAttr(cfg['physics_hz']).Set(cfg['physics_hz'])
    stage.GetRootLayer().Export(str(dest/'scene.usda'))
    timeline.play()
    for _ in range(8):
        app.update()
    carb.settings.get_settings().set_bool('/app/player/playSimulations',False)
    require(scene.GetSolverTypeAttr().Get()==solver,'Solver drift')
    pre, post = [], []
    sm.register_callback(lambda step,ctx:pre.append(float(step)),SimulationEvent.PHYSICS_PRE_STEP)
    sm.register_callback(lambda step,ctx:post.append(float(step)),SimulationEvent.PHYSICS_POST_STEP)
    clocks = dict(reported_dt=sm.get_physics_dt(),scene_dts=[obj.get_dt() for obj in sm.get_physics_scenes()],
                  author_hz=scene.GetTimeStepsPerSecondAttr().Get())
    write(dest/'clock.json',clocks)
    origin,first = sm.get_simulation_time(),sm.get_num_physics_steps()
    vec = lambda a:a.numpy()[0].astype(float).tolist()
    content = [0.,0.,0.]
    maximum = dict(speed=0.,stopped_error=0.,mirror_shift=0.)
    with (dest/'frames.jsonl').open('x',encoding='utf8',buffering=1) as f:
        for frame in range(cfg['end_frame']+1):
            pre.clear()
            post.clear()
            target = base.displacement(cfg,frame)
            rate = reference_rate(cfg,frame) if mode=='feedforward' else 0.
            if frame:
                position.Set(target)
                velocity.Set(rate)
                sm.step()
            when = sm.get_simulation_time()-origin
            steps = sm.get_num_physics_steps()-first
            require(steps==frame and abs(when-frame*dt)<=cfg['clock_tolerance_s'],'Clock divergence')
            p,q = map(vec,body.get_world_poses())
            v,omega = map(vec,body.get_velocities())
            speed = math.dist(v,[0.,0.,0.])
            maximum['speed'] = max(maximum['speed'],speed)
            expected = list(cfg['base_m'])
            filling = 240<=frame<=cfg['return_start_frame']
            if filling:
                expected[1] += cfg['stroke_m']
            if filling or frame>=cfg['parked_deadline_frame']:
                error = math.dist(p,expected)
                maximum['stopped_error'] = max(maximum['stopped_error'],error)
                require(error<=cfg['position_tolerance_m'] and speed<=cfg['stationary_m_s'],'Not stopped')
            transfer = None
            if frame in packets:
                tick,delta,rho = packets[frame]
                content = [a+b for a,b in zip(content,delta,strict=True)]
                require(filling and 0<=content[0]<=cfg['capacity_kg'],'Unsupported cup interval')
                m,com,inertia = base.body_properties(cfg['outer_m'],cfg['wall_m'],cfg['tare_kg'],content[0],rho)
                body.set_masses([[m]],indices=[0])
                body.set_coms([com],indices=[0])
                body.set_inertias([inertia],indices=[0])
                shift = float(np.max(np.abs(np.array(vec(body.get_world_poses()[0]))-p)))
                maximum['mirror_shift'] = max(maximum['mirror_shift'],shift)
                transfer = dict(tick=tick,delta=delta,mirror_shift_m=shift)
            actual = float(body.get_masses().numpy().reshape(-1)[0])
            f.write(json.dumps(dict(frame=frame,time_s=when,steps=steps,target_m=target,p=p,q=q,v=v,omega=omega,
                                    mass_kg=actual,transfer=transfer,contents=content,
                                    rate_target_m_s=rate,drive_readback=[position.Get(),velocity.Get()],pre_s=pre,post_s=post),
                               separators=(',',':'),allow_nan=False)+'\n')
            require(abs(actual-cfg['tare_kg']-content[0])<=cfg['mass_tolerance_kg'] and
                    maximum['mirror_shift']<=cfg['mirror_tolerance_m'] and
                    speed<=cfg['speed_limit_m_s'],'Physical limit')
    timeline.pause()
    return dict(physics_engine='physx',solver_attribute=scene.GetSolverTypeAttr().Get(),frames=cfg['end_frame']+1,
                contents=content,maximum=maximum,frames_sha256=sha(dest/'frames.jsonl'),scene_sha256=sha(dest/'scene.usda'))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('output',type=Path)
    ap.add_argument('variant',choices=OPTIONS)
    args = ap.parse_args()
    dest = args.output.resolve()
    require(dest.is_relative_to(ROOT/'outputs') and not dest.exists(),'Fresh output only')
    require(sha(ORIGINAL/'scene.usda')==APPROVED_SCENE,'Prior model changed')
    cfg,_,packets = base.sources()
    prior = read(ORIGINAL/'protocol.json')
    require(all(sha(ROOT/k)==v for k,v in prior['sources'].items()),'Changed source')
    dest.mkdir()
    write(dest/'protocol.json',dict(variant=args.variant,options=OPTIONS,config=cfg,limits=LIMITS,
          driver=sha(Path(__file__)),launcher=sha(ROOT/'setup/launch_s1_carriage_clocks.ps1'),
          scene=APPROVED_SCENE,original=sha(ORIGINAL/'protocol.json')))
    os.environ.update(OMNI_KIT_ACCEPT_EULA='YES',KMP_DUPLICATE_LIB_OK='TRUE')
    from isaacsim import SimulationApp
    app = SimulationApp({'headless':True,'renderer':'RayTracedLighting','width':640,'height':480,
                         'enable_crashreporter':False,'fast_shutdown':True})
    result = dict(status='failed',variant=args.variant,whole_testbed_qualified=False,customer_release=False,
                  live_wet=False,closed_loop=False)
    try:
        result.update(run(dest,cfg,packets,args.variant,app))
        result['status']='complete'
    except Exception as exc:
        result['reason'] = repr(exc)
        traceback.print_exc()
    finally:
        write(dest/'result.json',result)
        print(json.dumps(result),flush=True)
        app.close(exit_code=0 if result['status']=='complete' else 1)


if __name__=='__main__':
    main()
