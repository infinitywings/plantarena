"""Installed dev5 new-user regression. Use the isolated interpreter with -I -B."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import unittest


BRIEF='I want to test an anomaly detector for water delivery. There is a pump and one storage tank, and customer demand is 14.292 m³/h. I have no tank size yet.'
DEST=os.getenv('PLANTARENA_DEV5_DEST')
PIN='09b04e6a1e48a425e1fa9aff25ffa3d7b7e3fe2dc3b80d1c3e38b550fa6c133c'
ROBOT='d2657fae0219b571d4e63cf474d7cec06da8d9fdcb20dfee4f070a38f992f5a1'


def read(p):
    return json.loads(p.read_bytes())


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


@unittest.skipUnless(DEST,'Run inside the installed dev5 environment with explicit fixtures')
class Portable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=Path(DEST).resolve()
        cls.archives=Path(os.environ['PLANTARENA_DEV5_ARCHIVES']).resolve(strict=True)
        cls.root.mkdir()
        cls.logs=cls.root/'logs'
        cls.logs.mkdir()
        cls.data=cls.root/'researcher files'
        cls.data.mkdir()

    def call(self,tag,*args,expect=0,node=False,console=False):
        cmd=[str(Path(sys.executable).with_name('plantarena-local.exe'))] if console else [
            sys.executable,'-I','-B','-m','plantarena_local']
        cmd.extend(map(str,args))
        env={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','PYTHONHOME','VIRTUAL_ENV')
             and not k.startswith('PLANTARENA_DEV5_')}
        if not node:
            env['PLANTARENA_NODE']=str(self.data/'absent.exe')
        p=subprocess.run(cmd,env=env,cwd=self.data,stdin=subprocess.DEVNULL,timeout=220,
                         capture_output=True,encoding='utf8',errors='replace')
        with (self.logs/(tag+'.json')).open('x',encoding='utf8') as f:
            json.dump(dict(args=cmd,exit=p.returncode,expected=expect,stdout=p.stdout,stderr=p.stderr,node=node),f)
        self.assertEqual(p.returncode,expect,p.stderr[-500:]+p.stdout[-500:])
        return json.loads(p.stdout if expect!=2 else p.stderr.splitlines()[-1])

    def test_cli(self):
        self.assertTrue(sys.flags.isolated)
        self.assertNotEqual(sys.prefix,sys.base_prefix)
        for module in ('sim','isaacsim','rclpy','mujoco'):
            self.assertIsNone(importlib.util.find_spec(module))
        self.assertTrue(Path(importlib.util.find_spec('plantarena_local').origin).resolve().is_relative_to(
            Path(sys.prefix).resolve()))
        report=self.call('doctor','doctor',node=True,console=True)
        self.assertEqual(report['assets']['files'],37)
        self.assertEqual(report['distribution'],'0.1.0.dev5')
        self.assertFalse(report['live_robot'])

    def test_exact_study(self):
        args=['decimal','plan','--brief',BRIEF,'--layout','level-guard','--alternatives','--output','plan.json']
        response=self.call('plan',*args,console=True)
        plan=read(self.data/'plan.json')
        self.assertEqual(response['file_sha256'],digest(self.data/'plan.json'))
        self.assertEqual(response['version'],'plantarena.intake.water.v3')
        self.assertEqual(plan['brief'],BRIEF)
        self.assertEqual(plan['request']['brief'],BRIEF)
        self.assertEqual(plan['origins']['capacity_m3'],'default')
        self.assertEqual([c['assumptions']['capacity_m3'][0] for c in plan['candidates']],[12.,8.,16.])
        self.assertEqual(plan['sensitivity'],{'capacity_m3':[8.,12.,16.]})
        self.assertEqual(plan['explicit_unknowns'][0]['statement'],'I have no tank size yet')
        earlier=read(self.archives/'plantarena_dev5_20261221/repro/changed.json')
        for old,new in zip(earlier['candidates'],plan['candidates'],strict=True):
            self.assertEqual(old['profile']['objects'],new['profile']['objects'])
            self.assertEqual(new['profile']['brief'],BRIEF)
            self.assertEqual(new['flow'],{'lps':'3.97','m3_s':'0.00397'})
        self.call('example','example','--rolling','monitor.py')
        run=self.call('evaluate','decimal','evaluate','--plan','plan.json','--plan-sha256',
                      response['file_sha256'],'--output','run','--detector','monitor.py',node=True)
        folder=self.data/'run'
        self.assertEqual(run['receipt_sha256'],digest(folder/'receipt.json'))
        self.assertEqual(run['brief_sha256'],hashlib.sha256(BRIEF.encode('utf8')).hexdigest())
        self.assertEqual(read(folder/'intake.json'),plan)
        self.assertEqual(read(folder/'receipt.json')['intake.json'],digest(folder/'intake.json'))
        self.assertEqual(run['status'],'verified')
        self.assertEqual(sum(c['decisions'] for c in run['cells']),21240)
        self.assertEqual(len({c['pair_id'] for c in run['cells']}),3)
        for c in run['cells']:
            self.assertEqual(c['flow']['lps'],'3.97')
            self.assertEqual(c['flow']['native_inputs'],2)
            self.assertEqual(c['flow']['boundary_rows'],7200)
            self.assertEqual(c['flow']['judge_rows'],3600)
            for name in ['profile.json','pair/approved-profile.json','pair/profile.json']:
                self.assertEqual(read(folder/c['key']/name)['brief'],BRIEF)
        (self.data/'monitor.py').write_text('raise AssertionError("read-only check")\n')
        check=self.call('verify','decimal','verify','run','--receipt-sha256',run['receipt_sha256'])
        self.assertTrue(check['dual_review'] and check['external_input_pin'])
        self.assertEqual(check['cells'],run['cells'])
        self.assertEqual(check['brief_sha256'],run['brief_sha256'])
        self.call('bad_hash','decimal','verify','run','--receipt-sha256','0'*64,expect=2)

    def test_declined(self):
        for i,(brief,opts,expected) in enumerate([
                (BRIEF,['--capacity-m3','12'],3),
                (BRIEF+' There is no pump.',[],4),
                (BRIEF+' Explicit tank capacity 12 m3.',[],3),
                (BRIEF.replace('tank size yet','tank yet'),[],4),
                (BRIEF.replace('I have no tank size yet.','Customer demand is unknown.'),[],3),
                ('Water delivery. Tank capacity is unspecified.',['--capacity-m3','12'],3),
                ('Water delivery. Customer demand is unknown.',['--demand-lps','3.97'],3),
                ('Water delivery. No tank size yet. No filter.',[],4),
                ('Water delivery. There is no tank or pump.',[],4),
                ('Water delivery. The tank is not installed.',[],4),
                ('Water delivery. No customer demand yet.',[],4),
                ('Water delivery at 14.293 m3/h. I have no tank size yet.',[],3)]):
            with self.subTest(brief=brief):
                tag='decline'+str(i)
                result=self.call(tag,'decimal','evaluate','--brief',brief,'--layout','level-guard',
                                 '--alternatives',*opts,'--detector','missing.py','--output',tag,expect=expected)
                self.assertEqual(result['brief'],brief)
                self.assertNotIn('candidates',result)
                self.assertEqual([p.name for p in (self.data/tag).iterdir()],['intake.json'])

    def test_archives(self):
        folder=self.archives/'plantarena_dev4_20261221/clean A/evidence01/work area/trial'
        earlier=self.call('verify_dev4','decimal','verify',folder,'--receipt-sha256',PIN)
        self.assertEqual(earlier['version'],'plantarena.intake.water.v2')
        self.assertEqual(earlier['cells'][0]['decisions'],7080)
        handoff=self.call('verify_robot','verify',self.archives/'plantarena_diag_20261221/intake/robot02',
                          '--receipt-sha256',ROBOT)
        self.assertFalse(handoff['cells'][0]['eligible'])
        self.assertEqual(handoff['source'],'archived_isaac_ros2')
        self.assertEqual(handoff['cells'][0]['decisions'],618)


if __name__=='__main__':
    unittest.main(verbosity=2)
