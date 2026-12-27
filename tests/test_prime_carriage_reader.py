"""Offline controls for the S1 startup catch reader. No Isaac or wet runtime imports."""
from copy import deepcopy
import importlib.util
import math
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
POOL = ROOT/'outputs/plantarena_diag_20261221'
TRIAL = POOL/'carriage01'
SPEC = importlib.util.spec_from_file_location('carriage_audit', ROOT/'setup/audit_prime_carriage.py')
reader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reader)


class Mechanics(unittest.TestCase):
    def test_quintic_boundaries(self):
        for n, x in ((0, 0), (108, .135), (216, .27), (2400, .27), (2556, .135), (2712, 0), (2880, 0)):
            self.assertAlmostEqual(reader.reference(n), x)

    def test_liquid_edge_and_dry_triangle(self):
        self.assertAlmostEqual(reader.freeboard(0., 1.), .048)
        self.assertAlmostEqual(reader.freeboard(.35, 0.), .048-.35/(990*.088*.108))
        self.assertGreater(reader.freeboard(.35, .3), 0.)
        self.assertLess(reader.freeboard(.35, 3.), 0.)
        mass = .001*990*.088*.108
        self.assertAlmostEqual(reader.freeboard(mass, .01*9.81/.054), .048-2*math.sqrt(.001*.01))

    def test_identity_and_prismatic_restriction(self):
        self.assertEqual(reader.rotation([1, 0, 0, 0]), reader.rotation([-1, 0, 0, 0]))
        for q in ([0, 0, 0, 0], [1, 0., 0., .01], [0., 0., 1., 0.], [float('nan'), 0, 0, 0]):
            with self.assertRaises(ValueError):
                reader.rotation(q)

    def test_swept_not_endpoint_only(self):
        q = [1., 0., 0., 0.]
        obstruction = {'obstacle': [[3.15, -.885, .92], [.002, .002, .002]]}
        bounds = reader.check_geometry(reader.BASE, q, obstruction, False, {}, {})
        reader.check_geometry(reader.COLLECT, q, obstruction, False, {}, {})
        with self.assertRaisesRegex(ValueError, 'overlap'):
            reader.check_geometry(reader.COLLECT, q, obstruction, False, bounds, {})

    def test_slide_filter_does_not_excuse_body_overlap(self):
        q = [1., 0., 0., 0.]
        fixed = {'Guide': deepcopy(reader.MOUNT['Guide'])}
        reader.check_geometry(reader.BASE, q, fixed, False, {}, {})
        fixed['Guide'][0][0] -= .040
        with self.assertRaisesRegex(ValueError, 'cup/Guide'):
            reader.check_geometry(reader.BASE, q, fixed, False, {}, {})
        fixed['Guide'][0][0] += .042
        with self.assertRaisesRegex(ValueError, 'slide interface'):
            reader.check_geometry(reader.BASE, q, fixed, False, {}, {})

    def test_raised_but_misaligned_nozzle(self):
        fixed = {'Nozzle_B': [[3.2, -.75, .98], [.008, .008, .04]]}
        with self.assertRaisesRegex(ValueError, 'aperture'):
            reader.check_geometry(reader.COLLECT, [1, 0, 0, 0], fixed, True, {}, {})

    def test_velocity_integral_is_independent_of_position_pass(self):
        rows = [{'p': [0., i/120, 0.], 'v': [0., 1., 0.]} for i in range(121)]
        self.assertTrue(reader.velocity_comparison(rows, 0, 120)['consistent_within_2mm'])
        for r in rows:
            r['v'][1] = .95
        comparison = reader.velocity_comparison(rows, 0, 120)
        self.assertFalse(comparison['consistent_within_2mm'])
        self.assertAlmostEqual(comparison['absolute_error_m'], .05)


