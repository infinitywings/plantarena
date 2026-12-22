"""Offline commissioning of a measured PhysX carriage with a live local OpenModelica wet line.

This isolated component test never connects to a real controller. No dry packages
are present. The wet process and the simulated carriage each advance exactly once
per scheduled step. Sensor grants bind to the left edge of each interval.
"""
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

import run_s1_prime_carriage as base
import run_s1_wet_prime as wet
from sim.processnet.bridge import ProcessBridge,linux_command,linux_path,MODELICA_DISTRO

ROOT = base.ROOT
require,sha,read,write = base.require,base.digest,base.read,base.write
ORIGINAL = ROOT/'outputs/plantarena_diag_20261221/carriage01'
SCENE = 'bacc5a4aacaa271e19233a50e1ec46967ac56cc3083e9704552130b1cb65e3a3'


def authorize_clock(clocks,dt):
    require(clocks['author_hz']==120 and clocks['reported_dt']==dt and clocks['scene_dts']==[dt],
            'Single registered 120 Hz scene required')


def measure_clock(frame,pre,post,dt):
    if frame==0:
        require(not pre and not post,'Unexpected initial step')
    else:
        require(len(pre)==len(post)==1 and pre==post and abs(pre[0]-dt)<1e-9,'Physics callback drift')


class Owner(ProcessBridge):
    """Re-use the production wet worker in its explicit local grant-twin mode."""
    def __init__(self,plan,dest):
        require(MODELICA_DISTRO=='CPS-OpenModelica-1.27.1','Dedicated simulator required')
        self.sequence,self.snapshot,self.responses,self.closed = 0,{},queue.Queue(),False
        self.log = (dest/'wet_worker.stderr.log').open('x',encoding='utf8')
        self.audit = (dest/'wet_transactions.jsonl').open('x',encoding='utf8',buffering=1)
        payload = {k:plan[k] for k in ('lines','lane_heads','join_rule','release_hold','join_receiver_kg',
                   'maximum_join_s','steady_local','step_wall_timeout_s')}
        payload.update(output=linux_path(dest/'native_line'),python_grant=True,
                       build=linux_path(ROOT/plan['build']),input_bridge=linux_path(ROOT/plan['input_bridge']))
        command = linux_command(ROOT,['/opt/cps-modelica/opcua-client-2.1.0/bin/python','-B','-m',
                                      'sim.materialflow.native_line_worker'])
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

    def close(self):
        if not self.closed:
            try:
                self.call('close',timeout=180)
                self.process.stdin.close()
                require(self.process.wait(timeout=90)==0,'Owner exit')
            finally:
                self.abort()


class Interlock:
    """Position switches, one totalizer and a simulated high-level switch only."""
    def __init__(self,config):
        self.cfg = config
        self.index = 0
        self.close = None
        self.active = False
        self.failed = False

    def measure(self,frame,p,v,raised,kg,high):
        require(not self.failed,'Latched stop')
        try:
            return self.scan(frame,p,v,raised,kg,high)
        except Exception:
            self.failed = True
            raise

    def scan(self,frame,p,v,raised,kg,high):
        c = self.cfg
        require(frame==12*self.index and self.index<240 and type(high) is type(raised) is bool,'Invalid control scan')
        self.index+=1
        require(math.isfinite(kg) and 0<=kg<.3 and all(math.isfinite(x) for x in [*p,*v]),'Instrument range')
        n = frame//12
        stopped = math.hypot(*v)<=c['stationary_m_s']
        base_pose = c['base_m']
        collect_pose = [base_pose[0],base_pose[1]+c['stroke_m'],base_pose[2]]
        present = stopped and math.dist(p,collect_pose)<=c['position_tolerance_m']
        parked = stopped and math.dist(p,base_pose)<=c['position_tolerance_m']
        require(raised and not (present and parked),'Nozzle or ambiguous position')
        if n<20:
            phase = 'absent'
        elif n<50:
            require(high and present,'Unverified inhibition')
            phase = 'high'
        elif self.close is None:
            require(present and not high and (self.active or kg==0.),'Cup unavailable')
            self.active = True
            if kg>=.25:
                self.close = n
            phase = 'prime' if self.close is None else 'settle'
        elif n-self.close<60:
            require(present and not high and kg>=.25,'Tail no longer supported')
            phase = 'settle'
        else:
            phase = 'return' if n<230 else 'parked'
        permit = self.close is not None and n-self.close>=60
        if n>=200:
            require(permit and not high and kg>=.25, 'Tail not cleared')
        if n>=230:
            require(parked,'Missing park before downstroke')
        return dict(tick=c['join_tick']+n,frame=frame,phase=phase,present=present,parked=parked,
                    high=high,nozzle_up=raised,reported_kg=kg,request=int(phase=='prime'),
                    permit_lower=bool(parked and n>=230 and permit),permit_enter=raised)


