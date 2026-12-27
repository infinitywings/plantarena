"""Independent TGS dwell crossover using the first 31 s of measured plant02 inputs.

register, check and review are offline operations. One acquire per process
under the shared runtime lock. No controller, wet owner or scene playback.
"""
from __future__ import annotations

import argparse
import hashlib
from itertools import islice
import json
import math
import os
from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'setup'),str(ROOT)]
import run_s1_rail_force as ref
from sim.materialflow import collector_force as rail

POOL = ROOT/'outputs/plantarena_plc_20261221'
PLANT = POOL/'plant02/short/run01/attempt_1'
DESIGN = ROOT/'docs/scenarios/S1_RAIL_DWELL_PLAN_20261222_EN.md'
ARMS = ('point','band')
DT = 1/120
FIRST, FILL, BACK, HOME, CLEAR = 12,252,2052,2412,3552
CUT = 3720
END = CLEAR + 120*120
LIMIT = 1e-5
WINDOWS = dict(index=(FIRST,FILL), filled_hold=(FILL,BACK), retract=(BACK,HOME),
               drain=(HOME,CLEAR), cleared_hold=(CLEAR,END))
PINS = {
    'setup/run_s1_rail_force.py':'aa39072e33582255ddcc5a542e389da4f629bae66dabc4581c01a6452bb55351',
    'sim/materialflow/collector_force.py':'1aaa28573f925e3200b8cc57ea2858e16db43d1149e40688f76d957ee56074bd',
    'setup/audit_prime_carriage.py':'95a5464fffd4b41c4fe5078d26429d1d1e04942e98ac5bab04be641dfd7759fc',
    'setup/audit_carriage_variants.py':'65ec7eda50e8ed30f8e2b0dd874dd4012e245418a27b6d085d2614c3d79ce40c',
    'sim/materialflow/filling.py':'41c6d50a01f662ff7f4cf7bb00dbcb43242689e1df6d470b2b5c630abc097fb2',
}
PREFIX = {
    'collector_frames.jsonl':(3721,'8989e421ccc5fd44167bceeea23921204b7ee2036d2c851a1624fd352eef3a7c'),
    'collector_forces.jsonl':(3720,'d77b6d294fe9de90b587423fc25f7efeb8b665a912e3e3c3814c475c694a3937'),
    'collector_routes.jsonl':(310,'3c0282d1bc2f621fbf52c95f55e3ac637bb2460677f75afe06999199b813b2a0'),
    'wet_transactions.jsonl':(311,'783fc673c88d8e4f0da9002d5bf27272a72c34ba18cbd14da85271a0f9711f6f'),
    'collector_drain.jsonl':(113,'146851a53b89dd435e9efbc0209a02df6c7d737b9bcfc07319fd6d9589debc93'),
}
check, read, write, sha = ref.check, ref.read, ref.write, ref.digest


def prefix(name):
    count,pin = PREFIX[name]
    with (PLANT/name).open('rb') as stream:
        lines = list(islice(stream,count))
    check(len(lines)==count and hashlib.sha256(b''.join(lines)).hexdigest()==pin,
          'Acquisition prefix changed '+name)
    return [json.loads(line) for line in lines]


