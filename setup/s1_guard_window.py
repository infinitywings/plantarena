"""Clock-guarded successor to the frozen S1 native window. No payload in this trial."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import traceback
from types import SimpleNamespace

from s1_local_cases import ROOT, digest, read, verify, write
import ros2_stack_wrapper
DT = 1/120


def measure(out, cases, mode, timing_test):
    # Use the production launcher's Isaac library precedence in this child only.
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
    from isaacsim.core.experimental.prims import Articulation
    from isaacsim.core.simulation_manager import SimulationManager as sm
    from isaacsim.storage.native import get_assets_root_path_async
    from pxr import Gf,UsdGeom,UsdPhysics,PhysxSchema
    from sim.materialflow.ros2_arm import Ros2Arm
    from sim.materialflow.native_capping import CapperScene, rotation, seat_geometry
    from sim.materialflow import frame_fastpath
    from sim.materialflow.arm_feedforward import ros2_velocity_feedforward
    Ros2Arm.enable_extensions(app)
    arm=read(ROOT/'configs/design/robot_handling_v5.json')
    joints=read(ROOT/arm['robot_spec'])['joints']
    stage=stage_utils.create_new_stage()
    stage_utils.set_stage_units(meters_per_unit=1.)
    mount=UsdGeom.Xform.Define(stage,'/World/RobotMount')
    mount.AddTranslateOp().Set(Gf.Vec3d(*arm['base_translation_m']))
    path=arm['robot_prim']
    asset=app.run_coroutine(get_assets_root_path_async())+arm['asset_relative_path']
    stage_utils.add_reference_to_stage(usd_path=asset,path=path)
    for _ in range(15):
        app.update()
    for prim in stage.Traverse():
        if str(prim.GetPath()).startswith(path+'/'):
            for schema,api in [(UsdPhysics.RigidBodyAPI,PhysxSchema.PhysxRigidBodyAPI),
                               (UsdPhysics.ArticulationRootAPI,PhysxSchema.PhysxArticulationAPI)]:
                if prim.HasAPI(schema):
                    attrs=api.Apply(prim)
                    attrs.CreateSolverPositionIterationCountAttr(arm['solver_position_iterations'])
                    attrs.CreateSolverVelocityIterationCountAttr(arm['solver_velocity_iterations'])
    host=Ros2Arm(path,joints,out)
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
    host.start(app,timeline,DT)
    controller=read(cases/'recipe.json')
    verify(digest(out/'ros2_controllers.yaml')==controller['yaml'],'different JTC parameters')
    robot=Articulation(path)
    order=[list(robot.dof_names).index(j) for j in joints]
    target=lambda:robot.get_dof_position_targets().numpy()[0,order].astype(float).tolist()
    for _ in range(3):
        sm.step()
        app.update()
    write(out/'loaded_modules.json',dict(asset=asset,modules=ros2_stack_wrapper.loaded_modules()))
    # Wall stamps only align observer messages. SimulationManager owns plant time.
    frame=0

    # Evaluate the pinned lid loop on identical recorded arrays. No command is sent to the plant.
    # The original CapperScene.read on tuple-backed views provides the baseline calculations.
    class FixedLane:
        def __init__(self,zone):
            self.sign=1 if zone['lane']=='A' else -1
            self.x,self.y=zone['stop_x'],zone['y']
            self.package,self.plan=controller['package'],controller['capper_plan']
            self.break_pending=[]
            self.law=SimpleNamespace(records={},observe=lambda *args:None)
            self._departed=set()
            self._arrived=set()
            self._dry_events=[]
            self.head=None
            self.rollers=SimpleNamespace(get_velocities=lambda:(None,SimpleNamespace(numpy=lambda:np.zeros((1,3)))))
            self.targets={}
            self.cache=frame_fastpath.LidBoundsCache()

        @staticmethod
        def states(view,ids):
            return view

        def forces(self,view,dt):
            if view is None:
                return np.zeros((1,1,3)),np.zeros((1,1,3))
            return self.normal,self.friction

        def sample(self,rec):
            raw,self.normal,self.friction=rec
            self.bodies,self.lids,self.mechanics=raw['bodies'],raw['lids'],raw['mechanisms']
            self.body_ids,self.lid_ids=list(self.bodies),list(self.lids)
            self.axes,self.contact_paths=self.mechanics,raw['contact_paths']
            if mode=='reference':
                return CapperScene.read(self,raw['frame'],DT)['geometries']
            return frame_fastpath.capper_lid_loop(self,raw['frame'],DT,self.bodies,self.lids,self.mechanics,
                       self.normal,self.friction,seat_geometry,rotation,self.cache)

    fixtures={}
    with gzip.open(cases/'capper.jsonl.gz','rb') as f:
        for line in f:
            i,name,lanes=json.loads(line)
            for lane,r in lanes.items():
                fixtures[i,lane]=(r,np.asarray(r['lid_normal_forces_N'],np.float32),
                                    np.asarray(r['lid_friction_forces_N'],np.float32))
    caps={lane:FixedLane(zone) for lane,zone in controller['zones'].items()}
    calls=0
    geometry_hash=hashlib.sha256()
    events=[]
    started=sm.get_simulation_time()
    n0=sm.get_num_physics_steps()
    last=target()
    errors=[]
    from sim.materialflow.controller_clock import ClockBarrier
    write(out/'origin.json',dict(origin_step=n0,origin_s=started,joints=joints,initial_target=last))
    barrier=ClockBarrier(out,n0,joints,last)
    current=lambda:(sm.get_num_physics_steps(),sm.get_simulation_time())
    # Local probe only. Never used by the plant or its control path.
    targets={e['token']:e['point'] for s in read(cases/'history.json')['archives'].values()
             for e in s['failures']} if timing_test else {}
    def play(job,test):
        nonlocal frame,calls,last
        token=job['token']
        start=frame+30
        pts=job['points']
        time0=sm.get_simulation_time()
        host.request(token,frame,time0+30*DT,DT,pts,kind='motion',name=job['name'])
        verify(sm.get_simulation_time()==time0,'physics progressed during acknowledgment')
        events.append(dict(token=token,start=start,frames=len(pts),test=test))
        for rel in range(-29,len(pts)+60):
            frame+=1
            verify(frame==start+rel,'window alignment')
            index,rate=ros2_velocity_feedforward(job,start,token,False,frame,DT,len(joints))
            velocity=np.zeros((1,len(order)))
            velocity[0,order]=rate
            robot.set_dof_velocity_targets(velocity)
            before=target()
            t0=time.perf_counter_ns()
            sm.step()
            post=target()
            n1=sm.get_num_physics_steps()
            t1=time.perf_counter_ns()
            skipped=targets.get(token)==rel+1
            if not skipped:
                app.update()
            t2=time.perf_counter_ns()
            now=sm.get_simulation_time()
            after=target()
            q=robot.get_dof_positions().numpy()[0,order].astype(float).tolist()
            verify(n0+frame==n1==sm.get_num_physics_steps() and abs(now-started-frame*DT)<1e-7,'clock discontinuity')
            ref=pts[max(0,min(rel,len(pts)-1))]
            host.record(frame,now,after,ref,token)
            cap_ns=0
            sample=None
            if test and rel<len(pts):
                sample=(job['start_frame']+rel)//12
                cpu=time.perf_counter_ns()
                for lane in 'AB':
                    rec=fixtures[sample,lane]
                    geom=caps[lane].sample(rec)
                    verify(geom==rec[0]['geometries'],'capper parity failed')
                    geometry_hash.update(json.dumps(geom,separators=(',',':')).encode())
                cap_ns=time.perf_counter_ns()-cpu
                calls+=1
            err=max(abs(a-b) for a,b in zip(after,ref,strict=True))
            if err>1e-6:
                errors.append([token,rel,err])
            row=dict(token=token,test=test,frame=frame,relative=rel,step=n1,sim_s=now,
                   before=before,post=post,after=after,q=q,reference=ref,feedforward=rate.tolist(),index=index,
                   skipped_app_update=skipped,sample=sample,wall_ns=time.time_ns(),physics_ns=t1-t0,update_ns=t2-t1,cap_ns=cap_ns)
            log.write(json.dumps(row,allow_nan=False)+'\n')
            try:
                barrier.credit(row,current)
            except Exception:
                write(out/'schedule.json',events)
                host.close()
                barrier.close()
                raise
        last=pts[-1]
        print(token,'frames',frame,'deviations',len(errors),flush=True)

    with gzip.open(out/'samples.jsonl.gz','xt',encoding='utf-8',compresslevel=1) as log:
        for j,job in enumerate(read(cases/'jobs.json')):
            # Smooth preparation in joint space. All target positions come through the controller.
            a,b=np.asarray(last),np.asarray(job['points'][0])
            n=max(240,round(270*np.max(np.abs(b-a))))
            u=np.linspace(0.,1.,n+1)
            pts=(a+(10*u**3-15*u**4+6*u**5)[:,None]*(b-a)).tolist()
            pts[0],pts[-1]=a.tolist(),b.tolist()
            play(dict(token=f'PREP:{j}',name='PREP',frames=n,path=[a.tolist(),b.tolist()],points=pts),False)
            play(job,True)
    barrier.close()
    verify(barrier.credited==frame,'incomplete barrier coverage')
    for _ in range(1000):
        host.spin()
        if len(host.results)==len(host.requests):break
        time.sleep(.002)
    host.close()
    telemetry=[json.loads(line) for line in (out/'observer.jsonl').read_bytes().splitlines() if line.endswith(b'}')]
    write(out/'schedule.json',events)
    verify(len(host.requests)==len(host.results)==12,'incomplete action results')
    write(out/'result.json',dict(arm=mode,origin_s=started,origin_step=n0,frames=frame,requests=len(host.requests),
             statuses=[x['status'] for x in host.results.values()],deviations=errors[:12],total_deviations=len(errors),
             geometry_sha256=geometry_hash.hexdigest(),paired_cap_samples=calls,
             state_messages=sum('state_ns' in m for m in telemetry),clock_messages=sum('clock_ns' in m for m in telemetry)))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--cases',type=Path,required=True)
    parser.add_argument('--arm',choices=['reference','optimized'],required=True)
    parser.add_argument('--timing-test',action='store_true')
    args=parser.parse_args()
    try:
        measure(args.output,args.cases,args.arm,args.timing_test)
    except Exception as error:
        traceback.print_exc()
        write(args.output/'failure.json',dict(message=repr(error),traceback=traceback.format_exc()))
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(1)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)
