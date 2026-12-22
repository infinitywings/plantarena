"""Offline decimal coverage checks and optional original archive regression.

Set PLANTARENA_DECIMAL_EVIDENCE to the checkout's outputs folder to include
the two guest studies and additional archived controls. No detector is loaded.
"""
from copy import deepcopy
import csv
from decimal import Decimal as D
import hashlib
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'setup'))
import review_decimal_coverage as reader

EVIDENCE = os.environ.get('PLANTARENA_DECIMAL_EVIDENCE')
MAINTENANCE = 'c7e0303313802b4a5ea9cbd24f0f9de80bfdc172bb19b4780c62268fce3f7c3a'
CONTROL = '486a93838a0f01c783896c013c4ac9ef80beeb4f21522183914c2f227e501891'
SUMS = '336fdce1953dfc821a9fe6c17d4c8db3d39a37e085f04e654de6e67147705d13'
service = reader.service


class Semantics(unittest.TestCase):
    def summary(self, alarms, effect=(10, 40), event=(5, 20)):
        active = set(alarms)
        rules = service.Rules(0, 60, 5, .0001, 10, .5)
        case = [0. if effect[0] <= t < effect[1] else .004 for t in range(60)]
        result = service.service([.004] * 60, case, .004, active, rules, event)
        return result, reader.persistence(result, active)

    def test_early_then_repeated(self):
        result, view = self.summary([7, 8, 10, 11, 50])
        self.assertEqual(result['alarm_cleared_before_recovery_s'], 0)
        self.assertEqual(view['warning_start_s'], 7)
        self.assertEqual(view['first_clear_s'], 9)
        self.assertEqual(view['clear_lead_s'], 31)
        self.assertEqual(view['clear_to_confirmation_s'], 41)
        self.assertEqual(view['reactivations_before_recovery'], 1)
        self.assertFalse(view['sustained_until_recovery'])
        self.assertTrue(view['at_shortage_onset'])
        self.assertEqual(view['silent_before_recovery_s'], 28)

    def test_late_start_not_sustained_coverage(self):
        result, view = self.summary(range(25, 42))
        self.assertEqual(result['warning']['classification'], 'delayed')
        self.assertTrue(view['sustained_until_recovery'])
        self.assertFalse(view['at_shortage_onset'])
        self.assertEqual(view['silent_before_recovery_s'], 15)
        self.assertEqual(view['clear_lead_s'], 0)
        self.assertEqual(view['clear_to_confirmation_s'], 8)

    def test_right_censor_on_either_clock(self):
        result, view = self.summary(range(9, 19), effect=(10, 55))
        self.assertEqual(result['recovery_state'], 'right_censored')
        self.assertEqual(view['first_clear_s'], 19)
        self.assertIsNone(view['clear_lead_s'])
        self.assertIsNone(view['sustained_until_recovery'])
        self.assertIsNone(result['post_recovery'])
        result, view = self.summary(range(9, 60))
        self.assertTrue(result['alarm_right_censored'])
        self.assertIsNone(view['first_clear_s'])
        self.assertIsNone(view['clear_to_confirmation_s'])
        self.assertTrue(view['sustained_until_recovery'])

    def test_healthy_and_neutral_keep_unknowns(self):
        for event in ((5, 20), None):
            result, view = self.summary([10], effect=(0, 0), event=event)
            self.assertEqual(result['recovery_state'], 'no_incremental_shortage')
            self.assertIsNone(result['active_fraction'])
            self.assertIsNone(result['recovery_start_s'])
            self.assertIsNone(result['post_recovery'])
            self.assertTrue(all(item is None for item in view.values()))
        with self.assertRaisesRegex(ValueError, 'Changed neutral'):
            self.summary([], event=None)

    def test_preexisting_alarm_does_not_gain_a_warning(self):
        result, view = self.summary(range(60))
        self.assertEqual(result['warning']['classification'], 'preexisting_only')
        self.assertFalse(view['new_warning'])
        self.assertIsNone(view['clear_lead_s'])
        self.assertEqual(view['silent_before_recovery_s'], 0)

    def test_decimal_boundary_and_clipping_order(self):
        rules = service.Rules(0, 4, 2, .0001, 2, .5)
        reference = [D('.00397')] * 4
        case = [D('.00387'), D('.00407'), D('.00387'), D('.00397')]
        active = {2}
        measured = {'ledger': [
            dict(start_s=0, reference_unmet_L=0., case_unmet_L=0., excess_L=0.,
                 reference_impaired=False, case_impaired=False, qualifying=False),
            dict(start_s=2, reference_unmet_L=0., case_unmet_L=.1, excess_L=.1, active_s=1,
                 reference_impaired=False, case_impaired=True, qualifying=True)],
            'reference_unmet_L': 0., 'case_unmet_L': .1, 'signed_excess_L': .1,
            'qualifying_excess_L': .1, 'fully_active_excess_L': 0.,
            'partly_active_excess_L': .1, 'wholly_silent_excess_L': 0.}
        result, blocks = reader.decimal_blocks((reference, case), D('.00397'), active, rules, measured)
        self.assertEqual(blocks[0][3], D(0))
        self.assertEqual(blocks[1][3], D('.0001'))
        self.assertEqual(D(result['partly_active_excess_L']), D('.1'))
        measured['ledger'][1]['qualifying'] = False
        with self.assertRaisesRegex(ValueError, 'Decimal/native'):
            reader.decimal_blocks((reference, case), D('.00397'), active, rules, measured)

    def test_threshold_strict_and_release_complete(self):
        rules = service.Rules(0, 4, 2, .0001, 2, .5)
        scores = [[t, t, s] for t, s in enumerate([.5, .51, .5, .4])]
        self.assertEqual(service.flags(scores, rules), {1})
        for changed in (scores[:-1], scores[:-1] + [[3, 4, 1]], scores[:-1] + [[3, 3, True]]):
            with self.assertRaises(ValueError):
                service.flags(changed, rules)

    def test_refuse_unmatched_controls_and_missing_receipts(self):
        study = dict(normal_control=False, plan_id='plan', plan_sha256='hash', detector_sha256='detector',
                     cells={'base': dict(input_sha256=dict(reference={'scores.json': 'a'}))})
        clean = deepcopy(study)
        clean['normal_control'] = True
        clean['cells']['base']['input_sha256']['case'] = dict(study['cells']['base']['input_sha256']['reference'])
        self.assertTrue(reader.compare_clean(study, clean)['identical_reference_and_both_neutral_arms'])
        clean['cells']['base']['input_sha256']['case']['scores.json'] = 'b'
        with self.assertRaisesRegex(ValueError, 'Unmatched reference'):
            reader.compare_clean(study, clean)
        with self.assertRaisesRegex(ValueError, 'directory and original'):
            reader.run(Path('.'), MAINTENANCE, clean=Path('.'))
        with self.assertRaisesRegex(ValueError, 'Pin mismatch'):
            reader.pin(Path(__file__), 'x' * 64)

    def test_no_source_edits(self):
        digest = hashlib.sha256(Path(service.__file__).read_bytes()).hexdigest()
        self.assertEqual(digest, reader.SERVICE_SHA)