def timeline():
    """Gather measured targets and dose/withdrawal mirrors, never body states."""
    frames = prefix('collector_frames.jsonl')
    outputs = prefix('collector_routes.jsonl')
    actions = prefix('collector_forces.jsonl')
    wet = prefix('wet_transactions.jsonl')
    extraction = {row['tick']:row for row in prefix('collector_drain.jsonl')}
    targets = []
    mirrors = {}
    rho = 1000.
    contents = [0.,0.,0.]
    for i,row in enumerate(frames):
        target = row['target']
        check(i==row['steps']==row['frame'] and abs(row['time_s']-i/120)<=1e-6
              and 0<=target<=rail.f32(.27) and abs(row['mass_kg']-.12-contents[0])<=2e-6,
              'Incorrect physical frame')
        if i:
            check(i==actions[i-1]['frame'] and target==actions[i-1]['target'],'Unbound readback')
        targets.append(target)
        if not i or i%12:
            continue
        n = i//12
        tick = 29317+n
        route = outputs[n-1]
        response = wet[n]['response']
        tx = response['result']['image']
        command = route['command']
        check(route['frame']==wet[n]['request']['payload']['frame']==i
              and route['tick']==tx['ql'][0]==tick and response['ok'] is True
              and command['destination']==tx['qw'][43] and command['drain']==tx['qw'][29]
              and int(i>=CLEAR)==command['permit']==tx['qw'][30], 'Input clock or grant')
        received = command['destination']==1
        drained = bool(command['drain'])
        check(received==(21<=n<=170) and drained==(201<=n<=295),'Changed mirror windows')
        if received:
            rho = response['snapshot']['B']['nozzleDensity']
            check(990.<=rho<=1100 and route['measured']['B']=='CUP_B','Unsupported fill')
            movement = route['packets']['B']
            expected = [x+y for x,y in zip(contents,movement,strict=True)]
        elif drained:
            waste = extraction[tick]
            check(waste['drain'] and not waste['blocked'] and waste['cup']==route['cup']
                  and waste['switches']['parked'] and waste['end_tick']==tick+1, 'Drain identity')
            movement = [-x for x in waste['delta']]
            expected = [x+y for x,y in zip(contents,movement,strict=True)]
        else:
            expected = contents
        contents = route['cup']
        check(all(abs(x-y)<=eps for x,y,eps in zip(contents,expected,(1e-12,1e-16,1e-8),strict=True))
              and abs(route['mass_kg']-.12-contents[0])<=2e-6,'Material accounting')
        if received or drained:
            mirrors[i] = dict(tick=tick,kind='fill' if received else 'drain',
                              contents=contents, delta=movement, density=rho)
    check(len(mirrors)==245 and contents[0]==.02 and not any(targets[2364:]),'Changed parked heel')
    return targets + [0.]*(END-CUT),mirrors,frames


def definition():
    check(all(sha(ROOT/name)==pin for name,pin in PINS.items()), 'Study input drift')
    check(sha(PLANT/'manifest.json')=='10823eb5f8a8bc2c5db2234abdd6440f642722cbf782a56d75b633edac1359ef'
          and sha(POOL/'plant02/paired02.json')=='98193f155d89cb7bd3880b820dfda583e6ec5abe6270eba8a05521f7159d8afc'
          and sha(POOL/'rail01/review02.json')=='d769e06b9d2fbf2d84388b6797cb14de8a6126d9ef43c6a27d5d6ddc5dd54c2c'
          and sha(ref.ORIGINAL/'scene.usda')==ref.legacy.APPROVED_SCENE
          and sha(ref.base.CONFIG)==ref.base.CONFIG_SHA, 'Changed rig or qualification basis')
    paired = read(POOL/'plant02/paired02.json')
    check(paired['verified'] and not paired['additional_dwell_consistent']
          and paired['arms']['point']['physical']['permit']==CLEAR and paired['intervals']==1156,
          'Missing plant02 discrepancy')
    settings = read(PLANT/'robot_hardware.json')['solver_settings']
    check(settings and all((v['position'],v['velocity'])==(32,8) for v in settings),
          'Original robot solver metadata')
    targets,mirrors,original = timeline()
    payload = dict(targets=targets,mirrors=mirrors)
    protocol = dict(revision=1,arms=list(ARMS),dt_s=DT,frames=END+1,clearance=CLEAR,last_frame=END,
                    minutes_at_heel=2,solver='TGS',iterations=[32,8],active_axis='world Y',
                    gains=[5000.,100.],limit_N=15.,half_width_m=LIMIT,heel_kg=.02,
                    max_travel_error_m=.002,speed_gap_m_s=.005,max_interior_force_residual_N=.001,
                    allocation='Both arms explicitly use 32/8 on the isolated carriage.',
                    original_rail_mode='Not independently recorded. Production explicitly configures robot parts.',
                    driver=sha(Path(__file__)),design=sha(DESIGN),dependencies=PINS,scene=ref.legacy.APPROVED_SCENE,
                    prefixes={k:list(v) for k,v in PREFIX.items()},api=ref.API,
                    source=sha(PLANT/'manifest.json'),paired=sha(POOL/'plant02/paired02.json'),
                    input_sha256=hashlib.sha256(ref.compare.encode(payload)).hexdigest(),
                    live_wet=False,production_scene=False,whole_testbed_qualified=False)
    return protocol,payload,original


