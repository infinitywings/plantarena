"""Isolated PhysX commissioning of a force-driven startup cup and measured loading.

Only the rigid carriage runs live. The wet trace is pinned, previously acquired
evidence. An invalid or unaligned recipient stops the trial without rerouting.
"""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.materialflow.filling import body_properties

CONFIG = ROOT/'configs/design/s1_prime_carriage_v1.json'
CONFIG_SHA = '3624dc8aad0f1d19374241aedfb755fc11d3de0391b79cf03df14cf0379599e6'
MOUNT = {
    'Post_B':[[3.15,-1.18,.76],[.052,.052,1.52]],
    'Foot_B':[[3.15,-1.18,.053],[.16,.14,.106]],
    'Post_A':[[3.15,-.08,.76],[.052,.052,1.52]],
    'Foot_A':[[3.15,-.08,.053],[.16,.14,.106]],
    'Beam':[[3.15,-.63,1.535],[.064,1.16,.064]],
    'Bracket':[[3.1985,-1.132,.92],[.097,.044,.032]],
    'Guide':[[3.235,-.885,.92],[.024,.45,.02]],
    'Plate_local':[[.0595,0.,0.],[.027,.060,.032]],
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, obj):
    with path.open('x',encoding='utf8',newline='\n') as stream:
        json.dump(obj,stream,indent=2,allow_nan=False)
        stream.write('\n')


def sources():
    require(digest(CONFIG)==CONFIG_SHA,'Wrong carriage protocol')
    cfg = read(CONFIG)
    root = ROOT/cfg['source']
    geometry = ROOT/cfg['geometry']
    require(digest(geometry)==cfg['geometry_sha256'] and digest(root/'audit02.json')==cfg['audit_sha256'],
            'Unverified acquisition or mechanism reference')
    audit = read(root/'audit02.json')
    require(audit['verified'] and not audit['whole_testbed_qualified'],'Unexpected source scope')
    path = root/'prime/ledger.jsonl'
    native = root/'prime/native_line/line_res.csv'
    require(digest(path)==cfg['ledger_sha256']==audit['prime']['files']['ledger.jsonl']
            and digest(native)==audit['prime']['files']['native_line/line_res.csv'],'Changed wet source')
    with native.open() as f:
        density = {i:float(row['line[2].productDensity']) for i,row in enumerate(csv.DictReader(f))
                   if cfg['first_cup_tick']<=i<=cfg['clearance_tick']}
    require(min(density.values())>=cfg['minimum_density_kg_m3'],'Density assumption')
    rows = [json.loads(s) for s in path.read_bytes().splitlines()]
    packets = {}
    for row in rows:
        if row['recipients'][1]!='cup':
            continue
        t = row['tick']
        frame = (t-cfg['join_tick']+1)*12
        require(row['present'] and not row['high'] and row['phase'] in ('prime','settle')
                and frame not in packets,'Invalid wet transfer')
        packets[frame] = (t,row['delta'][1],density[t+1])
    require([p[0] for p in packets.values()]==list(range(cfg['first_cup_tick'],cfg['clearance_tick'])),
            'Missing cup interval')
    return cfg,read(geometry),packets


def displacement(cfg,frame):
    def smooth(x):
        s = max(0.,min(x,1.))
        return s*s*s*(10.+s*(-15.+s*6.))
    enter = smooth(frame/cfg['arrival_frame'])
    leave = smooth((frame-cfg['return_start_frame'])/(cfg['return_end_frame']-cfg['return_start_frame']))
    return cfg['stroke_m']*(enter-leave)


