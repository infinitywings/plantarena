"""Check recovery, censoring and the empirical long-horizon counterexample."""
import json
from pathlib import Path
import runpy
import unittest

ROOT = Path(__file__).resolve().parents[1]
EXT = runpy.run_path(str(ROOT / 'setup/extend_gravity_reference.py'))
PROOF = ROOT / 'docs/evidence/plantarena-gravity-20261222'


class ExtendedRecovery(unittest.TestCase):
    def test_two_complete_bins_and_relapse(self):
        loss = {1800: 0.1, 1810: 0., 1820: 0., 1830: 0.1}
        self.assertEqual(EXT['recovery'](loss, 600, 1820), (None, []))
        self.assertEqual(EXT['recovery'](loss, 600, 1840), (1810, [1830]))

    def test_equal_impaired_arms_do_not_restore_service(self):
        normal = {t: (0.2 if t >= 1800 else 0.) for t in range(60, 2400, 10)}
        case = {t: (0.2 if t >= 400 else 0.) for t in normal}
        arms = {'reference': ([1.] * 2401, normal), 'case': ([1.] * 2401, case)}
        result = EXT['measure']({'capacity_m3': 10.}, arms, {}, 2400)
        self.assertEqual(result['incremental_clear_s'], 1800)
        self.assertIsNone(result['absolute_clear_s'])
        self.assertEqual(result['clearance_followup'], 'impaired')
        self.assertEqual(result['baseline_impaired_s'], 600)

    def test_incomplete_clean_observation(self):
        normal = {t: 0. for t in range(60, 2100, 10)}
        case = {t: float(400 <= t < 1800) for t in normal}
        arms = {'reference': ([1.] * 2101, normal), 'case': ([1.] * 2101, case)}
        at = lambda t: EXT['measure']({'capacity_m3': 10.}, arms, {}, t)
        self.assertEqual(at(2090)['clearance_followup'], 'not_observed')
        self.assertEqual(at(2100)['clearance_followup'], 'complete_clean')

    def test_original_denominator_and_projection(self):
        def read(name):
            return json.loads((PROOF / name).read_bytes())

        source = read('summary.json')['rows'][:24]
        extended = read('tail02.json')
        self.assertTrue(extended['all_completed'])
        self.assertFalse(extended['admitted'])
        self.assertEqual(len(extended['rows']), 24)
        late, impaired = [], []
        for original, row in zip(source, extended['rows'], strict=True):
            self.assertEqual(original['id'], row['id'])
            self.assertEqual(original['spec'], row['spec'])
            self.assertTrue(row['outcomes_stable'])
            a, b = row['results']
            self.assertEqual(EXT['status'](a['extended']), EXT['status'](b['extended']))
            self.assertEqual(b['initial']['incremental_clear_s'], original['recovery_s'])
            steady = EXT['equilibrium'](original['spec'])
            full = b['extended']
            if full['absolute_clear_s'] is None:
                impaired.append(row['id'])
                self.assertTrue(steady['persistent_shortage'])
                self.assertEqual(full['clearance_followup'], 'impaired')
                self.assertEqual(full['first_baseline_impairment_s'], 6530)
                self.assertEqual(full['incremental_clear_s'], 10670)
                self.assertTrue(all(m['alarm_after_recovery_300_s'] is None
                                    for m in full['monitors'].values()))
            elif original['recovery_s'] is None:
                self.assertEqual(full['clearance_followup'], 'complete_clean')
                self.assertGreater(full['absolute_clear_s'], 3600)
                late.append(row['id'])
        self.assertEqual(impaired, ['case_015'])
        self.assertEqual(len(late), 10)
