"""Installed-only dev4 conformance on a fresh Windows directory and pinned archives.

Use the installed interpreter with -I -B and set PLANTARENA_DEV4_DEST,
PLANTARENA_DEV4_ARCHIVES and PLANTARENA_DEV4_ARM (A or B).
"""
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest


DEST=os.environ.get('PLANTARENA_DEV4_DEST')
WATER='Monitor water delivery from a 10,000 L tank with demand '
ROBOT='Monitor robot handoff of 3 packages at the inspection station'
ARCHIVE_SHA='d2657fae0219b571d4e63cf474d7cec06da8d9fdcb20dfee4f070a38f992f5a1'
PAIR_SHA='591cf457d29587ffcf01a6437a78dd542f58bde2d78b2a521a6bc2a15c6a12de'
MONITOR_SHA='ffc32f1698040c6478f4a9615908af004d3727a3755260ffd8f51fb13402a298'
CELL_SHA='dde56e03e07b6ade5bf9b46d3a2d78549e0c083f0a644999f30b68ec0a9bcf18'
BAD='0'*64


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def put(path,record):
    with path.open('x',encoding='utf8',newline='\n') as f:
        json.dump(record,f,indent=2,allow_nan=False)
        f.write('\n')


@unittest.skipUnless(DEST,'Use an isolated dev4 installation with explicit evidence fixtures.')
class Installed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.arm=os.environ['PLANTARENA_DEV4_ARM']
        if cls.arm not in ('A','B'):
            raise ValueError('Expected A or B')
        cls.source=Path(os.environ['PLANTARENA_DEV4_ARCHIVES']).resolve(strict=True)
        cls.output=Path(DEST).resolve()
        cls.output.mkdir(parents=True,exist_ok=False)
        cls.data=cls.output/'work area'
        cls.logs=cls.output/'logs'
        cls.data.mkdir()
        cls.logs.mkdir()
        cls.package=Path(importlib.util.find_spec('plantarena_local').origin).resolve().parent
        cls.alias=Path(sys.executable).with_name('plantarena-local.exe')
        cls.options={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','PYTHONHOME','VIRTUAL_ENV')
                     and not k.startswith('PLANTARENA_DEV4_')}
        cls.options.update(PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1')
        put(cls.output/'environment.json',dict(isolated=bool(sys.flags.isolated),version=sys.version.split()[0],
                  installed=importlib.metadata.version('plantarena-local'),python=sys.executable,
                  package=str(cls.package),prefix=sys.prefix,paths=sys.path,
                  has_unrelated=[n for n in ['sim','isaacsim','rclpy','mujoco'] if importlib.util.find_spec(n)]))

    def call(self,tag,*args,code=0,alias=False,offline=False):
        prefix=[self.alias] if alias else [sys.executable,'-B','-I','-m','plantarena_local']
        cmd=list(map(str,[*prefix,*args]))
        env=dict(self.options)
        if offline:
            env['PLANTARENA_NODE']=str(self.data/'node_missing.exe')
        result=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,env=env,cwd=self.data,
                              timeout=300,encoding='utf8',errors='replace')
        put(self.logs/(tag+'.json'),dict(command=cmd,expected=code,exit=result.returncode,stdout=result.stdout,
                                       stderr=result.stderr,no_node=offline))
        self.assertEqual(result.returncode,code,result.stderr[-740:]+result.stdout[-400:])
        return json.loads(result.stderr.splitlines()[-1] if code==2 else result.stdout)

    def test_isolation(self):
        env=read(self.output/'environment.json')
        self.assertTrue(env['isolated'])
        self.assertFalse(env['has_unrelated'])
        self.assertNotEqual(sys.prefix,sys.base_prefix)
        self.assertEqual(env['installed'],'0.1.0.dev4')
        self.assertTrue(self.package.is_relative_to(Path(sys.prefix).resolve()))
        self.assertNotIn(Path(__file__).resolve().parents[1],map(Path,sys.path))
        doctor=self.call('doctor','doctor',alias=True)
        self.assertFalse(doctor['live_robot'])
        self.assertTrue(doctor['archived_robot'])
        self.assertEqual(doctor['assets']['files'],36)
        self.assertEqual(doctor['runtime']['epanet'],'2.2')
        self.assertEqual(doctor['distribution'],'0.1.0.dev4')
        self.assertEqual(doctor['assets']['manifest_sha256'],digest(self.package/'sources.json'))

    def test_fresh_decimal(self):
        rate='3.97 L/s' if self.arm=='A' else '14.292 m3/h'
        a=['--brief',WATER+rate,'--layout','level-guard']
        self.assertEqual(self.call('monitor','example','--rolling','monitor.py')['sha256'],MONITOR_SHA)
        plan=self.call('plan','decimal','plan',*a,'--output','review.json',alias=True,offline=True)
        self.assertEqual(plan['file_sha256'],digest(self.data/'review.json'))
        self.assertEqual(plan['candidates'][0]['flow'],{'lps':'3.97','m3_s':'0.00397'})
        approved=['decimal','evaluate','--plan','review.json','--detector','monitor.py','--output','trial']
        self.call('bad_pin',*approved,'--plan-sha256',BAD,code=2)
        self.call('override',*approved,'--threshold','0.3',code=2)
        self.call('no_node',*approved,code=2,offline=True)
        self.assertFalse((self.data/'trial').exists())
        if self.arm=='A':
            answer=self.call('fresh',*approved,'--plan-sha256',plan['file_sha256'])
        else:
            answer=self.call('fresh','decimal','evaluate',*a,'--detector','monitor.py','--output','trial',alias=True)
        path=self.data/'trial'
        self.assertEqual(read(path/'intake.json'),read(self.data/'review.json'))
        self.assertEqual(answer['receipt_sha256'],digest(path/'receipt.json'))
        self.assertEqual(answer['detector_sha256'],MONITOR_SHA)
        self.assertEqual(answer['status'],'verified')
        self.assertFalse(answer['admitted'])
        self.assertIsNone(answer['formal_rank'])
        self.assertEqual(answer['source'],'fresh_epanet')
        cell,=answer['cells']
        self.assertEqual((cell['decisions'],cell['flow']['native_inputs'],cell['flow']['boundary_rows'],
                          cell['flow']['judge_rows']),(7080,2,7200,3600))
        self.assertEqual(cell['physical']['first_incremental'],1270)
        self.assertTrue(cell['eligible'])
        self.assertEqual(cell['alarms']['case']['timely'],1)
        self.assertEqual(cell['alarms']['reference']['occupied'],0)
        (self.data/'monitor.py').write_text('raise RuntimeError("Do not execute during verification")\n')
        self.call('bad_receipt','decimal','verify',path,'--receipt-sha256',BAD,code=2,offline=True)
        verified=self.call('offline','decimal','verify',path,'--receipt-sha256',answer['receipt_sha256'],offline=True)
        self.assertEqual(verified['cells'],answer['cells'])
        self.assertTrue(verified['external_input_pin'] and verified['dual_review'])
        src=self.source/'plantarena_decimal_20261221/suite02/litres/evaluation'
        reference=self.call('checkout','decimal','verify',src,'--receipt-sha256',CELL_SHA,offline=True)
        self.assertEqual(verified['cells'],reference['cells'])
        self.call('wrong_reader','verify',path,code=2,offline=True)
        self.call('wrong_coverage','coverage',path,'--output','invalid_coverage.json',code=2,offline=True)
        self.assertFalse((self.data/'invalid_coverage.json').exists())
        bad=self.data/'changed'
        shutil.copytree(path,bad)
        raw=(bad/'intake.json').read_bytes()
        altered=raw.replace(b'0.00397,',b'0.003970000000000000001,',1)
        self.assertNotEqual(raw,altered)
        self.assertEqual(json.loads(raw),json.loads(altered))
        (bad/'intake.json').write_bytes(altered)
        outer=read(bad/'receipt.json')
        outer['intake.json']=digest(bad/'intake.json')
        (bad/'receipt.json').write_text(json.dumps(outer))
        error=self.call('precision_change','decimal','verify',bad,code=2,offline=True)
        self.assertIn('Demand differs',error['error'])

    def test_rejections(self):
        for key,brief,code in [('unclear','Water quality monitoring',4),
                               ('service','Anomaly detection for a water tank',3),
                               ('range','Water delivery from 3.97 to 4 L/s',3),
                               ('rounding',WATER+'3.97000000001 L/s',3),
                               ('inexact',WATER+'14.293 m3/h',3),
                               ('rating','Water delivery with a 3.97 L/s pump',3),
                               ('handoff',ROBOT,3)]:
            row=self.call(key,'decimal','evaluate','--brief',brief,'--detector','missing.py',
                          '--output',key,code=code,offline=True)
            self.assertNotIn('candidates',row)
            self.assertEqual([p.name for p in (self.data/key).iterdir()],['intake.json'])
        self.call('legacy_precision','plan','--brief',WATER+'3.97 L/s','--output','old.json',code=3)

    def test_previous_water(self):
        self.call('example','example','--rolling','previous.py')
        answer=self.call('legacy','evaluate','--brief',WATER+'4 L/s','--layout','level-guard',
                         '--detector','previous.py','--output','previous')
        self.assertEqual(answer['version'],'plantarena.intake.v1')
        self.assertEqual(answer['cells'][0]['decisions'],7080)
        self.assertAlmostEqual(answer['cells'][0]['physical']['excess'],0.1706421878561379,places=10)
        self.assertEqual(answer['cells'],self.call('previous_verify','verify','previous',
                         '--receipt-sha256',answer['receipt_sha256'],offline=True)['cells'])
        self.call('coverage','coverage','previous','--receipt-sha256',answer['receipt_sha256'],
                  '--output','coverage.json',offline=True)
        coverage=read(self.data/'coverage.json')
        self.assertEqual(coverage['verified_cells'],1)
        self.assertEqual(coverage['distribution'],'0.1.0.dev4')
        self.assertFalse(coverage['participant_code_executed'])

    def test_robot(self):
        archives=self.source/'plantarena_diag_20261221'
        pair=archives/'robot01/base/pair'
        old=self.call('robot_verify','verify',archives/'intake/robot02','--receipt-sha256',ARCHIVE_SHA,offline=True)
        self.assertEqual(old['source'],'archived_isaac_ros2')
        self.assertEqual(old['cells'][0]['decisions'],618)
        self.assertEqual(digest(pair/'manifest.json'),PAIR_SHA)
        self.call('robot_monitor','example','--rolling','robot.py')
        plan=self.call('robot_plan','plan','--brief',ROBOT,'--delay-generation','2',
                       '--hold-s','15','--seed','207','--output','robot.json')
        self.assertEqual(plan['execution'],'recorded_pair_only')
        cmd=['evaluate','--plan','robot.json','--plan-sha256',plan['file_sha256'],
             '--detector','robot.py','--output','reprojected']
        self.call('no_live_robot',*cmd,code=4)
        self.call('wrong_pair',*cmd,'--recorded-pair',pair,'--pair-sha256',BAD,code=2)
        fresh=self.call('robot_reprojection',*cmd,'--recorded-pair',pair,'--pair-sha256',PAIR_SHA)
        self.assertEqual(fresh['cells'],old['cells'])
        self.assertFalse(fresh['cells'][0]['eligible'])
        self.assertEqual(fresh['cells'][0]['physical']['excess'],1)
        self.assertEqual(digest(pair/'manifest.json'),PAIR_SHA)


if __name__=='__main__':
    unittest.main(verbosity=2)