def request(arm,y,speed,mass,target,prior):
    check(arm in ARMS and all(rail.finite(x) for x in (y,speed,mass,target,prior))
          and .12-2e-6<=mass<=.47+2e-6 and 0<=target<=rail.f32(.27),'Invalid measured actuator state')
    band = (arm=='band' and target==prior and target in (0.,rail.f32(.27))
            and abs(target-(y-rail.BASE_Y))<=LIMIT)
    if band:
        # With K=0 the backward-Euler law is a pure implicit damper.
        free = -100.*speed/(1.+DT*100./mass)
        return free,rail.f32(max(-15.,min(15.,free))),True
    return (*rail.spring(y,speed,mass,target),False)


def props(load,rho):
    return ref.base.body_properties([.092,.112,.05],.002,.12,load,rho)


def command(body,arm,frame,target,prior):
    p,q = map(rail.vector,body.get_world_poses())
    v = rail.vector(body.get_velocities()[0])
    com = rail.vector(body.get_coms()[0])
    mass = float(body.get_masses().numpy().reshape(-1)[0])
    world = rail.point(p,q,com)
    free,force,dead = request(arm,p[1],v[1],mass,target,prior)
    return dict(frame=frame,p=p,q=q,v=v,com_local=com,mass_kg=mass,target=target,world=world,
                free_N=free,force_N=force,inside=dead)


