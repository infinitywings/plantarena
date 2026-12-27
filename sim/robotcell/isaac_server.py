# SPDX-License-Identifier: Apache-2.0
# Controller bootstrap adapted from NVIDIA Isaac Sim v6.2.0
# source/standalone_examples/api/isaacsim.ros2.control/ros2_control_smoke_test.py
# Original copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# See THIRD_PARTY.md and THIRD_PARTY_LICENSES/Apache-2.0.txt.
"""Headless industrial articulation with actual ROS2 control and physical feedback."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
parser = argparse.ArgumentParser()
parser.add_argument("--config", type=Path, default=ROOT / "configs/robot/ur10_cell.json")
parser.add_argument("--controllers", type=Path, default=ROOT / "configs/robot/ur10_controllers.yaml")
parser.add_argument("--cell-config",type=Path)
parser.add_argument("--output", type=Path, required=True)
parser.add_argument("--stop-file", type=Path)
parser.add_argument("--rmw", default="rmw_zenoh_cpp")
parser.add_argument("--max-wall-seconds", type=float, default=600)
parser.add_argument("--task", choices=["integration", "tending", "plantwide", "native_factory"], default="integration")
parser.add_argument("--plant-config",type=Path,default=ROOT/"configs/robot/plantwide_robot_v1.json")
parser.add_argument("--plant-seed",type=int)
parser.add_argument("--jobs",type=int)
parser.add_argument("--fault", choices=["none", "no_grip", "pose_offset", "infeed_stopped"], default="none")
parser.add_argument("--controller",choices=["in_process","external_topics"],default="in_process")
args = parser.parse_args()
spec = json.loads(args.config.read_text())
if args.task in ("tending","plantwide","native_factory"):
    spec["asset_relative_path"] = "/Isaac/Robots_Multiphysics/UniversalRobots/ur10/ur10.usda"
os.environ.update(ROS_DOMAIN_ID=str(spec["ros_domain_id"]), RMW_IMPLEMENTATION=args.rmw, ROS_DISTRO="jazzy", OMNI_KIT_ACCEPT_EULA="YES", KMP_DUPLICATE_LIB_OK="TRUE")
args.output.mkdir(parents=True, exist_ok=False)

# The native ROS environment is already activated by Pixi. Load type-support
# DLLs before Kit starts rendering/physics worker threads.
from rclpy.type_support import check_is_valid_msg_type, check_is_valid_srv_type
from controller_manager_msgs.srv import ConfigureController, LoadController, SwitchController, UnloadController
from sensor_msgs.msg import JointState
from std_msgs.msg import String
from std_srvs.srv import SetBool, Trigger
from control_msgs.msg import JointTrajectoryControllerState
for message in (JointState, String, JointTrajectoryControllerState):
    check_is_valid_msg_type(message)
for service in (ConfigureController, LoadController, SwitchController, UnloadController, SetBool, Trigger):
    check_is_valid_srv_type(service)

from isaacsim import SimulationApp
app = SimulationApp({"headless": True, "renderer": "RayTracedLighting", "width": 1280, "height": 720, "enable_crashreporter": False})

import isaacsim.core.experimental.utils.app as app_utils
import isaacsim.core.experimental.utils.stage as stage_utils
import omni.graph.core as og
import omni.timeline
from isaacsim.core.simulation_manager import SimulationManager
from isaacsim.core.rendering_manager import ViewportManager
from isaacsim.storage.native import get_assets_root_path_async
from pxr import Gf, UsdGeom, UsdPhysics, UsdLux


def write(name, value):
    (args.output / name).write_text(json.dumps(value, indent=2, allow_nan=False), encoding="utf-8")


def main():
    node = None
    manager_registered = False
    controllers_active = False
    cell = None
    wet_display = None
    bridge = None
    synchronize_home = False
    home_released = False
    recorder = None
    timeline = omni.timeline.get_timeline_interface()
    trace = []
    controller_trace = []
    try:
        for extension in ("isaacsim.ros2.core", "isaacsim.ros2.bridge", "isaacsim.ros2.control", "isaacsim.robot.surface_gripper"):
            app_utils.enable_extension(extension)
        app.update()
        import rclpy
        from controller_manager_msgs.srv import ConfigureController, LoadController, SwitchController, UnloadController
        from isaacsim.ros2.control import Ros2ControlManager
        from isaacsim.ros2.control.bindings import _isaacsim_ros2_control as backend
        from sensor_msgs.msg import JointState
        stage = stage_utils.create_new_stage()
        stage_utils.set_stage_units(meters_per_unit=1.0)
        root = app.run_coroutine(get_assets_root_path_async())
        asset = root + spec["asset_relative_path"]
        stage_utils.add_reference_to_stage(usd_path=asset, path=spec["robot_prim"])
        if args.task in ("tending","plantwide","native_factory"):
            variants = stage.GetPrimAtPath(spec["robot_prim"]).GetVariantSets().GetVariantSet("Gripper")
            if "short_suction" not in variants.GetVariantNames():
                raise ValueError(f"Expected suction variant, available: {variants.GetVariantNames()}")
            variants.SetVariantSelection("short_suction")
            app.update()
        UsdLux.DomeLight.Define(stage, "/World/Light").CreateIntensityAttr(800.0 if args.task=='native_factory' else 1500.0)
        def box(path, xyz, scale, color):
            geom = UsdGeom.Cube.Define(stage, path)
            geom.CreateSizeAttr(1.0)
            geom.AddTranslateOp().Set(Gf.Vec3d(*xyz))
            geom.AddScaleOp().Set(Gf.Vec3d(*scale))
            geom.CreateDisplayColorAttr([Gf.Vec3f(*color)])
            UsdPhysics.CollisionAPI.Apply(geom.GetPrim())
        box("/World/Floor", (1.5, 0, -0.06) if args.task=='native_factory' else (0,0,-.06), (8, 6, .1) if args.task=='native_factory' else (4, 4, .1), (.2, .23, .27))
        if args.task == 'native_factory':
            from sim.native_factory.cell import NativeFactoryCell
            coupling=json.loads(args.plant_config.read_text())
            if args.plant_seed is not None:coupling['plant_seed']=args.plant_seed
            if args.jobs is not None:coupling['jobs']=args.jobs
            cell=NativeFactoryCell(stage,spec,args.output,args.fault,coupling_config=coupling)
        elif args.task == "plantwide":
            from sim.plantwide.robot_coupling import CoupledTendingCell
            from sim.robotcell import handoff_start
            coupling=json.loads(args.plant_config.read_text())
            synchronize_home = handoff_start.enabled(coupling)
            if synchronize_home and (args.controller != 'external_topics' or args.fault != 'none'
                                      or spec['physics_dt_s'] != 1/60 or args.plant_seed is not None
                                      or args.jobs is not None):
                raise ValueError('The registered handoff timing trial requires its original external controller and workload')
            if coupling.get('process_backend')=='openmodelica':
                from sim.processnet.robot_coupling import FactoryTendingCell
                CoupledTendingCell=FactoryTendingCell
            if args.plant_seed is not None:coupling['plant_seed']=args.plant_seed
            if args.jobs is not None:coupling['jobs']=args.jobs
            cell=CoupledTendingCell(stage,spec,args.output,args.fault,coupling_config=coupling)
            if coupling.get('process_backend')!='openmodelica' and coupling.get('show_wet_line',True):
                from sim.robotcell.wet_display import HandoffSkid,EYE,TARGET,light_handoff,prepare_viewport
                wet_display=HandoffSkid(stage,cell.plant)
                light_handoff(stage)
        elif args.task == "tending":
            from sim.robotcell.tending import TendingCell
            cell = TendingCell(stage, spec, args.output, args.fault,cell_config=json.loads(args.cell_config.read_text()) if args.cell_config else None)
        else:
            box("/World/LeftFixture", (.6, -.65, .04), (.25, .25, .08), (.18, .5, .6))
            box("/World/RightFixture", (.6, .65, .04), (.25, .25, .08), (.6, .4, .2))
        app.update()
        ViewportManager.set_camera_view("/OmniverseKit_Persp", eye=[-2.2, -3.5, 3.6] if args.task=='native_factory' else [2.6, 2.6, 1.8], target=[1.7, 0, .4] if args.task=='native_factory' else [0, 0, .6])
        if wet_display:
            prepare_viewport(stage)
            ViewportManager.set_camera_view("/OmniverseKit_Persp",eye=EYE,target=TARGET)
        keys = og.Controller.Keys
        og.Controller.edit({"graph_path": "/ROSClock", "evaluator_name": "execution"}, {
            keys.CREATE_NODES: [("Tick", "omni.graph.action.OnPlaybackTick"),
                                ("Time", "isaacsim.core.nodes.IsaacReadSimulationTime"),
                                ("Clock", "isaacsim.ros2.bridge.ROS2PublishClock")],
            keys.CONNECT: [("Tick.outputs:tick", "Clock.inputs:execIn"), ("Time.outputs:simulationTime", "Clock.inputs:timeStamp")],
        })
        SimulationManager.setup_simulation(dt=spec["physics_dt_s"], device="cpu")
        rclpy.init()
        node = rclpy.create_node("cps_robotcell_sim_monitor")
        latest_controller_s=None
        def on_controller_state(msg):
            nonlocal latest_controller_s
            latest_controller_s=msg.header.stamp.sec+msg.header.stamp.nanosec*1e-9
            def point(value):
                return {"positions":list(value.positions),"velocities":list(value.velocities),"accelerations":list(value.accelerations)}
            controller_trace.append({"received_sim_s":SimulationManager.get_simulation_time(),
                "stamp_s":msg.header.stamp.sec+msg.header.stamp.nanosec*1e-9,"names":list(msg.joint_names),
                "reference":point(msg.reference),"feedback":point(msg.feedback),"error":point(msg.error),"output":point(msg.output)})
        node.create_subscription(JointTrajectoryControllerState,f'/{spec["ros_namespace"]}/arm_controller/controller_state',on_controller_state,10)
        def on_state(msg):
            trace.append({"stamp_s": msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9,
                          "names": list(msg.name), "positions": list(msg.position), "velocities": list(msg.velocity)})
        if args.controller=="in_process":
            node.create_subscription(JointState, f'/{spec["ros_namespace"]}/joint_states', on_state, 10)
        def tick():
            nonlocal home_released
            for _ in range(4):rclpy.spin_once(node, timeout_sec=0)
            # The external controller follows /clock. If its ROS executor stalls,
            # let it catch up in wall time before advancing another physics step.
            # Both feedback and the hardware command must be recent.
            if bridge and bridge.drive_filter and bridge.commands and latest_controller_s is not None:
                now=SimulationManager.get_simulation_time()
                limit=3*spec['physics_dt_s']+1e-8
                command_time=bridge.command_trace[-1]['received_sim_s']
                def lagging():
                    return now-min(latest_controller_s,bridge.command_trace[-1]['received_sim_s'])>limit
                if lagging() and not (args.output.parent/'control_stop').exists():
                    began=time.monotonic()
                    stamp=latest_controller_s
                    while lagging() and not (args.output.parent/'control_stop').exists():
                        if time.monotonic()-began>15:
                            raise TimeoutError('No fresh ROS2 controller update on the paused simulation clock')
                        rclpy.spin_once(node,timeout_sec=.01)
                    bridge.clock_waits.append({'time_s':now,'previous_controller_s':stamp,
                        'previous_command_s':command_time,'wall_wait_s':time.monotonic()-began})
            app.update()
            if bridge and timeline.is_playing():bridge.step()
            if cell and timeline.is_playing():
                cell.step()
                if synchronize_home and not home_released and bridge is not None:
                    now=SimulationManager.get_simulation_time
                    if handoff_start.tick(now()) >= handoff_start.TICK:
                        state=cell.state()
                        # Resend the one measured state to a late subscriber.
                        # This adds no physics step or participant release.
                        def resend():
                            cell.publisher.publish(String(data=json.dumps(state)))
                        handoff_start.gate(args.output,state,now,lambda:rclpy.spin_once(node,timeout_sec=.01),
                                           resend,controller_trace,bridge.command_trace)
                        home_released=True
                if wet_display:wet_display.refresh()
            if recorder and timeline.is_playing():recorder.step()
        def wait(predicate, seconds=60):
            deadline = time.monotonic() + seconds
            while not predicate() and time.monotonic() < deadline:
                tick()
            if not predicate():
                raise TimeoutError("Simulator/ROS2 startup condition timed out")
        timeline.play()
        for _ in range(5):
            app.update()
        if args.controller=="in_process":wait(backend.is_ready)
        timeline.pause()
        if cell:
            cell.initialize_robot()
        for _ in range(2):
            app.update()
        if args.controller=="in_process":
            rc = Ros2ControlManager.setup(spec["robot_prim"], str(args.controllers.resolve()), namespace=spec["ros_namespace"])
            if rc != 0:
                raise RuntimeError(f"Controller Manager setup returned {rc}")
            manager_registered = True
        timeline.play()
        cm = f'/{spec["ros_namespace"]}/controller_manager'
        def call(kind, service, request):
            client = node.create_client(kind, cm + "/" + service)
            wait(client.service_is_ready)
            future = client.call_async(request)
            wait(future.done)
            response = future.result()
            node.destroy_client(client)
            if response is None or not response.ok:
                raise RuntimeError(f"Controller service failed: {service}: {response}")
        if args.controller=="in_process":
            for controller in ("joint_state_broadcaster", "arm_controller"):
                call(LoadController, "load_controller", LoadController.Request(name=controller))
                call(ConfigureController, "configure_controller", ConfigureController.Request(name=controller))
            call(SwitchController, "switch_controller", SwitchController.Request(activate_controllers=["joint_state_broadcaster", "arm_controller"], strictness=SwitchController.Request.STRICT))
            controllers_active = True
        else:
            from sim.robotcell.topic_bridge import JointTopicBridge
            if cell is None:raise ValueError("External topics currently requires the tending cell")
            study=getattr(cell,'coupling',{}).get('handoff_study',{})
            bridge=JointTopicBridge(node,cell.robot_view,spec,trace,drive_filter=study.get('drive_filter'))
        if cell:
            cell.bind(node)
        wait(lambda: len(trace) >= 3)
        if cell:
            for _ in range(30):tick()
            cell.calibrate()
        missing = set(spec["joints"]) - set(trace[-1]["names"])
        if missing:
            raise ValueError(f"Configured joints not present: {missing}")
        stage.GetRootLayer().Export(str(args.output / "cell.usda"))
        write("asset_layers.json", [{"identifier":layer.identifier,"serialized_layer_sha256":hashlib.sha256(layer.ExportToString().encode()).hexdigest()} for layer in stage.GetUsedLayers()])
        write("ready.json", {"asset": asset, "namespace": spec["ros_namespace"], "ros_domain_id": spec["ros_domain_id"],
                             "rmw": args.rmw,"controller":args.controller, "joints": trace[-1]["names"], "physics_dt_s": spec["physics_dt_s"],
                             "config_sha256": hashlib.sha256(args.config.read_bytes()).hexdigest(),
                             "controller_config_sha256": hashlib.sha256(args.controllers.read_bytes()).hexdigest()})
        print("CPS_ROBOTCELL_READY", flush=True)
        if args.task=='native_factory' and coupling.get('record_fps',0)>0:
            from sim.native_factory.recording import LiveRecorder
            recorder=LiveRecorder(args.output,cell,coupling['record_fps'])
        deadline = time.monotonic() + args.max_wall_seconds
        while app.is_running() and time.monotonic() < deadline and not (args.stop_file and args.stop_file.exists()):
            tick()
            if args.task=='native_factory' and cell.local_time()>=coupling['max_sim_seconds']:break
        if synchronize_home and not home_released:
            raise RuntimeError('Missing handoff synchronization receipt')
        if cell:
            cell.save()
        if wet_display:
            timeline.pause()
            wet_display.refresh(force=True)
            prepare_viewport(stage)
            write("wet_display.json",wet_display.report())
            stage.GetRootLayer().Export(str(args.output / "cell_final.usda"))
            for _ in range(12):app.update()
        if args.task=='native_factory':timeline.pause()
        from omni.kit.viewport.utility import capture_viewport_to_file, get_active_viewport
        viewport = get_active_viewport()
        if viewport is not None:
            capture = capture_viewport_to_file(viewport, str(args.output / "cell.png"))
            app.run_coroutine(capture.wait_for_result(completion_frames=5))
        write("summary.json", {"joint_state_samples": len(trace), "finished": True, "stop_file_seen": bool(args.stop_file and args.stop_file.exists()),
                               "scope": "ROS2/industrial-articulation control integration. Grasp, collision safety and machine-process qualification remain separate."})
    except Exception as exc:
        write("failure.json", {"error": repr(exc)})
        if args.task=='native_factory' and cell:
            try:cell.save()
            except Exception as save_error:write('partial_save_failure.json',{'error':repr(save_error)})
        raise
    finally:
        if recorder:recorder.save()
        with (args.output / "joint_states.jsonl").open("w", encoding="utf-8") as stream:
            for row in trace:
                stream.write(json.dumps(row) + "\n")
        for name,rows in (("controller_states",controller_trace),("joint_commands",bridge.command_trace if bridge else [])):
            with (args.output/(name+".jsonl")).open("w",encoding="utf-8") as stream:
                for row in rows:stream.write(json.dumps(row)+"\n")
        if bridge and bridge.applied_trace:
            write('controller_clock_waits.json',bridge.clock_waits)
            with (args.output/'applied_joint_targets.jsonl').open('w') as stream:
                for row in bridge.applied_trace:stream.write(json.dumps(row)+'\n')
        # Match the extension's own integration-test teardown: release its physics
        # subscriptions/hardware interfaces before stopping and destroying physics.
        if controllers_active:
            call(SwitchController,"switch_controller",SwitchController.Request(deactivate_controllers=["arm_controller","joint_state_broadcaster"],strictness=SwitchController.Request.STRICT))
            for controller in ("arm_controller","joint_state_broadcaster"):
                call(UnloadController,"unload_controller",UnloadController.Request(name=controller))
        if cell and node:
            if bridge:bridge.close()
            cell.close(node)
        if manager_registered:
            Ros2ControlManager.teardown(spec["robot_prim"])
        timeline.stop()
        for _ in range(5):
            app.update()
        if node:
            node.destroy_node()
            rclpy.shutdown()
        app.close()


if __name__ == "__main__":
    main()
