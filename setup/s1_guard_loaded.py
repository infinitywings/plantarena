"""Prepared S1 package pickup to supported Q502 release. Diagnostic, offline simulation only."""
import argparse
from contextlib import ExitStack
from dataclasses import asdict
import gzip
import itertools
import json
import math
import os
from pathlib import Path
import sys
import traceback
from types import SimpleNamespace

from s1_local_cases import ROOT, read, write, verify, digest
from s1_payload_fixture import ARCHIVE, UID, LID, fixture
from sim.materialflow.controller_clock import ClockBarrier
from sim.materialflow.handling_observer import HandlingObserver
from sim.materialflow.inspect_handling import InspectHandlingControl
from sim.materialflow.transfers import PhysicalCustody
from sim.materialflow import frame_fastpath as fp
import ros2_stack_wrapper

DT=1/120
BODY='/World/Bodies/'+UID
COVER='/World/Capper_A/Lids/'+LID
DECK='/World/Belts/PICK_A'
FILTERS=['ROBOT_JAW_MINUS','ROBOT_JAW_PLUS','ROBOT_CARRIER','FLOOR']


def freeze(out,cases,negative):
    payload=fixture(cases)
    original=read(ARCHIVE/'manifest.json')
    plan=original['robot_transfer_plan'].copy()
    plan['target_body_id']=UID
    verify(plan['robot_reset_joints']=='home_before_first_physics' and
           plan['robot_control']=='ros2_control' and plan['control_period_s']==6*DT,'changed handling configuration')
    selected=('capper_plan','package','grip_hold_lock','grip_load_instruments','unload_plan','outbound_plan')
    m={key:original[key] for key in selected}
    # The prepared pickup uses no production driver, wet owner, bridge or plant PLC.
    # They remain pinned by the original run manifest and are not imported here.
    unused={'sim/materialflow/'+k+'.py' for k in
            ('native_robot_cycle','native_line_bridge','native_line_worker','dry_plc_loop')}
    sources={name:h for name,h in original['source_sha256'].items() if name not in unused
             and name.startswith(('sim/materialflow/','sim/robotcell/','configs/design/','configs/robot/','setup/audit_capping'))}
    for f in ('setup/s1_guard_loaded.py','setup/s1_payload_fixture.py','sim/materialflow/controller_clock.py'):
        sources[f]=digest(ROOT/f)
    for name,h in sources.items():
        verify(digest(ROOT/name)==h,'upstream implementation changed: '+name)
        path=out/'source'/name
        path.parent.mkdir(exist_ok=True,parents=True)
        path.write_bytes((ROOT/name).read_bytes())
    m.update(case='no_close' if negative else 'normal',source_sha256=sources,body_id=UID,lid_id=LID,body_path=BODY,
             lid_path=COVER,robot_transfer_plan=plan,physics_dt_s=DT,actual_ROS2_control=True,whole_testbed_qualified=False,
             payload_constraints_to_tool=0,post_start_payload_pose_velocity_assignments=0,prepared=payload,
             scope='Measured S1 load at rest on the pickup deck, local controller, no upstream or inspection claim.',
             controller='InspectHandlingControl with in-process ROS2 JTC, no PLC',zone=next(z for z in original['zones'] if z['id']=='PICK_A'))
    write(out/'manifest.json',m)
    return m,original['plan']