class Loading(unittest.TestCase):
    def test_signed_tail_exactness(self):
        small = [-1e-15, 2e-21, -1e-9]
        packet = (29517, small)
        prev = [.256, 2e-7, 35000.]
        final = [x+y for x, y in zip(prev, small)]
        row = dict(contents=final, mass_kg=.376, transfer=dict(tick=29517, delta=small, mirror_shift_m=0.))
        self.assertEqual(reader.booked(row, packet, prev)[0], final)
        row['transfer']['delta'] = [abs(x) for x in small]
        with self.assertRaisesRegex(ValueError, 'changed transfer'):
            reader.booked(row, packet, prev)

    def test_wrong_tick_missing_transfer_overshoot_and_mirror(self):
        packet = (29368, [.1, 0., 2.])
        row = dict(contents=packet[1], mass_kg=.22, transfer=dict(tick=29368, delta=packet[1], mirror_shift_m=0.))
        prev = [0., 0., 0.]
        for change in (dict(mass_kg=.225), dict(mass_kg=float('inf')), dict(transfer=None),
                       dict(transfer=dict(row['transfer'], tick=29369)), dict(contents=[.12, 0., 2.]),
                       dict(transfer=dict(row['transfer'], mirror_shift_m=.000002))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                reader.booked(dict(row, **change), packet, prev)
        with self.assertRaises(ValueError):
            reader.booked(row, None, prev)
        with self.assertRaises(ValueError):
            reader.booked(dict(row, contents=[.36, 0., 2.], mass_kg=.48), packet, [.26, 0., 0.])

    def test_duplicate_fields(self):
        with self.assertRaises(ValueError):
            reader.decode('{"mass_kg": 0, "mass_kg": 1}')


@unittest.skipUnless((TRIAL/'result.json').exists() and (POOL/'priming01/prime/native_line/line_res.csv').exists(),
                     'requires local Isaac scene, station and wet acquisition')
class RecordedCarriage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sys
        sys.path.insert(0, str(ROOT/'setup'))
        try:
            from replay_carriage_archive import historical_inputs
        finally:
            sys.path.pop(0)
        cls.enterClassContext(historical_inputs(reader))
        cfg = reader.read(ROOT/reader.CONFIG)
        cls.packets, cls.wet = reader.source(cfg)
        cls.fixed = reader.station(cfg)
        cls.rows = list(reader.lines(TRIAL/'frames.jsonl'))
        cls.scene = (TRIAL/'scene.usda').read_text(encoding='utf8')

    def test_real_physics_and_discrepancy(self):
        report = reader.audit(TRIAL)
        metrics = report['trajectory']
        self.assertTrue(report['motion_and_loading_passed'])
        self.assertFalse(report['velocity_integral_consistent'])
        self.assertFalse(report['whole_testbed_qualified'])
        self.assertFalse(report['closed_loop'])
        self.assertEqual(metrics['transfer_count'], 150)
        self.assertAlmostEqual(metrics['travel']['outbound']['absolute_error_m'], .036308, places=6)
        self.assertAlmostEqual(metrics['travel']['loaded_return']['absolute_error_m'], .018109, places=6)
        self.assertAlmostEqual(metrics['final_measured_mass_kg'], .375742, places=6)
        self.assertAlmostEqual(metrics['gaps_m']['cup/Nozzle_B'], .015, places=6)
        self.assertAlmostEqual(metrics['gaps_m']['cup/JawMinus_B'], .055, places=6)
        self.assertGreater(metrics['freeboard']['quasi_static_margin_m'], .019)
        self.assertEqual(self.wet['signed_negative_mass_rows'], 6)
        self.assertEqual(self.wet['transfer_frames'], [612, 2400])

    def test_missing_rigid_body_wrong_geometry_or_unlimited_drive(self):
        for token, replacement in [('PhysicsRigidBodyAPI', 'PhysicsKinematicAPI'),
                                   ('physics:maxForce = 15', 'physics:maxForce = 25'),
                                   ('physics:axis = "Y"', 'physics:axis = "X"'),
                                   ('0.008, 0.008, 0.04', '0.008, 0.008, 0.08'),
                                   ('physics:filteredPairs = </World/Guide>', 'physics:filteredPairs = </World/Beam>')]:
            with self.subTest(token=token), self.assertRaises(ValueError):
                reader.scene(self.scene.replace(token, replacement), self.fixed)

    def test_frame_mutations(self):
        for frame, change in [(0, dict(steps=False)), (1, dict(time_s=0.)), (2, dict(frame=1)),
                              (3, dict(target_m=.2)), (4, dict(omega=[.1, 0., 0.])),
                              (5, dict(p=reader.COLLECT)), (240, dict(v=[0., .02, 0.])),
                              (611, dict(transfer=self.rows[612]['transfer'])), (612, dict(transfer=None)),
                              (613, dict(mass_kg=.12))]:
            rows = self.rows.copy()
            rows[frame] = dict(rows[frame], **change)
            with self.subTest(frame=frame), self.assertRaises(ValueError):
                reader.trajectory(rows, self.packets, self.fixed)

    def test_lost_tail_or_missing_frame(self):
        with self.assertRaisesRegex(ValueError, 'horizon'):
            reader.trajectory(self.rows[:-1], self.packets, self.fixed)
        with self.assertRaisesRegex(ValueError, 'horizon'):
            reader.trajectory(self.rows, dict(list(self.packets.items())[:-1]), self.fixed)

    def test_wet_switch_and_grant_rejections(self):
        ledger = list(reader.lines(POOL/'priming01/prime/ledger.jsonl'))
        wet = list(reader.native_ticks(POOL/'priming01/prime/native_line/line_res.csv'))
        for tick, change in [(20, dict(high=False)), (49, dict(present=False)),
                             (50, dict(states=[1, 1])), (140, dict(requests=[0, 1])),
                             (190, dict(recipients=[None, None]))]:
            rows = ledger.copy()
            rows[tick] = dict(rows[tick], **change)
            with self.subTest(tick=tick), self.assertRaises(ValueError):
                reader.reconcile(rows, wet)


if __name__ == '__main__':
    unittest.main(verbosity=2)