def wet_scan(owner,interlock,frame,p,v,raised,b0,load,ledger):
    left = owner.snapshot
    require(left['time']==frame/120 and left['dt']==.1,'Wet/dry disagreement before dispatch')
    signal = round((left['B']['outletMass']-b0)*1000)/1000
    high = 240<=frame<600 or load>=.300
    row = interlock.measure(frame,p,v,raised,signal,high)
    if row['phase']=='return':
        require(abs(left['B']['nozzleFlow'])<1e-6 and left['B']['valvePosition']<1e-4,'Valve still discharging')
    owner.call('step',{'commands':{'A':0,'B':row['request']}},timeout=120)
    right = owner.snapshot
    require(right['time']==(frame+12)/120 and abs(right['native_time_s']-(row['tick']+1)/10)<1e-6,
            'Wet/dry disagreement on receipt')
    row['delta'] = [right['B'][k]-left['B'][k] for k in wet.FIELDS]
    ledger.write(json.dumps(row,allow_nan=False,separators=(',',':'))+'\n')
    require(abs(right['A']['outletMass'])<1e-8 and right['B']['nozzleDensity']>=990,'Unexpected transfer or density')
    if row['phase'] in ('prime','settle'):
        require(row['present'] and row['nozzle_up'] and not row['high'],'No supported vessel')
        return row['tick'],row['delta'],right['B']['nozzleDensity']
    require(abs(row['delta'][0])<1e-9,'Outside collecting window')
    return None


