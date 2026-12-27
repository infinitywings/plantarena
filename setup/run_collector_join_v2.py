"""V2 commissioning with measured weight and a cumulative pump meter.

The phase, stroke and permissive commands are always returned by the plant
program. The two additional measured values are independently projected
from the prior completed frame and from actual metered process flow.
"""
from fractions import Fraction
import run_collector_join as original
import argparse
import json
import math
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import traceback

import run_s1_live_prime as live
import run_s1_prime_carriage as base
from sim.materialflow.startup_waste import WasteBoundary, parked
from sim.processnet.bridge import ProcessBridge,MODELICA_DISTRO,linux_command,linux_path

ROOT,ORIGINAL = live.ROOT,live.ORIGINAL
write,read,sha,require = live.write,live.read,live.sha,live.require
CONFIG = ROOT/'configs/design/s1_collector_join_v2.json'
FOLDER = ROOT/'outputs/plantarena_plc_20261221'
PIN = 'ba0c495fa1e0fceb8c569e325dd96d850d6a825c38fb8e8a8a043530cd4fe29e'


def emit(stream,row):
    stream.write(json.dumps(row,separators=(',',':'),allow_nan=False)+'\n')


class Owner(ProcessBridge):
    """The WSL process owns both local simulator and compiled controller."""
    def __init__(self,dest,meter):
        self.meter=meter
        require(MODELICA_DISTRO=='CPS-OpenModelica-1.27.1','Dedicated simulator required')
        self.sequence,self.snapshot,self.responses,self.closed = 0,{},queue.Queue(),False
        self.log = (dest/'wet_worker.stderr.log').open('x',encoding='utf8')
        self.audit = (dest/'wet_transactions.jsonl').open('x',encoding='utf8',buffering=1)
        payload = dict(folder=linux_path(dest))
        command = linux_command(ROOT,['/opt/cps-modelica/opcua-client-2.1.0/bin/python','-B','-m',
                                      'sim.materialflow.collector_worker_v2'])
        self.process = subprocess.Popen(command,cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.log,
                                        text=True,encoding='utf8',bufsize=1,creationflags=subprocess.CREATE_NO_WINDOW)
        def pump():
            try:
                for line in self.process.stdout:
                    self.responses.put(json.loads(line))
            except Exception as exc:
                self.responses.put(exc)
            finally:
                self.responses.put(EOFError('Wet owner closed'))
        self.reader = threading.Thread(target=pump,daemon=True)
        self.reader.start()
        try:
            self.call('initialize',payload,timeout=1200)
        except Exception:
            self.abort()
            raise

    def call(self,operation,payload=None,timeout=30):
        begin = time.perf_counter_ns()
        try:
            return super().call(operation,payload,timeout)
        finally:
            end = time.perf_counter_ns()
            emit(self.meter,dict(sequence=self.sequence,operation=operation,begin_ns=begin,end_ns=end))
            require(end>begin,'RPC timer stalled')

    def close(self):
        if not self.closed:
            try:
                self.call('close',timeout=180)
                self.process.stdin.close()
                require(self.process.wait(timeout=90)==0,'Owner exit')
            finally:
                self.abort()



class DrawMeter:
    """Cumulative indicated grams from the last completed 100 ms flow interval."""
    def __init__(self):
        self.micrograms=0

    def observe(self,flow_kg_s):
        require(type(flow_kg_s) is float and math.isfinite(flow_kg_s)
                and 0<=flow_kg_s<=.025000001,'Pump flow out of bounds')
        self.micrograms+=round(flow_kg_s*100000000)

    @property
    def grams(self):
        return round(Fraction(self.micrograms,1000000))


