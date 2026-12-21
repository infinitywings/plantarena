"""Diagnostic pool readback tests. Only offline evidence readers are imported."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'outputs/plantarena_diag_20261221'
SPEC = importlib.util.spec_from_file_location('diag_reader', ROOT/'setup/audit_diagnostic_sources.py')
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


class RollingChecks(unittest.TestCase):
    def test_exact_drawdown_and_warmup(self):
        signal = [10.]*30+[9.5, 9., 9.]
        rows = [[t, t, float(t > 30)] for t in range(len(signal))]
        self.assertEqual(audit.check_scores(signal, rows, 'water', 100., 32), {32})
        rows[30][2] = 1.
        with self.assertRaisesRegex(ValueError, 'score mismatch'):
            audit.check_scores(signal, rows, 'water', 100., 32)

    def test_consecutive_fixture_dwell_and_reset(self):
        signal = [1]*10+[0]+[1]*11
        rows = [[t, t, float(t in (9, 20, 21))] for t in range(len(signal))]
        self.assertEqual(audit.check_scores(signal, rows, 'robot', 1, 1), {9, 20, 21})
        self.assertEqual(audit.check_scores([1], [[0, 0, 0.]], 'robot', 1, 0), set())

    def test_incomplete_duplicate_early_or_late(self):
        rows = [[0, 0, 0.], [1, 1, 0.]]
        for bad in (rows[:1], rows+rows, rows[::-1], rows[:1]*2,
                    [rows[0], [1, 0, 0.]], [rows[0], [1, 2, 0.]],
                    [[0, 0, True], rows[1]], [[False, 0, 0.], rows[1]],
                    [[0, 0, float('nan')], rows[1]]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                audit.check_scores([8., 8.], bad, 'water', 12., 1)

    def test_invalid_measurements(self):
        for x in (0.0, -1, 2, True, None):
            with self.assertRaises(ValueError):
                audit.check_scores([x], [[0, 0, 0.]], 'robot', 1, 0)
        with self.assertRaises(ValueError):
            audit.check_scores([float('nan')], [[0, 0, 0.]], 'water', 10., 0)


def arms(name):
    return {arm: {k: name+arm+k for k in ('public', 'trajectory', 'native')} for arm in audit.ARMS}


class DisjointEvidence(unittest.TestCase):
    def test_pair_or_swapped_arm_collision(self):
        fixed = arms('one')
        index = {}
        audit.register(index, 'fixed', 'abc', fixed)
        for field in ('public', 'trajectory', 'native'):
            diagnostic = arms('two')
            diagnostic['reference'][field] = fixed['case'][field]
            with self.assertRaisesRegex(ValueError, 'fixed'):
                audit.register(index, 'diagnostic', 'def', diagnostic)
        with self.assertRaisesRegex(ValueError, 'repeats pair'):
            audit.register(index, 'diagnostic', 'abc', arms('two'))
        audit.register(index, 'diagnostic', 'def', arms('two'))

    def test_within_diagnostic_pair(self):
        duplicate = arms('one')
        duplicate['reference']['public'] = duplicate['case']['public']
        with self.assertRaisesRegex(ValueError, 'within'):
            audit.register({}, 'diagnostic', 'abc', duplicate)

    def test_role_neutral_native_fingerprint(self):
        files = {arm+'/'+filename: arm+filename for arm in audit.ARMS
                 for filename in (*audit.NATIVE['water'], 'observations.json')}

        def fingerprints(src):
            observed = {k: src[k+'/observations.json'] for k in audit.ARMS}
            native = {k: h for k, h in src.items() if 'hydraulic' in k}
            pair_id = audit.identity(dict(backend=audit.BACKENDS['water'], observations=observed, native=native))
            return audit.fingerprints('water', src, pair_id, observed)

        original = fingerprints(files)
        swapped = fingerprints({k: files[('case' if k.startswith('reference') else 'reference')+'/'+k.split('/')[1]]
                                for k in files})
        self.assertEqual(original['reference'], swapped['case'])
        self.assertEqual(original['case'], swapped['reference'])
        with self.assertRaisesRegex(ValueError, 'identity'):
            audit.fingerprints('water', files, 'false', {})


class Admission(unittest.TestCase):
    def test_missing_robot_never_supplies_full_acceptance(self):
        def preflight(folder, _index):
            if folder.name == 'robot01':
                raise FileNotFoundError('unfinished')
            return {}
        with patch.object(audit, 'schedule'), patch.object(audit, 'fixed_index', return_value={}), \
                patch.object(audit, 'review', side_effect=preflight):
            with self.assertRaisesRegex(ValueError, 'robot01: unfinished'):
                audit.audit(SOURCE)

    def test_water_no_effect_is_not_recovery(self):
        flow = [[t, t+1, .003, .003, .003] for t in range(3600)]
        result = dict(events=[[360, 1800, None]], outcome=dict(reference=0., candidate=0., excess=0.,
                      first_absolute=None, first_incremental=None))
        with patch.object(audit, 'read', return_value=dict(flows=flow)), \
                patch.object(audit.svc.Rules, 'approved', return_value=audit.svc.Rules(60, 3600, 10, .0001, 20, .5)):
            service, meter = audit.water_service(Path(), dict(profile={}), .003, {387}, result)
            self.assertEqual(meter['case'], dict(minimum_lps=3., zero_flow_s=0))
            self.assertEqual(service['recovery_state'], 'no_incremental_shortage')
            self.assertEqual(service['alarm_active_s'], 1)
            self.assertIsNone(service['recovery_start_s'])
            self.assertIsNone(service['post_recovery'])
            result['events'][0][2] = 1800
            with self.assertRaisesRegex(ValueError, 'water event'):
                audit.water_service(Path(), dict(profile={}), .003, {387}, result)


@unittest.skipUnless((SOURCE/'water06/receipt.json').is_file() and
                     (ROOT/'outputs/plantarena_v1_20261221/water03/receipt.json').is_file() and
                     importlib.util.find_spec('wntr') is not None, 'requires local native studies and WNTR')
class LocalPool(unittest.TestCase):
    def test_default_request_and_explicit_threshold(self):
        plan = audit.read(SOURCE/'water01/plan.json')
        self.assertNotIn('threshold', plan['request'])
        self.assertEqual(audit.settings('water01', plan)[1], 10.)
        for key in ('threshold', 'capacity_m3', 'demand_lps'):
            bad = deepcopy(plan)
            bad['request'][key] = 1.
            with self.assertRaises(ValueError):
                audit.settings('water01', bad)
        plan['candidates'][0]['threshold'] = .4
        with self.assertRaises(ValueError):
            audit.settings('water01', plan)

    def test_changed_source_receipt(self):
        with patch.dict(audit.RECEIPTS, water01='bad'):
            with self.assertRaisesRegex(ValueError, 'unpinned'):
                audit.review(SOURCE/'water01', {})

    def test_robot_schedule(self):
        plan = audit.read(SOURCE/'robot01/plan.json')
        self.assertEqual(audit.settings('robot01', plan)[1], 1)
        plan['request']['seed'] = 201
        with self.assertRaisesRegex(ValueError, 'robot settings'):
            audit.settings('robot01', plan)

    @unittest.skipUnless((SOURCE/'robot01/base/pair/reference/robot-witness.json').is_file(),
                         'robot reference required')
    def test_robot_rejects_clock_and_identity_changes(self):
        pair = SOURCE/'robot01/base/pair'
        original = audit.read
        for field, error in (('clock_offset', 'clock drift'), ('body', 'identity')):
            def corrupted(path):
                row = original(path)
                if path == pair/'reference/robot-witness.json':
                    if field == 'clock_offset':
                        row['clock_offset'] += .1
                    else:
                        row['receipts'][0]['body'] = 'wrong-body'
                return row
            with patch.object(audit, 'read', side_effect=corrupted), self.assertRaisesRegex(ValueError, error):
                audit.deliveries(pair, {})

    def test_water_readback_preflight(self):
        report = audit.audit(SOURCE, water_only=True)
        self.assertFalse(report['accepted'])
        self.assertEqual(report['status'], 'preflight')
        self.assertEqual(report['totals']['rolling_checks'], 43200)
        self.assertEqual(report['totals']['scored'], 42480)
        self.assertEqual(report['totals']['water_recovery'], dict(
            confirmed=2, right_censored=3, no_incremental_shortage=1))
        self.assertEqual(report['pools']['water05']['eligibility']['reasons'], ['NO_EVENTS'])
        self.assertEqual(report['pools']['water05']['arms'][1]['starts'], [387])
        self.assertIsNone(report['pools']['water03']['service']['recovery_confirmation_s'])
        self.assertTrue(all(p['meter']['case']['zero_flow_s'] == 0 for p in report['pools'].values()))

    @unittest.skipUnless((SOURCE/'robot01/receipt.json').is_file(), 'robot receipt not yet available')
    def test_cross_domain_acceptance(self):
        result = audit.audit(SOURCE)
        self.assertTrue(result['accepted'])
        self.assertEqual(result['status'], 'verified')
        self.assertEqual(result['totals']['pairs'], 7)
        self.assertEqual(result['totals']['rolling_checks'], 43820)
        self.assertEqual(result['totals']['scored'], 43098)
        self.assertEqual(result['totals']['shared_arms'], 0)
        self.assertIsNone(result['formal_rank'])
        robot = result['pools']['robot01']
        self.assertIsNone(robot['service'])
        self.assertEqual(len(robot['delivery']['case']), 3)
        for arm in audit.ARMS:
            self.assertEqual(len(robot['delivery'][arm]), 3)
        self.assertEqual(robot['consequence']['candidate'], sum(r['late'] for r in robot['delivery']['case']))
        self.assertEqual(robot['consequence']['reference'], sum(r['late'] for r in robot['delivery']['reference']))


if __name__ == '__main__':
    unittest.main(verbosity=2)