def run(out,cases,no_close,timing_test):
    m,plant=freeze(out,cases,no_close)
    payload=m['prepared']
    plan=m['robot_transfer_plan']
    pkg=m['package']
    cap=m['capper_plan']
    design=read(out/'source/configs/design/material_chain_v2.json')
    os.environ.update(OMNI_KIT_ACCEPT_EULA='YES',KMP_DUPLICATE_LIB_OK='TRUE',
                      ROS_DISTRO='jazzy',RMW_IMPLEMENTATION='rmw_zenoh_cpp')
    exts=Path(sys.prefix)/'Lib/site-packages/isaacsim/exts'
    prefixes=[exts/'isaacsim.ros2.control/jazzy',exts/'isaacsim.ros2.core/jazzy']
    for var,sub in [('PATH','lib'),('AMENT_PREFIX_PATH','')]:
        os.environ[var]=os.pathsep.join([str(p/sub) for p in prefixes]+[os.environ.get(var,'')])
    from isaacsim import SimulationApp
    app=SimulationApp({'headless':True,'renderer':'RayTracedLighting','width':1280,'height':720,
                       'enable_crashreporter':False,'fast_shutdown':True})
    import carb.settings
    import numpy as np
    import omni.timeline
    import isaacsim.core.experimental.utils.stage as stage_utils
    from isaacsim.core.experimental.prims import RigidPrim
    from isaacsim.core.simulation_manager import SimulationManager as sm
    from pxr import Gf,UsdGeom,UsdPhysics,UsdShade,PhysxSchema,UsdLux
    from sim.materialflow.native_robot_loading import NativeRobotLoading
    from sim.materialflow.native_cycle_robot import CycleRobot
    from sim.materialflow.native_capping import CapperScene, rotation, seat_geometry
    NativeRobotLoading.prepare_runtime(app,ros2_control=True)
    stage=stage_utils.create_new_stage()
    stage_utils.set_stage_units(meters_per_unit=1.)
    UsdGeom.SetStageUpAxis(stage,UsdGeom.Tokens.z)
    UsdLux.DomeLight.Define(stage,'/World/Light').CreateIntensityAttr(700)
    mat=UsdShade.Material.Define(stage,'/World/ContactMaterial')
    material=UsdPhysics.MaterialAPI.Apply(mat.GetPrim())
    material.CreateStaticFrictionAttr(.6)
    material.CreateDynamicFrictionAttr(.5)
    material.CreateRestitutionAttr(0)
    geometry=SimpleNamespace(root='/World/Capper_A',stage=stage,body_paths={UID:BODY},lid_paths={LID:COVER},
                             weak=False,plan=cap,mat=mat)
    geometry.collision=lambda p:CapperScene.collision(geometry,p)

    def box(path,center,size,color=(.55,.35,.18)):
        return CapperScene.box(geometry,path,center,size,color)

    def rigid(path,pose,mass):
        obj=UsdGeom.Xform.Define(stage,path)
        obj.AddTranslateOp().Set(Gf.Vec3d(*pose['p']))
        q=pose['q']
        obj.AddOrientOp(UsdGeom.XformOp.PrecisionDouble).Set(Gf.Quatd(q[0],Gf.Vec3d(*q[1:])))
        prim=obj.GetPrim()
        UsdPhysics.RigidBodyAPI.Apply(prim)
        ma=UsdPhysics.MassAPI.Apply(prim)
        ma.CreateMassAttr(mass)
        PhysxSchema.PhysxContactReportAPI.Apply(prim).CreateThresholdAttr(0.)
        PhysxSchema.PhysxRigidBodyAPI.Apply(prim).CreateSleepThresholdAttr(0.)
        return ma

    offset=np.array(design['frame']['world_translation_m'])
    z=m['zone']
    box('/World/Floor',plant['factory_floor_center_m'],plant['factory_floor_size_m'])
    center=np.array([(z['inlet_x']+z['outlet_x'])/2,z['y'],z['deck_z']-.025])+offset
    deck=box(DECK,center,[z['inlet_x']-z['outlet_x'],plan['pickup_deck_width_m'],.05])
    UsdPhysics.RigidBodyAPI.Apply(deck).CreateKinematicEnabledAttr(True)
    surface=PhysxSchema.PhysxSurfaceVelocityAPI.Apply(deck)
    surface.CreateSurfaceVelocityLocalSpaceAttr(False)
    surface.CreateSurfaceVelocityAttr(Gf.Vec3f(0,0,0))
    pickup=next(v for v in design['lanes'] if v['id']=='A')['pickup']
    for name,plane in [('Index',pickup['index_stopper_x_m']),('Retainer',pickup['independent_retainer_x_m'])]:
        box('/World/'+name+'_A',np.array([plane-.005,z['y'],z['deck_z']+.02])+offset,[.01,.20,.04])
    mass_api=rigid(BODY,payload['body'],payload['body_kg'])
    mass_api.CreateCenterOfMassAttr(Gf.Vec3f(*payload['com_m']))
    mass_api.CreateDiagonalInertiaAttr(Gf.Vec3f(*[payload['inertia'][i] for i in (0,4,8)]))
    x,y,h=pkg['body_size_m']
    t=pkg['body_wall_m']
    box(BODY+'/Floor',[0,0,-h/2+t/2],[x,y,t])
    for sign,name in [(-1,'Minus'),(1,'Plus')]:
        box(BODY+'/SideX'+name,[sign*(x/2-t/2),0,t/2],[t,y,h-t])
        box(BODY+'/SideY'+name,[0,sign*(y/2-t/2),t/2],[x-2*t,t,h-t])
    rigid(COVER,payload['lid'],payload['lid_kg'])
    PhysxSchema.PhysxRigidBodyAPI.Apply(stage.GetPrimAtPath(COVER)).CreateEnableCCDAttr(True)
    x,y,h=pkg['lid_size_m']
    t,mem=pkg['lid_skirt_width_m'],pkg['lid_membrane_m']
    box(COVER+'/Membrane',[0,0,h/2-mem/2],[x,y,mem])
    for sign,name in [(-1,'Minus'),(1,'Plus')]:
        box(COVER+'/SkirtX'+name,[sign*(x/2-t/2),0,-mem/2],[t,y,h-mem])
        box(COVER+'/SkirtY'+name,[0,sign*(y/2-t/2),-mem/2],[x-2*t,t,h-mem])
    joint=CapperScene.create_fastener(geometry,UID,LID,payload['body'],payload['lid'])
    robot=CycleRobot(stage,app,ROOT,plan,pkg,{UID:BODY},out,unload_plan=m['unload_plan'],outbound_plan=m['outbound_plan'])
    robot.ros2_velocity_feedforward=True
    robot.record_contact_points=True
    robot.tool.set_hold_lock(m['grip_hold_lock']['plan'])
    lid=RigidPrim([COVER],contact_filter_paths=robot.tool.jaw_paths+[robot.tool.tool_path,'/World/Floor'],max_contact_count=8192)
    body=RigidPrim([BODY],contact_filter_paths=[DECK]+robot.contact_paths,max_contact_count=16384)
    sm.setup_simulation(dt=DT,device='cpu')
    for prim in stage.Traverse():
        if prim.IsA(UsdPhysics.Scene):
            api=PhysxSchema.PhysxSceneAPI.Apply(prim)
            api.CreateEnableCCDAttr(True)
            api.CreateTimeStepsPerSecondAttr(120)
    verify(sm.get_active_physics_engine()=='physx','PhysX required')
    timeline=omni.timeline.get_timeline_interface()
    timeline.play()
    for _ in range(8):
        app.update()
    carb.settings.get_settings().set_bool('/app/player/playSimulations',False)
    robot.start_ros2_control(app,timeline,DT)
    verify(digest(out/'ros2_controllers.yaml')==read(cases/'recipe.json')['yaml'],'unexpected controller parameters')
    for _ in range(3):
        sm.step()
        app.update()
    robot.initialize(DT)
    write(out/'loaded_modules.json',dict(modules=ros2_stack_wrapper.loaded_modules()))
    target=lambda:robot.robot.get_dof_position_targets().numpy()[0,robot.idx].astype(float).tolist()
    current=lambda:(sm.get_num_physics_steps(),sm.get_simulation_time())
    origin,started=current()
    write(out/'origin.json',dict(origin_step=origin,origin_s=started,joints=robot.spec['joints'],initial_target=target()))
    barrier=ClockBarrier(out,origin,robot.spec['joints'],target())
    corners=np.array(list(itertools.product(*[(-k/2,k/2) for k in pkg['body_size_m']])))
    snapshot=fp.SnapshotRows([UID],[BODY],corners,offset,['PICK_A'],[],robot.contact_names,rotation)
    custody=PhysicalCustody({'PICK_A'},{'native.robot_contact'})
    custody.admit(UID,BODY,'PICK_A',now=0)
    observer=HandlingObserver(custody,{**plan,'_gripper_geometry':robot.grip_plan},pkg)
    control=InspectHandlingControl(plan)
    image={}
    command=None
    claims={'A':{},'B':{}}
    stable=None
    peak=0.
    scan=round(plan['control_period_s']/DT)
    def forces(view):
        norm=view.get_contact_force_matrix(dt=DT).numpy()
        f,_,counts,starts=view.get_friction_data(dt=DT)
        return norm,fp.friction_sums(norm,f.numpy(),counts.numpy(),starts.numpy(),1,norm.shape[1])
    with ExitStack() as stack:
        stack.callback(barrier.close)
        stack.callback(robot.close_ros2_control)
        def writer(name):
            log=stack.enter_context(gzip.open(out/(name+'.jsonl.gz'),'xt',encoding='utf8',compresslevel=1))
            return lambda row:log.write(json.dumps(row,allow_nan=False)+'\n')
        save=writer('samples')
        save_lid=writer('lid')
        save_handling=writer('handling_physics_witnesses')
        for frame in range(1,90*120+1):
            robot.before_physics(frame)
            before=target()
            sm.step()
            post=target()
            index=frame-robot.ros2_start
            skipped=bool(timing_test and robot.ros2_sent=='PICK_CLEAR:'+UID and index==120)
            if not skipped:
                app.update()
            step,now=current()
            pos,quat=body.get_world_poses()
            vel,ang=body.get_velocities()
            items=snapshot.build(pos.numpy(),quat.numpy(),np.concatenate([vel.numpy(),ang.numpy()],axis=1),*forces(body))
            raw=robot.read(frame)
            sample=dict(frame=frame,step=step,sim_s=now,token=robot.ros2_sent,relative=index,test=True,before=before,
                        post=post,after=raw['joint_targets'],q=raw['joints'],reference=raw['ros2_reference_targets'],
                        skipped_app_update=skipped)
            save(sample)
            masses={UID:float(body.get_masses().numpy().reshape(-1)[0])}
            normal,friction=forces(lid)
            contacts={}
            tool_load=0.
            for i,key in enumerate(FILTERS):
                force=float(np.linalg.norm(normal[0,i]+friction[0,i]))
                if key.startswith('ROBOT_'):
                    tool_load=max(tool_load,force)
                if force>1e-8:
                    contacts[key]=dict(normal_N=normal[0,i].astype(float).tolist(),friction_N=friction[0,i].astype(float).tolist())
            peak=max(peak,tool_load)
            part=CapperScene.states(lid,[LID])[LID]
            row=items[UID]
            measured=dict(p=row['position_world_m'],q=row['orientation_wxyz'])
            seated=seat_geometry(measured,part,pkg,cap)['seated']
            save_lid(dict(frame=frame,body_id=UID,lid_id=LID,**part,seated=seated,
                          joint_present=bool(stage.GetPrimAtPath(joint)),tool_contact_N=tool_load))
            tick=frame*5
            observer.step(items,raw,masses,tick)
            # The external scale observation is released once, after continuous measured pickup support.
            supported=(row['support_forces_N'].get('PICK_A',[0.,0.,0.])[2]>.8*masses[UID]*plan['gravity_m_s2']
                       and robot.pick_candidates(items)['A']==UID)
            stable=(frame if stable is None else stable) if supported else None
            if stable is not None and frame-stable>=60 and not claims['A']:
                claims['A'][UID]=payload['prior_gross']
                write(out/'weigh_release.json',dict(frame=frame,first_stable=stable,reported=claims['A'][UID]))
            if frame%scan==0:
                sensor=robot.image(items,claims,control)
                image=asdict(sensor)
                old=control.state
                command=control.step(tick,sensor)
                if old!=control.state:
                    print(frame,control.state,custody.items[UID]['owner'],flush=True)
                robot.apply(command,frame)
                if no_close and control.state=='CLOSE':
                    robot.mode='OPEN'
            save_handling(dict(frame=frame,sim_s=now-started,body_ids=[UID],robot=raw,control=control.summary(),
                               instrument_image=image,command=command,bodies=items,body_masses_kg=masses,
                               physical_owners=custody.items,lid_contacts_N={LID:contacts} if contacts else {}))
            barrier.credit(sample,current)
            verify(not control.fault_reason,'handling failure '+str(control.fault_reason))
            verify(seated and not contacts.get('FLOOR'),'lid lost or unseated')
            if no_close:
                if control.state=='CLOSE' and tick-control.state_since>=750:
                    break
            elif control.state=='WAIT_PROOF' and tick-control.state_since>=300:
                break
        else:
            raise ValueError('90 s local horizon exceeded')
        for _ in range(1000):
            robot.ros2.spin()
            if len(robot.ros2.results)==len(robot.ros2.requests):
                break
        verify(len(robot.ros2.results)==len(robot.ros2.requests),'missing action results')
    write(out/'handling_physical_events.json',observer.events)
    write(out/'handling_controller_events.json',control.events)
    write(out/'robot_motion_events.json',robot.events)
    write(out/'ledger.json',dict(items=custody.items,transfers=custody.transfers,events=custody.events))
    write(out/'result.json',dict(frames=frame,final_sim_s=now-started,grip_hold_lock=True,grip_load_instruments=True,
          grip_hold_lock_events=robot.tool.lock_events,maximum_tool_lid_contact_N=peak,
          whole_testbed_qualified=False,clock_frames=barrier.credited,final_state=control.state,
          owner=custody.items[UID]['owner'],case=m['case']))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--cases',type=Path,required=True)
    parser.add_argument('--arm',choices=['reference','optimized'],required=True)
    parser.add_argument('--no-close',action='store_true')
    parser.add_argument('--timing-test',action='store_true')
    args=parser.parse_args()
    try:
        run(args.output,args.cases,args.no_close,args.timing_test)
    except Exception as exc:
        traceback.print_exc()
        write(args.output/'failure.json',dict(message=repr(exc),traceback=traceback.format_exc()))
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(1)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)