def run(dest,cfg,geometry,packets,app):
    import numpy as np
    import omni.timeline
    import isaacsim.core.experimental.utils.stage as stages
    from isaacsim.core.experimental.prims import RigidPrim
    from isaacsim.core.simulation_manager import SimulationManager as sm
    from pxr import Gf,UsdGeom,UsdPhysics,PhysxSchema
    import carb.settings

    timeline = omni.timeline.get_timeline_interface()
    stage = stages.create_new_stage()
    stages.set_stage_units(meters_per_unit=1)
    UsdGeom.SetStageUpAxis(stage,UsdGeom.Tokens.z)
    def box(path,pos,size):
        part = UsdGeom.Cube.Define(stage,path)
        part.CreateSizeAttr(1)
        part.AddTranslateOp().Set(Gf.Vec3d(*pos))
        part.AddScaleOp().Set(Gf.Vec3d(*size))
        UsdPhysics.CollisionAPI.Apply(part.GetPrim())
        col = PhysxSchema.PhysxCollisionAPI.Apply(part.GetPrim())
        col.CreateContactOffsetAttr(.001)
        col.CreateRestOffsetAttr(0.)
    box('/World/Nozzle_B',geometry['Nozzle_B']['reference_m'],[.008,.008,.04])
    for name,dimensions in MOUNT.items():
        if name!='Plate_local':
            box('/World/'+name,*dimensions)
    for sign in ('Minus','Plus'):
        name = 'Jaw'+sign+'_B'
        roller = UsdGeom.Cylinder.Define(stage,'/World/'+name)
        roller.CreateAxisAttr('X')
        roller.CreateHeightAttr(.08)
        roller.CreateRadiusAttr(.01)
        roller.AddTranslateOp().Set(Gf.Vec3d(*geometry[name]['reference_m']))
        UsdPhysics.CollisionAPI.Apply(roller.GetPrim())
    path = '/World/Catch_B'
    cup = UsdGeom.Xform.Define(stage,path)
    cup.AddTranslateOp().Set(Gf.Vec3d(*cfg['base_m']))
    UsdPhysics.RigidBodyAPI.Apply(cup.GetPrim())
    PhysxSchema.PhysxRigidBodyAPI.Apply(cup.GetPrim()).CreateSleepThresholdAttr(0.)
    x,y,z = cfg['outer_m']
    w = cfg['wall_m']
    # The bolted guide interface is carried by the prismatic joint. This
    # ideal joint has no rail friction or separate plate inertia.
    box(path+'/Plate',*MOUNT['Plate_local'])
    filter_api = UsdPhysics.FilteredPairsAPI.Apply(cup.GetPrim())
    filter_api.CreateFilteredPairsRel().AddTarget('/World/Guide')
    box(path+'/Floor',[0,0,(w-z)/2],[x,y,w])
    for sign,suffix in ((-1,'Minus'),(1,'Plus')):
        box(path+'/X'+suffix,[sign*(x-w)/2,0,w/2],[w,y,z-w])
        box(path+'/Y'+suffix,[0,sign*(y-w)/2,w/2],[x-2*w,w,z-w])
    m,com,inertia = body_properties(cfg['outer_m'],w,cfg['tare_kg'],0)
    mass = UsdPhysics.MassAPI.Apply(cup.GetPrim())
    mass.CreateMassAttr(m)
    mass.CreateCenterOfMassAttr(Gf.Vec3f(*com))
    mass.CreateDiagonalInertiaAttr(Gf.Vec3f(inertia[0],inertia[4],inertia[8]))
    joint = UsdPhysics.PrismaticJoint.Define(stage,'/World/Rail_B')
    joint.CreateBody1Rel().SetTargets([path])
    joint.CreateAxisAttr('Y')
    joint.CreateLocalPos0Attr(Gf.Vec3f(*cfg['base_m']))
    joint.CreateLocalPos1Attr(Gf.Vec3f(0,0,0))
    joint.CreateLowerLimitAttr(0.)
    joint.CreateUpperLimitAttr(cfg['stroke_m'])
    drive = UsdPhysics.DriveAPI.Apply(joint.GetPrim(),'linear')
    drive.CreateTypeAttr('force')
    drive.CreateStiffnessAttr(cfg['stiffness_N_m'])
    drive.CreateDampingAttr(cfg['damping_N_s_m'])
    drive.CreateMaxForceAttr(cfg['force_limit_N'])
    command = drive.CreateTargetPositionAttr(0.)
    body = RigidPrim([path])
    dt = 1/cfg['physics_hz']
    sm.setup_simulation(dt=dt,device='cpu')
    for obj in stage.Traverse():
        if obj.IsA(UsdPhysics.Scene):
            PhysxSchema.PhysxSceneAPI.Apply(obj).CreateTimeStepsPerSecondAttr(cfg['physics_hz'])
    require(sm.get_active_physics_engine()=='physx','PhysX required')
    stage.GetRootLayer().Export(str(dest/'scene.usda'))
    timeline.play()
    for _ in range(8):
        app.update()
    carb.settings.get_settings().set_bool('/app/player/playSimulations',False)
    origin,first = sm.get_simulation_time(),sm.get_num_physics_steps()
    vec = lambda a:a.numpy()[0].astype(float).tolist()
    content = [0.,0.,0.]
    peak_speed,peak_drift,max_shift = 0.,0.,0.
    with (dest/'frames.jsonl').open('x',encoding='utf8',buffering=1) as f:
        for frame in range(cfg['end_frame']+1):
            target = displacement(cfg,frame)
            if frame:
                command.Set(target)
                sm.step()
            when = sm.get_simulation_time()-origin
            steps = sm.get_num_physics_steps()-first
            require(steps==frame and abs(when-frame*dt)<=cfg['clock_tolerance_s'],'Clock divergence')
            p,q = map(vec,body.get_world_poses())
            v,omega = map(vec,body.get_velocities())
            phase = 240<=frame<=cfg['return_start_frame']
            parked = frame>=cfg['parked_deadline_frame']
            speed = math.dist(v,[0.,0.,0.])
            peak_speed = max(peak_speed,speed)
            ideal = list(cfg['base_m'])
            if phase:
                ideal[1] += cfg['stroke_m']
            drift = math.dist(p,ideal)
            if phase or parked:
                peak_drift = max(peak_drift,drift)
            transfer = None
            if frame in packets:
                require(phase and drift<=cfg['position_tolerance_m'] and speed<=cfg['stationary_m_s'],
                        'Liquid recipient not stopped under outlet')
                tick,delta,rho = packets[frame]
                content = [a+b for a,b in zip(content,delta,strict=True)]
                require(0<=content[0]<=cfg['capacity_kg'],'Cup capacity')
                m,com,inertia = body_properties(cfg['outer_m'],w,cfg['tare_kg'],content[0],rho)
                before = np.array(p)
                body.set_masses([[m]],indices=[0])
                body.set_coms([com],indices=[0])
                body.set_inertias([inertia],indices=[0])
                after = vec(body.get_world_poses()[0])
                shift = float(np.max(np.abs(np.array(after)-before)))
                max_shift = max(max_shift,shift)
                transfer = dict(tick=tick,delta=delta,mirror_shift_m=shift)
            actual = float(body.get_masses().numpy().reshape(-1)[0])
            entry = dict(frame=frame,time_s=when,steps=steps,target_m=target,p=p,q=q,v=v,omega=omega,
                         mass_kg=actual,transfer=transfer,contents=content)
            f.write(json.dumps(entry,separators=(',',':'),allow_nan=False)+'\n')
            require(abs(actual-(content[0]+cfg['tare_kg']))<=cfg['mass_tolerance_kg']
                    and max_shift<=cfg['mirror_tolerance_m'],'Mass properties')
            require(speed<=cfg['speed_limit_m_s'] and (not (phase or parked) or
                    (drift<=cfg['position_tolerance_m'] and speed<=cfg['stationary_m_s'])),'Motion allowance')
    timeline.pause()
    return dict(physics_engine='physx',frames=cfg['end_frame']+1,contents=content,
                max_speed_m_s=peak_speed,max_stopped_error_m=peak_drift,peak_shift_m=max_shift,
                frames_sha256=digest(dest/'frames.jsonl'),scene_sha256=digest(dest/'scene.usda'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    dest = parser.parse_args().output.resolve()
    require(dest.is_relative_to(ROOT/'outputs') and not dest.exists(),'Fresh local folder required')
    cfg,geometry,packets = sources()
    dest.mkdir()
    files = [Path(__file__),ROOT/'setup/launch_s1_prime_carriage.ps1',CONFIG,ROOT/'sim/materialflow/filling.py']
    write(dest/'protocol.json',dict(config=cfg,mount=MOUNT,sources={p.resolve().relative_to(ROOT).as_posix():digest(p) for p in files}))
    os.environ.update(OMNI_KIT_ACCEPT_EULA='YES',KMP_DUPLICATE_LIB_OK='TRUE')
    from isaacsim import SimulationApp
    app = SimulationApp({'headless':True,'renderer':'RayTracedLighting','width':640,'height':480,
                         'enable_crashreporter':False,'fast_shutdown':True})
    result = dict(status='failed',whole_testbed_qualified=False,customer_release=False,
                  live_wet=False,closed_loop=False)
    try:
        result.update(run(dest,cfg,geometry,packets,app))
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
