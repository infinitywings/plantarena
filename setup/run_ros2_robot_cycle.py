"""Launch native_robot_cycle.py with the ROS2 robot path (sub-phase R1b/R1c) under the declared retry policy.

Each attempt gets a fresh Zenoh router on 127.0.0.1:7472, a fresh external motion client and a fresh output folder
<series>/attempt_<k>. Policy (docs/PLAN_NEXT_STEPS_20261109_EN.md, "Retry and censoring policy"):
- an attempt that writes result.json or failure.json is final, whatever its verdict;
- an attempt that writes neither (native crash, or a hang stopped at the wall timeout) is retried: before the
  'activated' startup stage it is a startup failure, after it the run is censored;
- at most --max-attempts attempts; every attempt is kept and summarised in <series>/series.json;
- a Python refusal before the scene exists (for example an admission check) is final and not retried.

Usage (cycle arguments after --, without --output and --robot-control):
  python setup/run_ros2_robot_cycle.py --series outputs/<dir>/<name> -- --case nominal --robot-path-preflight ...
"""
import argparse
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import socket
import subprocess
import time

ROOT=Path(__file__).resolve().parents[1]


def stop_tree(process):
    """pixi.exe launches the real process as a child; end the whole tree this launcher started, nothing else."""
    if process is not None and process.poll() is None:
        subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'] if os.name=='nt' else ['kill','-9',str(process.pid)],capture_output=True)


def last_stage(folder):
    f=folder/'ros2_control_startup.json'
    if not f.exists():return None
    try:return json.loads(f.read_text())['stages'][-1]['stage']
    except Exception:return 'unreadable'


def reached(folder,name):
    f=folder/'ros2_control_startup.json'
    try:return any(s['stage']==name for s in json.loads(f.read_text())['stages'])
    except Exception:return False