def acquire_run(folder,arm,inputs,app):
    import inspect
    import carb.settings
    import omni.timeline
    from isaacsim.core.experimental.prims import RigidPrim
    from isaacsim.core.simulation_manager import SimulationManager as sm, SimulationEvent
    import isaacsim.core.experimental.utils.stage as stages
    from pxr import Sdf,UsdPhysics,PhysxSchema

    check(sha(Path(inspect.getfile(RigidPrim)))==ref.API,'Changed force API')
    timeline_api = omni.timeline.get_timeline_interface()
    stage = stages.create_new_stage()
    stages.set_stage_units(meters_per_unit=1)
    layer = Sdf.Layer.FindOrOpen(str(ref.ORIGINAL/'scene.usda'))
    check(Sdf.CopySpec(layer,'/World',stage.GetRootLayer(),'/World'),'No commissioned station')
    UsdPhysics.Scene.Define(stage,'/PhysicsScene')
    scene = PhysxSchema.PhysxSceneAPI.Apply(stage.GetPrimAtPath('/PhysicsScene'))
    scene.CreateSolverTypeAttr('TGS').Set('TGS')
    rb = PhysxSchema.PhysxRigidBodyAPI.Apply(stage.GetPrimAtPath('/World/Catch_B'))
    pos_iter = rb.CreateSolverPositionIterationCountAttr(32)
    vel_iter = rb.CreateSolverVelocityIterationCountAttr(8)
    drive = UsdPhysics.DriveAPI.Get(stage.GetPrimAtPath('/World/Rail_B'),'linear')
    pos,vel = drive.GetTargetPositionAttr(),drive.CreateTargetVelocityAttr(0.)
    k,d = drive.GetStiffnessAttr(),drive.GetDampingAttr()
    check([k.Get(),d.Get(),drive.GetMaxForceAttr().Get()]==[5000.,100.,15.],'Uncommissioned hardware')
    k.Set(0.)
    d.Set(0.)
    body = RigidPrim(['/World/Catch_B'])
    sm.setup_simulation(dt=DT,device='cpu')
    scene.CreateTimeStepsPerSecondAttr(120).Set(120)
    stage.GetRootLayer().Export(str(folder/'scene.usda'))
    timeline_api.play()
    for _ in range(8):
        app.update()
    carb.settings.get_settings().set_bool('/app/player/playSimulations',False)
    check(sm.get_active_physics_engine()=='physx' and scene.GetSolverTypeAttr().Get()=='TGS'
          and body.is_physics_tensor_entity_valid(),'Wrong physics')
    pre,post = [],[]
    sm.register_callback(lambda step,ctx:pre.append(float(step)),SimulationEvent.PHYSICS_PRE_STEP)
    sm.register_callback(lambda step,ctx:post.append(float(step)),SimulationEvent.PHYSICS_POST_STEP)
    clock = dict(reported_dt=sm.get_physics_dt(),scene_dts=[s.get_dt() for s in sm.get_physics_scenes()],
                 author_hz=scene.GetTimeStepsPerSecondAttr().Get(),iterations=[pos_iter.Get(),vel_iter.Get()])
    write(folder/'clock.json',clock)
    check(clock==dict(reported_dt=DT,scene_dts=[DT],author_hz=120,iterations=[32,8]),'Clock or iterations')
    start,origin = sm.get_simulation_time(),sm.get_num_physics_steps()
    stock = [0.,0.,0.]
    targets = inputs['targets']
    with ((folder/'forces.jsonl').open('x',encoding='utf8',buffering=1,newline='\n') as forces,
          (folder/'frames.jsonl').open('x',encoding='utf8',buffering=1,newline='\n') as frames):
        for n,target in enumerate(targets):
            pre.clear()
            post.clear()
            if n:
                pos.Set(target)
                check(pos.Get()==target and vel.Get()==k.Get()==d.Get()==0. and
                      [pos_iter.Get(),vel_iter.Get()]==[32,8],'Actuator or solver drift')
                cmd = command(body,arm,n,target,targets[n-1])
                forces.write(json.dumps(cmd,allow_nan=False,separators=(',',':'))+'\n')
                body.apply_forces_and_torques_at_pos(forces=[[0.,cmd['force_N'],0.]],
                                                     positions=[cmd['world']],indices=[0],local_frame=False)
                sm.step()
            t = sm.get_simulation_time()-start
            steps = sm.get_num_physics_steps()-origin
            p,q = map(rail.vector,body.get_world_poses())
            v,omega = map(rail.vector,body.get_velocities())
            check(steps==n and abs(t-n*DT)<=1e-6 and pre==post==([rail.f32(DT)] if n else []),'Clock drift')
            check(math.hypot(*v)<=.35 and abs(q[0])>.9999,'Velocity or rotation')
            if FILL<=n<=BACK or n>=HOME:
                seat = -.75 if n<=BACK else -1.02
                check(math.dist(p,(3.15,seat,.92))<=.002 and math.hypot(*v)<=.005,'Lost seat')
            mass = float(body.get_masses().numpy().reshape(-1)[0])
            check(abs(mass-.12-stock[0])<=2e-6,'Unexplained mass')
            receipt = inputs['mirrors'].get(n)
            shift = 0.
            if receipt:
                stock = receipt['contents']
                mass_new,com,inertia = props(stock[0],receipt['density'])
                body.set_masses([[mass_new]],indices=[0])
                body.set_coms([com],indices=[0])
                body.set_inertias([inertia],indices=[0])
                shift = math.dist(rail.vector(body.get_world_poses()[0]),p)
                check(shift<=1e-6,'Mirror moved body')
            after = float(body.get_masses().numpy().reshape(-1)[0])
            check(abs(after-.12-stock[0])<=2e-6,'Mirror mass')
            row = dict(frame=n,time_s=t,steps=steps,p=p,q=q,v=v,omega=omega,target=pos.Get(),
                       pre=pre,post=post,mass_kg=mass,post_mass_kg=after,contents=stock,
                       mirror=receipt,shift=shift)
            frames.write(json.dumps(row,allow_nan=False,separators=(',',':'))+'\n')
    timeline_api.pause()
    return {name:sha(folder/name) for name in ('forces.jsonl','frames.jsonl','clock.json','scene.usda')}


def acquire(folder,arm,inputs):
    check(os.environ.get('S1_DWELL_LOCK_HELD')=='1','Use the exclusive launch sequence in the protocol')
    dest = folder/arm
    dest.mkdir()
    app = None
    receipt = dict(arm=arm,complete=False,registration=sha(folder/'protocol.json'),
                   whole_testbed_qualified=False,live_wet=False,customer_release=False)
    try:
        os.environ.update(OMNI_KIT_ACCEPT_EULA='YES',KMP_DUPLICATE_LIB_OK='TRUE')
        from isaacsim import SimulationApp
        app = SimulationApp({'headless':True,'renderer':'RayTracedLighting','width':640,'height':480,
                             'enable_crashreporter':False,'fast_shutdown':True})
        receipt.update(files=acquire_run(dest,arm,inputs,app),complete=True)
    except BaseException as exc:
        receipt['failure'] = repr(exc)
        traceback.print_exc()
    finally:
        write(dest/'result.json',receipt)
        print(json.dumps(receipt),flush=True)
        if app is not None:
            app.close(exit_code=0 if receipt['complete'] else 1)
    if not receipt['complete']:
        raise SystemExit(1)