class Cycle(original.Cycle):
    def __init__(self,owner,cfg,arm):
        super().__init__(owner,cfg,arm)
        self.meter=DrawMeter()

    def sample(self,frame,p,v,raised,load,contents,ledger):
        n=frame//12
        require(frame==self.next*12 and self.draw is None and self.pending is None,'Incomplete prior work')
        self.next+=1
        docked=parked(p,v)
        indexed=self.indexed(p,v)
        require(raised,'Physical nozzle not raised')
        tick=self.cfg['join_tick']+n
        left=self.owner.snapshot
        require(left['time']==n/10 and abs(left['native_time_s']-tick/10)<1e-6,'Left clock')
        out=left['B']
        quiet=abs(out['nozzleFlow'])<1e-6 and abs(out['valvePosition'])<1e-4
        fault=self.fault(self.arm['pump_unavailable'],n)
        exchange=None
        if n==230:
            require(docked and self.return_frame is not None and quiet,'Return not confirmed')
            self.waste=WasteBoundary(contents,tick,receiver=self.arm['waste_initial'],substeps=10)
        if self.waste:
            if self.service==50:
                exchange=self.waste.exchange(tick,parked=docked,drain=False,
                    receiver_id='WASTE-B-002',recipient_id='sealed-storage')
                self.service=0
            switches=self.waste.switches(parked=docked,pump_failed=fault)
            available,low=switches['available'],switches['low']
        else:
            available,low=True,load<=.020
        signals=dict(indexed=indexed,home=docked and not self.fault(self.arm['home_suppressed'],n),
                     up=raised,high=bool(20<=n<50 or load>=.300),available=available,low=low,
                     fault=fault,quiet=quiet,clear=True,
                     cup_g=max(0,round(load*1000)),draw_g=self.meter.grams)
        reply=self.owner.call('step',dict(frame=frame,signals=signals),timeout=120)
        command=reply['collector']
        right=self.owner.snapshot
        grant=reply['grant']
        require(right['time']==(n+1)/10 and abs(right['native_time_s']-(tick+1)/10)<1e-6
                and grant['wet_tick']==tick,'Right clock')
        require(not grant['A']['granted'] and grant['B']['granted']==bool(command['dose'])
                and command['destination'] in (0,1) and not command['failure'],'Grant ambiguity')
        require(command['move'] in (1,2) and not (command['dose'] and command['drain']),'Unsafe output')
        if command['move']==2 and self.return_frame is None:
            require(quiet and self.move==1 and command['cup_doses']==1,'Return before settled')
            self.return_frame=frame
        require(self.return_frame is None or command['move']==2,'Unscheduled re-entry')
        self.move=command['move']
        if command['permit']:
            require(self.waste is not None and signals['home'] and low and not command['drain']
                    and not indexed and quiet,'Dry permit without clearance')
            if self.permit_at is None:
                self.permit_at=n
        delta=[right['B'][k]-out[k] for k in live.wet.FIELDS]
        emit(ledger,dict(tick=tick,frame=frame,signals=signals,command=command,grant=grant,delta=delta,exchange=exchange))
        if command['destination']==1:
            require(indexed and not signals['high'] and not self.waste and not command['permit'],
                    'Unsupported cup receipt')
            require(right['B']['nozzleDensity']>=990,'Unsupported density')
            self.pending=(tick,delta,right['B']['nozzleDensity'])
        else:
            require(not command['dose'] and abs(delta[0])<1e-9,'Flow outside recipient')
        if self.waste:
            require(not command['drain'] or (signals['home'] and not fault and available and not low),
                    'Unpermitted pump')
            self.draw=(tick,bool(command['drain']),fault,docked)
        else:
            require(not command['drain'],'Early pump')

    def observe(self,frame,p,v,content,waste_log):
        change=None
        if self.pending:
            require(self.indexed(p,v),'Lost recipient during interval')
            if frame%12==0:
                tick,delta,rho=self.pending
                self.pending=None
                require(frame==12*(tick-self.cfg['join_tick']+1),'Late delivery')
                content=[a+b for a,b in zip(content,delta,strict=True)]
                self.liquid_density=rho
                change=('in',tick,delta)
        if self.draw:
            tick,drain,fault,dock=self.draw
            require(dock and parked(p,v),'Lost docking during interval')
            if frame%12==0:
                require(frame==12*(tick-self.cfg['join_tick']+1),'Late extraction')
                self.draw=None
                row=self.waste.step(tick,drain,parked=dock,pump_failed=fault)
                emit(waste_log,row)
                self.meter.observe(row['flow_kg_s'])
                require(row['blocked'] is None,'PLC disagrees with hard stop')
                self.service=self.service+1 if row['switches']['high'] and not drain else 0
                if drain:
                    require(row['delta'][0]>0,'Pump started without extraction')
                    content=list(self.waste.cup)
                    change=('out',tick,row['delta'])
        return content,change


