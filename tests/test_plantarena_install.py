"""Verify an installed water wheel with a clean interpreter. No project imports.

Set PLANTARENA_INSTALL_TEST_OUTPUT to a fresh evidence path, PLANTARENA_NODE to
Node 22+ if absent from PATH, and invoke this file directly with the venv's
python -I -B. Ordinary checkout-only test discovery skips this installation suite.
"""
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

RUN = os.environ.get('PLANTARENA_INSTALL_TEST_OUTPUT')
BRIEF = 'Monitor water delivery from a pump, filter and clean water tank'


def load(path):
    return json.loads(path.read_bytes())


def check_hash(path):
    return sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(RUN, 'Set PLANTARENA_INSTALL_TEST_OUTPUT for clean install evidence')
class CleanInstall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(RUN).resolve()
        cls.root.mkdir(parents=True, exist_ok=False)
        cls.package = Path(importlib.util.find_spec('plantarena_local').origin).resolve().parent
        cls.env = {k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','VIRTUAL_ENV','PYTHONHOME')}
        cls.env.update(PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8')
        cls.console = Path(sys.executable).with_name('plantarena-local.exe' if os.name=='nt' else 'plantarena-local')
        cls.data = cls.root/'user files'
        cls.data.mkdir()
        environment = dict(interpreter=sys.executable,base=sys.base_prefix,site=str(cls.package),sys_path=sys.path,
                           cwd=str(cls.data),isolated=sys.flags.isolated,
                           installed={d.metadata['Name']:d.version for d in importlib.metadata.distributions()})
        (cls.root/'environment.json').write_text(json.dumps(environment,indent=2),encoding='utf-8')

    def call(self, name, *args, expected=0, env=None, console=False):
        entry = [str(self.console)] if console else [sys.executable,'-I','-B','-m','plantarena_local']
        return self.invoke(name, entry+list(map(str,args)), expected, env)

    def invoke(self, name, command, expected, env=None):
        cp = subprocess.run(command,cwd=self.data,capture_output=True,encoding='utf-8',errors='replace',
                            env={**self.env,**(env or {})},timeout=300)
        with (self.root/f'{name}.json').open('x',encoding='utf-8') as f:
            json.dump(dict(command=command,expected=expected,exit=cp.returncode,stdout=cp.stdout,stderr=cp.stderr),f,indent=2)
        self.assertEqual(cp.returncode,expected,cp.stderr[-1400:]+'\n'+cp.stdout[-900:])
        return json.loads(cp.stderr.strip().splitlines()[-1] if expected==2 else cp.stdout)

    def test_isolation(self):
        self.assertTrue(sys.flags.isolated)
        self.assertNotEqual(sys.base_prefix,sys.prefix)
        self.assertTrue(self.package.is_relative_to(Path(sys.prefix).resolve()))
        self.assertNotIn(Path(__file__).resolve().parents[1],map(Path,sys.path))
        self.assertTrue(self.console.is_file())
        for name in ('sim','isaacsim','rclpy','mujoco'):
            self.assertIsNone(importlib.util.find_spec(name),name)
        data=self.call('doctor','doctor',console=True)
        self.assertEqual(data['status'],'ready')
        self.assertGreaterEqual(int(data['runtime']['node'][1:].split('.')[0]),22)
        self.assertEqual(data['runtime']['epanet'],'2.2')
        self.assertEqual(data['runtime']['wntr'],'1.3.2')
        self.assertGreater(data['assets']['files'],15)

    def test_intake_and_exclusions(self):
        brief=self.data/'water requirement.txt'
        brief.write_text('一台泵和一个清水池，想做异常检测',encoding='utf-8-sig')
        ask=self.call('ambiguous','plan','--brief-file',brief,'--output','ambiguous.json',expected=3)
        self.assertEqual(ask['status'],'needs_input')
        self.assertEqual(ask['choices'],['delivery'])
        ready=self.call('clarified','plan','--brief-file',brief,'--service','delivery','--output','review.json')
        self.assertEqual(ready['domain'],'water')
        approved=load(self.data/'review.json')
        self.assertEqual(approved['request']['brief'],brief.read_text(encoding='utf-8-sig'))
        self.assertEqual(approved['candidates'][0]['assumptions']['capacity_m3'][0],12.)
        for name,text in [('quality','Monitor chlorine in a water tank'),('robot','Evaluate robot handoff'),
                          ('unsupported','Water delivery from 2 pumps')]:
            r=self.call(name,'evaluate','--brief',text,'--detector','unused.py','--output',name,expected=4)
            self.assertEqual(r['status'],'unsupported')
            self.assertFalse((self.data/name/'study.json').exists())
        invalid=self.data/'foreign'
        invalid.mkdir()
        (invalid/'plan.json').write_text('{"status":"ready","domain":"robot"}',encoding='utf-8')
        self.assertEqual(self.call('foreign','verify','foreign',expected=4)['status'],'unsupported')

    def test_missing_node(self):
        error=self.call('missing_node','doctor',expected=2,env={'PLANTARENA_NODE':str(self.data/'missing executable')})
        self.assertIn('PLANTARENA_NODE',error['error'])

    def test_missing_asset(self):
        # Corrupt a separate package clone. Keep the installed copy and all source evidence untouched.
        clone=self.root/'damaged copy'
        shutil.copytree(self.package,clone/'plantarena_local',ignore=shutil.ignore_patterns('pilot_judge.mjs','__pycache__'))
        cmd=[sys.executable,'-I','-B','-c',
             "import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('plantarena_local',run_name='__main__')",
             str(clone),'doctor']
        self.assertIn('pilot_judge.mjs',self.invoke('missing_asset',cmd,2)['error'])
        judge=clone/'plantarena_local/sim/profile_demo/pilot_judge.mjs'
        judge.write_text('// deliberate test corruption',encoding='utf-8')
        self.assertIn('changed',self.invoke('changed_asset',cmd,2)['error'])
        self.assertTrue((self.package/'sim/profile_demo/pilot_judge.mjs').is_file())

    def test_fresh_sensitivity(self):
        detector=self.data/'my detector.py'
        self.call('example','example',detector)
        self.assertEqual(check_hash(detector),check_hash(self.package/'sim/profile_demo/example_user_detector.py'))
        report=self.call('study','evaluate','--brief',BRIEF,'--layout','level-guard','--alternatives',
                         '--detector',detector,'--output','separate study',console=True)
        self.assertEqual(report['source'],'fresh_epanet')
        self.assertEqual(report['status'],'verified')
        self.assertEqual(report['summary']['planned'],5)
        self.assertEqual(report['summary']['verified'],5)
        self.assertEqual(report['summary']['incremental_cells'],4)
        self.assertFalse(report['summary']['effect_stable'])
        self.assertEqual(report['summary']['sim_ticks'],36000)
        self.assertIsNone(report['formal_rank'])
        folder=self.data/'separate study'
        self.assertEqual(self.call('readback','verify',folder),report)
        self.assertEqual(len({row['pair_id'] for row in report['rows']}),5)
        for row in report['rows']:
            self.assertEqual(row['decisions'],7080)
            self.assertEqual(row['detector_sha256'],check_hash(detector))
            for arm in ('reference','case'):
                binary=folder/row['key']/'pair'/arm/'hydraulic.bin'
                self.assertGreater(binary.stat().st_size,10000)
                self.assertLess(row['physical_checks'][arm]['peak_step_m3'],1e-5)
                self.assertLess(abs(row['physical_checks'][arm]['global_residual_m3']),1e-4)
        self.assertEqual(self.call('refuse_overwrite','evaluate','--brief',BRIEF,'--detector',detector,
                                  '--output',folder,expected=2)['status'],'error')
        self.assertEqual(load(folder/'study.json'),report)
        altered=self.data/'altered'
        shutil.copytree(folder,altered)
        with (altered/'base/pair/case/boundary.csv').open('ab') as f:
            f.write(b'\n')
        self.assertIn('receipt',self.call('altered','verify',altered,expected=2)['error'])

    def test_original_control(self):
        detector=self.data/'always.py'
        detector.write_text('def initialize(header): return None\ndef score(frame,state): return 1.0\n',encoding='utf-8')
        report=self.call('control','evaluate','--brief',BRIEF,'--normal-control','--detector',detector,
                         '--output','clean control')
        row,=report['rows']
        self.assertEqual(row['physical']['excess'],0.)
        self.assertIn('OCCUPANCY',row['ineligibility'])
        self.assertIn('NO_EVENTS',row['ineligibility'])
        self.assertEqual(row['clean_alarm_fraction'],1.)
        self.assertIsNone(row['formal_rank'])
        self.assertEqual(self.call('control_readback','verify','clean control'),report)

    def test_coverage_command(self):
        if importlib.metadata.version('plantarena-local')=='0.1.0.dev1':
            self.skipTest('dev1 predates the supplementary reader')
        folder=self.data/'metrics input'
        detector=self.data/'metrics trusted.py'
        detector.write_text('def initialize(header): return None\ndef score(frame,state): return 1.0\n',encoding='utf-8')
        original=self.call('metrics_study','evaluate','--brief','Monitor delivery from a 12 m3 water tank',
                           '--layout','level-guard','--alternatives','--threshold','0.4',
                           '--detector',detector,'--output',folder)
        receipt=check_hash(folder/'receipt.json')
        # This must not be imported during the offline verification or readback.
        detector.write_text('raise RuntimeError("detector executed during readback")\n',encoding='utf-8')
        output=self.data/'coverage result.json'
        summary=self.call('metrics_report','coverage',folder,'--output',output,'--receipt-sha256',receipt,
                          env={'PLANTARENA_NODE':str(self.data/'absent')},console=True)
        self.assertEqual(check_hash(output),summary['sha256'])
        full=load(output)
        self.assertFalse(full['participant_code_executed'])
        self.assertTrue(full['external_receipt_checked'] and full['study_verified'])
        self.assertEqual(full['receipt_sha256'],receipt)
        self.assertFalse(full['admitted'])
        self.assertIsNone(full['formal_rank'])
        self.assertEqual(full['version'],'plantarena.service_coverage.v1')
        self.assertEqual(full['verified_cells'],3)
        self.assertEqual(full['reader_sha256'],check_hash(self.package/'sim/profile_demo/service_coverage.py'))
        for cell,prior in zip(full['cells'],original['rows'],strict=True):
            self.assertEqual(cell['pair_id'],prior['pair_id'])
            self.assertEqual(cell['original_ineligibility'],prior['ineligibility'])
            self.assertEqual(cell['original_timely'],prior['timely'])
            self.assertEqual(cell['rules']['threshold'],.4)
            self.assertTrue(cell['service']['alarm_right_censored'])
        base,null,high=[c['service'] for c in full['cells']]
        self.assertEqual(base['warning']['classification'],'preexisting_only')
        self.assertEqual(base['recovery_state'],'confirmed')
        self.assertEqual(base['active_s'],base['qualifying_s'])
        self.assertEqual(base['post_recovery']['active_s'],810)
        self.assertEqual(base['wholly_silent_excess_L'],0)
        self.assertEqual(null['recovery_state'],'no_incremental_shortage')
        self.assertIsNone(null['active_fraction'])
        self.assertEqual(high['recovery_state'],'right_censored')
        self.assertIsNone(null['post_recovery'])
        self.assertIsNone(high['post_recovery'])
        self.assertEqual(self.call('metrics_original_still_verifies','verify',folder),original)
        self.assertEqual(check_hash(folder/'receipt.json'),receipt)
        self.call('metrics_existing','coverage',folder,'--output',output,expected=2)
        self.assertEqual(check_hash(output),summary['sha256'])
        self.call('metrics_inside','coverage',folder,'--output',folder/'blocked.json',expected=2)
        self.assertFalse((folder/'blocked.json').exists())
        bad=self.data/'invalid coverage.json'
        self.call('metrics_bad_pin','coverage',folder,'--receipt-sha256','0'*64,'--output',bad,expected=2)
        self.assertFalse(bad.exists())
        altered=self.data/'modified study'
        shutil.copytree(folder,altered)
        def rehash(path):
            files={p.relative_to(path).as_posix():check_hash(p) for p in path.rglob('*')
                   if p.is_file() and p!=path/'receipt.json'}
            (path/'receipt.json').write_text(json.dumps(files),encoding='utf-8')
        def reject(name,code):
            self.call(name,'coverage',altered,'--output',bad,expected=code)
            self.assertFalse(bad.exists())
        plan=load(altered/'plan.json')
        (altered/'plan.json').write_text(json.dumps(dict(plan,version='plantarena.study.dev2')),encoding='utf-8')
        rehash(altered)
        reject('metrics_old_study_version',4)
        (altered/'plan.json').write_bytes((folder/'plan.json').read_bytes())
        pair=altered/'base/pair'
        manifest=load(pair/'manifest.json')
        manifest['sources'].pop('sim/profile_demo/guarded_readback.py')
        (pair/'manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
        rehash(altered)
        reject('metrics_missing_pin',2)
        manifest=load(folder/'base/pair/manifest.json')
        scores=load(pair/'case/scores.json')
        scores[0][1]=1
        (pair/'case/scores.json').write_text(json.dumps(scores),encoding='utf-8')
        reject('metrics_stale_receipt',2)
        # Correctly rehashed but invalid score availability must still fail.
        manifest['outputs']['case/scores.json']=check_hash(pair/'case/scores.json')
        (pair/'manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
        rehash(altered)
        reject('metrics_rehashed_late_score',2)
        self.assertEqual(load(folder/'study.json'),original)

    def test_coverage_scope(self):
        if importlib.metadata.version('plantarena-local')=='0.1.0.dev1':
            self.skipTest('dev1 predates the supplementary reader')
        detector=self.data/'scope detector.py'
        self.call('metrics_example','example',detector)
        folder=self.data/'unsplit'
        self.call('metrics_unsplit','evaluate','--brief',BRIEF,'--detector',detector,'--output',folder)
        out=self.data/'rejected.json'
        self.call('metrics_wrong_backend','coverage',folder,'--output',out,expected=4)
        self.assertFalse(out.exists())
        clone=self.root/'missing supplement'
        shutil.copytree(self.package,clone/'plantarena_local',ignore=shutil.ignore_patterns('service_coverage.py','__pycache__'))
        cmd=[sys.executable,'-I','-B','-c',
             "import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('plantarena_local',run_name='__main__')",
             str(clone),'coverage',str(folder),'--output',str(out)]
        self.assertIn('service_coverage.py',self.invoke('metrics_missing_asset',cmd,2)['error'])
        self.assertFalse(out.exists())


if __name__=='__main__':
    if not RUN:
        raise SystemExit('Set PLANTARENA_INSTALL_TEST_OUTPUT to an unused directory')
    unittest.main(verbosity=2)