def parked(rows):
    """Maximum signed integration error over every prefix of the parked period."""
    check(rows[0]['frame']==CLEAR and len(rows)==END-CLEAR+1,'Dwell horizon')
    first = rows[0]
    worst = right = trap = total = 0.
    breach = None
    nz = 0
    for i,(a,b) in enumerate(zip(rows,rows[1:]),1):
        check(b['frame']==a['frame']+1 and b['target']==0.,'Unbound dwell')
        delta = b['p'][1]-first['p'][1]
        v = b['v'][1]
        right += v/120.
        trap += (a['v'][1]+v)/240.
        nz += int(v!=0.)
        total += abs(v)/120.
        worst = max(worst,abs(right-delta),abs(trap-delta))
        if worst>.002 and breach is None:
            breach = CLEAR+i
    return dict(samples=len(rows)-1,nonzero_steps=nz,first_breach=breach,
                displacement_m=rows[-1]['p'][1]-first['p'][1],signed_right_m=right,
                signed_trapezoid_m=trap,absolute_integral_m=total,peak_error_m=worst,
                passed=breach is None)


def force_check(cmd,arm,prev,cur,com):
    """Reconstruct force using a separate end-velocity solve."""
    check(cmd['frame']==cur['frame']==prev['frame']+1 and cmd['target']==cur['target']
          and cmd['mass_kg']==cur['mass_kg']==prev['post_mass_kg']
          and math.dist(cmd['com_local'],com)<=1e-6 and cmd['q']==prev['q']
          and cmd['v']==prev['v'] and math.dist(cmd['p'],prev['p'])<=(1e-6 if prev['mirror'] else 0.),
          'Unobserved change before force application')
    expected = [rail.f32(p+sum(x*y for x,y in zip(row,cmd['com_local'],strict=True)))
                for p,row in zip(cmd['p'],ref.reader.rotation(cmd['q']),strict=True)]
    check(cmd['world']==expected,'Force point disagrees with COM')
    x = cmd['p'][1]-rail.BASE_Y
    goal = cur['target']
    active = (arm=='band' and prev['target']==goal and goal in (0.,rail.f32(.27))
              and abs(x-goal)<=LIMIT)
    check(cmd['inside'] is active,'Inconsistent deadband')
    gain = 0 if active else 5000.
    v0 = prev['v'][1]
    m = prev['post_mass_kg']
    v1 = (m*v0+DT*gain*(goal-x))/(m+DT*100.+DT*DT*gain)
    raw = m*(v1-v0)/DT
    check(abs(cmd['free_N']-raw)<1e-10 and
          cmd['force_N']==rail.f32(min(15.,max(-15.,cmd['free_N']))) and abs(cmd['force_N'])<=15.,
          'Actuation request differs')
    if all(.002 < row['p'][1]-rail.BASE_Y < .268 for row in (prev,cur)):
        return abs(m*(cur['v'][1]-v0)*120-cmd['force_N'])
    return None


def verify_stage(text):
    # Compare all remaining layer bytes with the certified TGS point fixture.
    lines = text.splitlines(keepends=True)
    for key,value in [('solverPositionIterationCount',32),('solverVelocityIterationCount',8)]:
        matches = [l for l in lines if 'physxRigidBody:'+key+' =' in l]
        check(len(matches)==1 and matches[0].strip().split()[-1]==str(value),'Iteration override')
        lines.remove(matches[0])
    check(''.join(lines)==ref.scene('point'),'Fixture or point actuator changed')


