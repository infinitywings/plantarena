"""User pilot CLI. See USER_GUIDE.md for the first-run walkthrough."""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import hashlib
import subprocess
import sys
import time

from .pilot_profile import PACK, load, prepare, put, sha, validate
from .pilot_backends import ON, OFF, robot_arm, water_arm
from .detector_gateway import ABI, PORT, evaluate

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]


def draft(args):
    brief=args.brief_file.read_text(encoding='utf-8-sig').rstrip('\r\n') if args.brief_file is not None else args.brief
    if not brief.strip():raise ValueError('Provide a nonempty brief.')
    live=args.backend=='isaac-ros2'
    supplied={k:v for k,v in {'jobs':args.jobs,'delay_generation':args.delay_generation,
                              'hold_s':args.hold_s,'seed':args.seed}.items() if v is not None}
    handoff=None
    if live or supplied:
        from .native_handoff import HandoffSettings
        if 'jobs' in supplied and 'delay_generation' not in supplied:
            supplied['delay_generation']=min(HandoffSettings.delay_generation,supplied['jobs'])
        handoff=HandoffSettings(**supplied)
    result=prepare(brief,args.service,args.capacity_m3,args.demand_lps,live=live,handoff=handoff)
    if args.ask and result['status']=='needs_input' and result.get('choices'):
        choices='/'.join(result['choices'])
        print(f"{result['question']} [{choices}]",file=sys.stderr)
        try:answer=input().strip().casefold()
        except EOFError:return {**result,'next':'Retry with the same brief and --service, or answer --ask from an interactive terminal.'}
        if answer not in result['choices']:raise ValueError('Expected '+choices)
        result=prepare(brief,answer,args.capacity_m3,args.demand_lps,live=live,handoff=handoff)
    if result['status']!='ready':return result
    profile=result.pop('profile')
    validate(profile)
    if args.threshold is not None:
        if not math.isfinite(args.threshold):raise ValueError('Finite threshold required')
        profile['objects']['defense']['threshold']=args.threshold
    validate(profile)
    path=args.output.resolve()
    path.parent.mkdir(parents=True,exist_ok=True)
    put(path,profile)
    return {**result,'threshold':profile['objects']['defense']['threshold'],
            'threshold_source':'profile default' if args.threshold is None else 'explicit --threshold',
            'file':str(path),'next':'Review profile, then run with your own --detector FILE.py.'}


