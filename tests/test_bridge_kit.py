"""Bridge source selection and external checkout-independent application tests.

Use an empty working folder and set PLANTARENA_BRIDGE_DIR, PLANTARENA_BRIDGE_RESULTS,
PLANTARENA_BRIDGE_ENGINE, PLANTARENA_BRIDGE_SMOKE=1, PLANTARENA_BRIDGE_RECORDING
and PLANTARENA_NODE. Invoke with the clean environment's python -I -B and select
Portable. All output goes into a new external directory. No robot runtime starts.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
APP = os.getenv('PLANTARENA_BRIDGE_DIR')
ENGINE = '2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
RECORDING = '591cf457d29587ffcf01a6437a78dd542f58bde2d78b2a521a6bc2a15c6a12de'
MODULES = ('bridge', 'flow_brief', 'completion_report', 'water_structure', 'reserve_study', 'reserve_review')
PARENT = 'd5cb31fa40a0f3ff3ac008c220950531f5bf8dcbba3e8df0097ff98e826b7117'
ENGLISH = 'Monitor water delivery through a pump, a filter and a 9.625 m3 tank. Customer demand is 3.91137 litres per second.'
CHINESE = '我想监测供水系统的水量是否异常。有一个水泵和储水罐。用户需求为每秒 4.137 升。水箱容积未知。'
ROBOT = 'Monitor robot handoff of 3 packages at the inspection station'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def record(path, obj):
    with path.open('x', encoding='utf8', newline='\n') as f:
        json.dump(obj, f, indent=2, allow_nan=False)
        f.write('\n')


def inventory(root):
    return {p.relative_to(root).as_posix(): digest(p) for p in root.rglob('*') if p.is_file()}


@unittest.skipIf(APP, 'Run checkout checks separately')
class SourceSelection(unittest.TestCase):
    def test_original_export_and_new_pins(self):
        here = ROOT/'distribution/plantarena-local/bridge'
        parent = here.parent/'checked'
        self.assertEqual(digest(parent/'build_source.py'),
                         '88efcd65014880b10d7ffb18c770581175212d09f3300459d18ec100956a3d79')
        self.assertEqual(digest(parent/'sources.lock.json'),
                         '3483a9a40d2c2de06edf684e27c9979fd57af839aef93cb2c6cec230b25851e6')
        base = read(parent/'sources.lock.json')
        for path, pin in {**base['legacy'], **base['checked']}.items():
            self.assertEqual(digest(ROOT/path), pin)
        for path, pin in base['launcher'].items():
            self.assertEqual(digest(parent/path), pin)
        lock = read(here/'sources.lock.json')
        self.assertEqual(lock['parent_sources_sha256'], PARENT)
        self.assertEqual(set(lock['additional']), {'sim/profile_demo/' + name + '.py' for name in MODULES})
        self.assertEqual(set(lock['launcher']), {'plantarena.py', 'START_HERE.md'})
        for path, pin in lock['additional'].items():
            self.assertEqual(digest(ROOT/path), pin)
        for path, pin in lock['launcher'].items():
            self.assertEqual(digest(here/path), pin)


@unittest.skipUnless(APP, 'Select an independently extracted kit')
class Portable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Path(APP).resolve(strict=True)
        cls.destination = Path(os.environ['PLANTARENA_BRIDGE_RESULTS']).resolve()
        cls.engine = Path(os.environ['PLANTARENA_BRIDGE_ENGINE']).resolve(strict=True)
        if cls.destination.is_relative_to(cls.app) or cls.destination.is_relative_to(ROOT):
            raise ValueError('Use an external results path outside both checkout and application')
        cls.destination.mkdir()
        cls.logs, cls.data = cls.destination/'logs', cls.destination/'data'
        cls.logs.mkdir()
        cls.data.mkdir()
        cls.env = {k: v for k, v in os.environ.items() if not k.startswith('PLANTARENA_BRIDGE_')
                   and k not in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'PLANTARENA_EPANET23_DLL')}
        cls.env.update(TEMP=str(cls.data), TMP=str(cls.data), PIP_NO_INDEX='1', UV_OFFLINE='1')
        cls.before = inventory(cls.app)

    @classmethod
    def tearDownClass(cls):
        if inventory(cls.app) != cls.before:
            raise AssertionError('Modified application tree')

    def invoke(self, name, *args, code=0, node=False, engine=False, app=None):
        target = self.app if app is None else app
        argv = [sys.executable, '-I', '-B', str(target/'plantarena.py'), *map(str, args)]
        env = dict(self.env)
        if not node:
            env['PLANTARENA_NODE'] = str(self.data/'missing-node.exe')
        env['PLANTARENA_EPANET23_DLL'] = str(self.engine if engine else self.data/'missing-engine.dll')
        run = subprocess.run(argv, env=env, cwd=self.data, stdin=subprocess.DEVNULL, capture_output=True,
                             encoding='utf8', errors='replace', timeout=720)
        record(self.logs/(name+'.json'), dict(command=argv, exit=run.returncode, expected=code, node=node,
                                              engine=engine, stdout=run.stdout, stderr=run.stderr))
        self.assertEqual(run.returncode, code, run.stderr[-450:] + run.stdout[-400:])
        return json.loads(run.stdout) if run.stdout.strip() else run.stderr

    def test_isolation(self):
        self.assertTrue(sys.flags.isolated and sys.dont_write_bytecode)
        self.assertNotEqual(sys.prefix, sys.base_prefix)
        self.assertFalse(self.app.is_relative_to(ROOT))
        self.assertFalse(Path(sys.prefix).is_relative_to(ROOT))
        self.assertFalse(self.engine.is_relative_to(self.app))
        self.assertEqual(digest(self.engine), ENGINE)
        for name in ('sim', 'isaacsim', 'mujoco', 'rclpy', 'plantarena_local'):
            self.assertIsNone(importlib.util.find_spec(name))
        manifest = read(self.app/'sources.json')
        self.assertEqual(manifest['version'], 'plantarena.bridge.source.v1')
        self.assertEqual(manifest['engine_sha256'], ENGINE)
        self.assertEqual(manifest['parent_sources_sha256'], PARENT)
        self.assertTrue(manifest['portable'])
        self.assertFalse(manifest['native_robot'])
        self.assertEqual(len(self.before), 53)
        self.assertEqual(manifest['sha256'], {k: v for k, v in self.before.items() if k != 'sources.json'})
        self.assertFalse(any(n.startswith(('outputs/', 'setup/')) or
                             n.lower().endswith(('.whl', '.exe', '.dll', '.pyd', '.so')) for n in self.before))
        for filename in ('LICENSE', 'AUTHORS'):
            self.assertEqual(digest(self.app/'notices/EPANET-v2.3'/filename), digest(self.engine.parent/filename))
        check = self.invoke('doctor_unavailable', 'doctor')
        self.assertFalse(check['water_prerequisites'])
        self.assertIn('node_error', check)
        self.assertIn('engine_error', check)
        live = self.invoke('doctor_selected', 'doctor', engine=True, node=True)
        self.assertFalse(live['live_robot_option'])
        self.assertTrue(live['recorded_robot_option'])
        self.assertTrue(live['water_prerequisites'])
        self.assertEqual(live['source_files'], 37)
        self.assertEqual(live['reserve_choices'], ['downstream', 'upstream'])

    def test_text_and_joins(self):
        (self.data/'request.txt').write_text(CHINESE, encoding='utf-8-sig')
        zh = self.invoke('chinese', 'plan', '--brief-file', 'request.txt', '--alternatives', '--output', 'zh.json')
        self.assertEqual(zh['scheduled'], 6)
        self.assertEqual(zh['joins'], ['downstream', 'upstream'])
        self.assertEqual(zh['plan_sha256'], digest(self.data/'zh.json'))
        plan = read(self.data/'zh.json')
        self.assertEqual(plan['conversion']['original'], CHINESE)
        self.assertEqual(zh['rewrites'][0]['proof']['decimal_lps'], '4.137')
        for join in zh['joins']:
            self.assertEqual(len(plan['executable'][join]), 3)
            for row in plan['executable'][join].values():
                self.assertEqual(row['typed_graph']['reserve_join'], join)
        en = self.invoke('english', 'plan', '--brief', ENGLISH, '--output', 'en.json')
        self.assertEqual(en['scheduled'], 1)
        self.assertEqual(en['joins'], ['downstream'])
        self.assertEqual(en['rewrites'][0]['proof']['decimal_m3_s'], '0.00391137')
        specific = 'Monitor water delivery through a tank and filter. The reserve joins before the filter.'
        up = self.invoke('specified', 'plan', '--brief', specific, '--output', 'up.json')
        self.assertEqual(up['joins'], ['upstream'])
        self.invoke('contradiction', 'plan', '--brief', specific, '--reserve-join', 'downstream',
                    '--output', 'wrong.json', code=3)
        self.invoke('outside', 'plan', '--brief', 'Monitor water delivery. Customer demand is 9 litres per second.',
                    '--output', 'outside.json', code=4)

    def test_tampered_source(self):
        target = self.destination/'damaged'
        shutil.copytree(self.app, target)
        file = target/'sim/profile_demo/flow_brief.py'
        file.write_bytes(b'raise RuntimeError("Unreviewed code")\n')
        self.assertIn('Changed kit member', self.invoke('changed_module', 'doctor', code=2, app=target))
        shutil.copyfile(self.app/'sim/profile_demo/flow_brief.py', file)
        (target/'sim/profile_demo/extra.py').write_bytes(b'pass\n')
        self.assertIn('Unlisted file', self.invoke('extra_module', 'doctor', code=2, app=target))

    def test_study_bounds(self):
        self.invoke('example', 'example', '--output', 'user.py')
        self.invoke('op_plan', 'plan', '--brief', ENGLISH, '--output', 'review.json')
        pin = digest(self.data/'review.json')
        self.invoke('wrong_pin', 'evaluate', '--plan', 'review.json', '--plan-sha256', '0'*64,
                    '--detector', 'user.py', '--output', 'refused', code=2)
        self.invoke('forbidden_override', 'evaluate', '--plan', 'review.json', '--plan-sha256', pin,
                    '--reserve-join', 'upstream', '--detector', 'user.py', '--output', 'refused', code=2)
        self.assertFalse((self.data/'refused').exists())
        self.invoke('missing_engine', 'evaluate', '--plan', 'review.json', '--plan-sha256', pin,
                    '--detector', 'user.py', '--output', 'unavailable', code=5, node=True)
        self.assertFalse(list((self.data/'unavailable').rglob('hydraulic.bin')))
        self.invoke('no_recording', 'evaluate', '--brief', ROBOT, '--service', 'handoff',
                    '--detector', 'user.py', '--output', 'no_recording', code=2)
        self.invoke('live_disabled', 'evaluate', '--brief', ROBOT, '--service', 'handoff', '--live-robot',
                    '--detector', 'user.py', '--output', 'robot_not_permitted', code=2)
        self.assertFalse((self.data/'robot_not_permitted').exists())

    def check_result(self, name, result):
        folder = self.data/name
        original = inventory(folder)
        pin = original['receipt.json']
        self.assertEqual(result['receipt_sha256'], pin)
        check = self.invoke(name+'_verify', 'verify', name, '--receipt-sha256', pin)
        self.assertEqual(check, result)
        self.assertTrue(check['verified'])
        self.assertFalse(check['admitted'])
        self.assertIsNone(check['formal_rank'])
        self.assertEqual(original, inventory(folder))
        self.assertTrue(set(read(folder/'execution.json')['sources'].items()) <= set(self.before.items()))

    @unittest.skipUnless(os.getenv('PLANTARENA_BRIDGE_SMOKE') == '1', 'Requires a coordinated local water run')
    def test_water_structural_pair(self):
        self.invoke('water_monitor', 'example', '--output', 'water.py')
        approved = self.invoke('water_plan', 'plan', '--brief', ENGLISH, '--reserve-join', 'both',
                               '--threshold', '0.63', '--output', 'water.json')
        pin = digest(self.data/'water.json')
        self.assertEqual(approved['plan_sha256'], pin)
        run = ['evaluate', '--plan', 'water.json', '--plan-sha256', pin, '--detector', 'water.py']
        for name, normal in [('water', False), ('neutral', True)]:
            result = self.invoke(name+'_evaluate', *run, *(['--normal-control'] if normal else []),
                                 '--output', name, node=True, engine=True)
            self.check_result(name, result)
            self.assertEqual(result['scheduled'], result['completed'])
            self.assertEqual(result['completed'], 2)
            self.assertEqual(result['normal_control'], normal)
            self.assertEqual(result['source'], 'fresh_checked_epanet23')
            self.assertEqual(result['sensitivity_scope'], 'downstream')
            self.assertEqual(result['sensitivity']['status'], 'single_completion')
            self.assertEqual([r['join'] for r in result['cells']], ['downstream', 'upstream'])
            self.assertTrue(all(row['decisions'] == 7080 and row['threshold'] == .63 for row in result['cells']))
            if normal:
                self.assertTrue(all('NO_EVENTS' in row['reasons'] for row in result['cells']))
            a, b = result['cells']
            contrast, = result['structural_contrasts']
            self.assertTrue(contrast['available'])
            self.assertEqual(contrast['extra_unmet_delta_L'],
                             b['service']['signed_excess_L'] - a['service']['signed_excess_L'])
        self.invoke('water_bad_receipt', 'verify', 'water', '--receipt-sha256', '0'*64, code=2)

    @unittest.skipUnless(os.getenv('PLANTARENA_BRIDGE_RECORDING'), 'Provide the original recorded handoff pair')
    def test_robot_archive(self):
        original = Path(os.environ['PLANTARENA_BRIDGE_RECORDING']).resolve(strict=True)
        self.assertEqual(digest(original/'manifest.json'), RECORDING)
        self.invoke('robot_monitor', 'example', '--output', 'handoff.py')
        args = ['evaluate', '--brief', ROBOT, '--service', 'handoff', '--delay-generation', '2', '--hold-s', '15',
                '--seed', '207', '--recorded-pair', original, '--detector', 'handoff.py']
        self.invoke('bad_robot_pin', *args, '--recorded-sha256', '0'*64, '--output', 'bad_robot', code=2)
        result = self.invoke('robot_evaluate', *args, '--recorded-sha256', RECORDING,
                             '--output', 'robot', node=True)
        self.check_result('robot', result)
        self.assertEqual(result['source'], 'archived_isaac_ros2')
        self.assertEqual(result['scheduled'], 1)
        self.assertEqual(result['cells'][0]['decisions'], 618)
        self.assertEqual(result['sensitivity_scope'], 'handoff')
        self.assertTrue(result['sensitivity']['recorded'])
        self.assertEqual(digest(original/'manifest.json'), RECORDING)


if __name__ == '__main__':
    unittest.main(verbosity=2)