def review_arm(folder,arm,inputs):
    dest = folder/arm
    result = read(dest/'result.json')
    check(result['complete'] is True and result['arm']==arm and
          result['registration']==sha(folder/'protocol.json') and not result['whole_testbed_qualified']
          and not result['live_wet'] and not result['customer_release'],'Incomplete acquisition')
    names = ('forces.jsonl','frames.jsonl','clock.json','scene.usda')
    check(result['files']=={name:sha(dest/name) for name in names},'Changed trajectory or clock')
    verify_stage((dest/'scene.usda').read_text(encoding='utf8'))
    check(read(dest/'clock.json')==dict(reported_dt=DT,scene_dts=[DT],author_hz=120,iterations=[32,8]),
          'Wrong physical assignment')
    rows = list(ref.reader.lines(dest/'frames.jsonl'))
    check(len(rows)==END+1,'Wrong frame count')
    samples = ref.reader.lines(dest/'forces.jsonl')
    previous = None
    fd_last = None
    load = [0.,0.,0.]
    com = props(0.,1000.)[1]
    peak_force = peak_speed = peak_gap = peak_stopped = peak_inertia = max_accel = 0.
    maximum_load = 0.
    interior = [[],[]]
    inside = count = clipped = 0
    gaps,bounds = {},{}
    fixed = ref.station(read(ref.base.CONFIG))
    for n,row in enumerate(rows):
        check(row['frame']==n==row['steps'] and row['target']==inputs['targets'][n]
              and abs(row['time_s']-n/120)<=1e-6 and row['pre']==row['post']==([rail.f32(DT)] if n else []),
              'Wrong clock, target or callbacks')
        receipt = inputs['mirrors'].get(n)
        check(row['mirror']==receipt and abs(row['mass_kg']-.12-load[0])<=2e-6
              and 0<=row['shift']<=(1e-6 if receipt else 0.),'Incorrect mirror state')
        p,v = row['p'],row['v']
        check(abs(p[0]-3.15)<=2e-6 and abs(p[2]-.92)<=2e-6 and -1.020002<=p[1]<=-.749998
              and math.hypot(v[0],v[2])<1e-4 and math.hypot(*row['omega'])<1e-4,'Off prismatic axis')
        filled = FILL<=n<=BACK
        bounds = ref.reader.check_geometry(p,row['q'],fixed,filled,bounds,gaps)
        halted = n<=FIRST or filled or n>=HOME
        if halted:
            drift = math.dist(p,(3.15,-.75 if filled else -1.02,.92))
            peak_stopped = max(peak_stopped,drift)
            check(drift<=.002 and math.hypot(*v)<=.005,'Stopped state')
        if n:
            cmd = next(samples)
            err = force_check(cmd,arm,previous,row,com)
            inside += int(cmd['inside'])
            clipped += int(abs(cmd['free_N'])>15.)
            peak_force = max(peak_force,abs(cmd['force_N']))
            if err is not None:
                interior[int(n>BACK)].append(err)
            fd = (p[1]-previous['p'][1])*120
            speed = math.dist(p,previous['p'])*120
            check(not halted or speed<=.005,'Unsteady seat')
            if not halted:
                sign = 1 if n<FILL else -1
                check(sign*fd>=-.005 and sign*v[1]>=-.005,'Wrong direction')
            peak_speed = max(peak_speed,speed,math.hypot(*v))
            peak_gap = max(peak_gap,abs(fd-v[1]))
            acceleration = 120*max(abs(v[1]-previous['v'][1]), abs(fd-fd_last) if fd_last is not None else 0.)
            peak_inertia = max(peak_inertia,acceleration*row['mass_kg'])
            if load[0]>0:
                max_accel = max(max_accel,acceleration)
            fd_last = fd
        if receipt:
            count += 1
            load = receipt['contents']
            maximum_load = max(maximum_load,load[0])
            com = props(load[0],receipt['density'])[1]
        check(row['contents']==load and abs(row['post_mass_kg']-.12-load[0])<=2e-6
              and (n<CLEAR or load[0]==.02),'Different post-mirror load')
        previous = row
    check(next(samples,None) is None and count==245 and (inside>0)==(arm=='band'),'Incomplete controls')
    check(all(interior) and peak_speed<=.35 and peak_inertia<=15. and peak_force<=15.,'Physical envelope')
    freeboard = ref.reader.freeboard(maximum_load,max_accel)
    check(freeboard>0,'Insufficient quasi-static margin')
    sections = {k:ref.compare.segment(rows,*ij) for k,ij in WINDOWS.items()}
    for key,travel in [('index',.27),('retract',-.27)]:
        check(abs(sections[key]['displacement_m']-travel)<=.002,'Missing travel')
    travel_ok = all(m['integral_error_m']<=.002 and m['trapezoid_error_m']<=.002 and
                    m['max_speed_gap_m_s']<=.005 for k,m in sections.items() if k!='cleared_hold')
    rest = parked(rows[CLEAR:])
    impulse = [max(x) for x in interior]
    return rows,dict(arm=arm,receipt=sha(dest/'result.json'),steps=END,mirrors=count,heel_kg=load[0],
                     windows=sections,post_clearance=rest,travel_passed=travel_ok,force_clipped=clipped,
                     peak_stopped_error_m=peak_stopped,max_request_N=peak_force,max_measured_speed_m_s=peak_speed,
                     peak_inertial_demand_N=peak_inertia,interior_steps=list(map(len,interior)),
                     max_force_residual_N=impulse,inside_band_steps=inside,quasi_static_freeboard_m=freeboard,
                     peak_gap_m_s=peak_gap,pass_motion_and_force=bool(travel_ok and peak_gap<=.005 and max(impulse)<=.001),
                     all_checks=bool(travel_ok and peak_gap<=.005 and max(impulse)<=.001 and rest['passed']))


