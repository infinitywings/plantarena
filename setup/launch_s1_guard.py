"""Isolated single-process S1 target probe launcher. Call under setup/runtime_lock.ps1."""
import argparse
import json
import os
import socket
import subprocess
import time
from pathlib import Path
from run_ros2_robot_cycle import ROOT, stop_tree
from s1_local_cases import digest, read, verify, write


def run(cases, out, arm, runtime, timing_test=False, loaded=False, negative=False):
    verify(not (loaded and timing_test) and not (negative and not loaded), 'incompatible condition')
    probe='s1_guard_loaded.py' if loaded else 's1_guard_window.py'
    verify(out.is_relative_to(ROOT/'outputs') and not out.exists(), 'fresh output required')
    spec=read(cases/'recipe.json')
    for name,h in spec['hashes'].items():
        verify(digest(cases/name)==h, 'changed fixture '+name)
    for name,h in spec['pins'].items():
        verify(digest(ROOT/name)==h,'changed source '+name)
    with socket.socket() as check:
        check.bind(('127.0.0.1',7472))
    out.mkdir(parents=True)
    cfg=runtime/'.pixi/envs/default/Library/share/rmw_zenoh_cpp/config'
    env=os.environ.copy()
    env.update(OMNI_KIT_ACCEPT_EULA='YES',PYTHONUNBUFFERED='1',PYTHONDONTWRITEBYTECODE='1',
               PYTHONPATH=str(ROOT),ROS_DOMAIN_ID='72')
    for kind,host in [('ROUTER','[::]'),('SESSION','localhost')]:
        preset=(cfg/f'DEFAULT_RMW_ZENOH_{kind}_CONFIG.json5').read_text()
        target=out/(kind.lower()+'.json5')
        verify(f'tcp/{host}:7447' in preset, 'zenoh config changed')
        target.write_text(preset.replace(f'tcp/{host}:7447','tcp/127.0.0.1:7472'))
        env[f'ZENOH_{kind}_CONFIG_URI']=str(target)
    flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
    prefix=[str(runtime/'tools/pixi.exe'),'run','--manifest-path',str(runtime/'pixi.toml')]
    processes=[]
    def spawn(args,name):
        with (out/(name+'.log')).open('xb') as handle:
            proc=subprocess.Popen(prefix+args,stdout=handle,stderr=subprocess.STDOUT,env=env,cwd=ROOT,creationflags=flags)
        processes.append(proc)
        return proc
    start=time.time()
    source=[probe,'launch_s1_guard.py','s1_local_cases.py','ros2_stack_wrapper.py','run_ros2_robot_cycle.py','s1_topic_observer.py']
    write(out/'manifest.json',dict(guard=digest(ROOT/'sim/materialflow/controller_clock.py'),loaded=loaded,
                                  no_close=negative,arm=arm,fixture=digest(cases/'recipe.json'),started=start,timing_test=timing_test,
                                  sources={k:digest(ROOT/'setup'/k) for k in source}))
    code=None
    try:
        router=spawn(['ros2','run','rmw_zenoh_cpp','rmw_zenohd'],'router')
        time.sleep(3)
        verify(router.poll() is None,'router failed')
        client=spawn(['python','sim/materialflow/robot_motion_client.py','--trace',str(out/'client.jsonl')],'client')
        observer=spawn(['python','setup/s1_topic_observer.py',str(out)],'observer')
        time.sleep(3)
        verify(client.poll() is None and observer.poll() is None,'client or observer failed')
        proc=spawn(['python','setup/'+probe,'--cases',str(cases),'--output',str(out),'--arm',arm,
                    *(['--timing-test'] if timing_test else []),*(['--no-close'] if negative else [])],'probe')
        code=proc.wait(timeout=1800)
    finally:
        for proc in reversed(processes):
            stop_tree(proc)
        write(out/'exit.json',dict(exit_code=code,seconds=time.time()-start))
    verify(code==0 and (out/'result.json').is_file(), 'see '+str(out/'probe.log'))
    print(read(out/'result.json'))


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('cases',type=Path)
    ap.add_argument('output',type=Path)
    ap.add_argument('arm',choices=('reference','optimized'))
    ap.add_argument('--timing-test',action='store_true',help='Isolated clock diagnostic, never benchmark data')
    ap.add_argument('--loaded',action='store_true')
    ap.add_argument('--no-close',action='store_true')
    ap.add_argument('--runtime',type=Path,default=Path('C:/cps-envs/robot-platform'))
    a=ap.parse_args()
    run(a.cases.resolve(),a.output.resolve(),a.arm,a.runtime.resolve(),a.timing_test,a.loaded,a.no_close)
