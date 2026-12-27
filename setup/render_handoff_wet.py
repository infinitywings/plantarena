"""Render the saved handoff display in a fresh paused stage. No control graph."""
import argparse
import json
from pathlib import Path
import sys
import traceback
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
ap=argparse.ArgumentParser()
ap.add_argument('--run',type=Path,required=True)
ap.add_argument('--output',type=Path,required=True)
args=ap.parse_args()
out=args.output.resolve()
out.mkdir(parents=True,exist_ok=False)
from isaacsim import SimulationApp
app=SimulationApp({'headless':True,'width':1600,'height':900,'enable_crashreporter':False,'fast_shutdown':True})
from isaacsim.core.rendering_manager import ViewportManager
import isaacsim.core.experimental.utils.stage as stages
from omni.kit.viewport.utility import capture_viewport_to_file,get_active_viewport
from sim.robotcell.wet_display import EYE,TARGET,prepare_viewport
from pxr import UsdGeom,UsdLux,Sdf

try:
    stage=stages.create_new_stage()
    UsdGeom.SetStageUpAxis(stage,'Z')
    UsdGeom.SetStageMetersPerUnit(stage,1.)
    for name,src in [('initial','cell.usda'),('final','cell_final.usda')]:
        layer=Sdf.Layer.OpenAsAnonymous(str(args.run/'server'/src))
        Sdf.CopySpec(layer,'/World',stage.GetRootLayer(),'/World')
        for _ in range(10):app.update()
        lights={str(p.GetPath()):p.GetAttribute('inputs:intensity').Get()
                for p in stage.Traverse() if p.HasAPI(UsdLux.LightAPI)}
        print(lights,flush=True)
        prepare_viewport(stage)
        ViewportManager.set_camera_view('/OmniverseKit_Persp',eye=EYE,target=TARGET)
        for _ in range(40):app.update()
        tag=stage.GetPrimAtPath('/World/WetLine').GetCustomDataByKey('nativeSeconds')
        path=out/(name+'.png')
        app.run_coroutine(capture_viewport_to_file(get_active_viewport(),str(path)).wait_for_result(completion_frames=5))
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            try:
                if path.read_bytes().endswith(b'IEND\xaeB\x60\x82'):break
            except (FileNotFoundError,PermissionError):
                pass
            app.update()
        else:
            raise RuntimeError('No complete capture')
        (out/(name+'.json')).write_text(json.dumps(dict(lights=lights,source=src,plant_s=tag)))
except BaseException:
    (out/'error.txt').write_text(traceback.format_exc())
    raise
finally:
    app.close()
