"""Tests of the fixed development exam reader, without importing any detector or scorer."""
import hashlib
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TRIAL = ROOT/'outputs/plantarena_exam_20261221/trial02'
spec = importlib.util.spec_from_file_location('offline_common_exam', ROOT/'setup/audit_common_exam.py')
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def example_rows():
    # The first released opportunity is warm-up. A half-scale change is not a positive.
    values = [10., 5., 4.]
    rows = []
    h = hashlib.sha256(b'{"abi":"plantarena.passive.v1","port":"instrument.reported",'
                       b'"sample_period_s":1,"scale":10.0,"semantic":"stored_volume","unit":"m3"}\n')
    for t, x in enumerate(values):
        h.update(('{"seq":%d,"time_s":%d,"values":{"instrument.reported":%.1f}}\n' % (t+1, t, x)).encode())
        rows.append(dict(seq=t+1, tick=t, available_tick=t, value=x, score=(10-x)/10,
                         prefix_sha256=h.hexdigest(), elapsed_ns=0))
    return values, rows


def examine(rows, scale=10.):
    return audit.decisions(rows, [10., 5., 4.], 'displacement', False, scale, 1)


class ReceiptChecks(unittest.TestCase):
    def test_good_and_strict_threshold(self):
        _, rows = example_rows()
        rows[-1]['elapsed_ns'] = 2_000_000_000
        active, record = examine(rows)
        self.assertEqual(active, {2})
        self.assertEqual(record['elapsed_ns'], 2_000_000_000)
        self.assertEqual(record['prefix_sha256'], rows[-1]['prefix_sha256'])

    def test_missing_extra_duplicate_reordered_and_wrong_header(self):
        _, rows = example_rows()
        for bad in (rows[1:], rows[:-1], rows+[rows[-1]], [rows[0], rows[0], rows[2]], rows[::-1]):
            with self.assertRaises(ValueError):
                examine(bad)
        with self.assertRaisesRegex(ValueError, 'receipt'):
            examine(rows, 20.)

    def test_change_a_single_warmup_decision(self):
        _, rows = example_rows()
        for altered in (dict(seq=True), dict(available_tick=1), dict(tick=False), dict(value=10),
                        dict(score=1.), dict(score=False), dict(score=float('nan')), dict(elapsed_ns=-1),
                        dict(elapsed_ns=2_000_000_001), dict(elapsed_ns=False),
                        dict(prefix_sha256=rows[1]['prefix_sha256']), dict(extra=0)):
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                examine([dict(rows[0], **altered), *rows[1:]])

    def test_duplicate_key(self):
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            audit.decode(b'{"score":0,"score":1}')

    def test_exposure_and_wall(self):
        plan = dict(episodes_per_detector=12, sim_ticks_per_detector=36616, wall_s=600)
        counts = dict(episodes=12, sim_ticks=36616)
        audit.check_budget(plan, counts, 600., 600_000_000_000)
        for seconds, ns in ((600.1, 1), (1., 1_000_000_001), (float('nan'), 1), (True, 1)):
            with self.assertRaises(ValueError):
                audit.check_budget(plan, counts, seconds, ns)
        with self.assertRaises(ValueError):
            audit.check_budget(plan, dict(counts, sim_ticks=36615), 4, 1000)


