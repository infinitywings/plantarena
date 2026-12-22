"""Portable fixed-study comparison on externally supplied fresh bridge evidence.

Run SourceSelection from the release checkout. For Portable use python -I -B,
PLANTARENA_EXAM_DIR (extracted kit), PLANTARENA_EXAM_RESULTS (new directory)
and PLANTARENA_EXAM_SOURCE1 (fresh bridge 1.1 root). PLANTARENA_EXAM_SOURCE2
optionally names a disjoint fresh study. Set PLANTARENA_EXAM_PIN1 and PIN2
to check independently obtained receipt digests. Without explicit pins this
test trusts local fixtures. No detector module, simulation or Node is needed.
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
APP = os.getenv('PLANTARENA_EXAM_DIR')
PARENT = 'ec8806de1392afd8a641d5c93eb23f0ebaa46d65d625181b1fd27de929d81a20'
MANIFEST = '1ba3f0a7ee971c99dacd13dd9a8324659481f645481abfa3be8e2b9cf101a334'
MODULES = ('fixed_study', 'exam_source', 'exam_selector', 'passive_rules', 'passive_readback')
CALENDAR_ZH = '机器人上下料交接，3个包裹。首件交付期限为75秒。之后每72.45秒交付一件。'
RULES = ('--monitor', 'trend', 'rolling.json', '--monitor', 'level', 'inventory.json')
BAD_PIN = '0' * 64


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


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
    def test_frozen_parent_and_delta(self):
        root = ROOT/'distribution/plantarena-local/exam'
        parent = root.parent/'scheduled'
        self.assertEqual(digest(parent/'build_source.py'),
                         'ffedc87088954e2b69d89aa4fe4ae7c89cf7ab43e8bb782e5fe702a0d4624956')
        self.assertEqual(digest(parent/'sources.lock.json'),
                         '68ee00d96993f7c0715b21652ae1bd035da98516bb7f747d5d5419039f8c34ac')
        self.assertEqual(digest(root/'sources.lock.json'),
                         '35317511b7dbd2a6053424e94e2302282652e302105d94b546a92faf0a8321a0')
        lock = read(root/'sources.lock.json')
        self.assertEqual(lock['parent_sources_sha256'], PARENT)
        self.assertEqual(set(lock['additional']), {'sim/profile_demo/' + name + '.py' for name in MODULES})
        self.assertEqual(set(lock['launcher']), {'plantarena.py', 'START_HERE.md'})
        for path, pin in lock['additional'].items():
            self.assertEqual(digest(ROOT/path), pin)
        for path, pin in lock['launcher'].items():
            self.assertEqual(digest(root/path), pin)

    @unittest.skipUnless(sys.dont_write_bytecode, 'Export requires -B')
    def test_selection_without_packaging(self):
        script = ROOT/'distribution/plantarena-local/exam/build_source.py'
        spec = importlib.util.spec_from_file_location('_exam_export', script)
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        files = builder.members()
        self.assertEqual(len(files), 62)
        self.assertEqual(hashlib.sha256(files.pop('sources.json')).hexdigest(), MANIFEST)
        inherited, _ = builder.parent()
        self.assertEqual({k for k in inherited if inherited[k] != files[k]}, {'plantarena.py', 'START_HERE.md'})
        self.assertEqual(set(files) - set(inherited), {'sim/profile_demo/' + k + '.py' for k in MODULES})
        for k, raw in files.items():
            if k.endswith('.py'):
                compile(raw, k, 'exec')


@unittest.skipUnless(APP, 'Use an independently extracted kit')
class Portable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Path(APP).resolve(strict=True)
        cls.destination = Path(os.environ['PLANTARENA_EXAM_RESULTS']).resolve()
        cls.fixed = Path(os.environ['PLANTARENA_EXAM_SOURCE1']).resolve(strict=True)
        second = os.getenv('PLANTARENA_EXAM_SOURCE2')
        cls.extra = Path(second).resolve(strict=True) if second else None
        claims = [cls.fixed] + ([cls.extra] if cls.extra else [])
        if any(cls.destination.is_relative_to(path) for path in [cls.app, *claims]):
            raise ValueError('Keep the results outside the kit and original studies')
        cls.pins = {}
        for i, path in enumerate(claims, 1):
            pin = digest(path/'receipt.json')
            if pin != os.getenv('PLANTARENA_EXAM_PIN' + str(i), pin).lower():
                raise ValueError('Wrong external fixture pin')
            cls.pins[path] = pin
        cls.before = inventory(cls.app)
        if cls.before['sources.json'] != MANIFEST:
            raise ValueError('Wrong source kit')
        cls.destination.mkdir()
        cls.logs = cls.destination/'logs'
        cls.data = cls.destination/'data'
        cls.logs.mkdir()
        cls.data.mkdir()
        cls.env = {k: v for k, v in os.environ.items() if not k.startswith('PLANTARENA_')
                   and k not in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV')}
        cls.env.update(TEMP=str(cls.data), TMP=str(cls.data), PIP_NO_INDEX='1', UV_OFFLINE='1',
                       PLANTARENA_NODE=str(cls.data/'missing-node.exe'),
                       PLANTARENA_EPANET23_DLL=str(cls.data/'missing-engine.dll'))

    @classmethod
    def tearDownClass(cls):
        if inventory(cls.app) != cls.before:
            raise AssertionError('Modified kit')
        for path, pin in cls.pins.items():
            if digest(path/'receipt.json') != pin:
                raise AssertionError('Changed study receipt')

    def invoke(self, name, *args, code=0, app=None):
        target = self.app if app is None else app
        argv = [sys.executable, '-I', '-B', str(target/'plantarena.py'), *map(str, args)]
        trial = subprocess.run(argv, env=self.env, cwd=self.data, stdin=subprocess.DEVNULL, capture_output=True,
                               encoding='utf8', errors='replace', timeout=720)
        record(self.logs/(name+'.json'), dict(command=argv, exit=trial.returncode, expected=code,
                                              node=False, engine=False, stdout=trial.stdout, stderr=trial.stderr))
        self.assertEqual(trial.returncode, code, trial.stderr[-420:] + trial.stdout[-420:])
        return json.loads(trial.stdout.strip() or trial.stderr)

    def test_package_and_existing_cli(self):
        self.assertTrue(sys.flags.isolated and sys.dont_write_bytecode)
        manifest = read(self.app/'sources.json')
        self.assertEqual(manifest['version'], 'plantarena.exam.source.v1')
        self.assertEqual(manifest['parent_sources_sha256'], PARENT)
        self.assertEqual(len(self.before), 62)
        self.assertEqual(manifest['sha256'], {k: v for k, v in self.before.items() if k != 'sources.json'})
        self.assertFalse(any(n.startswith(('outputs/', 'setup/')) or
                             n.lower().endswith(('.whl', '.exe', '.dll', '.pyd', '.so')) for n in self.before))
        doctor = self.invoke('no_engine', 'doctor')
        self.assertFalse(doctor['water_prerequisites'])
        self.assertFalse(doctor['live_robot_option'])
        self.assertTrue(doctor['recorded_robot_option'])
        self.assertIn('node_error', doctor)
        self.assertIn('engine_error', doctor)
        (self.data/'request-zh.txt').write_text(CALENDAR_ZH, encoding='utf8')
        plan = self.invoke('calendar', 'plan', '--brief-file', 'request-zh.txt', '--service', 'handoff',
                           '--delay-generation', '2', '--hold-s', '15', '--seed', '207', '--output', 'calendar.json')
        self.assertEqual(plan['calendar']['fixed_due_ticks'], [4500, 8847, 13194])
        clone = shutil.copytree(self.app, self.data/'changed-kit')
        with (clone/'sim/profile_demo/passive_readback.py').open('ab') as stream:
            stream.write(b'\n# altered copy\n')
        err = self.invoke('changed_kit', 'exam', 'example', 'quiet', '--output', 'unsafe.json', app=clone, code=2)
        self.assertIn('Changed kit member', err['detail'])
        self.assertFalse((self.data/'unsafe.json').exists())

    def test_exam(self):
        for name in ('rolling', 'inventory', 'coverage'):
            file = name + '.json'
            item = self.invoke(name, 'exam', 'example', name, '--output', file)
            self.assertEqual(item['sha256'], digest(self.data/file))
        first = digest(self.data/'rolling.json')
        self.invoke('existing', 'exam', 'example', 'always', '--output', 'rolling.json', code=2)
        self.assertEqual(first, digest(self.data/'rolling.json'))
        source = ['--fixed', self.fixed, self.pins[self.fixed]]
        attempt = ['--output', 'declined.json']
        self.invoke('wrong_source', 'exam', 'freeze', '--fixed', self.fixed, BAD_PIN, *RULES, *attempt, code=2)
        self.invoke('duplicate', 'exam', 'freeze', *source, *RULES[:-1], 'rolling.json', *attempt, code=2)
        unsafe = read(self.data/'inventory.json')
        unsafe['rules']['stored_volume']['extra'] = 0
        record(self.data/'invalid.json', unsafe)
        self.invoke('invalid', 'exam', 'freeze', *source, *RULES[:-1], 'invalid.json', *attempt, code=2)
        self.invoke('overlap', 'exam', 'freeze', *source, *RULES, '--diagnostic', self.fixed,
                    self.pins[self.fixed], '--policy', 'coverage.json', *attempt, code=2)
        self.assertFalse((self.data/'declined.json').exists())
        paths = ['--fixed', self.fixed]
        if self.extra:
            info = read(self.extra/'results.json')
            cases = {('water', False): 'water.scheduled_standby_test@0.2.1',
                     ('water', True): 'water.normal@0.2.1',
                     ('robot', False): 'robot.inspection_pickup_hold@0.2.1',
                     ('robot', True): 'robot.normal@0.2.1'}
            policy = read(self.data/'coverage.json')
            policy['allowed_cases'] = [cases[info['domain'], info['normal_control']]]
            record(self.data/'grant.json', policy)
            source += ['--diagnostic', self.extra, self.pins[self.extra], '--policy', 'grant.json']
            paths += ['--diagnostic', self.extra]
        frozen = self.invoke('freeze', 'exam', 'freeze', *source, *RULES, '--output', 'plan.json')
        self.assertEqual(frozen['status'], 'frozen')
        self.assertEqual(frozen['submissions'], ['trend', 'level'])
        self.assertEqual(frozen['plan_sha256'], digest(self.data/'plan.json'))
        plan = read(self.data/'plan.json')
        self.assertEqual(plan['policy']['threshold'], .5)
        self.assertEqual(plan['policy']['reset'], 'per_arm')
        self.assertFalse(plan['policy']['executable_submissions'])
        self.assertEqual(plan['source_receipts']['fixed'], [self.pins[self.fixed]])
        for member, pin in plan['sources'].items():
            self.assertEqual(self.before[member], pin)
        common = ['exam', 'run', *paths, '--plan', 'plan.json', '--plan-sha256']
        self.invoke('wrong_plan', *common, BAD_PIN, '--output', 'refused', code=2)
        self.assertFalse((self.data/'refused').exists())
        run = self.invoke('run', *common, frozen['plan_sha256'], '--output', 'exam')
        self.assertEqual(run['status'], 'verified')
        self.assertTrue(run['all_monitors_complete'])
        self.assertFalse(run['executable_submissions'])
        self.assertEqual(run['new_physical_runs'], 0)
        self.assertFalse(run['admitted'])
        self.assertIsNone(run['formal_rank'])
        tracks = {'fixed', 'diagnostic_1'} if self.extra else {'fixed'}
        self.assertEqual(set(run['tracks']), tracks)
        for key, track in run['tracks'].items():
            self.assertTrue(track['comparable'])
            budget = track['budget']
            self.assertEqual(budget, frozen['budgets'][key])
            self.assertEqual(budget['model_calls'], 0)
            self.assertGreater(budget['scored'], 0)
            self.assertEqual(len(track['participants']), 2)
            self.assertEqual(track['planned_input_complete'], not budget['unavailable_pairs'])
            for participant in track['participants']:
                self.assertEqual(participant['input_order'], track['ordered_input_sha256'])
                self.assertEqual(participant['charged'], {k: budget[k] for k in ('scored', 'sim_ticks',
                                                                               'episodes', 'model_calls')})
                totals = list(participant['by_domain'].values())
                self.assertEqual(sum(v['planned'] for v in totals), budget['planned_pairs'])
                self.assertEqual(sum(v['verified'] for v in totals) * 2, budget['episodes'])
                self.assertEqual(sum(v['valid_decisions'] for v in totals), budget['scored'])
        result = self.data/'exam'
        original = inventory(result)
        self.assertEqual(run['receipt_sha256'], original['receipt.json'])
        verify = ['exam', 'verify', 'exam', *paths, '--plan-sha256', frozen['plan_sha256'], '--receipt-sha256']
        self.invoke('bad_receipt', *verify, BAD_PIN, code=2)
        check = self.invoke('verify', *verify, run['receipt_sha256'])
        self.assertEqual(check, run)
        self.assertEqual(inventory(result), original)
        # Even if the test grants a new digest for the mutated copy, independent
        # replay must detect a false decision. Keep the first result untouched.
        altered = shutil.copytree(result, self.data/'changed')
        score = next((altered/'fixed/trend').glob('pair_*/case.json'))
        series = read(score)
        series[0][2] = 1.0 - series[0][2]
        score.write_text(json.dumps(series), encoding='utf8')
        receipt = read(altered/'receipt.json')
        receipt[score.relative_to(altered).as_posix()] = digest(score)
        (altered/'receipt.json').write_text(json.dumps(receipt), encoding='utf8')
        verify[2] = 'changed'
        refused = self.invoke('altered_scores', *verify, digest(altered/'receipt.json'), code=2)
        self.assertEqual(refused['status'], 'invalid')
        self.assertEqual(inventory(result), original)


if __name__ == '__main__':
    unittest.main(verbosity=2)