@unittest.skipUnless(EVIDENCE, 'Supply the local acquisition root to run native checks')
class Archive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guest = Path(EVIDENCE).resolve(strict=True) / 'plantarena_dev4_guest_20261221'
        cls.suite = cls.guest.parent / 'plantarena_decimal_20261221/suite02'

    def test_six_guest_pairs(self):
        root = self.guest
        with patch.object(reader.v2.detector_gateway, 'evaluate', side_effect=AssertionError('Detector call')), \
                patch.object(reader.v2, 'acquire', side_effect=AssertionError('Acquisition call')):
            data = reader.run(root / 'study2', MAINTENANCE, clean=root / 'clean', clean_receipt=CONTROL,
                              guest_sums=root / 'GUEST-SHA256SUMS', guest_pin=SUMS)
        self.assertEqual(data['guest_comparison']['bins'], 2124)
        self.assertTrue(data['guest_comparison']['exact_decimal_reconciliation'])
        self.assertFalse(data['participant_code_executed'] or data['admitted'])
        self.assertIsNone(data['formal_rank'])
        self.assertEqual(data['new_physical_pairs'], 0)
        expected = {8: (552, 1470, 918), 12: (355, 1320, 965), 16: (5, 930, 925)}
        for k, row in data['study']['cells'].items():
            s, p = row['service'], row['persistence']
            self.assertTrue(row['original_eligible'])
            self.assertEqual(row['original_timely'], 1)
            self.assertEqual((s['active_s'], s['qualifying_s'], p['clear_lead_s']), expected[row['capacity_m3']])
            self.assertEqual(p['reactivations_before_recovery'], 0)
            self.assertFalse(p['sustained_until_recovery'])
            control = data['clean']['cells'][k]
            self.assertFalse(control['original_eligible'])
            self.assertEqual(control['original_ineligibility'], ['NO_EVENTS'])
            self.assertIsNone(control['service']['active_fraction'])
            self.assertIsNone(control['persistence']['clear_lead_s'])

    def test_high_precision_and_unobserved_recovery(self):
        for name, receipt, flow, status in [
                ('lower', '6722f8f8190f035cbee7d3775bc750f1ab47f02f5165c1b3e8ca6f21ffef37ac',
                 '2.0000000001', 'no_incremental_shortage'),
                ('upper', '36f8f137d963b5142a0422f50466f7e430adde7a41368b7dcf0e87a789e0feec',
                 '5.9999999999', 'right_censored')]:
            with self.subTest(name=name):
                result = reader.run(self.suite / name / 'evaluation', receipt)
                row = result['study']['cells']['base']
                self.assertEqual(row['flow']['lps'], flow)
                self.assertEqual(row['service']['recovery_state'], status)
                self.assertIsNone(row['persistence']['clear_lead_s'])
                self.assertIsNone(result['clean'])

    def test_guest_five_quiet_seconds_do_not_prove_service_recovery(self):
        # This guest-specific check reads only instruments and recorded scores.
        root = self.guest / 'study2'
        reader.pin(root / 'receipt.json', MAINTENANCE)
        pins = reader.read(root / 'receipt.json')
        for name, cut, missing in [('capacity_m3_8', 1642, '2.315'),
                                   ('base', 1805, '1.706'), ('capacity_m3_16', 1805, '1.018')]:
            pair = name + '/pair/case/'
            for filename in ('boundary.csv', 'scores.json'):
                reader.pin(root / (pair + filename), pins[pair + filename])
            with (root / (pair + 'boundary.csv')).open(newline='') as stream:
                rows = list(csv.DictReader(stream))
            scores = reader.read(root / (pair + 'scores.json'))
            self.assertEqual([v[-1] for v in scores[cut-1:cut+1]], [1, 0])
            volume = [D(row['storage_m3']) * 1000 for row in rows]
            drops = [volume[t-1] - volume[t] for t in range(cut-5, cut+1)]
            self.assertGreater(drops[0], D('.9925'))
            self.assertTrue(all(v <= D('.9925') for v in drops[1:]))
            self.assertEqual({row['pump'] for row in rows[cut-4:cut+1]}, {'0' if cut == 1642 else '1'})
            self.assertTrue(all(v > 0 if cut == 1642 else v < 0 for v in drops[1:]))
            start = ((cut + 9) // 10) * 10
            self.assertFalse(any(v[-1] for v in scores[start:start+10]))
            delivered = sum(D(row['delivery_m3_s']) for row in rows[start:start+10])
            short = max(D(0), D('.0397') - delivered) * 1000
            self.assertEqual(short.quantize(D('.001')), D(missing))

    def test_external_pin_original_topology_and_changed_decimal(self):
        with self.assertRaisesRegex(ValueError, 'Pin mismatch'):
            reader.run(self.guest / 'study2', CONTROL)
        with self.assertRaisesRegex(ValueError, 'Requires guarded'):
            reader.run(self.suite / 'original/evaluation',
                       'bf84bc69661997b0225e917d9e58e99b25896e1cba13fb9d80b9319d21aa249c')
        changed = self.guest.parent / 'plantarena_dev4_20261221/clean A/evidence01/work area/changed'
        with self.assertRaisesRegex(ValueError, 'Demand differs from the approved decimal'):
            reader.run(changed, '876e480a9fceb4f2248a2ef10035acb1d242f1f6e5681366c007e96ccc2aad4c')


if __name__ == '__main__':
    unittest.main()