def run(args):
    if not 0 < args.timeout <= 60:raise ValueError('Detector timeout must be in (0,60] seconds')
    profile=load(args.profile)
    domain=validate(profile)
    live=profile['objects']['manifest']['backend']=='robot.isaac_ros2@0.2.1'
    captured=getattr(args,'captured_pair',None)
    if captured and not live:raise ValueError('--captured-pair requires an Isaac/ROS2 profile')
    detector=args.detector.resolve(strict=True)
    if not detector.is_file() or detector.suffix!='.py':raise ValueError('Expected a Python detector module')
    digest=sha(detector)
    reused=getattr(args,'reuse',None)
    parent=None
    if reused:
        from .pilot_audit import verify
        reused=reused.resolve()
        verify(reused)
        parent={'manifest_sha256':sha(reused/'manifest.json'),'reference_sha256':sha(reused/'reference/observations.json'),
                'case_sha256':sha(reused/'case/observations.json')}
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
    start=time.monotonic()
    try:
        # Keep author input and resolved participant identity as separate auditable artifacts.
        put(out/'approved-profile.json',profile)
        profile['objects']['defense']['artifact']='user.d'+digest+'@0.2.1'
        material={k:v for k,v in profile['objects']['defense'].items() if k!='id'}
        identity=hashlib.sha256(json.dumps(material,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        profile['objects']['defense']['id']='user.monitor.d'+identity+'@0.2.1'
        profile['uses']['defense']=profile['objects']['defense']['id']
        put(out/'profile.json',profile)
        put(out/'detector.json',{'abi':ABI,'sha256':digest,'module_name':detector.name,
                                 'threshold':profile['objects']['defense']['threshold'],'mode':'user-trusted local Python module'})
        ctx=load(reused/'judge-input.json') if reused else {'domain':domain,'maintenance':not args.normal_control}
        meta={}
        rows_by_arm={}
        if domain=='water':
            capacity=profile['objects']['testbed']['components'][3]['parameters']['capacity']['value']
            header={'semantic':'stored_volume','unit':'m3','scale':capacity}
        else:header={'semantic':'inspection_fixture_occupancy' if live else 'q502_support_occupancy','unit':'item','scale':1}
        for arm in ('reference','case'):
            dst=out/arm
            enabled=ctx['maintenance'] and arm=='case'
            if live:
                from .native_handoff import HandoffSettings, capture, project
                settings=HandoffSettings.from_objects(profile['objects'])
                source_pair=reused or captured
                if source_pair:
                    dst.mkdir()
                    shutil.copytree(source_pair/arm/'native',dst/'native')
                    shutil.copyfile(source_pair/arm/'campaign.json',dst/'campaign.json')
                else:capture(dst,settings.seed,enabled,settings=settings)
                frames,witness=project(dst,enabled,settings=settings)
                put(dst/'robot-witness.json',witness)
                rows=witness['receipts']
                meta[arm]={'backend':'Isaac Sim / ROS2 Jazzy','fresh_this_invocation':not bool(source_pair),
                           'runtime_inventory_sha256':sha(dst/'native/runtime_inventory.json')}
            elif reused:
                dst.mkdir()
                names=('hydraulic.inp','hydraulic.bin','hydraulic.rpt','boundary.csv') if domain=='water' else ('robot-witness.json',)
                for filename in names:shutil.copyfile(reused/arm/filename,dst/filename)
                frames=load(reused/arm/'observations.json')
                meta[arm]=load(reused/'backend.json')[arm]
                rows=[]
            elif domain=='water': frames,rows,meta[arm]=water_arm(dst,profile,enabled)
            else: frames,rows,meta[arm]=robot_arm(dst,profile,enabled)
            rows_by_arm[arm]=rows
            put(dst/'observations.json',frames)
            values,timing=evaluate(detector,frames,header,args.timeout,args.detector_python)
            put(dst/'scores.json',values);put(dst/'timing.json',timing)
        if sha(detector)!=digest:raise ValueError('Detector artifact changed during run')
        if live:
            ctx['source']=('previously acquired' if reused or captured else 'fresh')+' Isaac Sim / ROS2 tending pair'
            ctx['live_handoff']=True
        elif reused:
            ctx['source']='replayed verified pair: '+('EPANET 2.2 native binary' if domain=='water' else 'short_v1 occupancy and synthetic delay')
        elif domain=='water':
            ref,case=rows_by_arm['reference'],rows_by_arm['case']
            stopped=[r[0] for r in case if r[-1]==0]
            if ctx['maintenance'] and stopped!=list(range(ON,OFF)):raise ValueError('Native maintenance receipt differs')
            if not ctx['maintenance'] and stopped:raise ValueError('Unexpected shutdown in normal control')
            if any(r[-1]==0 for r in ref):raise ValueError('Reference pump status differs')
            ctx.update(on=ON,off=OFF,source='fresh EPANET 2.2 PDD extended-period hydraulics',flows=[[r[0],r[0]+1,r[3],r[4],c[4]] for r,c in zip(ref,case)])
        else:
            ctx['source']='archived native Q502 receipt/departure events; synthetic due times'
            if ctx['maintenance']:ctx['source']+=' and case delay'
        put(out/'backend.json',meta);put(out/'judge-input.json',ctx)
        node=os.environ.get('PLANTARENA_NODE') or shutil.which('node')
        if not node:raise ValueError('Install Node.js or set PLANTARENA_NODE')
        subprocess.run([node,str(HERE/'pilot_judge.mjs'),str(out)],check=True)
        report=load(out/'evaluation.json')
        deps=[Path(__file__),HERE/'pilot_profile.py',HERE/'pilot_backends.py',HERE/'detector_gateway.py',HERE/'detector_host.py',HERE/'pilot_judge.mjs',HERE/'pilot_audit.py',PACK/'evaluation-profile.schema.json',PACK/'conformance.mjs',PACK/'adjudicate.mjs',PACK/(domain+'.example.json')]
        if live:deps.extend([HERE/'native_handoff.py',HERE/'native_handoff_run.ps1',HERE/'native_handoff_audit.py'])
        put(out/'manifest.json',{'status':'complete','wall_s':time.monotonic()-start,'stored_pair':True,'reused_pair':parent,
            'sources':{p.relative_to(ROOT).as_posix():sha(p) for p in deps},
            'outputs':{f.relative_to(out).as_posix():sha(f) for f in sorted(out.rglob('*')) if f.is_file()}})
        return {'status':'complete','report':str(out/'evaluation.json'),'source':ctx['source'],'outcome':report['outcome'],
                'detector':detector.name,'clean_alarm_fraction':report['development']['occupancy'],'event_hits':report['arms'][1]['hits']}
    except Exception as e:
        put(out/'partial.json',{'status':'failed','reason':str(e),'formal_rank':None})
        raise


def main():
    p=argparse.ArgumentParser(description='PlantArena local evaluation pilot')
    cmd=p.add_subparsers(dest='cmd',required=True)
    d=cmd.add_parser('prepare',help='Generate a reviewable profile from a short brief')
    brief_group=d.add_mutually_exclusive_group(required=True)
    brief_group.add_argument('--brief',help='Original short description')
    brief_group.add_argument('--brief-file',type=Path,help='Read the original description from a UTF-8 text file')
    d.add_argument('--service',choices=['delivery','quality','handoff'])
    d.add_argument('--backend',choices=['default','isaac-ros2'],default='default',
                   help='Use isaac-ros2 for fresh simulated machine-tending runs.')
    d.add_argument('--ask',action='store_true',help='Interactively answer a missing service objective.')
    d.add_argument('--require-ready',action='store_true',
                   help='For automation, return exit 3 for needs_input and 4 for unsupported, with the same JSON.')
    d.add_argument('--capacity-m3',type=float);d.add_argument('--demand-lps',type=float);d.add_argument('--threshold',type=float)
    d.add_argument('--jobs',type=int,help='Live robot packages per arm (1–16)')
    d.add_argument('--delay-generation',type=int,help='1-based index of the package held in the case arm')
    d.add_argument('--hold-s',type=float,help='Pickup hold in simulation seconds; zero produces a null case')
    d.add_argument('--seed',type=int,help='Upstream plant seed, shared by both native arms')
    d.add_argument('--output',type=Path,required=True)
    r=cmd.add_parser('run',help='Execute matched cases with your passive detector')
    r.add_argument('--profile',type=Path,required=True);r.add_argument('--detector',type=Path,required=True)
    r.add_argument('--detector-python',type=Path);r.add_argument('--timeout',type=float,default=2.0)
    r.add_argument('--normal-control',action='store_true');r.add_argument('--output',type=Path,required=True)
    r.add_argument('--captured-pair',type=Path,help='Score an existing reference/case acquisition using its native raw records.')
    a=cmd.add_parser('verify',help='Independently read backend evidence and check all reported metrics')
    a.add_argument('folder',type=Path)
    replay=cmd.add_parser('attach',help='Attach another detector to an already verified physical pair')
    replay.add_argument('--from-run',dest='reuse',type=Path,required=True);replay.add_argument('--detector',type=Path,required=True)
    replay.add_argument('--detector-python',type=Path);replay.add_argument('--timeout',type=float,default=2.0)
    replay.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if args.cmd=='verify':
        from .pilot_audit import verify
        result=verify(args.folder.resolve())
    elif args.cmd=='prepare':result=draft(args)
    else:
        if args.cmd=='attach':
            args.profile=args.reuse/'approved-profile.json'
        result=run(args)
    print(json.dumps(result,indent=2,ensure_ascii=True,allow_nan=False))
    if args.cmd=='prepare' and args.require_ready and result['status']!='ready':
        sys.exit({'needs_input':3,'unsupported':4}[result['status']])

if __name__=='__main__':
    try:main()
    except (ValueError,OSError,RuntimeError,subprocess.SubprocessError) as exc:
        print(str(exc),file=sys.stderr);sys.exit(2)