def main():
    p=argparse.ArgumentParser();p.add_argument('--series',type=Path,required=True);p.add_argument('--max-attempts',type=int,default=3)
    p.add_argument('--wall-timeout-s',type=float,default=8400.);p.add_argument('--runtime',type=Path,default=Path('C:/cps-envs/robot-platform'))
    # Startup-crash revision (19 November, after ab_v1): 'isaac' runs the unchanged cycle through setup/ros2_stack_wrapper.py
    # with Isaac Sim's bundled coherent jazzy stack first on PATH/AMENT_PREFIX_PATH; the default keeps the earlier launch.
    p.add_argument('--ros2-stack',choices=('pixi','isaac'),default='pixi')
    p.add_argument('cycle_args',nargs=argparse.REMAINDER)
    a=p.parse_args();series=a.series.resolve();cycle_args=[x for x in a.cycle_args if x!='--']
    if any(x in ('--output','--robot-control') for x in cycle_args):raise ValueError('The launcher sets --output and --robot-control')
    if not series.is_relative_to(ROOT/'outputs') or series.exists():raise ValueError('Fresh series folder under outputs/ required')
    series.mkdir(parents=True);runtime=a.runtime.resolve()
    prefix=[str(runtime/('tools/pixi.exe' if os.name=='nt' else 'tools/pixi')),'run','--manifest-path',str(runtime/'pixi.toml')]
    env=os.environ.copy();env.update(OMNI_KIT_ACCEPT_EULA='YES',PYTHONUNBUFFERED='1')
    configdir=next(d for d in [runtime/'.pixi/envs/default/Library/share/rmw_zenoh_cpp/config',runtime/'.pixi/envs/default/share/rmw_zenoh_cpp/config'] if d.exists())
    router=(configdir/'DEFAULT_RMW_ZENOH_ROUTER_CONFIG.json5').read_text();session=(configdir/'DEFAULT_RMW_ZENOH_SESSION_CONFIG.json5').read_text()
    assert 'tcp/[::]:7447' in router and 'tcp/localhost:7447' in session
    (series/'router.json5').write_text(router.replace('tcp/[::]:7447','tcp/127.0.0.1:7472'));(series/'session.json5').write_text(session.replace('tcp/localhost:7447','tcp/127.0.0.1:7472'))
    env.update(ZENOH_ROUTER_CONFIG_URI=str(series/'router.json5'),ZENOH_SESSION_CONFIG_URI=str(series/'session.json5'))
    flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
    attempts=[];final=None
    summary=lambda:(series/'series.json').write_text(json.dumps({'policy':'docs/PLAN_NEXT_STEPS_20261109_EN.md: Retry and censoring policy',
        'cycle_args':cycle_args,'ros2_stack':a.ros2_stack,'max_attempts':a.max_attempts,'attempts':attempts,'final_attempt':final,
        'blocked_by_platform':final is None and len(attempts)>=a.max_attempts and all(x['classification']!='refused_before_start' for x in attempts)},indent=2))
    for k in range(1,a.max_attempts+1):
        # One Isaac/ROS instance at a time: refuse to start beside another one on the port.
        probe=socket.socket()
        try:probe.bind(('127.0.0.1',7472))
        finally:probe.close()
        out=series/f'attempt_{k}';record={'attempt':k,'output':str(out.relative_to(ROOT)),'started_utc':datetime.now(timezone.utc).isoformat()}
        router_process=client=cycle=observer=None;timed_out=False
        with (series/f'attempt_{k}_router.log').open('w') as rlog,(series/f'attempt_{k}_motion_client.log').open('w') as clog,(series/f'attempt_{k}.log').open('w') as log:
            try:
                router_process=subprocess.Popen(prefix+['ros2','run','rmw_zenoh_cpp','rmw_zenohd'],cwd=ROOT,env=env,stdout=rlog,stderr=subprocess.STDOUT,creationflags=flags)
                time.sleep(3)
                if router_process.poll() is not None:raise RuntimeError('Zenoh router failed')
                # R3: the robot job server (a motion client that also owns the PLC -> goal catalogue) replaces the client.
                server='robot_job_server.py' if '--robot-jobs' in cycle_args else 'robot_motion_client.py'
                client=subprocess.Popen(prefix+['python',str(ROOT/'sim/materialflow'/server),'--trace',str(series/f'attempt_{k}_motion_client_trace.jsonl')],
                    cwd=ROOT,env=env,stdout=clog,stderr=subprocess.STDOUT,creationflags=flags)
                time.sleep(3)
                if client.poll() is not None:raise RuntimeError('Motion client failed')
                if '--s1-clock-guard' in cycle_args:
                    evidence=series/f'attempt_{k}_timing'
                    evidence.mkdir()
                    with (evidence/'observer.log').open('xb') as trace_log:
                        observer=subprocess.Popen(prefix+['python','setup/s1_topic_observer.py',str(evidence)],
                            cwd=ROOT,env=env,stdout=trace_log,stderr=subprocess.STDOUT,creationflags=flags)
                    deadline=time.monotonic()+60
                    while not (evidence/'observer.jsonl').exists():
                        if observer.poll() is not None or time.monotonic()>=deadline:
                            raise RuntimeError('S1 timing observer failed to start')
                        time.sleep(.05)
                entry=['python','sim/materialflow/native_robot_cycle.py'] if a.ros2_stack=='pixi' else ['python','setup/ros2_stack_wrapper.py','--stack','isaac','--']
                cycle=subprocess.Popen(prefix+entry+['--output',str(out),'--robot-control','ros2_control',*cycle_args],
                    cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=flags)
                deadline=time.monotonic()+a.wall_timeout_s
                while cycle.poll() is None and time.monotonic()<deadline:time.sleep(5)
                timed_out=cycle.poll() is None
            finally:
                for proc in (cycle,observer,client,router_process):stop_tree(proc)
        written=[n for n in ('result.json','failure.json') if (out/n).exists()]
        record.update(finished_utc=datetime.now(timezone.utc).isoformat(),exit_code=cycle.returncode if cycle else None,timed_out=timed_out,
            outputs_written=written,last_startup_stage=last_stage(out),activated=reached(out,'activated'))
        # r1c_v1: a Python refusal before the scene exists (an admission check) is neither a crash nor a hang; it is final.
        text=(series/f'attempt_{k}.log').read_text(encoding='utf-8',errors='replace')
        refused=not (out/'ros2_control_startup.json').exists() and 'Traceback (most recent call last)' in text and 'Windows fatal exception' not in text and not timed_out
        # path_preflight_r5 (16 November, declared before gate R4-P2): a failure.json written while the ROS2 startup had not
        # reached 'activated' (e.g. 'spawner exit 1' in cm_setup) is a platform startup failure, retried like a crash.
        startup_exception=written==['failure.json'] and (out/'ros2_control_startup.json').exists() and not record['activated']
        if startup_exception:written=[]
        record['startup_exception']=startup_exception
        # C3 (17 November): a segment-1 attempt that wrote its checkpoint and then its declared crash marker ended as
        # declared; it is final (the resume is a separate series), never retried as a crash.
        declared_crash=not written and (out/'c3_checkpoint.json').exists() and (out/'c3_crash.json').exists()
        if declared_crash:written=['c3_crash.json']
        record['c3_declared_crash']=declared_crash
        record['classification']=('c3_declared_crash' if declared_crash else 'final' if written else 'refused_before_start' if refused else ('censored_after_activation' if record['activated'] else 'startup_failure'))
        attempts.append(record);print(json.dumps(record),flush=True)
        if written:final=k;summary();break
        if refused:summary();break
        summary();time.sleep(10)  # let the router's port and session leases expire before the next start
    summary()
    raise SystemExit(0 if final is not None else 3)


if __name__=='__main__':main()
