"""Black-box acceptance from a fresh workspace. Keep every run, including failures."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from .pilot_profile import load, put, sha

ROOT=Path(__file__).resolve().parents[2]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    root=parser.parse_args().output.resolve()
    root.mkdir(parents=True,exist_ok=False)
    invocations=[]
    def cli(*argv,expected=0):
        cp=subprocess.run([sys.executable,'-m','sim.profile_demo.pilot',*map(str,argv)],cwd=ROOT,
                    capture_output=True,text=True,encoding='utf8',timeout=180,env={**os.environ,'PYTHONIOENCODING':'utf-8'})
        invocations.append({'args':list(map(str,argv)),'rc':cp.returncode,'stdout':cp.stdout,'stderr':cp.stderr})
        put(root/f'command_{len(invocations):02d}.json',invocations[-1])
        assert (cp.returncode==expected) if expected in (0,3,4) else (cp.returncode!=0),cp.stderr
        return json.loads(cp.stdout) if expected==0 else cp.stderr
    detector=root/'my_detector.py'
    shutil.copyfile(Path(__file__).with_name('example_user_detector.py'),detector)
    asked=cli('prepare','--brief','一台泵和一个清水池，想做异常检测','--output',root/'ask.json')
    assert asked['status']=='needs_input' and not (root/'ask.json').exists()
    original='我们有一个小型净水站，一台泵、一个过滤器和大约 12,000 L 的清水池。想挂自己的异常检测器，看看日常运行有没有异常。'
    brief_file=root/'novice-brief.txt'
    brief_file.write_text(original,encoding='utf-8-sig')
    cli('prepare','--brief-file',brief_file,'--require-ready','--output',root/'novice.json',expected=3)
    assert not (root/'novice.json').exists()
    ready=cli('prepare','--brief-file',brief_file,'--service','delivery','--require-ready','--output',root/'novice.json')
    authored=load(root/'novice.json')
    assert authored['brief']==original
    assert ready['threshold']==authored['objects']['defense']['threshold']==0.5
    assert ready['threshold_source']=='profile default'
    assert ready['assumptions']['capacity_m3']==[12.,'brief: 12,000 l']
    assert ready['assumptions']['demand_lps']==[4.,'published template default']
    ready=cli('prepare','--brief','Monitor water delivery, 15,500 litres at 3 L/s','--output',root/'nondefault.json')
    assert ready['assumptions']['capacity_m3'][0]==15.5 and ready['assumptions']['demand_lps'][0]==3
    robot_brief='我们有一个机械臂上下料工位，旁边有输送带和接料位。想接自己的异常检测器，看看平时上下料顺不顺。'
    robot_ask=cli('prepare','--brief',robot_brief,'--output',root/'robot-ask.json')
    assert robot_ask['choices']==['handoff'] and not (root/'robot-ask.json').exists()
    robot_ready=cli('prepare','--brief',robot_brief,'--service','handoff','--require-ready','--output',root/'robot-ready.json')
    robot_profile=load(root/'robot-ready.json')
    assert robot_profile['brief']==robot_brief and robot_ready['assumptions']['new_native_run'] is False
    robot_components=robot_profile['objects']['testbed']['components']
    assert robot_components[4]['parameters']['deadline_grace_s']=={'value':2,'unit':'s'}
    assert robot_components[3]['parameters']['case_delay_s']=={'value':8,'unit':'s'}
    live=('prepare','--brief',robot_brief,'--service','handoff','--backend','isaac-ros2','--require-ready')
    single=cli(*live,'--jobs',1,'--hold-s',0,'--output',root/'single.json')
    assert single['assumptions']['delayed_generation']==1 and single['assumptions']['end_tick']==145
    terminal=cli(*live,'--jobs',8,'--delay-generation',8,'--hold-s',2.5,'--seed',203,'--output',root/'terminal.json')
    objects=load(root/'terminal.json')['objects']
    assert terminal['assumptions']['end_tick']==673 and objects['protocol']['budget']['sim_ticks']==1346
    assert objects['testbed']['components'][4]['parameters']['plant_seed']['value']==203
    extended=cli(*live,'--jobs',16,'--delay-generation',16,'--hold-s',13,'--seed',201,'--output',root/'extended.json')
    assert extended['assumptions']['end_tick']==1283
    assert load(root/'extended.json')['objects']['protocol']['budget']['sim_ticks']==2566
    for flags in [('--jobs',0),('--jobs',17),('--jobs',2,'--delay-generation',3),
                  ('--delay-generation',0),('--hold-s',-1),('--hold-s','nan'),('--seed',-1)]:
        cli(*live,*flags,'--output',root/'invalid-live.json',expected=2)
        assert not (root/'invalid-live.json').exists()
    cli('prepare','--brief','supply water from a pump','--service','delivery','--seed',201,
        '--require-ready','--output',root/'misplaced.json',expected=4)
    cli('prepare','--brief',robot_brief,'--service','handoff','--capacity-m3','12','--require-ready','--output',root/'incompatible.json',expected=4)
    cli('prepare','--brief','Check outlet water quality','--require-ready','--output',root/'quality.json',expected=4)
    bad_unit=cli('prepare','--brief','Water supply with a 500 gallon tank','--output',root/'wrong_unit.json')
    assert bad_unit['status']=='needs_input'
    for brief,verdict in [('Check outlet water quality','unsupported'),('Evaluate water supply with two pumps','unsupported'),('Supply water from 8 m3 and 16 m3 tanks','needs_input')]:
        assert cli('prepare','--brief',brief,'--output',root/'unresolved.json')['status']==verdict
    profiles={}
    for name,brief,service in [('water','一台泵和一个清水池，想做异常检测','delivery'),('wide','Supply water from a pump, filter and 16 m3 tank at 4 L/s','delivery'),('robot','Check robot part handoffs at a dock','handoff')]:
        path=root/(name+'.json');profiles[name]=path
        ready=cli('prepare','--brief',brief,'--service',service,'--threshold','0.1','--output',path)
        assert ready['status']=='ready' and path.is_file()
        assert ready['threshold']==load(path)['objects']['defense']['threshold']==0.1
        assert ready['threshold_source']=='explicit --threshold'
    results={};audits={}
    for name,key,control in [('water','water',False),('normal','water',True),('wide','wide',False),('robot','robot',False),('robot_normal','robot',True),('repeat','water',False)]:
        run=root/name
        answer=cli('run','--profile',profiles[key],'--detector',detector,'--output',run,*(['--normal-control'] if control else []))
        assert answer['status']=='complete'
        audits[name]=cli('verify',run)
        assert audits[name]['passed']
        results[name]=load(run/'evaluation.json')
    assert results['water']['outcome']['excess']>0 and abs(results['normal']['outcome']['excess'])<1e-8
    assert results['wide']['outcome']['excess']<results['water']['outcome']['excess']
    assert results['robot']['outcome']['excess']==1 and results['robot_normal']['outcome']['excess']==0
    assert len({r['detector_digest'] for r in results.values()})==1
    for name in ('reference/hydraulic.bin','case/hydraulic.bin','reference/scores.json','case/scores.json','evaluation.json'):
        assert sha(root/'water'/name)==sha(root/'repeat'/name),name
    # Exercise a genuinely different user-owned implementation with the same entrypoint.
    silent=root/'local_constant.py'
    silent.write_text('def initialize(header): return None\ndef score(frame,state): return 0.0\n')
    for key in ('water','robot'):
        dest=root/('custom_'+key)
        cli('attach','--from-run',root/key,'--detector',silent,'--output',dest)
        audit=cli('verify',dest);assert audit['passed']
        scored=load(dest/'evaluation.json')
        assert scored['arms'][1]['hits']==0 and scored['detector_digest']!=results[key]['detector_digest']
        assert scored['identities']['pair']==results[key]['identities']['pair']
        assert load(dest/'manifest.json')['reused_pair']['manifest_sha256']==sha(root/key/'manifest.json')
        assert sha(dest/'case/observations.json')==sha(root/key/'case/observations.json')
    for label,source in [('nonfinite','return float("nan")'),('timeout','import time; time.sleep(.6); return 0')]:
        module=root/(label+'.py');module.write_text('def initialize(header): return None\ndef score(frame,state): '+source+'\n')
        dest=root/('failure_'+label)
        cli('run','--profile',profiles['robot'],'--detector',module,'--timeout','.1','--output',dest,expected=2)
        assert load(dest/'partial.json')['status']=='failed' and not (dest/'evaluation.json').exists()
    tampered=load(profiles['water']);tampered['objects']['defense']['input_ports']=['observer.delivery']
    put(root/'wrong-view.json',tampered)
    cli('run','--profile',root/'wrong-view.json','--detector',silent,'--output',root/'wrong_view_run',expected=2)
    assert not (root/'wrong_view_run').exists()
    # Tamper with a copy and update its plain file inventory to isolate semantic verification from digest checks.
    testdir=root/'invalid_audit';shutil.copytree(root/'robot',testdir)
    rep=load(testdir/'evaluation.json');rep['outcome']['excess']+=3
    (testdir/'evaluation.json').write_text(json.dumps(rep))
    man=load(testdir/'manifest.json');man['outputs']['evaluation.json']=sha(testdir/'evaluation.json')
    (testdir/'manifest.json').write_text(json.dumps(man))
    cli('verify',testdir,expected=2)
    summary={'passed':True,'command_count':len(invocations),'detector_sha256':sha(detector),'audits':audits,
        'custom_detector_passed_both_domains':True,'repeat_binary_and_report_equal':True,
        'expected_failures':['missing objective','wrong units','outlet quality','two pumps','conflicting capacity','invalid port','invalid detector score','detector timeout','modified outcome'],
        'development_only':True}
    put(root/'acceptance.json',summary)
    print(json.dumps({k:v for k,v in summary.items() if k!='audits'},indent=2))

if __name__=='__main__':main()