def compare(rows,other):
    return dict(steps=len(rows)-1,first_difference=next((i for i,(x,y) in enumerate(zip(rows,other,strict=True))
                if x['p']!=y['p'] or x['v']!=y['v']),None),
                max_dy_m=max(abs(x['p'][1]-y['p'][1]) for x,y in zip(rows,other,strict=True)),
                max_dv_m_s=max(abs(x['v'][1]-y['v'][1]) for x,y in zip(rows,other,strict=True)))


def review(folder,inputs,source):
    point,baseline = review_arm(folder,'point',inputs)
    band,candidate = review_arm(folder,'band',inputs)
    check(all(x['target']==y['target'] and x['mirror']==y['mirror'] and x['contents']==y['contents']
              and x['mass_kg']==y['mass_kg'] and x['post_mass_kg']==y['post_mass_kg']
              for x,y in zip(point,band,strict=True)),'Unmatched target or measured loading')
    same_input = sha(folder/'point/scene.usda')==sha(folder/'band/scene.usda')
    check(same_input,'Different authored scenes')
    reproduced = baseline['pass_motion_and_force'] and not baseline['post_clearance']['passed']
    return dict(verified=True,protocol=sha(folder/'protocol.json'),baseline=baseline,candidate=candidate,
                differences=compare(point,band),point_vs_plant02_first_31s=compare(point[:CUT+1],source),
                baseline_dwell_failure_reproduced=reproduced,component_candidate=reproduced and candidate['all_checks'],
                production_substitution=False,whole_testbed_qualified=False,formal_rank=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation',choices=('register','acquire','review','check'))
    parser.add_argument('folder',type=Path)
    parser.add_argument('arm',nargs='?',choices=ARMS)
    args = parser.parse_args()
    folder = args.folder.resolve()
    check(folder.parent==POOL.resolve() and folder.name.startswith('dwell') and folder.name.isidentifier()
          and (args.arm is not None)==(args.operation=='acquire'),'Expected an isolated dwell study')
    protocol,inputs,original = definition()
    if args.operation=='register':
        folder.mkdir()
        write(folder/'inputs.json',inputs)
        protocol['serialized_inputs_sha256'] = sha(folder/'inputs.json')
        write(folder/'protocol.json',protocol)
        print('Registered',sha(folder/'protocol.json'),len(inputs['mirrors']),END)
        return
    protocol['serialized_inputs_sha256'] = sha(folder/'inputs.json')
    check(read(folder/'protocol.json')==protocol and json.loads(json.dumps(inputs))==read(folder/'inputs.json'),
          'Changed protocol or replay input')
    if args.operation=='acquire':
        acquire(folder,args.arm,inputs)
    elif args.operation=='check':
        print('Verified frozen registration',sha(folder/'protocol.json'))
    else:
        with (folder/'review.json').open('x',encoding='utf8',newline='\n') as out:
            try:
                result = review(folder,inputs,original)
            except Exception as exc:
                json.dump(dict(verified=False,reason=repr(exc),reader=sha(Path(__file__))),out)
                raise
            json.dump(result,out,allow_nan=False,indent=2)
            out.write('\n')
        print(result['verified'],result['baseline_dwell_failure_reproduced'],result['component_candidate'])


if __name__=='__main__':
    main()
