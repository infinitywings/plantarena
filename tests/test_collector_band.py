"""Bounded force controls. No Isaac process or scene change."""
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from sim.materialflow import collector_band as band
from sim.materialflow import collector_force as point

ROOT = Path(__file__).resolve().parents[1]
ACTUAL = ROOT/'outputs/plantarena_plc_20261221/dwell01/band/forces.jsonl'


class Band(unittest.TestCase):
    def test_restore_only_at_repeated_seated_target(self):
        for goal in (0., point.f32(.27)):
            for error in (-.000009, 0., .000009):
                for v in (-.00013, 0., .00013):
                    y = point.BASE_Y + goal + error
                    out, applied, seated = band.bounded_request(y, v, .14, goal, goal)
                    self.assertTrue(seated)
                    self.assertLessEqual(applied*v, 0.)
                    after = .14*v/(.14+point.DT*100)
                    self.assertAlmostEqual(.14*(after-v)/point.DT, out, places=12)
                    self.assertEqual(applied, point.f32(out))

    def test_transit_and_dispatch(self):
        for goal, last, distance in [(0., .01, 0.), (.14, .14, 0.), (0., 0., .000011),
                                     (point.f32(.27), .23, 0.)]:
            args = (point.BASE_Y+goal+distance, .0001, .14, goal)
            self.assertEqual(band.bounded_request(*args, last), (*point.spring(*args), False))

    def test_reject_nonfinite_or_invalid_values(self):
        for args in [(0.,0.,0.,0.,0.),(0.,float('nan'),.14,0.,0.),(0.,0.,.14,.3,0.),
                     (0.,0.,.14,0.,-.1),(0.,False,.14,0.,0.)]:
            with self.assertRaises(ValueError):
                band.bounded_request(*args)

    def test_dispatch_preserves_measurements_and_single_force(self):
        obj = band.BandDrive.__new__(band.BandDrive)
        obj.body = Mock()
        obj.body.get_world_poses.return_value = [[3.15,point.BASE_Y+.000004,.92],[1.,0.,0.,0.]]
        obj.body.get_velocities.return_value = [[0.,-.00013,0.]]
        obj.body.get_coms.return_value = [[0.,0.,-.003]]
        obj.body.get_masses.return_value.numpy.return_value.reshape.return_value = [.14]
        obj.position = obj.k = obj.d = obj.velocity = Mock()
        obj.position.Get.return_value = 0.
        obj.cap = Mock()
        obj.cap.Get.return_value = point.CAP
        obj.previous = 0.
        obj.log = io.StringIO()
        obj.failed = False
        obj.frame = 0
        with patch.object(point,'vector',side_effect=lambda args:args):
            obj.before(1,0.)
            with self.assertRaises(ValueError):
                obj.before(1,0.)
            with self.assertRaises(ValueError):
                obj.before(2,0.)
        row = json.loads(obj.log.getvalue())
        self.assertTrue(row['inside'] and row['force_N']>0)
        self.assertEqual(row['v'][1],-.00013)
        obj.body.apply_forces_and_torques_at_pos.assert_called_once_with(
            forces=[[0.,row['force_N'],0.]], positions=[row['world']], indices=[0], local_frame=False)
        obj.body.set_velocities.assert_not_called()
        obj.body.set_world_poses.assert_not_called()

    @unittest.skipUnless(ACTUAL.exists(), 'Isolated native band control unavailable')
    def test_all_frozen_commands(self):
        import hashlib
        proof = json.loads((ACTUAL.parent/'result.json').read_bytes())
        self.assertEqual(hashlib.sha256(ACTUAL.read_bytes()).hexdigest(), proof['files']['forces.jsonl'])
        previous, count = 0., 0
        with ACTUAL.open(encoding='utf-8') as f:
            for i, line in enumerate(f,1):
                row = json.loads(line)
                self.assertEqual(row['frame'],i)
                self.assertEqual(band.bounded_request(row['p'][1], row['v'][1], row['mass_kg'],
                                                      row['target'],previous),
                                 (row['free_N'],row['force_N'],row['inside']))
                count += row['inside']
                previous = row['target']
        self.assertEqual((i,count),(17952,17421))


if __name__=='__main__':
    unittest.main()
