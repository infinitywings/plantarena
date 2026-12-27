"""Render an existing S1 run with Isaac RTX, without starting the timeline."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys
import time
import math

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--run', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--movie', action='store_true')
args = parser.parse_args()
out = args.output.resolve()
run = args.run.resolve()
out.mkdir(exist_ok=False,parents=True)
from isaacsim import SimulationApp
app = SimulationApp({'headless':True,'renderer':'RayTracedLighting','width':1600,'height':900,
                     'enable_crashreporter':False,'fast_shutdown':True})
import omni.timeline
import isaacsim.core.experimental.utils.stage as stage_utils
from isaacsim.core.rendering_manager import ViewportManager
from omni.kit.viewport.utility import capture_viewport_to_file,get_active_viewport
from pxr import Gf,Sdf,Usd,UsdGeom,UsdLux
from sim.materialflow.wet_display import NativeRows,WetLine,EYE,TARGET,package_height,COLORS

def pose(path, p, q=None):
    prim = stage.GetPrimAtPath(path)
    if not prim or not prim.GetAttribute('xformOp:translate'):
        raise ValueError(f'Missing pose {path}')
    attr=prim.GetAttribute('xformOp:translate')
    attr.Set((Gf.Vec3d if attr.GetTypeName()==Sdf.ValueTypeNames.Double3 else Gf.Vec3f)(*p))
    if q and prim.GetAttribute('xformOp:orient'):
        prim.GetAttribute('xformOp:orient').Set(Gf.Quatf(q) if isinstance(q,Gf.Quatd) else Gf.Quatf(*q))
    UsdGeom.Imageable(prim).MakeVisible()

def show(path, visible):
    prim=stage.GetPrimAtPath(path)
    if prim:
        prim.CreateAttribute('visibility', Sdf.ValueTypeNames.Token).Set('inherited' if visible else 'invisible')

def robot_links(robot):
    """Forward kinematics from the asset's own joint frames, checked at the measured flange."""
    root='/World/RobotMount/UR10/'
    chain=('shoulder_pan','shoulder_lift','elbow','wrist_1','wrist_2','wrist_3')
    mat=Gf.Matrix4d(1)
    for name,theta in zip(chain,robot['joints']):
        joint=stage.GetPrimAtPath(root+'joints/'+name+'_joint')
        def anchor(i):
            anchor_q=joint.GetAttribute('physics:localRot'+i).Get()
            anchor_p=joint.GetAttribute('physics:localPos'+i).Get()
            return Gf.Matrix4d(Gf.Rotation(Gf.Quatd(anchor_q)),Gf.Vec3d(anchor_p))
        axis={'X':(1,0,0),'Y':(0,1,0),'Z':(0,0,1)}[joint.GetAttribute('physics:axis').Get()]
        motion=Gf.Matrix4d(1).SetRotate(Gf.Rotation(Gf.Vec3d(*axis),math.degrees(theta)))
        mat=anchor('1').GetInverse()*motion*anchor('0')*mat
        body=joint.GetRelationship('physics:body1').GetTargets()[0]
        pose(body,mat.ExtractTranslation(),mat.ExtractRotationQuat())
        joint.GetAttribute('state:angular:physics:position').Set(math.degrees(theta))
    measured=robot['flange']['p']
    calc=mat.ExtractTranslation()+Gf.Vec3d(0,0,.68)
    if math.dist(calc,measured)>.001:
        raise ValueError(f'Inconsistent flange {calc} vs {measured}')
    pose(root+'ee_link',mat.ExtractTranslation(),mat.ExtractRotationQuat())

