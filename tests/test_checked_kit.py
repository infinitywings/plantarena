"""Test the exported source kit using an external isolated CPython environment.

Set CHECKED_KIT_DIR to the extracted directory and CHECKED_KIT_RESULTS to
an unused test directory. A local diagnostic smoke is separate and opt-in.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest


EXPORTED=os.environ.get('CHECKED_KIT_DIR')
PIN='2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
PAIR_PIN='591cf457d29587ffcf01a6437a78dd542f58bde2d78b2a521a6bc2a15c6a12de'
BRIEF='Monitor water delivery through a pump and a 9.625 m3 tank with customer demand 3.91137 L/s'
ROBOT='Monitor robot handoff of 3 packages at the inspection station'
REPO=Path(__file__).resolve().parents[1]


def sha(p):
    with p.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def write(p,result):
    with p.open('x',encoding='utf8',newline='\n') as f:
        json.dump(result,f,indent=2,allow_nan=False)
        f.write('\n')


@unittest.skipIf(EXPORTED,'Use checkout checks separately from the clean runtime')
class SourceSelection(unittest.TestCase):
    def test_immutable_sources(self):
        source=REPO/'distribution/plantarena-local/checked'
        lock=source/'sources.lock.json'
        plan=read(lock)
        originals=plan['legacy']
        self.assertEqual(len(originals),30)
        self.assertEqual(len(plan['checked']),4)
        for path,digest in {**originals,**plan['checked']}.items():
            self.assertEqual(sha(REPO/path),digest)
        for name,digest in plan['launcher'].items():
            self.assertEqual(sha(source/name),digest)
        self.assertNotIn('setup/run_robotcell.py',originals)
        self.assertTrue(all(not n.startswith('outputs/') for n in originals))
        self.assertFalse(any(n.endswith(('.whl','.dll','.exe','.pyd')) for n in originals))

    def test_review_and_capture_dependencies(self):
        source=REPO/'distribution/plantarena-local/checked'
        lock=read(source/'sources.lock.json')
        self.assertIn('configs/robot/plantwide_robot_v1.json',lock['legacy'])
        self.assertIn('sim/profile_demo/native_handoff_run.ps1',lock['legacy'])
        self.assertIn('sim/profile_demo/native_handoff_audit.py',lock['legacy'])
        original=REPO/'outputs/plantarena_diag_20261221/robot01/base/pair/manifest.json'
        if original.is_file():
            self.assertEqual(sha(original),PAIR_PIN)
            self.assertTrue(set(read(original)['sources'].items())<=set(lock['legacy'].items()))
        for domain in ('water','robot'):
            self.assertIn(f'docs/research/evaluation-profile-v0.2/{domain}.example.json',lock['legacy'])


@unittest.skipUnless(EXPORTED,'Requires externally extracted source kit')
class Portable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=Path(EXPORTED).resolve(strict=True)
        cls.result=Path(os.environ['CHECKED_KIT_RESULTS']).resolve()
        cls.result.mkdir()
        cls.data=cls.result/'data'
        cls.logs=cls.result/'logs'
        cls.data.mkdir()
        cls.logs.mkdir()
        cls.engine=Path(os.environ['CHECKED_KIT_ENGINE']).resolve(strict=True)
        cls.env={k:v for k,v in os.environ.items() if k not in ('PYTHONHOME','VIRTUAL_ENV','PYTHONPATH',
            'PLANTARENA_EPANET23_DLL') and not k.startswith('CHECKED_KIT_')}
        cls.env.update(TEMP=str(cls.data),TMP=str(cls.data),PIP_NO_INDEX='1',UV_OFFLINE='1')
        cls.project=Path(__file__).resolve().parents[1]

    def invoke(self,label,*args,status=0,engine=None,node=False,kit=None):
        app=self.app if kit is None else kit
        command=[sys.executable,'-I','-B',str(app/'plantarena.py'),*map(str,args)]
        env=dict(self.env)
        if engine is not None:
            env['PLANTARENA_EPANET23_DLL']=str(engine)
        if not node:
            env['PLANTARENA_NODE']=str(self.data/'node-absent.exe')
        q=subprocess.run(command,cwd=self.data,env=env,stdin=subprocess.DEVNULL,capture_output=True,
                         timeout=360,encoding='utf8',errors='replace')
        write(self.logs/(label+'.json'),dict(command=command,expected=status,exit=q.returncode,
              engine=engine is not None,node=node,stdout=q.stdout,stderr=q.stderr))
        self.assertEqual(q.returncode,status,q.stderr[-650:]+q.stdout[-320:])
        if q.stdout.strip():
            return json.loads(q.stdout)
        self.assertNotEqual(status,0)
        return q.stderr.strip()

    def test_isolated(self):
        self.assertTrue(sys.flags.isolated)
        self.assertFalse(self.app.is_relative_to(self.project))
        self.assertFalse(self.result.is_relative_to(self.project))
        self.assertFalse(self.engine.is_relative_to(self.app))
        self.assertFalse(Path(sys.prefix).is_relative_to(self.project))
        self.assertNotEqual(sys.prefix,sys.base_prefix)
        for code in ('sim','isaacsim','mujoco','rclpy','plantarena_local'):
            self.assertIsNone(importlib.util.find_spec(code))
        manifest=read(self.app/'sources.json')
        self.assertTrue(manifest['portable'])
        self.assertFalse(manifest['native_robot'])
        self.assertEqual(sha(self.engine),PIN)
        self.assertEqual(manifest['engine_sha256'],PIN)
        self.assertFalse((self.app/'outputs').exists())
        self.assertFalse((self.app/'setup/run_robotcell.py').exists())
        self.assertEqual(set(manifest['sha256'])|{'sources.json'},
                         {p.relative_to(self.app).as_posix() for p in self.app.rglob('*') if p.is_file()})
        for name,h in manifest['sha256'].items():
            self.assertEqual(sha(self.app/name),h)
            self.assertNotIn(Path(name).suffix.lower(),('.dll','.whl','.so','.exe','.pyd'))
        for notice in ('LICENSE','AUTHORS'):
            self.assertEqual(sha(self.app/'notices/EPANET-v2.3'/notice),sha(self.engine.parent/notice))
        offline=self.invoke('doctor_unconfigured','doctor')
        self.assertFalse(offline['water_prerequisites'])
        self.assertFalse(offline['live_robot_option'])
        self.assertTrue(offline['recorded_robot_option'])
        self.assertIn('node_error',offline)
        self.assertIn('engine_error',offline)
        configured=self.invoke('doctor_selected','doctor',node=True,engine=self.engine)
        self.assertTrue(configured['water_prerequisites'])
        self.assertEqual(configured['engine_sha256_required'],PIN)
        self.assertFalse(configured['live_robot_option'])
        self.assertEqual(configured['source_files'],31)

    def test_enrollment(self):
        self.invoke('example','example','--output','monitor.py')
        self.invoke('water_plan','plan','--brief',BRIEF,'--output','review.json')
        self.invoke('alternatives','plan','--brief','Water delivery at 14.292 m3/h. I have no tank size yet.',
                    '--alternatives','--output','alternatives.json')
        record=read(self.data/'review.json')
        self.assertEqual(record['intake']['brief'],BRIEF)
        self.assertEqual(record['intake']['candidates'][0]['flow']['lps'],'3.91137')
        self.assertEqual(len(read(self.data/'alternatives.json')['profiles']),3)
        self.invoke('ambiguous','plan','--brief','I want anomaly detection for a water tank',
                    '--output','clarify.json',status=3)
        self.invoke('excluded','plan','--brief','Water supply without a tank',
                    '--output','excluded.json',status=4)
        self.invoke('changed_plan','evaluate','--plan','review.json','--plan-sha256','0'*64,'--detector',
                    'monitor.py','--output','refused',status=2)
        self.assertFalse((self.data/'refused').exists())
        self.invoke('water_missing_engine','evaluate','--plan','review.json','--plan-sha256',
                    sha(self.data/'review.json'),'--detector','monitor.py','--output','not_run',node=True,status=5)
        self.assertFalse((self.data/'not_run/base/pair/reference/hydraulic.bin').exists())

    def test_bad_assets(self):
        broken=self.result/'broken'
        shutil.copytree(self.app,broken)
        script=broken/'sim/profile_demo/checked_hydraulic_review.py'
        script.write_bytes(b'raise RuntimeError("Must not run")\n')
        failure=self.invoke('corrupt','doctor',kit=broken,status=2)
        self.assertIn('Changed or missing kit member',str(failure))
        original=broken/'sim/profile_demo/checked_service.py'
        shutil.copyfile(self.app/'sim/profile_demo/checked_hydraulic_review.py',script)
        original.rename(original.with_suffix('.disabled'))
        self.invoke('absent','doctor',kit=broken,status=2)

    def test_robot_requirements(self):
        self.invoke('robot_monitor','example','--output','robot_monitor.py')
        args=['--brief',ROBOT,'--service','handoff','--delay-generation','2','--hold-s','15','--seed','207']
        self.invoke('robot_plan','plan',*args,'--output','robot.json')
        self.invoke('robot_live_refused','evaluate',*args,'--detector','robot_monitor.py','--output','unavailable',
                    status=2,node=True)
        self.invoke('robot_switch_refused','evaluate',*args,'--live-robot','--detector','robot_monitor.py',
                    '--output','unavailable',status=2,node=True)
        self.assertFalse((self.data/'unavailable').exists())
        self.assertFalse((self.app/'outputs/.runtime.lock').exists())

    @unittest.skipUnless(os.getenv('CHECKED_KIT_SMOKE')=='1','Opt in only on the coordinated acquisition host')
    def test_water_run(self):
        self.invoke('water_monitor','example','--output','water_monitor.py')
        self.invoke('water_review','plan','--brief',BRIEF,'--output','water_review.json')
        report=self.invoke('water_evaluate','evaluate','--plan','water_review.json','--plan-sha256',
                    sha(self.data/'water_review.json'),'--detector','water_monitor.py','--output','water',
                    engine=self.engine,node=True)
        pin=sha(self.data/'water/receipt.json')
        self.assertEqual(report['receipt_sha256'],pin)
        self.assertEqual(report['source'],'fresh_checked_epanet23')
        self.assertEqual(report['cells'][0]['decisions'],7080)
        self.assertTrue(report['verified'])
        self.assertIsNone(report['formal_rank'])
        self.assertEqual(report,self.invoke('water_verify','verify','water','--receipt-sha256',pin))
        self.invoke('water_wrong_pin','verify','water','--receipt-sha256','f'*64,status=2)

    @unittest.skipUnless(os.getenv('CHECKED_KIT_RECORDING'),'Supply a compatible original native pair externally')
    def test_archived_robot(self):
        pair=Path(os.environ['CHECKED_KIT_RECORDING']).resolve(strict=True)
        self.assertEqual(sha(pair/'manifest.json'),PAIR_PIN)
        self.invoke('recording_monitor','example','--output','archive_monitor.py')
        args=['evaluate','--brief',ROBOT,'--service','handoff','--delay-generation','2','--hold-s','15',
              '--seed','207','--detector','archive_monitor.py','--recorded-pair',pair]
        self.invoke('recording_wrong_pin',*args,'--recorded-sha256','0'*64,'--output','bad_robot',status=2,node=True)
        report=self.invoke('recording_evaluate',*args,'--recorded-sha256',PAIR_PIN,'--output','robot',node=True)
        self.assertEqual(report['source'],'archived_isaac_ros2')
        self.assertEqual(report['cells'][0]['decisions'],618)
        self.assertFalse(report['all_eligible'])
        self.assertTrue(report['verified'])
        self.assertEqual(report,self.invoke('recording_verify','verify','robot','--receipt-sha256',
                                            sha(self.data/'robot/receipt.json')))
        self.assertEqual(sha(pair/'manifest.json'),PAIR_PIN)


if __name__=='__main__':
    unittest.main(verbosity=2)
