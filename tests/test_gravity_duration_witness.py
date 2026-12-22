"""Measurement tests using independent synthetic bins and unedited native archives."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from sim.profile_demo import gravity_duration_witness as witness

PROOF = Path(__file__).resolve().parents[1] / 'docs/evidence/plantarena-gravity-20261222'
END = 3600


def _zero():
    return dict.fromkeys(range(60, END, 10), 0.)


class DurationWitness(unittest.TestCase):
    def test_persistent_absolute_with_impaired_control(self):
        normal = {t: .0002 if t >= 2000 else 0. for t in _zero()}
        test = {t: .0002 if t >= 400 else 0. for t in _zero()}
        row = witness._resolve(normal, test, END)
        self.assertEqual(row['onset_s'], 400)
        self.assertEqual(row['incremental_clear_s'], 2000)
        self.assertIsNone(row['absolute_clear_s'])
        self.assertEqual(row['baseline_impaired_s'], 1600)
        self.assertEqual(row['first_baseline_impairment_s'], 2000)
        self.assertEqual(row['clearance_followup'], 'impaired')
        self.assertAlmostEqual(row['extra_l'], 32.)

    def test_signed_gap_dwell_and_relapses(self):
        a, b = _zero(), _zero()
        a[2700] = .0007
        b[410] = b[1810] = b[1840] = .0001
        row = witness._resolve(a, b, END)
        self.assertAlmostEqual(row['extra_l'], -.4)
        self.assertEqual(row['qualifying_s'], 30)
        for label in ('incremental', 'absolute'):
            self.assertEqual(row[label+'_clear_s'], 1820)
            self.assertEqual(row[label+'_relapse_s'], [1840])
        self.assertEqual(row['clearance_followup'], 'impaired')

    def test_no_onset_and_end_of_observation(self):
        normal = _zero()
        none = witness._resolve(normal, normal, END)
        self.assertIsNone(none['onset_s'])
        self.assertIsNone(none['incremental_clear_s'])
        self.assertIsNone(none['absolute_clear_s'])
        for clear, state in ((3300, 'complete_clean'), (3310, 'not_observed'),
                             (3580, 'not_observed'), (3590, 'not_observed')):
            impaired = {t: .0003 if 410 <= t < clear else 0. for t in normal}
            row = witness._resolve(normal, impaired, END)
            self.assertEqual(row['clearance_followup'], state)
            self.assertEqual(row['absolute_clear_s'], clear if clear <= 3580 else None)

    def test_bin_disagreement_despite_same_onset_and_clearance(self):
        pure, raw, direct = _zero(), _zero(), _zero()
        raw[360] = direct[360] = .0004
        raw[370], direct[370] = .000100001, .000099999
        raw[380] = direct[380] = .000100002
        band = dict.fromkeys(pure, .00002)
        result = witness._compare((pure, pure, band, '', 0), (raw, direct, band, '', 0), END)
        self.assertEqual(result['onset_s'], result['csv']['onset_s'])
        self.assertEqual(result['absolute_clear_s'], result['csv']['absolute_clear_s'])
        self.assertFalse(result['agrees'])
        self.assertEqual([(r['start_s'], r['field']) for r in result['disagreements']],
                         [(370, 'case'), (370, 'incremental')])
        self.assertEqual({r['start_s'] for r in result['near_threshold']}, {370, 380})


class OriginalEvidence(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.z = zipfile.ZipFile(PROOF/'elevated01.zip')
        self.addCleanup(self.z.close)
        self.records = json.loads(self.z.read('summary.json'))['rows']

    def folders(self, entry):
        for role in ('reference', 'case'):
            folder = self.root/role
            folder.mkdir(exist_ok=True)
            for name in ('observed.csv', 'hydraulic.bin'):
                (folder/name).write_bytes(self.z.read('/'.join([entry['id'], role, name])))
        return self.root/'reference', self.root/'case'

    def test_archived_pairs_and_reversals(self):
        self.assertEqual(len(self.records), 27)
        for entry in self.records:
            with self.subTest(pair=entry['id']):
                result = witness.measure(entry['spec'], *self.folders(entry), duration=END)
                self.assertEqual(result['compared_bins'], 354)
                self.assertEqual(result['binary_warnings'], {'reference': 0, 'case': 0})
                self.assertEqual(result['onset_s'], entry['onset_s'])
                self.assertEqual(result['qualifying_s'], entry['qualifying_s'])
                self.assertEqual(result['incremental_clear_s'], entry['recovery_s'])
                self.assertAlmostEqual(result['extra_l'], entry['excess_l'], places=9)
                self.assertTrue(result['agrees'])
                self.assertFalse(result['near_threshold'])
                self.assertFalse(result['disagreements'])
                json.dumps(result, allow_nan=False)

    def test_wrong_clock_arms_capacity_and_demand(self):
        pair = self.records[1]
        a, b = self.folders(pair)
        spec = pair['spec']
        with self.assertRaises(ValueError):
            witness.measure(spec, a, b)
        with self.assertRaisesRegex(ValueError, 'pump state'):
            witness.measure(spec, b, a, END)
        with self.assertRaisesRegex(ValueError, 'Tank mismatch'):
            witness.measure(dict(spec, capacity_m3=15.), a, b, END)
        with self.assertRaisesRegex(ValueError, 'outlet measurements'):
            witness.measure(dict(spec, demand_lps='5'), a, b, END)

    def test_damaged_tables_and_binary(self):
        pair = self.records[1]
        a, b = self.folders(pair)
        meter = a/'observed.csv'
        data = meter.read_bytes()
        for damage in (data.splitlines(keepends=True)[:-1], [data, data.splitlines(keepends=True)[-1]],
                       [data.replace(b'0,CUSTOMER2,', b'0,CUSTOMER,', 1)],
                       [data.replace(b'2.0000000923889356', b'NaN', 1)]):
            self.assertNotEqual(b''.join(damage), data)
            meter.write_bytes(b''.join(damage))
            with self.assertRaises(ValueError):
                witness.measure(pair['spec'], a, b, END)
        meter.write_bytes(data)
        binary = b/'hydraulic.bin'
        binary.write_bytes(binary.read_bytes()[:-4])
        with self.assertRaisesRegex(ValueError, 'report extent'):
            witness.measure(pair['spec'], a, b, END)