def restore(r):
    for name, item in r['items'].items():
        pose(item['body_path'],item['position_world_m'],item['orientation_wxyz'])
        path=item['body_path']+'/LiquidVisual'
        height=package_height(r,name)
        show(path,height>1e-8)
        if height>1e-8:
            prim=stage.GetPrimAtPath(path)
            prim.GetAttribute('xformOp:translate').Set(Gf.Vec3d(0,0,-.038+height/2))
            prim.GetAttribute('xformOp:scale').Set(Gf.Vec3f(.156,.116,height))
            prim.GetAttribute('primvars:displayColor').Set([Gf.Vec3f(*COLORS[name[0]])])
    for name,p in r['mechanism_positions_m'].items():
        pose('/World/Mechanisms/'+name,p)
        if name.startswith('Jaw'):
            pose('/World/Mechanisms/'+name.replace('_','Roller_'),p)
    for lane in 'AB':
        for group in ['lids','mechanisms']:
            for name,a in r['capper'][lane][group].items():
                if group=='lids' and not -2.5 < a['p'][1] < 3.5:
                    continue
                path=f'/World/Capper_{lane}/{group.capitalize()}/'
                pose(path+name,a['p'],a['q'])
                if name in ('GuideMinus','GuidePlus'):
                    pose(f'/World/Capper_{lane}/'+name.replace('Guide','GuideRoller'),a['p'])
    tool=r['robot']['tool']
    for name,a in zip(('Carrier','JawMinus','JawPlus'),[tool['carrier'],*tool['jaws']]):
        pose('/World/BodyGripper/'+name,a['p'],a['q'])
    robot_links(r['robot'])
    # This clip ends before the first pick, with the arm parked throughout.
    if max(abs(a-b) for a,b in zip(r['robot']['joints'],[-1.5708,-1.5708,-1.5708,-1.5708,1.5708,0]))>.002:
        raise ValueError('Outside the parked-arm replay interval')

def schedule():
    if not args.movie:
        return [('process',1150.),('plant',19.9),('plant',36.),('filler',36.),('filler',60.),('filler',76.)]
    return ([('process',round(t*20.,1)) for t in range(147)]
            +[('plant',round(.1+.6*t,1)) for t in range(61)]
            +[('filler',round(36.3+.4*t,1)) for t in range(111)])

def capture(path):
    if omni.timeline.get_timeline_interface().is_playing():
        raise RuntimeError('Playback must remain stopped')
    app.run_coroutine(capture_viewport_to_file(get_active_viewport(),str(path)).wait_for_result(completion_frames=3))
    deadline=time.monotonic()+15
    while time.monotonic()<deadline:
        try:
            data=path.read_bytes()
            if data.endswith(b'IEND\xaeB\x60\x82'):
                return hashlib.sha256(data).hexdigest()
        except (FileNotFoundError,PermissionError):
            pass
        app.update()
    raise TimeoutError(path)

