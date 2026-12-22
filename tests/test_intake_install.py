"""Clean-install integration and archive replay for PlantArena Local dev3.

Use the installed Python with -I -B, set PLANTARENA_DEV3_TEST_OUTPUT to a fresh
directory and PLANTARENA_DEV3_ARCHIVES to a project outputs directory. CLI
processes run in a separate path. Test runs never start a robot simulator.
"""
from __future__ import annotations

from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

DEST=os.environ.get('PLANTARENA_DEV3_TEST_OUTPUT')
ARCHIVES=os.environ.get('PLANTARENA_DEV3_ARCHIVES')
WATER='Monitor water delivery from one pump, a filter and a clean water tank'
ROBOT='Monitor robot handoff of 3 packages at the inspection station'
PAIR_PIN='591cf457d29587ffcf01a6437a78dd542f58bde2d78b2a521a6bc2a15c6a12de'
WATER_PIN='66ebc920a4e4c6ff40e310a623614aad59c02d419a0c7c9696fdc51df155c2a2'
ROBOT_PIN='d2657fae0219b571d4e63cf474d7cec06da8d9fdcb20dfee4f070a38f992f5a1'
BLIND_PIN='a0d58dbe8eea4ad2bbe8db98040381933ad75583ea5b9f0bcda0a59d69cccba7'
BAD='0'*64