def run(dest,cfg,owner,app):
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
    authorize_clock(clocks,dt)
    nozzle = stage.GetPrimAtPath('/World/Nozzle_B')
    require(not nozzle.HasAPI(UsdPhysics.RigidBodyAPI),'This protocol requires a fixed raised outlet')
    nozzle_pos = nozzle.GetAttribute('xformOp:translate')
    reference = read(ROOT/cfg['geometry'])['Nozzle_B']['reference_m']
    interlock = Interlock(cfg)
    initial = owner.snapshot['B']['outletMass']
    require(abs(initial)<=1e-9 and abs(owner.snapshot['native_time_s']-cfg['join_tick']/10)<1e-6,
            'Unexpected starting inventory or time')
    pending = None
    origin,first = sm.get_simulation_time(),sm.get_num_physics_steps()
    vec = lambda a:a.numpy()[0].astype(float).tolist()
    content = [0.,0.,0.]
    maximum = dict(speed=0.,stopped_error=0.,mirror_shift=0.)
    with (dest/'frames.jsonl').open('x',buffering=1) as f, (dest/'receipts.jsonl').open('x',buffering=1) as ledger, (dest/'timing.jsonl').open('x',buffering=1) as times:
        for frame in range(cfg['end_frame']+1):
            pre.clear()
            post.clear()
            target = base.displacement(cfg,frame)
            rate = 0.
            if frame:
                require(math.dist(nozzle_pos.Get(),reference)<1e-6,'Nozzle lost the up indication')
                if frame>cfg['return_start_frame']:
                    require(interlock.close is not None and interlock.index>interlock.close+60
                            and pending is None,'Return without completed tail')
                position.Set(target)
                velocity.Set(rate)
                sm.step()
            measure_clock(frame,pre,post,dt)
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
            if frame%12==0 and pending is not None:
                tick,delta,rho = pending
                require(frame==12*(tick-cfg['join_tick']+1),'Delivery on wrong edge')
                pending = None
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
            if frame%12==0 and frame<cfg['end_frame']:
                before = time.monotonic_ns()
                pending = wet_scan(owner,interlock,frame,p,v,math.dist(nozzle_pos.Get(),reference)<1e-6,
                                   initial,actual-cfg['tare_kg'],ledger)
                times.write(json.dumps(dict(frame=frame,begin_ns=before,end_ns=time.monotonic_ns()))+'\n')
    require(pending is None and interlock.index==240 and owner.snapshot['time']==24.,'Missing wet handoff')
    timeline.pause()
    return dict(physics_engine='physx',solver_attribute=scene.GetSolverTypeAttr().Get(),frames=cfg['end_frame']+1,
                contents=content,maximum=maximum,frames_sha256=sha(dest/'frames.jsonl'),scene_sha256=sha(dest/'scene.usda'))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('output',type=Path)
    dest = ap.parse_args().output.resolve()
    require(dest.is_relative_to(ROOT/'outputs') and not dest.exists(),'Use a new output')
    require(sha(ORIGINAL/'scene.usda')==SCENE and sha(base.CONFIG)==base.CONFIG_SHA,'Hardware drift')
    cfg = read(base.CONFIG)
    require(sha(ROOT/cfg['geometry'])==cfg['geometry_sha256'],'Station geometry drift')
    plan = wet.check_inputs(read(wet.CFG))
    dest.mkdir()
    names = [Path(__file__),ROOT/'setup/launch_s1_live_prime.ps1',Path(base.__file__),base.CONFIG,
             Path(wet.__file__),wet.CFG,ROOT/'sim/processnet/bridge.py',ROOT/'sim/processnet/native_io.py',
             *(ROOT/'sim/materialflow'/(name+'.py') for name in
               ('line_channels','native_line_worker','dose_grant','recipe_plc','release_hold','filling'))]
    pins = {p.resolve().relative_to(ROOT).as_posix():sha(p) for p in names}
    write(dest/'protocol.json',dict(scope='isolated_live_openmodelica_physx',config=cfg,sources=pins,
                                    scene_sha256=SCENE,controller='Python DoseTwin',stop_tick=29558,
                                    assumed_high_ticks=[29338,29368],live_wet=True,whole_testbed_qualified=False))
    result = dict(status='failed',live_wet=True,closed_loop=True,customer_release=False,
                  whole_testbed_qualified=False,assay=False)
    owner = app = None
    started = time.monotonic()
    try:
        owner = Owner(plan,dest)
        result['join_wall_s'] = time.monotonic()-started
        print('Wet join',owner.snapshot['native_time_s'],flush=True)
        os.environ.update(OMNI_KIT_ACCEPT_EULA='YES',KMP_DUPLICATE_LIB_OK='TRUE')
        from isaacsim import SimulationApp
        app = SimulationApp({'headless':True,'renderer':'RayTracedLighting','width':640,'height':480,
                             'enable_crashreporter':False,'fast_shutdown':True})
        result.update(run(dest,cfg,owner,app))
        owner.close()
        require(read(dest/'native_line/result.json')['native_process_exit_code']==0,'Wet process failed')
        require(all(sha(ROOT/k)==v for k,v in pins.items()),'Code changed during acquisition')
        result['status']='complete'
    except Exception as exc:
        result['failure'] = repr(exc)
        traceback.print_exc()
    finally:
        if owner and not owner.closed:
            try:
                owner.close()
            except Exception as exc:
                result['close_failure'] = repr(exc)
        result['wall_s'] = time.monotonic()-started
        result['files'] = {n:sha(dest/n) for n in ('wet_transactions.jsonl','timing.jsonl','receipts.jsonl',
                              'clock.json','native_line/line_res.csv','native_line/result.json') if (dest/n).is_file()}
        write(dest/'result.json',result)
        print(json.dumps(result),flush=True)
        status = int(result['status']!='complete')
        if app:
            app.close(exit_code=status)
    return status


if __name__=='__main__':
    raise SystemExit(main())