def render():
    global stage
    stage=stage_utils.create_new_stage()
    UsdGeom.SetStageUpAxis(stage,'Z')
    UsdGeom.SetStageMetersPerUnit(stage,1.)
    # Only the world prim, no ROS graph, simulation scene or saved render settings.
    source=Sdf.Layer.OpenAsAnonymous(str(run/'packaging.usda'))
    if not Sdf.CopySpec(source,'/World',stage.GetRootLayer(),'/World'):
        raise RuntimeError('Missing S1 scene')
    if stage.GetPrimAtPath('/World/WetLine'):
        stage.RemovePrim('/World/WetLine')
    for path in ['/World/BoundarySupply','/World/Bodies','/World/Capper_A/Lids','/World/Capper_B/Lids']:
        for ch in stage.GetPrimAtPath(path).GetChildren():
            show(ch.GetPath(),False)
    rows=NativeRows(run)
    view=WetLine(stage)
    stage.GetPrimAtPath('/World/Light').GetAttribute('inputs:intensity').Set(440.)
    key=UsdLux.DistantLight.Define(stage,'/Studio/Key')
    key.CreateIntensityAttr(1250.)
    key.CreateAngleAttr(3.)
    key.AddRotateXYZOp().Set(Gf.Vec3f(33,-36,-12))
    floor=UsdGeom.Cube.Define(stage,'/Studio/Ground')
    floor.CreateSizeAttr(1.)
    floor.AddTranslateOp().Set(Gf.Vec3d(0,0,-.15))
    floor.AddScaleOp().Set(Gf.Vec3f(2000,2000,.10))
    floor.CreateDisplayColorAttr([(.058,.088,.135)])
    import carb.settings
    carb.settings.get_settings().set('/app/viewport/grid/enabled',False)
    get_active_viewport().display_options=0
    cams={'plant':(EYE,TARGET),'process':([5.98,-7.43,5.54],[5.95,1.36,2.60]),
          'filler':([4.21,-1.86,1.81],[3.165,-.54,1.06])}
    log=json.loads((run/'native_line/result.json').read_text())['controller_log']
    records=[]
    previous=None
    dry_geometry=[p.GetPath() for p in stage.Traverse() if p.IsA(UsdGeom.Gprim)
                  and str(p.GetPath()).startswith('/World/') and not str(p.GetPath()).startswith(('/World/WetLine/','/World/Floor'))]
    with gzip.open(run/'trace.jsonl.gz','rt',encoding='utf-8') as trace:
        r=None
        for index,(cam,stamp) in enumerate(schedule()):
            process=cam=='process'
            if previous!=cam:
                if process or previous=='process':
                    for path in dry_geometry:
                        if process:
                            stage.GetPrimAtPath(path).GetAttribute('visibility').Set('invisible',Usd.TimeCode.Default())
                        else:
                            prior=source.GetAttributeAtPath(path.AppendProperty('visibility'))
                            show(path, not prior or prior.default!='invisible')
                    for path in ['/World/BoundarySupply','/World/Bodies','/World/Capper_A/Lids','/World/Capper_B/Lids']:
                        for ch in stage.GetPrimAtPath(path).GetChildren():
                            show(ch.GetPath(),False)
                    show('/World/WetLine/ConveyorFrames',not process)
                eye,target=cams[cam]
                ViewportManager.set_camera_view('/OmniverseKit_Persp',eye=eye,target=target)
            if process:
                row=rows.read(stamp)
            else:
                while not r or r['sim_s']<stamp-1e-6:
                    r=json.loads(next(trace))
                assert abs(stamp-r['sim_s'])<1e-6
                row=rows.coupled(r)
                restore(r)
            view.update(row,r)
            if not process:
                for lane in 'AB':
                    if abs(row[f"line[{1 if lane=='A' else 2}].receiver.mass"]-r['wet'][lane]['bufferMass'])>1e-6:
                        raise ValueError('Receiver does not match archived frame')
            for _ in range(32 if previous!=cam else (7 if cam=='plant' else 3)):
                app.update()
            previous=cam
            if not process and not any(p.IsA(UsdGeom.Mesh) for p in Usd.PrimRange(stage.GetPrimAtPath('/World/RobotMount/UR10'),Usd.TraverseInstanceProxies())):
                raise ValueError('Missing referenced UR10 geometry')
            path=out/f'{index:04d}.png'
            sha=capture(path)
            record={'index':index,'camera':cam,'native_s':row['time'],'packaging_s':None if process else r['sim_s'],
                    'sha256':sha,'file':path.name}
            for i,lane in enumerate('AB',1):
                phase=[e['to'] for e in log if e.get('line')==i and 'to' in e and e['time_s']<=row['time']+1e-6]
                record[lane]={'phase':phase[-1] if phase else 'wait','reactor_c':row[f'reactorTemperature[{i}]']-273.15,
                              'receiver_kg':row[f'line[{i}].receiver.mass'],
                              'received_kg':None if process else r['contents']['items'][lane+'000'][0],
                              'flow_kg_s':None if process else r['wet'][lane]['nozzleFlow']}
            if (not args.movie and index==2) or (args.movie and index==207):
                stage.GetRootLayer().Export(str(out/'s1_with_wet.usdc'))
            records.append(record)
            with (out/'frames.jsonl').open('a') as f:
                print(json.dumps(record,allow_nan=False),file=f)
            if index%10==0 or not args.movie:print('S1 frame',index,cam,stamp,flush=True)
    rows.close()
    (out/'replay.json').write_text(json.dumps({'run':str(run),'frames':records,'cameras':cams,
        'join_s':rows.offset,'mode':'S1 recorded states, static parked robot, stopped timeline'},indent=2))
    print('S1_REPLAY_COMPLETE',len(records),flush=True)

try:
    render()
except BaseException:
    import traceback
    (out/'error.txt').write_text(traceback.format_exc())
    traceback.print_exc()
    raise
finally:
    app.close()
