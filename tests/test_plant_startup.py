"""Regression tests for the portable V3 startup diagnostic. Standard library only."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'setup'))
import verify_plant_startup as proof


class Startup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index, cls.data = proof.read()
        cls.report = proof.verify(cls.index, cls.data)

    def test_scope_and_clocks(self):
        result = self.report
        self.assertTrue(result['verified'])
        self.assertFalse(result['customer_release'] or result['whole_testbed_qualified'])
        self.assertIsNone(result['formal_rank'])
        self.assertEqual(result['fresh_physical_pairs'], 0)
        self.assertEqual(result['intervals'], 1156)
        self.assertEqual(result['physical_frames'], 13872)
        self.assertEqual(result['body_observations'], 69360)
        self.assertEqual(result['in_progress_at_cut'], ['A001'])
        self.assertTrue(all(v['bytes'] < 1_000_000 for v in self.index['files'].values()))

    def test_collector_and_b_release(self):
        result = self.report
        self.assertEqual(result['phase_changes'], [[1, 1], [21, 2], [111, 3], [171, 4], [201, 5], [296, 6]])
        self.assertEqual(result['clearance_frame'], 3552)
        self.assertEqual(result['first_ext_b_command_frame'], 3552)
        self.assertEqual(result['b000_first_motion_frame'], 3564)
        self.assertGreater(result['b000_min_precommand_support_N'], 1.)
        self.assertLess(result['b000_max_precommand_speed_m_s'], .005)
        self.assertAlmostEqual(result['opening_cup_kg'], .255742134889, places=11)
        self.assertEqual(result['strokes'], 95)
        self.assertAlmostEqual(result['retained_cup_kg'], .020)
        self.assertAlmostEqual(result['pipe_kg'], .010)
        self.assertAlmostEqual(result['waste_kg'], .225742134889, places=11)

    def test_grades_after_closure(self):
        a, b = (self.report['packages'][lane + '000'] for lane in 'AB')
        self.assertTrue(a['candidate_pass'] and b['candidate_pass'])
        self.assertEqual([a['fill_station_exit_frame'], b['fill_station_exit_frame']], [10224, 13860])
        self.assertAlmostEqual(a['stock_fraction'], .283936510515, places=10)
        self.assertAlmostEqual(b['stock_fraction'], .589303511916, places=10)
        self.assertAlmostEqual(b['after_close_kg'], .006138026160, places=10)
        self.assertGreater(b['after_idle_kg'], 1e-8)
        self.assertLess(self.report['max_body_mass_error_kg'], 1e-6)

    def test_motion_stays_negative(self):
        self.assertFalse(self.report['velocity_consistent'])
        motion = self.report['motion']
        self.assertEqual({k for k in motion if not motion[k]['passed']}, {'index', 'retract'})
        self.assertEqual(motion['index']['peak_gap_frame'], 123)
        self.assertEqual(motion['retract']['peak_gap_frame'], 2215)
        for name in ('index', 'retract'):
            row = motion[name]
            self.assertGreater(row['max_gap_m_s'], .005)
            self.assertGreater(abs(row['right_m'] - row['travel_m']), .002)
            self.assertGreater(abs(row['trapezoid_m'] - row['travel_m']), .002)

    def test_digest_refusals(self):
        original = (proof.EVIDENCE / 'index.json').read_bytes()
        first = next(iter(self.index['files']))
        part = (proof.EVIDENCE / first).read_bytes()
        changed = part[:-1] + bytes([part[-1] ^ 1])
        with patch.object(Path, 'read_bytes', return_value=original + b' '):
            with self.assertRaisesRegex(ValueError, 'index changed'):
                proof.read()
        with patch.object(Path, 'read_bytes', side_effect=[original, changed]):
            with self.assertRaisesRegex(ValueError, 'Evidence changed'):
                proof.read()

    def altered(self, stream, n):
        data = self.data.copy()
        data[stream] = self.data[stream].copy()
        data[stream][n] = deepcopy(data[stream][n])
        return data

    def test_tampered_clock_load_and_switches(self):
        for stream, n, key, value, error in [
                ('collector_frames', 7, 'steps', 6, 'Carriage step'),
                ('collector_frames', 1165, 'mass_kg', .12, 'Carriage load'),
                ('stations', 0, 'speed', .01, 'B moved'),
                ('stations', 200, 'support', [{}, {}], 'B moved'),
                ('collector_drain', 10, 'line', [0., 0., 0.], 'Drain mass'),
                ('quality_events', 1, 'item_id', 'B001', 'First-package identity'),
                ('stations', 14, 'tick', 105, 'Dry image timing')]:
            with self.subTest(stream=stream, key=key):
                data = self.altered(stream, n)
                data[stream][n][key] = value
                with self.assertRaisesRegex(ValueError, error):
                    proof.verify(self.index, data)

    def test_tampered_prev_s_csv_and_nozzle(self):
        for stream, n, mutate, reason in [
                ('dry', 662, lambda d: d[5].__setitem__(3, 2002), 'Dry feed'),
                ('native', 665, lambda d: d.__setitem__(5, d[5] * 2), 'CSV mismatch'),
                ('native', 665, lambda d: d.__setitem__(10, 0.), 'valve application'),
                ('stations', 680, lambda d: d['nozzles'][1].__setitem__(0, 4.), 'nozzle traces'),
                ('wet', 200, lambda d: d[2].__setitem__(7, 10), 'gram indications'),
                ('wet', 0, lambda d: d[3].__setitem__(47, 42), 'acknowledgement')]:
            with self.subTest(stream=stream, reason=reason):
                data = self.altered(stream, n)
                mutate(data[stream][n])
                with self.assertRaisesRegex(ValueError, reason):
                    proof.verify(self.index, data)

    def test_ambiguous_aperture_and_wrong_body_mass(self):
        # Inject a second aperture at the same nozzle using real B000 pose.
        stride = proof.BODY.size
        begin = (680 * 60 + self.index['body_ids'].index('B000')) * stride
        for name in ('aperture', 'mass'):
            poses = bytearray(self.data['poses'])
            if name == 'aperture':
                poses[begin + stride:begin + stride + 56] = poses[begin:begin + 56]
            else:
                sample = list(proof.BODY.unpack_from(poses, begin))
                sample[7] += .01
                proof.BODY.pack_into(poses, begin, *sample)
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, 'Two body apertures|Body load'):
                    proof.verify(self.index, dict(self.data, poses=poses))


if __name__ == '__main__':
    unittest.main()
