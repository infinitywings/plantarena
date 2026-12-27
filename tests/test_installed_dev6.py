"""Test dev6 from installed Windows Python with -I -B and pinned offline fixtures."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest


DEST=os.environ.get('PLANTARENA_DEV6_DEST')
PINS={
    'study2':('998d82748bd5fcbe310c598bab9f3c967a109b5bb06229f9e8ba48b81b97ba29',
              '089785b61cccd91f25faa50975543d7f15c4764ae36add8417ce632fab32c022'),
    'clean':('b686b5ab920a7181c2a45fff5f90c2229144078bb3285d9f528dcff421ef4642',
             '590374ae0b45d83f758012bd33dcf62dae69c5bf98aa295eef6654c86ae549ec')}
BRIEF='Monitor water delivery from a 10,000 L tank with demand 3.97 L/s'
GUARD_PIN='bb49d41c45be1907c2acda923f0d4362ed06485c1281a99830105a410840cb7b'


def read(p):
    return json.loads(p.read_bytes())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def tree(path):
    return {f.relative_to(path).as_posix():sha(f) for f in path.rglob('*') if f.is_file()}


@unittest.skipUnless(DEST,'Set PLANTARENA_DEV6_DEST and PLANTARENA_DEV6_ARCHIVES for local Windows tests')
class Local(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=Path(DEST).resolve()
        cls.archives=Path(os.environ['PLANTARENA_DEV6_ARCHIVES']).resolve(strict=True)
        cls.guest=cls.archives/'plantarena_dev5_guest_20261221'
        cls.root.mkdir()
        cls.logs=cls.root/'logs'
        cls.logs.mkdir()
        cls.data=cls.root/'researcher files'
        cls.data.mkdir()

    def call(self,tag,*args,expect=0,node=False,console=False):
        prefix=[str(Path(sys.executable).with_name('plantarena-local.exe'))] if console else [
            sys.executable,'-I','-B','-m','plantarena_local']
        cmd=[*prefix,*map(str,args)]
        env={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','PYTHONHOME','VIRTUAL_ENV')
             and not k.startswith('PLANTARENA_DEV6_')}
        if not node:
            env['PLANTARENA_NODE']=str(self.data/'unavailable.exe')
        p=subprocess.run(cmd,cwd=self.data,env=env,timeout=250,capture_output=True,
                         stdin=subprocess.DEVNULL,encoding='utf8',errors='replace')
        with (self.logs/(tag+'.json')).open('x',encoding='utf8',newline='\n') as f:
            json.dump(dict(command=cmd,exit=p.returncode,expected=expect,node=node,stdout=p.stdout,stderr=p.stderr),f)
        self.assertEqual(p.returncode,expect,p.stderr[-680:]+p.stdout[-520:])
        if p.stdout.strip():
            return json.loads(p.stdout)
        return p.stderr.strip()

    def test_install(self):
        self.assertTrue(sys.flags.isolated)
        self.assertNotEqual(sys.prefix,sys.base_prefix)
        for missing in ('sim','isaacsim','rclpy','mujoco'):
            self.assertIsNone(importlib.util.find_spec(missing))
        package=Path(importlib.util.find_spec('plantarena_local').origin).resolve().parent
        self.assertTrue(package.is_relative_to(Path(sys.prefix)))
        self.assertEqual(sha(package/'setup/check_guarded_demand.py'),GUARD_PIN)
        self.assertFalse(list(package.rglob('*.dll')))
        doctor=self.call('doctor','doctor',node=True,console=True)
        self.assertEqual(doctor['distribution'],'0.1.0.dev6')
        self.assertEqual(doctor['assets']['files'],39)
        self.assertEqual(doctor['guard']['reader_sha256'],GUARD_PIN)
        self.assertIn('physically invalid',doctor['warning'])
        self.assertIn('chemistry',doctor['warning'])
        self.assertIsNone(doctor['guard']['physical_comparison'])

    def test_returning_guest(self):
        for name,(pin,expected) in PINS.items():
            root=self.guest/name
            before=tree(root)
            raw=self.call('legacy_'+name,'decimal','verify',root,'--receipt-sha256',pin)
            original=self.guest/('verify.json' if name=='study2' else 'clean-verify.json')
            self.assertEqual(raw,read(original))
            self.assertNotIn('guard',raw)
            result=self.call('guard_'+name,'guard',root,'--receipt-sha256',pin,'--output',name+'.json',
                             expect=5 if name=='study2' else 0,console=True)
            self.assertIsNone(result['physical_comparison'])
            self.assertFalse(result['admitted'])
            self.assertEqual(result['guard']['receipt_source'],'external')
            self.assertEqual(result['guard']['guard_sha256'],expected)
            self.assertEqual(sha(self.data/(name+'.json')),expected)
            self.assertEqual(result['guard']['violating_ticks'],937 if name=='study2' else 0)
            self.assertEqual(result['guard']['checked_ticks'],21240)
            self.assertEqual(result['physical_comparison_status'],
                             'withheld_numerical' if name=='study2' else 'undefined_no_event')
            self.assertEqual(read(self.data/(name+'.json'))['original_detector_report'],read(root/'independent.json'))
            self.assertEqual(tree(root),before)

    def test_refuse_bad_input(self):
        root=self.guest/'study2'
        pin=PINS['study2'][0]
        before=tree(root)
        self.call('missing_pin','guard',root,'--output','missing.json',expect=2)
        self.assertFalse((self.data/'missing.json').exists())
        bad=self.call('wrong_pin','guard',root,'--receipt-sha256',PINS['clean'][0],
                      '--output','bad.json',expect=2)
        self.assertEqual(bad['physical_comparison_status'],'withheld_invalid')
        self.assertIsNone(bad['physical_comparison'])
        self.assertEqual(read(self.data/'bad.json')['status'],'invalid_evidence')
        self.call('guard_inside','guard',root,'--receipt-sha256',pin,'--output',root/'inside.json',expect=2)
        self.assertEqual(before,tree(root))
        copy=self.data/'corrupt'
        shutil.copytree(root,copy)
        native=copy/'base/pair/case/hydraulic.bin'
        native.write_bytes(native.read_bytes()[:-4])
        changed=self.call('corrupt','guard',copy,'--receipt-sha256',pin,'--output','corrupt.json',expect=2)
        self.assertEqual(changed['physical_comparison_status'],'withheld_invalid')
        self.assertFalse(changed['guard']['verified_original'])
        self.assertNotIn('original_detector_report',read(self.data/'corrupt.json'))
        self.call('existing_guard','guard',root,'--receipt-sha256',pin,'--output','bad.json',expect=2)

    def test_automatic_and_clean_control(self):
        self.call('example','example','--rolling','detector.py')
        for name,control in (('scheduled',False),('normal',True)):
            response=self.call(name,'decimal','evaluate','--brief',BRIEF,'--layout','level-guard',
                               '--detector','detector.py','--output',name,*(('--normal-control',) if control else ()),
                               expect=0 if control else 5,node=True)
            folder=self.data/name
            historical=read(folder/'independent.json')
            self.assertEqual(response['status'],'verified')
            self.assertTrue(all(response[k]==value for k,value in historical.items()))
            self.assertEqual(response['receipt_sha256'],sha(folder/'receipt.json'))
            self.assertEqual(response['physical_comparison_status'],
                             'undefined_no_event' if control else 'withheld_numerical')
            self.assertIn('EPANET 2.2',response['warning'])
            self.assertIsNone(response['physical_comparison'])
            self.assertEqual(response['guard']['receipt_source'],'fresh_local_run')
            self.assertEqual(response['guard']['checked_ticks'],7080)
            self.assertEqual(response['guard']['violating_ticks'],0 if control else 262)
            auto=self.data/(name+'.demand.json')
            detail=read(auto)
            self.assertEqual(historical,detail['original_detector_report'])
            self.assertIsNone(detail['cells'][0]['event_recall'])
            self.assertEqual(historical['cells'][0]['eligible'],not control)
            if control:
                self.assertEqual(detail['cells'][0]['original_reasons'],['NO_EVENTS'])
                self.assertEqual(response['guard']['event_status'],'undefined_no_event')
            old=self.call('verify_'+name,'decimal','verify',name,'--receipt-sha256',response['receipt_sha256'])
            self.assertEqual(old['cells'],response['cells'])
            self.assertNotIn('guard',old)
            other=name+'.recheck.json'
            repeat=self.call('repeat_'+name,'guard',name,'--receipt-sha256',response['receipt_sha256'],
                             '--output',other,expect=0 if control else 5)
            self.assertEqual(repeat['guard']['guard_sha256'],sha(auto))
            self.assertEqual(auto.read_bytes(),(self.data/other).read_bytes())
        (self.data/'future.demand.json').write_text('keep')
        self.call('would_overwrite','decimal','evaluate','--brief',BRIEF,'--layout','level-guard',
                  '--detector','detector.py','--output','future',expect=2)
        self.assertEqual((self.data/'future.demand.json').read_text(),'keep')
        self.assertFalse((self.data/'future').exists())

    def test_unsupported(self):
        name='uncovered'
        self.call('monitor','example','--rolling','review.py')
        response=self.call('uncovered','decimal','evaluate','--brief',
                           'Water delivery from a 10,000 L tank with demand 3.911 L/s',
                           '--layout','original','--detector','review.py','--output',name,expect=4,node=True)
        self.assertEqual(response['physical_comparison_status'],'withheld_unsupported')
        self.assertIsNone(response['physical_comparison'])
        self.assertFalse(response['guard']['verified_original'])
        self.assertEqual(response['status'],'verified')
        self.assertEqual(response['cells'],read(self.data/name/'independent.json')['cells'])
        previous=self.archives/'plantarena_dev4_20261221/clean A/evidence01/work area/trial'
        old=self.call('unsupported_v2','guard',previous,'--receipt-sha256',
                      '09b04e6a1e48a425e1fa9aff25ffa3d7b7e3fe2dc3b80d1c3e38b550fa6c133c',
                      '--output','v2.json',expect=4)
        self.assertIsNone(old['physical_comparison'])
        self.assertEqual(old['status'],'unsupported')
        water=self.call('original_command','evaluate','--brief','Water delivery at 4 L/s','--layout','level-guard',
                        '--detector','review.py','--output','previous',node=True)
        self.assertEqual(water['physical_comparison_status'],'withheld_unsupported')
        self.assertIsNone(water['physical_comparison'])
        old_robot=self.call('robot','verify',self.archives/'plantarena_diag_20261221/intake/robot02',
                '--receipt-sha256','d2657fae0219b571d4e63cf474d7cec06da8d9fdcb20dfee4f070a38f992f5a1')
        self.assertEqual(old_robot['source'],'archived_isaac_ros2')
        self.assertEqual(old_robot['cells'][0]['decisions'],618)
        self.assertFalse(old_robot['cells'][0]['eligible'])


if __name__=='__main__':
    unittest.main(verbosity=2)
