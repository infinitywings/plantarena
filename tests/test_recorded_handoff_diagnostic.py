"""Offline tests for the separate no-primary-miss diagnostic, Python 3.12+."""
from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SPEC = spec_from_file_location(
    'recorded_handoff', Path(__file__).resolve().parents[1]/'setup/diagnose_recorded_handoffs.py')
d = module_from_spec(SPEC)
SPEC.loader.exec_module(d)


class Secondary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence = d.source()

    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(d, 'source', return_value=self.evidence))

    def test_repeated_inputs_and_denominators(self):
        with patch.object(d.rules, 'Monitor', side_effect=AssertionError('Ran before freeze')):
            plan, signals = d.design()
        self.assertEqual(plan['physical_arms'], 8)
        self.assertEqual(plan['distinct_public_streams'], 6)
        self.assertEqual(plan['distinct_released_pairs'], 3)
        self.assertEqual(plan['contrasts']['b_sync']['representative'], 'a_sync')
        self.assertEqual(signals['a_sync_hold'], signals['b_sync_hold'])
        self.assertEqual(plan['per_monitor']['sim_ticks'], sum(map(len, signals.values())))
        self.assertEqual(plan['per_monitor']['scored'], 2400)
        self.assertEqual(plan['original_detector_invocations'], 0)
        self.assertFalse(plan['production_credit'] or plan['fixed_exam_credit'])
        self.assertEqual(plan['contrasts']['a_sync']['case_window_s'], [124, 152])
        self.assertIsNone(plan['contrasts']['b_ordinary']['first_incremental_s'])

    def test_tick_rounding_and_equality(self):
        rows = [dict(born=60, exported=x) for x in (4559, 4560, 4561)]
        jobs = d.ledger(dict(jobs=rows))
        self.assertEqual([j['late'] for j in jobs], [False, False, True])
        for bad in ([1, 1], [1, 0], [True], [-1], [301]):
            with self.assertRaises(ValueError):
                d.signal(bad)

    def test_candidate_and_both_channels(self):
        spec = d.rules.example('inventory')
        spec['rules'][d.rules.ROBOT]['samples'] = 18
        plan, _ = d.design(json.dumps(spec).encode())
        self.assertEqual(plan['candidate_source'], 'user_json')
        self.assertNotEqual(plan['submissions'][1]['rule_sha256'], d.submissions(None)[1]['rule_sha256'])
        spec['rules'][d.rules.WATER] = dict(op='python', value='raise AssertionError()')
        for bad in (json.dumps(spec).encode(), b'import os', b'{"version":0,"version":0}',
                    b' '*8193, json.dumps(d.rules.example('rolling')).encode()):
            with self.assertRaises(ValueError):
                d.submissions(bad)

    def test_refuse_preview_and_changed_physical_labels(self):
        with patch.object(d.epoch, 'verify', return_value=dict(status='preview')):
            with self.assertRaises(ValueError):
                self.real_source()
        changed = deepcopy(self.evidence)
        changed['arms']['a_sync_hold']['jobs'][1]['exported'] += 2400
        with patch.object(d, 'source', return_value=changed), self.assertRaises(ValueError):
            d.design()

    real_source = staticmethod(d.source)

    def test_forward_alarm_merging_and_floor_edge(self):
        def rows(active):
            return [[t, t, float(t in active)] for t in range(301)]
        records = dict(reference=rows({0, 1, 3, 6}), case=rows({124, 127, 152}))
        arms, reasons = d.host_metrics(records, [124, 152])
        self.assertEqual(arms[0]['starts'], [1, 6])
        self.assertEqual(arms[1]['duplicates'], 1)
        self.assertEqual(arms[1]['false_starts'], 1)
        self.assertIn('NO_EVENTS', reasons)

    def test_plan_tamper_and_exclusive_creation(self):
        plan, _ = d.design()
        file = self.temp/'plan.json'
        pin = d.put(file, plan)
        with self.assertRaises(FileExistsError):
            d.put(file, plan)
        with self.assertRaises(ValueError):
            d.resolve(file, 'f'*64)
        for edit in (dict(arm_order=d.ORDER[::-1]), dict(representatives=d.PAIRS),
                     dict(per_monitor=dict(d.BUDGET, scored=2399)), dict(production_credit=True)):
            with tempfile.TemporaryDirectory(dir=self.temp) as sub:
                other = Path(sub)/'changed.json'
                h = d.put(other, plan | edit)
                with self.assertRaises(ValueError):
                    d.resolve(other, h)
        self.assertEqual(d.epoch.d.sha(file), pin)

    def trial(self):
        plan, _ = d.design()
        checked = self.temp/'plan.json'
        pin = d.put(checked, plan)
        folder = self.temp/'trial'
        receipt = d.run(checked, pin, folder)
        return checked, pin, folder, receipt

    def test_independent_recomputation_no_monitor(self):
        args = self.trial()
        with patch.object(d.rules, 'Monitor', side_effect=AssertionError('Verifier ran the monitor')):
            checked = d.verify(*args)
        rolling = checked['participants']['rolling']
        self.assertEqual(rolling['distinct_inputs']['false_starts'], 15)
        self.assertEqual(rolling['distinct_inputs']['occupied_clean_s'], 45)
        self.assertEqual(rolling['distinct_inputs']['clean_s'], 1716)
        self.assertEqual(rolling['all_recorded']['clean_s'], 2288)
        self.assertIsNone(rolling['distinct_inputs']['timely_rate'])
        candidate = checked['participants']['candidate']
        self.assertEqual(candidate['pairs']['b_sync']['reasons'], ['NO_EVENTS'])
        self.assertEqual(candidate['all_recorded']['false_starts'], 0)
        for name in ('../x.json', 'nul.json', 'd:x.json', 'bad.py'):
            with self.assertRaises(ValueError):
                d.artifact(name)

    def test_sub_millisecond_and_frozen_clock(self):
        with patch.object(d.time, 'monotonic_ns', return_value=0), patch.object(
                d.time, 'perf_counter_ns', side_effect=[100, 300, 400, 700]):
            _, _, folder, _ = self.trial()
        self.assertEqual(json.loads((folder/'rolling-cost.json').read_bytes())['elapsed_ns'], 200)
        self.assertEqual(json.loads((folder/'candidate-cost.json').read_bytes())['elapsed_ns'], 300)

    def test_nonadvancing_clock_never_credited(self):
        with patch.object(d.time, 'perf_counter_ns', return_value=1), self.assertRaisesRegex(
                ValueError, 'clock did not advance'):
            self.trial()
        self.assertTrue((self.temp/'trial/incomplete.json').exists())

    def test_archived_results_read_only(self):
        archive = d.ROOT/'docs/evidence/plantarena-epoch-20261222/secondary'
        for label in ('default', 'guest'):
            plan = archive/(label+'-plan.json')
            folder = archive/(label+'-run')
            pin = d.epoch.d.sha(plan)
            receipt = d.epoch.d.sha(folder/'receipt.json')
            self.assertEqual(receipt, d.ARCHIVED[pin])
            expected = json.loads((archive/(label+'-review.json')).read_bytes())
            self.assertEqual(d.verify(plan, pin, folder, receipt), expected)
            with self.assertRaises(ValueError):
                d.verify(plan, pin, folder, '0'*64)
            with self.assertRaises(ValueError):
                d.run(plan, pin, self.temp/'forbidden')
            self.assertFalse((self.temp/'forbidden').exists())

    def test_bad_scores_and_forged_repair(self):
        file, pin, folder, receipt = self.trial()
        with self.assertRaises(ValueError):
            d.verify(file, pin, folder, '1'*64)
        def corrupt(path, change):
            val = json.loads(path.read_bytes())
            change(val)
            path.write_text(json.dumps(val))
        tests = [
            ('rolling-scores.json', lambda x: x['a_ordinary_hold'][10].__setitem__(2, 1.)),
            ('rolling-scores.json', lambda x: x['b_sync_hold'].pop()),
            ('rolling-scores.json', lambda x: x['a_ordinary_hold'][6].__setitem__(1, 7)),
            ('candidate-cost.json', lambda x: x.update(elapsed_ns=301*10**9)),
            ('candidate-reservation.json', lambda x: x.update(order=d.ORDER[::-1])),
            ('report.json', lambda x: x.update(production_credit=True)),
        ]
        for i, (name, change) in enumerate(tests):
            with self.subTest(name=name):
                altered = shutil.copytree(folder, self.temp/f'altered{i}')
                corrupt(altered/name, change)
                corrupt(altered/'receipt.json', lambda x: x.update({name: d.epoch.d.sha(altered/name)}))
                with self.assertRaises(ValueError):
                    d.verify(file, pin, altered, d.epoch.d.sha(altered/'receipt.json'))
        (folder/'extra').write_bytes(b'')
        with self.assertRaises(ValueError):
            d.verify(file, pin, folder, receipt)

    def test_fresh_minimal_checkout(self):
        # No local acquisition dirs, prior reviews, prior results, venv or simulator.
        required = [d.HERE, d.DEMO, d.PORTABLE/'timing.zip', d.PORTABLE/'receipt.json',
                    *(d.ROOT/n for n in d.PINS)]
        for file in required:
            target = self.temp/file.relative_to(d.ROOT)
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(file, target)
        def cli(*args):
            proc = subprocess.run([sys.executable, '-I', '-S', '-B',
                                   'setup/diagnose_recorded_handoffs.py', *args], cwd=self.temp,
                                  capture_output=True, timeout=120, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return json.loads(proc.stdout)
        prior = cli('freeze', '--output', 'new.json')
        self.assertEqual(prior['plan_sha256'], d.put(self.temp/'expected.json', d.design()[0]))
        common = ['--plan', 'new.json', '--plan-sha256', prior['plan_sha256']]
        trial = cli('run', *common, '--output', 'results')
        review = cli('verify', *common, '--run', 'results', '--receipt-sha256', trial['receipt_sha256'],
                     '--output', 'review.json')
        self.assertTrue(review['verified'])
        self.assertFalse(review['causal_effect_established'])


if __name__ == '__main__':
    unittest.main()