def sha(path):
    with path.open('rb') as f:
        import hashlib
        return hashlib.file_digest(f,'sha256').hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def put(path,value):
    path.write_bytes((json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode())


@unittest.skipUnless(DEST,'Set PLANTARENA_DEV3_TEST_OUTPUT for isolated CLI tests')
class InstalledIntake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.output=Path(DEST).resolve()
        cls.output.mkdir(parents=True,exist_ok=False)
        cls.data=cls.output/'study files'
        cls.data.mkdir()
        cls.logs=cls.output/'logs'
        cls.logs.mkdir()
        cls.package=Path(importlib.util.find_spec('plantarena_local').origin).resolve().parent
        cls.env={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','PLANTARENA_DEV3_ARCHIVES')}
        cls.env.update(PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8')
        cls.console=Path(sys.executable).with_name('plantarena-local.exe' if os.name=='nt' else 'plantarena-local')
        if ARCHIVES:
            cls.old=Path(ARCHIVES).resolve()/'plantarena_diag_20261221'
            cls.pair=cls.old/'robot01/base/pair'
            cls.reviewed=cls.old/'intake'
        info=dict(python=sys.executable,isolated=sys.flags.isolated,sys_path=sys.path,
                  package=str(cls.package),cwd=str(cls.data),
                  packages={d.metadata['Name']:d.version for d in importlib.metadata.distributions()})
        put(cls.output/'environment.json',info)

    def invoke(self,tag,*args,expect=0,console=False,without_node=False,entry=None):
        prefix=entry or ([self.console] if console else [sys.executable,'-I','-B','-m','plantarena_local'])
        cmd=list(map(str,[*prefix,*args]))
        env=dict(self.env)
        if without_node:
            env['PLANTARENA_NODE']=str(self.data/'node-not-installed')
        cp=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,stdin=subprocess.DEVNULL,env=env,
                          cwd=self.data,encoding='utf-8',errors='replace',timeout=300)
        with (self.logs/(tag+'.json')).open('x',encoding='utf-8') as f:
            json.dump(dict(command=cmd,expect=expect,exit=cp.returncode,stdout=cp.stdout,stderr=cp.stderr,
                           node_missing=without_node),f,indent=2)
        self.assertEqual(cp.returncode,expect,cp.stderr[-1000:]+'\n'+cp.stdout[-800:])
        return json.loads(cp.stderr.strip().splitlines()[-1] if expect==2 else cp.stdout)

    def test_isolated(self):
        self.assertTrue(sys.flags.isolated)
        self.assertNotEqual(sys.prefix,sys.base_prefix)
        self.assertTrue(self.package.is_relative_to(Path(sys.prefix).resolve()))
        self.assertNotIn(Path(__file__).resolve().parents[1],map(Path,sys.path))
        for k in ('sim','isaacsim','rclpy','mujoco'):
            self.assertIsNone(importlib.util.find_spec(k),k)
        self.assertFalse((self.package/'setup/run_robotcell.py').exists())
        result=self.invoke('doctor','doctor',console=True)
        self.assertEqual(result['distribution'],'0.1.0.dev3')
        self.assertEqual(result['assets']['files'],33)
        self.assertTrue(result['archived_robot'])
        self.assertFalse(result['live_robot'])
        self.assertEqual(result['runtime']['epanet'],'2.2')
        self.assertIn('Node.js',self.invoke('no_node','doctor',expect=2,without_node=True)['error'])

    def test_intake_clarification(self):
        source=self.data/'ambiguous.txt'
        text='一台水泵和一个清水池，想做异常检测。\r\n'
        source.write_bytes(text.encode('utf-8-sig'))
        result=self.invoke('ambiguous','evaluate','--brief-file',source,'--detector','absent.py',
                           '--output','questions',expect=3,without_node=True)
        self.assertEqual(result['brief'],text)
        self.assertEqual([v['service'] for v in result['choices'] if v['supported']],['delivery'])
        self.assertEqual([p.name for p in (self.data/'questions').iterdir()],['intake.json'])
        answers=self.invoke('clarified','plan','--brief-file',source,'--service','delivery',
                            '--capacity-m3','12','--layout','level-guard','--alternatives',
                            '--output','clarified.json',without_node=True)
        self.assertEqual(answers['brief'],text)
        self.assertEqual(answers['sensitivity'],{'demand_lps':[2.,4.,6.]})
        self.assertEqual(answers['origins']['capacity_m3'],'option')
        # The pinned intake requests the service boundary before assessing a named analyte.
        # The explicit quality service is always refused, as is forcing delivery for chlorine.
        chlorine='Monitor chlorine in a water distribution tank'
        self.invoke('chlorine_as_delivery','plan','--brief',chlorine,'--service','delivery',
                    '--output','chemical.json',expect=4)
        for tag,text,code in [('quality','Monitor water quality in a distribution tank',4),
                              ('chlorine',chlorine,3),
                              ('two_pumps','Water delivery from 2 pumps',4),
                              ('two_domains','Monitor water delivery and robot handoff',3),
                              ('range','Water delivery at 3 to 6 L/s',3),
                              ('precision','Water delivery at 3.97 L/s',3),
                              ('fractional_jobs','Check robot handoff of 2.5 packages',3)]:
            r=self.invoke(tag,'plan','--brief',text,'--output',tag+'.json',expect=code)
            self.assertNotEqual(r['status'],'ready')
            self.assertNotIn('plan',read(self.data/(tag+'.json')))
        p=self.invoke('integer','plan','--brief',WATER,'--demand-lps','4','--capacity-m3','12','--output','integer.json')
        q=self.invoke('float','plan','--brief',WATER,'--demand-lps','4.0','--capacity-m3','12.0','--output','float.json')
        self.assertEqual(p['file_sha256'],q['file_sha256'])
        self.assertEqual(p['plan_id'],q['plan_id'])

    def test_absent_dependencies_and_bad_bindings(self):
        clone=self.output/'damaged'
        shutil.copytree(self.package,clone/'plantarena_local',ignore=shutil.ignore_patterns('study_fairness.py','__pycache__'))
        custom=[sys.executable,'-I','-B','-c',
                "import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('plantarena_local',run_name='__main__')",str(clone)]
        failure=self.invoke('missing_reader','doctor',expect=2,entry=custom)
        self.assertIn('study_fairness.py',failure['error'])
        (clone/'plantarena_local/sim/profile_demo/study_fairness.py').write_text('raise RuntimeError("corrupt")')
        self.assertIn('changed',self.invoke('changed_reader','doctor',expect=2,entry=custom)['error'])
        for name,extra,code in [('live_guard',[],4),('missing_pin',['--recorded-pair','missing'],2),
                                ('missing_archive',['--recorded-pair','missing','--pair-sha256',BAD],2)]:
            self.invoke(name,'evaluate','--brief',ROBOT,'--detector','not-called.py',
                        '--output',name,*extra,expect=code,without_node=True)
            self.assertFalse((self.data/name).exists())
        self.invoke('missing_detector','evaluate','--brief',WATER,'--detector','not-here.py',
                    '--output','missing detector',expect=2)
        self.assertFalse((self.data/'missing detector').exists())

    def test_reviewed_and_direct(self):
        path=self.data/'reviewed'
        detector=self.data/'rolling detector.py'
        copy=self.invoke('rolling_example','example','--rolling',detector)
        plan=self.invoke('review','plan','--brief',WATER,'--layout','level-guard','--capacity-m3','12',
                         '--alternatives','--output','review.json',console=True)
        self.assertEqual(plan['file_sha256'],sha(self.data/'review.json'))
        self.assertEqual(plan['execution'],'fresh_epanet')
        self.assertEqual(len(plan['candidates']),3)
        args=['evaluate','--plan','review.json','--detector',detector,'--output',path]
        self.invoke('wrong_review_pin',*args,'--plan-sha256',BAD,expect=2)
        self.invoke('override',*args,'--seed','207',expect=2)
        modified=read(self.data/'review.json')
        modified['origins']['capacity_m3']='default'
        put(self.data/'edited.json',modified)
        self.invoke('edited_plan','evaluate','--plan','edited.json','--detector',detector,'--output',path,expect=2)
        self.assertFalse(path.exists())
        answer=self.invoke('reviewed',*args,'--plan-sha256',plan['file_sha256'])
        self.assertEqual(answer['receipt_sha256'],sha(path/'receipt.json'))
        self.assertEqual(answer['detector_sha256'],copy['sha256'])
        self.assertEqual(answer['source'],'fresh_epanet')
        self.assertEqual(answer['summary']['verified'],3)
        self.assertEqual(answer['summary']['incremental_cells'],2)
        self.assertFalse(answer['summary']['effect_stable'])
        self.assertEqual(sum(c['decisions'] for c in answer['cells']),21240)
        self.assertEqual(answer['reader'],'plantarena.offline_fairness.v1')
        self.assertFalse(answer['admitted'])
        self.assertIsNone(answer['formal_rank'])
        self.assertEqual(read(path/'intake.json'),read(self.data/'review.json'))
        direct=self.invoke('direct','evaluate','--brief',WATER,'--capacity-m3','12','--demand-lps','4',
                           '--layout','level-guard','--detector',detector,'--output','direct',console=True)
        self.assertEqual(direct['cells'],answer['cells'][:1])
        self.assertEqual(direct['detector_sha256'],answer['detector_sha256'])
        detector.write_text('raise RuntimeError("must not execute during verification")\n',encoding='utf-8')
        self.invoke('wrong_receipt','verify',path,'--receipt-sha256',BAD,expect=2,without_node=True)
        rec=self.invoke('verify_reviewed','verify',path,'--receipt-sha256',answer['receipt_sha256'],without_node=True)
        self.assertTrue(rec['external_input_pin'] and rec['dual_review'])
        self.assertEqual(rec['cells'],answer['cells'])
        output=self.data/'coverage.json'
        self.invoke('coverage_inside','coverage',path,'--output',path/'unwanted.json',expect=2,without_node=True)
        self.invoke('coverage_bad_pin','coverage',path,'--output',output,'--receipt-sha256',BAD,expect=2,without_node=True)
        self.assertFalse(output.exists())
        summary=self.invoke('coverage_reviewed','coverage',path,'--output',output,
                            '--receipt-sha256',answer['receipt_sha256'],without_node=True)
        self.assertTrue(summary['dual_review'] and summary['external_input_pin'])
        self.assertEqual(summary['sha256'],sha(output))
        self.assertEqual(summary['input_receipt_sha256'],answer['receipt_sha256'])
        self.assertEqual(summary['receipt_sha256'],answer['study_receipt_sha256'])
        report=read(output)
        self.assertEqual(report['distribution'],'0.1.0.dev3')
        self.assertEqual(report['version'],'plantarena.service_coverage.v1')
        self.assertFalse(report['participant_code_executed'])
        self.assertEqual([c['service']['recovery_state'] for c in report['cells']],
                         ['confirmed','no_incremental_shortage','right_censored'])
        self.assertEqual(sha(path/'receipt.json'),answer['receipt_sha256'])
        self.assertEqual(read(path/'independent.json')['formal_rank'],None)
        bad=self.data/'tampered'
        shutil.copytree(self.data/'direct',bad)
        altered=read(bad/'independent.json')
        altered['summary']['rank']=1
        put(bad/'independent.json',altered)
        self.invoke('tamper_receipt','verify',bad,expect=2,without_node=True)
        receipts=read(bad/'receipt.json')
        receipts['independent.json']=sha(bad/'independent.json')
        put(bad/'receipt.json',receipts)
        self.assertIn('readback',self.invoke('tamper_rehashed','verify',bad,expect=2,without_node=True)['error'])

    def test_original_layout_control(self):
        detector=self.data/'control.py'
        detector.write_text('def initialize(header):return None\ndef score(frame,state):return 1.0\n')
        result=self.invoke('clean','evaluate','--brief',WATER,'--detector',detector,
                           '--normal-control','--output','control')
        self.assertEqual(result['cells'][0]['physical']['excess'],0.)
        self.assertFalse(result['cells'][0]['eligible'])
        self.assertIn('OCCUPANCY',read(self.data/'control/study/study.json')['rows'][0]['ineligibility'])
        self.invoke('no_unsplit_coverage','coverage','control','--output','unavailable.json',expect=4)
        self.assertFalse((self.data/'unavailable.json').exists())

    @unittest.skipUnless(ARCHIVES,'Intact archived intake studies and recorded robot pair required')
    def test_archived_handoff(self):
        orig=self.invoke('robot_original','verify',self.reviewed/'robot02',
                         '--receipt-sha256',ROBOT_PIN,without_node=True)
        self.assertEqual(orig['source'],'archived_isaac_ros2')
        self.assertEqual(sha(self.pair/'manifest.json'),PAIR_PIN)
        detector=self.data/'archived handoff.py'
        self.invoke('robot_detector','example','--rolling',detector)
        path=self.data/'archived handoff'
        pin=self.invoke('robot_plan','plan','--brief',ROBOT,'--delay-generation','2','--hold-s','15',
                        '--seed','207','--output','robot.json')
        self.assertEqual(pin['execution'],'recorded_pair_only')
        self.assertEqual(read(self.data/'robot.json'),read(self.reviewed/'robot02/intake.json'))
        args=['evaluate','--plan','robot.json','--plan-sha256',pin['file_sha256'],'--detector',detector,
              '--output',path]
        self.invoke('robot_guard_reviewed',*args,expect=4)
        self.invoke('wrong_pair',*args,'--recorded-pair',self.pair,'--pair-sha256',BAD,expect=2)
        self.invoke('wrong_workload','evaluate','--brief',ROBOT,'--delay-generation','2','--hold-s','18',
                    '--seed','207','--detector',detector,'--output',path,'--recorded-pair',self.pair,
                    '--pair-sha256',PAIR_PIN,expect=2)
        self.assertFalse(path.exists())
        answer=self.invoke('robot_recorded',*args,'--recorded-pair',self.pair,'--pair-sha256',PAIR_PIN)
        self.assertEqual(answer['source'],'archived_isaac_ros2')
        self.assertFalse(answer['admitted'])
        self.assertEqual(answer['cells'],orig['cells'])
        self.assertEqual(answer['cells'][0]['decisions'],618)
        self.assertEqual(answer['cells'][0]['physical']['excess'],1)
        self.assertFalse(answer['cells'][0]['eligible'])
        self.assertEqual(read(path/'execution.json')['recorded_manifest_sha256'],PAIR_PIN)
        detector.write_text('raise RuntimeError("never import me")')
        verified=self.invoke('robot_verified','verify',path,'--receipt-sha256',answer['receipt_sha256'],
                             console=True,without_node=True)
        self.assertTrue(verified['dual_review'] and verified['external_input_pin'])
        self.assertEqual(verified['cells'],orig['cells'])
        self.assertEqual(sha(self.pair/'manifest.json'),PAIR_PIN)
        self.invoke('robot_no_coverage','coverage',path,'--output','invalid robot.json',expect=4,without_node=True)
        self.assertFalse((self.data/'invalid robot.json').exists())

    @unittest.skipUnless(ARCHIVES,'Archive fixtures required')
    def test_previous_water_and_coverage(self):
        root=Path(ARCHIVES).resolve()
        original=self.invoke('water_original','verify',self.reviewed/'water02','--receipt-sha256',WATER_PIN,without_node=True)
        self.assertTrue(original['dual_review'] and original['external_input_pin'])
        self.assertEqual(original['cells'],read(self.reviewed/'water02/independent.json')['cells'])
        prior=root/'plantarena_install_20261221/clean A/evidence01/user files/separate study'
        old=self.invoke('first_release','verify',prior,'--receipt-sha256',
                        '2b1c141a87eea31ca00e52c69b09f15571545bffce29a036a8e25f8bedd7f35e',without_node=True)
        self.assertFalse(old['dual_review'])
        self.assertEqual(old['summary'],read(prior/'study.json')['summary'])
        blind=root/'plantarena_blind_20261221/participant_a/paired'
        receipt=self.invoke('blind_coverage','coverage',blind,'--output','prior coverage.json',
                            '--receipt-sha256',BLIND_PIN,without_node=True)
        self.assertFalse(receipt['dual_review'])
        self.assertTrue(receipt['external_input_pin'])
        expected=root/'plantarena_install_metrics_20261221/clean A/archives01/participant_a_paired.json'
        self.assertEqual(sha(expected),'d7c829769cc4187877b367e6f987be2c5d0dcadd1b2ad3cc02492f4037db9c3d')
        self.assertEqual(read(self.data/'prior coverage.json')['cells'],read(expected)['cells'])


if __name__=='__main__':
    if not DEST:
        raise SystemExit('Specify a fresh PLANTARENA_DEV3_TEST_OUTPUT')
    unittest.main(verbosity=2)