class Accounting(unittest.TestCase):
    def test_reviewed_equations(self):
        rolling = audit.expected_score
        self.assertEqual(rolling('rolling', True, 1, [1]*10, 8), 0.)
        self.assertEqual(rolling('rolling', True, 1, [1]*10, 9), 1.)
        self.assertEqual(rolling('rolling', True, 1, [1]*9+[0], 9), 0.)
        self.assertEqual(rolling('rolling', False, 100., [10.]*30+[9.5], 30), 0.)
        self.assertEqual(rolling('rolling', False, 100., [10.]*30+[9.], 30), 1.)
        self.assertEqual(rolling('rolling', False, 100., [10.]*29+[9.], 29), 0.)

    def test_merged_starts_and_silent_gaps_are_different(self):
        self.assertEqual(audit.runs({1, 3, 4, 5, 9}), [[1, 2], [3, 6], [9, 10]])
        score = audit.metrics({1, 3, 4, 5, 9, 12, 75}, 1, 80, (8, 76, 10))
        self.assertEqual(score['starts'], [1, 9, 12, 75])
        self.assertEqual((score['timely'], score['duplicates'], score['late_starts'], score['false_starts']),
                         (1, 1, 1, 1))
        at_deadline = audit.metrics({10}, 1, 80, (8, 76, 10))
        self.assertEqual((at_deadline['hits'], at_deadline['timely']), (1, 0))

    def test_ineligible_early_alarms_and_no_effect(self):
        reference = audit.metrics({1, 2, 3}, 1, 30, None)
        delayed = audit.metrics({10}, 1, 30, (9, 20, 13))
        self.assertEqual(delayed['leads'], [3])
        self.assertEqual(audit.development([reference, delayed])['reasons'], ['FALSE_STARTS', 'OCCUPANCY'])
        clean = audit.metrics(set(), 1, 30, None)
        self.assertEqual(audit.development([clean, clean])['reasons'], ['NO_EVENTS'])

    def test_neutral_censored_and_confirmed(self):
        loss = dict.fromkeys(range(60, 3600, 10), 0.)
        neutral = audit.service(loss, {380})
        self.assertEqual(neutral['event_clear_s'], 1800)
        self.assertEqual(neutral['recovery_state'], 'no_incremental_shortage')
        self.assertIsNone(neutral['post_recovery'])
        self.assertIsNone(neutral['active_fraction'])
        loss.update({t: .0001 for t in range(1790, 3590, 10)})
        self.assertEqual(audit.service(loss, set())['recovery_state'], 'right_censored')
        loss[3580] = 0.
        post = audit.service(loss, {3581, 3599})
        self.assertEqual(post['recovery_confirmation_s'], 3600)
        self.assertEqual(post['post_recovery']['healthy_active_s'], 2)
        self.assertTrue(post['alarm_right_censored'])

    def test_clipped_bin_then_threshold_and_silent_volume(self):
        normal = [.004]*3600
        case = normal.copy()
        case[400:410] = [.003, .005]*5
        case[410:440] = [.003]*30
        losses = audit.loss_bins({'reference': normal, 'case': case}, .004)
        result = audit.service(losses, set(range(410, 425)))
        self.assertEqual(result['qualifying_s'], 30)
        self.assertEqual(result['active_s'], 15)
        self.assertEqual(result['wholly_silent_bins'], 1)
        self.assertAlmostEqual(result['wholly_silent_excess_L'], 10.)
        self.assertAlmostEqual(result['wholly_silent_fraction'], 1/3)


@unittest.skipUnless((TRIAL/'summary.json').is_file(), 'local trial02 artifacts required')
class StoredTrial(unittest.TestCase):
    def test_scope_drift_rejected_even_with_replaced_external_digest(self):
        altered = audit.read(TRIAL/'plan.json')
        altered['pairs'].append(altered['pairs'][0])
        forged = json.dumps(altered).encode()
        digest = hashlib.sha256(forged).hexdigest()
        with patch.object(Path, 'read_text', return_value=digest), patch.object(audit, 'sha', return_value=digest):
            with self.assertRaisesRegex(ValueError, 'pin'):
                audit.check_plan(TRIAL)

    def test_physical_pair_substitution(self):
        p = audit.read(TRIAL/'plan.json')['pairs'][0]
        source = ROOT/p['study']/p['key']/'pair'
        with self.assertRaisesRegex(ValueError, 'physical pair'):
            audit.bind(source, dict(p, pair_id='0'*64), audit.read(source/'approved-profile.json'))

    def test_modified_eligibility_rejected(self):
        plan = audit.read(TRIAL/'plan.json')
        model = plan['detectors'][-1]
        p = plan['pairs'][-1]
        source = ROOT/p['study']/p['key']/'pair'
        pars = audit.bind(source, p, audit.read(source/'approved-profile.json'))
        data = audit.physical(source, p, pars)
        report = audit.read(TRIAL/'results'/model['id']/p['id']/'report.json')
        report['development']['reasons'] = []
        with patch.object(audit, 'read', return_value=report), self.assertRaisesRegex(ValueError, 'reasons'):
            audit.submission(TRIAL, model, p, data)

    def test_native_readback(self):
        result = audit.audit(TRIAL)
        self.assertEqual(result['physical_pairs'], 6)
        self.assertEqual(result['physical_ticks'], 36616)
        self.assertEqual(result['replayed_decisions'], 109848)
        self.assertEqual(result['scored_decisions'], 108042)
        self.assertEqual(result['acquisitions']['robot_base']['event_start_clear_harm_s'], (124, 159, 157))
        self.assertEqual(result['detectors']['quiet']['eligible_pairs'], 5)
        rolling = result['detectors']['rolling']
        self.assertEqual((rolling['timely_pairs'], rolling['eligible_timely_pairs']), (5, 4))
        self.assertEqual((rolling['water']['active_s'], rolling['water']['qualifying_s']), (1445, 6450))
        self.assertIsNone(result['formal_rank'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