def run(dest,cfg,owner,app,arm):
    import numpy as np
    import carb.settings
    import omni.timeline
    from isaacsim.core.experimental.prims import RigidPrim
    from isaacsim.core.simulation_manager import SimulationManager as sm
    import isaacsim.core.experimental.utils.stage as stages
    from pxr import UsdPhysics,PhysxSchema,Sdf
    from isaacsim.core.simulation_manager import SimulationEvent

    solver = 'PGS'
    timeline = omni.timeline.get_timeline_interface()
    stage = stages.create_new_stage()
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
    live.authorize_clock(clocks,dt)
    nozzle = stage.GetPrimAtPath('/World/Nozzle_B')
    require(not nozzle.HasAPI(UsdPhysics.RigidBodyAPI),'This protocol requires a fixed raised outlet')
    nozzle_pos = nozzle.GetAttribute('xformOp:translate')
    reference = read(ROOT/cfg['geometry'])['Nozzle_B']['reference_m']
    controller = Cycle(owner,cfg,arm)
    initial = owner.snapshot['B']['outletMass']
    require(abs(initial)<=1e-9 and abs(owner.snapshot['native_time_s']-cfg['join_tick']/10)<1e-6,
            'Unexpected starting inventory or time')
    origin,first = sm.get_simulation_time(),sm.get_num_physics_steps()
    vec = lambda a:a.numpy()[0].astype(float).tolist()
    content = [0.,0.,0.]
    maximum = dict(speed=0.,stopped_error=0.,mirror_shift=0.)
    with (dest/'frames.jsonl').open('x',buffering=1) as f, (dest/'receipts.jsonl').open('x',buffering=1) as ledger, (dest/'waste.jsonl').open('x',buffering=1) as waste_log:
        for frame in range(cfg['end_frame']+1):
            pre.clear()
            post.clear()
            target = controller.target(frame)
            rate = 0.
            if frame:
                require(math.dist(nozzle_pos.Get(),reference)<1e-6,'Nozzle lost the up indication')
                position.Set(target)
                velocity.Set(rate)
                sm.step()
            live.measure_clock(frame,pre,post,dt)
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
            transfer = withdrawal = None
            withdrawal_shift_m=0.
            content,change = controller.observe(frame,p,v,content,waste_log)
            if change:
                kind,tick,delta=change
                require(0<=content[0]<=cfg['capacity_kg'],'Capacity')
                m,com,inertia = base.body_properties(cfg['outer_m'],cfg['wall_m'],cfg['tare_kg'],
                                                      content[0],controller.liquid_density)
                body.set_masses([[m]],indices=[0])
                body.set_coms([com],indices=[0])
                body.set_inertias([inertia],indices=[0])
                shift = float(np.max(np.abs(np.array(vec(body.get_world_poses()[0]))-p)))
                maximum['mirror_shift'] = max(maximum['mirror_shift'],shift)
                if kind=='in':
                    transfer = dict(tick=tick,delta=delta,mirror_shift_m=shift)
                else:
                    withdrawal,withdrawal_shift_m=delta,shift
            actual = float(body.get_masses().numpy().reshape(-1)[0])
            f.write(json.dumps(dict(frame=frame,time_s=when,steps=steps,target_m=target,p=p,q=q,v=v,omega=omega,
                                    mass_kg=actual,transfer=transfer,contents=content,
                                    withdrawal=withdrawal,withdrawal_shift_m=withdrawal_shift_m,
                                    rate_target_m_s=rate,drive_readback=[position.Get(),velocity.Get()],pre_s=pre,post_s=post),
                               separators=(',',':'),allow_nan=False)+'\n')
            require(abs(actual-cfg['tare_kg']-content[0])<=cfg['mass_tolerance_kg'] and
                    maximum['mirror_shift']<=cfg['mirror_tolerance_m'] and
                    speed<=cfg['speed_limit_m_s'],'Physical limit')
            if frame%12==0 and frame<cfg['end_frame']:
                controller.sample(frame,p,v,math.dist(nozzle_pos.Get(),reference)<1e-6,
                                  actual-cfg['tare_kg'],content,ledger)
    require(controller.draw is None and controller.pending is None and controller.next==420
            and owner.snapshot['time']==42.,'Missing handoff')
    require(controller.permit_at is not None and controller.waste is not None,'Missing waste clearance')
    write(dest/'waste_summary.json',controller.waste.summary())
    timeline.pause()
    return dict(permit_at=controller.permit_at,return_start_frame=controller.return_frame,physics_engine='physx',solver_attribute=scene.GetSolverTypeAttr().Get(),frames=cfg['end_frame']+1,
                contents=content,maximum=maximum,frames_sha256=sha(dest/'frames.jsonl'),scene_sha256=sha(dest/'scene.usda'))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    ap.add_argument('arm',choices=['matched','recovery'])
    args=ap.parse_args()
    dest=args.folder.resolve()
    require(dest.parent==FOLDER.resolve() and not dest.exists(),'Use a fresh output path')
    require(sha(CONFIG)==PIN and sha(base.CONFIG)==base.CONFIG_SHA and
            sha(ORIGINAL/'scene.usda')==live.SCENE,'Incorrect protocol or carriage')
    study=read(CONFIG)
    arm=study['arms'][args.arm]
    cfg=read(base.CONFIG)
    require(sha(ROOT/cfg['geometry'])==cfg['geometry_sha256'],'Changed nozzle geometry')
    cfg['end_frame']=study['scans']*12
    info=time.get_clock_info('perf_counter')
    require(info.monotonic and not info.adjustable and info.resolution<=1e-6,'No fine clock')
    names=[CONFIG,base.CONFIG,Path(__file__),ROOT/'setup/launch_collector_join_v2.ps1',
           Path(base.__file__),Path(live.__file__),Path(original.__file__),ROOT/'plc/collector/StartupCollectorV2.st',
           ROOT/'setup/build_collector_source.py',ROOT/'setup/build_collector_v2.py',ROOT/'sim/processnet/native_io.py',
           ROOT/'sim/processnet/bridge.py',ROOT/'configs/design/robot_packaging_native_line_hfix_s1_v4.json',
           *(ROOT/'sim/materialflow'/(name+'.py') for name in
             ('collector_worker','collector_worker_v2','startup_waste','native_line_worker','filling','recipe_plc','dose_grant',
              'wet_plc','dry_plc','plc_restart','planned_stop','release_hold','line_channels'))]
    pins={p.resolve().relative_to(ROOT).as_posix():sha(p) for p in names}
    dest.mkdir()
    write(dest/'protocol.json',dict(arm=args.arm,settings=study,carriage=cfg,sources=pins,api='s1.collector.v2',
          clock=vars(info),scene=live.SCENE,whole_testbed_qualified=False))
    result=dict(status='failed',arm=args.arm,live_wet=True,closed_loop=True,whole_testbed_qualified=False,
                assay=False,customer_release=False,package_grants=0)
    owner=app=None
    start=time.perf_counter()
    with (dest/'rpc_timing.jsonl').open('x',buffering=1) as meter:
        try:
            owner=Owner(dest,meter)
            result['join_wall_s']=time.perf_counter()-start
            print('Wet join',owner.snapshot['native_time_s'],flush=True)
            os.environ.update(OMNI_KIT_ACCEPT_EULA='YES',KMP_DUPLICATE_LIB_OK='TRUE')
            from isaacsim import SimulationApp
            app=SimulationApp({'headless':True,'renderer':'RayTracedLighting','width':640,'height':480,
                               'enable_crashreporter':False,'fast_shutdown':True})
            result.update(run(dest,cfg,owner,app,arm))
            owner.close()
            require(read(dest/'native_line/result.json')['native_process_exit_code']==0 and
                    read(dest/'plc/exit.json')['runtime_exit']==0,'Simulator or PLC exit')
            require(owner.sequence==422 and all(sha(ROOT/k)==v for k,v in pins.items()),'Source or sequence drift')
            result['status']='complete'
        except Exception as exc:
            result['failure']=repr(exc)
            traceback.print_exc()
        finally:
            if owner and not owner.closed:
                try:
                    owner.close()
                except Exception as exc:
                    result['close_failure']=repr(exc)
    result['wall_s']=time.perf_counter()-start
    result['files']={n:sha(dest/n) for n in ('clock.json','native_line/line_res.csv','native_line/join.json',
        'native_line/result.json','native_line/wet_plc_trace.jsonl','plc/runtime.log','plc/ready.json','plc/exit.json',
        'wet_transactions.jsonl','rpc_timing.jsonl','receipts.jsonl','waste.jsonl','waste_summary.json',
        'frames.jsonl','scene.usda','protocol.json') if (dest/n).is_file()}
    write(dest/'result.json',result)
    print(json.dumps(result),flush=True)
    status=int(result['status']!='complete')
    if app:
        app.close(exit_code=status)
    return status


if __name__=='__main__':
    raise SystemExit(main())
