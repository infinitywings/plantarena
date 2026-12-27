"""Offline checks of the carriage variant reader and its retained negative results."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
POOL = ROOT/'outputs/plantarena_diag_20261221'
SPEC = importlib.util.spec_from_file_location('independent_variants', ROOT/'setup/audit_carriage_variants.py')
reader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reader)


def row(i):
    return dict(frame=i, time_s=i/120, steps=i, target_m=reader.baseline.reference(i),
                contents=[0., 0., 0.], mass_kg=.12, transfer=None)


class Commands(unittest.TestCase):
    def test_analytic_velocity(self):
        for n in (0, 216, 217, 2400, 2712, 2880):
            self.assertEqual(reader.derivative(n), 0.)
        self.assertAlmostEqual(reader.derivative(108), .28125)
        self.assertAlmostEqual(reader.derivative(2556), -.27*1.875/2.6)
        self.assertGreater(reader.derivative(1), 0.)
        self.assertLess(reader.derivative(2401), 0.)

    def test_authoring_precision_and_target_mode(self):
        original = [row(i) for i in range(109)]
        rows = [dict(r, rate_target_m_s=reader.derivative(i),
                     drive_readback=[reader.f32(r['target_m']), reader.f32(reader.derivative(i))])
                for i, r in enumerate(original)]
        projected, checks = reader.commands(rows, original, True)
        self.assertEqual(projected, original)
        self.assertEqual(checks['nonzero_rate_targets'], 108)
        with self.assertRaisesRegex(ValueError, 'command mismatch'):
            reader.commands(rows, original, False)
        for change in ([.135, .28125], [reader.f32(.135), 0.], [reader.f32(.135), float('nan')]):
            bad = rows[:-1]+[dict(rows[-1], drive_readback=change)]
            with self.assertRaisesRegex(ValueError, 'drive readback'):
                reader.commands(bad, original, True)

    def test_shared_trajectory_binding(self):
        original = [row(0)]
        control = dict(row(0), rate_target_m_s=0., drive_readback=[0., 0.])
        for key in reader.INPUT_FIELDS:
            altered = dict(control, **{key: 123})
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'shared trace'):
                reader.commands([altered], original, False)
        for rows in ([], [control, control]):
            with self.assertRaises(ValueError):
                reader.commands(rows, original, False)


class Integration(unittest.TestCase):
    def test_right_and_trapezoid_are_distinct(self):
        rows = [dict(p=[0., y, 0.], v=[0., v, 0.]) for y, v in [(0., 0.), (.001, .12), (.003, .24)]]
        a = reader.segment(rows, 0, 2)
        self.assertAlmostEqual(a['right_integral_m'], .003)
        self.assertAlmostEqual(a['trapezoid_integral_m'], .002)
        self.assertAlmostEqual(a['trapezoid_error_m'], .001)
        self.assertAlmostEqual(a['integral_error_m'], 0.)
        self.assertAlmostEqual(a['max_speed_gap_m_s'], 0.)

    def test_no_cancellation_or_posthoc_scaling(self):
        rows = []
        for i in range(2881):
            ticks = min(i, 240)-min(max(i-2400, 0), 240)
            speed = .06 if 0 < i <= 240 else -.06 if 2400 < i <= 2640 else 0.
            rows.append(dict(p=[0., ticks*.001, 0.], v=[0., speed, 0.]))
        review = reader.consistency(rows)
        self.assertAlmostEqual(reader.segment(rows, 0, 2880)['integral_error_m'], 0.)
        self.assertEqual(set(review['rejected_metrics']), set(reader.LIMITS))
        self.assertFalse(review['velocity_passed'])
        self.assertAlmostEqual(review['observed']['max_integral_error_m'], .12)
        for segment in review['legs'].values():
            self.assertAlmostEqual(segment['pose_speed_per_reported_speed_fit'], 2.)

    def test_peak_gap_in_dwell(self):
        rows = [dict(p=[0., 0., 0.], v=[0., 0., 0.]) for _ in range(2881)]
        self.assertTrue(reader.consistency(rows)['velocity_passed'])
        rows[1800]['v'][1] = .0051
        result = reader.consistency(rows)
        self.assertEqual(result['rejected_metrics'], ['max_speed_gap_m_s'])
        self.assertEqual(result['maximum_gap_frame'], 1800)


@unittest.skipUnless((POOL/'variants01/PGS_feedforward/result.json').is_file()
                     and (POOL/'priming01/prime/native_line/line_res.csv').is_file(),
                     'requires four native carriage variants and wet evidence')
class NativeEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from replay_carriage_archive import historical_inputs
        cls.enterClassContext(historical_inputs(reader.baseline))

    def test_solver_or_scene_change(self):
        original = (POOL/'carriage01/scene.usda').read_text(encoding='utf8')
        variant = (POOL/'variants01/TGS_position/scene.usda').read_text(encoding='utf8')
        fixed = reader.baseline.station(reader.read(ROOT/reader.baseline.CONFIG))
        for text, solver in ((variant, 'PGS'), (original, 'TGS'),
                             (variant.replace('physics:maxForce = 15', 'physics:maxForce = 10'), 'TGS')):
            with self.assertRaisesRegex(ValueError, 'scene edits'):
                reader.hardware(text, original, solver, fixed)

    def test_four_retained_failures(self):
        review = reader.audit(POOL/'variants01')
        self.assertTrue(review['verified'])
        self.assertTrue(review['motion_and_loading_passed'])
        self.assertFalse(review['velocity_passed'])
        self.assertEqual(review['rejected_variants'], list(reader.INTAKE))
        self.assertAlmostEqual(review['TGS_position_minus_original']['max_trapezoid_error_m'], .13995768, places=7)
        for name, result in review['variants'].items():
            with self.subTest(variant=name):
                self.assertEqual(result['command_checks']['readback_pairs'], 2881)
                self.assertEqual(result['command_checks']['nonzero_rate_targets'],
                                 526 if 'feedforward' in name else 0)
                self.assertEqual(result['motion_and_loading']['transfer_count'], 150)
                self.assertEqual(set(result['rejected_metrics']), set(reader.LIMITS))
                if name.startswith('PGS'):
                    for leg in result['legs'].values():
                        self.assertAlmostEqual(leg['pose_speed_per_reported_speed_fit'], 2., places=5)


if __name__ == '__main__':
    unittest.main(verbosity=2)
