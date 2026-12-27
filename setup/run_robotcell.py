"""Launch isolated local ROS2 router, Isaac robot, and external qualification client."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, default=Path("C:/cps-envs/robot-platform"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--smoke-only", action="store_true")
    parser.add_argument("--task", choices=["integration","tending","plantwide","native_factory"],default="integration")
    parser.add_argument("--fault",choices=["none","no_grip","pose_offset","infeed_stopped"],default="none")
    parser.add_argument("--rmw",choices=["rmw_zenoh_cpp","rmw_fastrtps_cpp"],default="rmw_zenoh_cpp")
    parser.add_argument("--controller",choices=["in_process","external_topics"])
    parser.add_argument("--initial-anchor",action="store_true")
    parser.add_argument("--controllers",type=Path)
    parser.add_argument("--cell-config",type=Path)
    parser.add_argument("--plant-config",type=Path,default=ROOT/"configs/robot/plantwide_robot_v1.json")
    parser.add_argument("--plant-seed",type=int)
    parser.add_argument("--jobs",type=int,choices=range(1,9))
    parser.add_argument("--plc-build",type=Path,default=ROOT/'outputs/native_factory_plc_dev_v2')
    args = parser.parse_args()
    study = args.task=='plantwide' and 'handoff_study' in json.loads(args.plant_config.read_text())
    native=args.task=='native_factory'
    if native:
        from sim.robotcell.process_lifecycle import assert_no_owned_controller
        assert_no_owned_controller(ROOT)
    modelica_task=native or (args.task=='plantwide' and json.loads(args.plant_config.read_text()).get('process_backend')=='openmodelica')
    args.controller=args.controller or ("external_topics" if args.task!="integration" else "in_process")
    args.controllers=args.controllers or ROOT/"configs/robot"/("ur10_controllers_desired.yaml" if args.task in ('plantwide','native_factory') else "ur10_controllers.yaml")
    if args.task in ('plantwide','native_factory') and (args.cell_config or args.initial_anchor or args.controller!='external_topics'):
        parser.error('plantwide requires external_topics and uses plant-config; cell-config/initial-anchor are tending-only')
    if args.controller=="external_topics" and (args.task=="integration" or args.rmw!="rmw_zenoh_cpp"):
        parser.error("external_topics requires tending/plantwide with rmw_zenoh_cpp")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    runtime = args.runtime.resolve()
    pixi = runtime / "tools/pixi.exe"
    prefix = [str(pixi), "run", "--manifest-path", str(runtime / "pixi.toml")]
    env = os.environ.copy()
    env.update(OMNI_KIT_ACCEPT_EULA="YES", PYTHONUNBUFFERED="1")
    if args.rmw=="rmw_fastrtps_cpp":
        env.update(FASTRTPS_DEFAULT_PROFILES_FILE=str(ROOT/"configs/robot/fastdds_local.xml"),ROS_LOCALHOST_ONLY="1")
    configdir = runtime / ".pixi/envs/default/Library/share/rmw_zenoh_cpp/config"
    router = (configdir / "DEFAULT_RMW_ZENOH_ROUTER_CONFIG.json5").read_text()
    session = (configdir / "DEFAULT_RMW_ZENOH_SESSION_CONFIG.json5").read_text()
    assert 'tcp/[::]:7447' in router and 'tcp/localhost:7447' in session
    (out / "router.json5").write_text(router.replace('tcp/[::]:7447', 'tcp/127.0.0.1:7472'))
    (out / "session.json5").write_text(session.replace('tcp/localhost:7447', 'tcp/127.0.0.1:7472'))
    env.update(ZENOH_ROUTER_CONFIG_URI=str(out / "router.json5"), ZENOH_SESSION_CONFIG_URI=str(out / "session.json5"))
    port_probe = socket.socket()
    try:
        port_probe.bind(("127.0.0.1", 7472))
    finally:
        port_probe.close()
    processes, logs = [], []
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    def start(label, command):
        logfile = (out / f"{label}.log").open("w", encoding="utf-8")
        logs.append(logfile)
        process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=logfile, stderr=subprocess.STDOUT, creationflags=flags)
        processes.append((label, process))
        return process
    def wait_file(path, process, seconds):
        deadline = time.monotonic() + seconds
        while not path.exists() and time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"Process exited {process.returncode} before {path.name}; inspect logs")
            time.sleep(0.5)
        if not path.exists():
            raise TimeoutError(f"Timed out waiting for {path.name}")
    source = list((ROOT / "sim/robotcell").glob("*.py")) + list((ROOT / "configs/robot").rglob("*.*")) + [Path(__file__),ROOT/"setup/robot_runtime_inventory.py",ROOT/"setup/robot_runtime.ps1"]
    if args.task in ('plantwide','native_factory'):source += list((ROOT/'sim/plantwide').glob('*.py'))+list((ROOT/'sim/batchline').glob('*.py'))+[ROOT/'configs/scenarios'/n for n in ('batchline_v1.json','plantwide_runtime_v1.json','plantwide_cip_v1.json')]
    if args.task=='plantwide' and not modelica_task:
        source.append(ROOT/'sim/materialflow/wet_display.py')
    if modelica_task:
        source+=list((ROOT/'sim/processnet').glob('*.py'))+[ROOT/'models/processnet/CPSProcess.mo',ROOT/'configs/scenarios/processnet_runtime_v1.json']
    if native:
        source+=list((ROOT/'sim/native_factory').glob('*.py'))+list((ROOT/'plc/native_factory').glob('*'))
    manifest = {"runtime": str(runtime), "scope": "Actual ROS2 + simulated industrial-articulation qualification", "source_hashes": {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in source}, "smoke_only": args.smoke_only,"task":args.task,"fault":args.fault,"rmw":args.rmw,"controller":args.controller,"initial_anchor":args.initial_anchor}
    manifest["controllers_path"]=str(args.controllers.resolve())
    manifest["cell_config_path"]=str(args.cell_config.resolve()) if args.cell_config else None
    manifest.update(plant_config_path=str(args.plant_config.resolve()) if args.task in ('plantwide','native_factory') else None,plant_seed_override=args.plant_seed,jobs_override=args.jobs)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    for path in source:
        dest = out / "source" / path.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(path.read_bytes())
    result = {"passed": False}
    try:
        inventory=start("inventory",prefix+["python",str(ROOT/"setup/robot_runtime_inventory.py"),"--output",str(out/"runtime_inventory.json")])
        if inventory.wait(timeout=60)!=0:raise RuntimeError("Runtime inventory failed")
        if args.rmw=="rmw_zenoh_cpp":
            router_process = start("router", prefix + ["ros2", "run", "rmw_zenoh_cpp", "rmw_zenohd"])
            time.sleep(2)
            if router_process.poll() is not None:
                raise RuntimeError("Zenoh router failed")
        if args.smoke_only:
            smoke = start("smoke", prefix + ["python", str(ROOT / "outputs/robot_stage/ros2_control_smoke_test.py"), "--headless"])
            code = smoke.wait(timeout=900)
            result = {"passed": code == 0, "smoke_exit": code, "scope": "Official one-joint in-process ros2_control smoke, not industrial-cell validation"}
        else:
            plc=None
            if native:
                from sim.processnet.bridge import linux_path
                native_config=json.loads(args.plant_config.read_text())
                plc=start('plc', ['wsl','-d','CPS-OpenModelica-1.27.1','--cd',linux_path(ROOT),'--',
                    '/opt/cps-modelica/venv/bin/python','-m','sim.native_factory.plc_runtime',
                    '--build',linux_path(args.plc_build),'--output',linux_path(out/'plc'),
                    '--stop-file',linux_path(out/'plc_stop'),'--port',str(native_config['plc_port'])])
                wait_file(out/'plc/ready.json',plc,45)
            sim_command=prefix + ["python", str(ROOT / "sim/robotcell/isaac_server.py"), "--output", str(out / "server"), "--stop-file", str(out / "stop"),"--task",args.task,"--fault",args.fault,"--rmw",args.rmw,"--controller",args.controller,"--controllers",str(args.controllers.resolve())]
            if args.cell_config:sim_command += ["--cell-config",str(args.cell_config.resolve())]
            if args.task in ('plantwide','native_factory'):
                sim_command += ['--plant-config',str(args.plant_config.resolve())]
                if native or study:sim_command += ['--max-wall-seconds','3600']
                if args.plant_seed is not None:sim_command += ['--plant-seed',str(args.plant_seed)]
                if args.jobs is not None:sim_command += ['--jobs',str(args.jobs)]
            simulator = start("simulator",sim_command)
            wait_file(out / "server/ready.json", simulator, 2100 if modelica_task else 900)
            print("ROBOT_SIM_READY", flush=True)
            if native:
                changed=[name for name,sha in manifest['source_hashes'].items() if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=sha]
                if changed:raise RuntimeError('Source changed during native startup: '+str(changed))
            control=None
            if args.controller=="external_topics":
                control_command=prefix+["python",str(ROOT/"sim/robotcell/external_control.py"),"--urdf",str(out/"server/robot.urdf"),"--output",str(out/"control"),"--stop-file",str(out/"control_stop"),"--controllers",str(args.controllers.resolve())]
                if native or study:control_command+=['--max-wall-seconds','3600']
                control=start("control",control_command)
                wait_file(out/"control/ready.json",control,120)
            client_path=ROOT/'sim/native_factory/ros_supervisor.py' if native else ROOT/'sim/plantwide/ros_supervisor.py' if args.task=='plantwide' else ROOT/'sim/robotcell'/('tending_client.py' if args.task=='tending' else 'ros_client.py')
            client_args=["python",str(client_path),"--output",str(out/"client"),"--rmw",args.rmw]
            if args.task in ('tending','plantwide','native_factory'):client_args += ["--plan",str(out/"server/planned_goals.json")]
            if args.task=="tending" and args.initial_anchor:client_args += ["--initial-anchor"]
            client = start("client", prefix + client_args)
            deadline=time.monotonic()+(3600 if native or study else 600 if modelica_task else 300)
            while client.poll() is None and time.monotonic()<deadline:
                if simulator.poll() is not None:raise RuntimeError("Simulator exited while production client was active")
                time.sleep(.25)
            code = client.wait(timeout=1)
            if (out / "client/result.json").exists():
                result = json.loads((out / "client/result.json").read_text())
            result["client_exit"] = code
            if control:
                (out/"control_stop").touch()
                result["control_supervisor_exit"]=control.wait(timeout=60)
            (out / "stop").touch()
            try:
                result["simulator_exit"] = simulator.wait(timeout=60)
            except subprocess.TimeoutExpired:
                result["simulator_exit"] = "graceful-stop-timeout"
                result["passed"] = False
            if native:
                integrated_path=out/'server/integrated_result.json'
                integrated=json.loads(integrated_path.read_text()) if integrated_path.exists() else {}
                result['integration']=integrated
                expected=native_config.get('expected_failure')
                if expected:
                    checks=integrated.get('checks',{})
                    result['passed']=bool(result.get('failure_kind')==expected and result.get('safe_abort_completed') and code==2 and
                        all(checks.get(k,False) for k in ('dry_packaging','process_conservation','custody','clock','zero_event_service_completions')))
                else:result['passed']=bool(result.get('task_success') and integrated.get('passed') and code==0)
                (out/'plc_stop').touch()
                result['plc_supervisor_exit']=plc.wait(timeout=30)
                result['passed'] &= result['plc_supervisor_exit']==0
            elif args.task=="tending":
                oracle_path=out/"server/task_oracle.json"
                oracle=json.loads(oracle_path.read_text()) if oracle_path.exists() else {}
                result["oracle"]=oracle
                if args.fault=="none":
                    result["passed"]=bool(result.get("task_success") and oracle.get("task_success") and code==0)
                else:
                    expected="input_not_ready" if args.fault=="infeed_stopped" else "grasp_not_established"
                    result["passed"]=bool(result.get("failure_kind")==expected and result.get("safe_abort_completed") and oracle.get("task_success") is False and not oracle.get("ever_physically_held") and code==2)
                result["expected_fault"]=args.fault
            elif args.task=='plantwide':
                integrated_path=out/'server/integrated_result.json'
                integrated=json.loads(integrated_path.read_text()) if integrated_path.exists() else {}
                result['integration']=integrated
                recover_infeed=json.loads(args.plant_config.read_text()).get('recover_infeed',False)
                if args.fault=='none':
                    result['passed']=bool(result.get('task_success') and integrated.get('passed') and code==0)
                elif args.fault=='infeed_stopped' and recover_infeed:
                    failures=result.get('recovered_failures',[])
                    result['passed']=bool(result.get('task_success') and integrated.get('passed') and code==0 and failures and
                        all(f['failure_kind']=='input_not_ready' and f.get('input_recovered_at_s',0)>f['time_s'] for f in failures))
                else:
                    expected='input_not_ready' if args.fault=='infeed_stopped' else 'grasp_not_established'
                    balance=integrated.get('plant_balance',{}).get('relative',[float('inf')])
                    dry=integrated.get('dry_packaging',{}).get('residual_kg',float('inf'))
                    accounting=bool(max(balance)<1e-6 and abs(dry)<1e-9 and -1e-6<integrated.get('clock_lag_min_s',-1) and integrated.get('clock_lag_max_s',1)<.100001)
                    result['passed']=bool(result.get('failure_kind')==expected and result.get('recovery_sequence_completed') and integrated.get('physical_deliveries')==0 and integrated.get('custody_valid') and accounting and code==2)
            result["passed"] = bool(result.get("passed") and result["simulator_exit"] == 0)
            if control:result["passed"] &= result["control_supervisor_exit"]==0
    except Exception as exc:
        result["passed"] = False
        result["error"] = repr(exc)
    finally:
        (out/"control_stop").touch()
        (out/"stop").touch()
        (out/"plc_stop").touch()
        for label, process in reversed(processes):
            if process.poll() is None:
                try:process.wait(timeout=5)
                except subprocess.TimeoutExpired:pass
            if process.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    process.terminate()
                process.wait(timeout=30)
        for stream in logs:
            stream.close()
        (out / "result.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2), flush=True)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
