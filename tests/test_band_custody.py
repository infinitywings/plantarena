"""Local read-only checks of band-specific evidence binding and rejection paths.

Preflight never grants a custody pass. The optional predecessor controls use
sealed plant02 data solely as examples of the reader's expected input schema.
"""
from copy import deepcopy
import io
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
from setup import review_band_custody as band

POOL = ROOT / 'outputs/plantarena_plc_20261221'
PRE = POOL / 'plant03/short/preflight'
RUN = POOL / 'plant03/short/run01/attempt_1'
PRIOR = POOL / 'plant02/short/run01/attempt_1'
HISTORICAL = POOL / 'plant02/closed01'


class Guards(unittest.TestCase):
    def test_frozen_readers_and_historical_negative(self):
        band._readers()
        previous = band.custody.reference()
        self.assertFalse(previous['B000']['inside_candidate_limits'])
        self.assertEqual(previous['customer_released'], [])
        self.assertNotIn(band.BAND, (band.handoff.MANIFEST, band.handoff.POINT))
        self.assertNotIn(band.BAND, (band.custody.PLANT, band.custody.FORCE))

    def test_wrong_request_or_incomplete_stream(self):
        for uid, n in [('B001', 100), ('C000', 100), ('A000', True), ('A000', 1.5),
                       ('A000', 0), ('B000', 108001)]:
            with self.subTest(uid=uid, n=n):
                with self.assertRaises(ValueError):
                    band.review(PRE, n, uid, archive=Path('absent'))
                with self.assertRaises(ValueError):
                    band.assess(PRE, uid, n)
        for raw in (b'', b'{}', b'{"a":1,"a":2}\n', b'{"v":NaN}\n'):
            with self.assertRaises(ValueError):
                band._line(io.BytesIO(raw))

    def test_measurement_thresholds(self):
        policy = dict(maximum_relative_displacement_m=.0005, maximum_body_displacement_m=.001,
                      minimum_deck_weight_fraction=.35, minimum_gross_kg=.5,
                      proof_force_N=2., proof_force_tolerance_N=.1, maximum_body_speed_m_s=.01)
        observed = dict(body=[0., 0., 0.], lid_z_m=0., gap_m=.0005, support_N=5., contact_pull_N=2.)
        image = dict(fine_velocity_m_s=0., body_speed_m_s=0.)
        self.assertFalse(band._observation(observed, observed, image, policy)['exceeded'])
        self.assertTrue(band._observation(observed, observed, image, policy)['force_hold'])
        for change in ({'gap_m': .000501}, {'lid_z_m': .000501}):
            self.assertTrue(band._observation({**observed, **change}, observed, image, policy)['exceeded'])
        for change in ({'support_N': 0}, {'body': [.002, 0., 0.]}):
            with self.assertRaisesRegex(ValueError, 'Unsupported'):
                band._observation({**observed, **change}, observed, image, policy)
        for change in ({'body_speed_m_s': .011}, {'fine_velocity_m_s': -.002}):
            self.assertFalse(band._observation(observed, observed, {**image, **change}, policy)['force_hold'])
        self.assertFalse(band._observation(dict(observed, contact_pull_N=1.4), observed, image, policy)['force_hold'])

    def test_malformed_fill_receipts(self):
        dose = dict(kg=1., grant_frame=120, station_exit_frame=360)
        base = dict(scope='closed interval', intervals=500, scope_includes_stopped_restart=True,
                    reader_sha256=band.PHYSICAL, manifest_sha256=band.BAND,
                    whole_testbed_qualified=False, production_ranking=False, physical_pairs_added=0,
                    receipts=dict(first={'A': 'A000', 'B': 'B000'}, physical_steps=6000,
                                  released_to_customer=False, measured_after_station_exit={'B000': dose}))
        self.assertEqual(band._article(base, 'B000', 600, 500), dose)
        for change in [dict(manifest_sha256=band.custody.FORCE), dict(reader_sha256='a'*64),
                       dict(scope='fixed prefix only'), dict(scope_includes_stopped_restart=False),
                       dict(production_ranking=True), dict(whole_testbed_qualified=True), dict(intervals=400)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                band._article({**base, **change}, 'B000', 600, 500)
        for change in [dict(kg=-1.), dict(kg=float('nan')), dict(grant_frame=360),
                       dict(station_exit_frame=350), dict(station_exit_frame=600)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                other = deepcopy(base)
                other['receipts']['measured_after_station_exit']['B000'].update(change)
                band._article(other, 'B000', 600, 500)

    def test_joint_and_witness_guard(self):
        vector = [0.]*6
        sample = dict(before=vector, after=vector, reference=vector, post=vector, q=vector, token=1)
        cmd = dict(target=vector, reference=vector, token=1)
        gate = dict(error_rad=dict(interface=0., render=0., target=0., physics=0.))
        body = dict(robot=dict(joint_targets=vector, joints=vector, ros2_reference_targets=vector))
        output = dict(output=vector)
        self.assertEqual(band.handoff.joint(sample, cmd, gate, body, output, vector), 0.)
        with self.assertRaises(ValueError):
            band.handoff.joint(sample, dict(cmd, token=2), gate, body, output, vector)
        with self.assertRaises(ValueError):
            band.handoff.joint(sample, cmd, gate, body, dict(output=[.1]*6), vector)
        with self.assertRaisesRegex(ValueError, 'Incomplete handoff'):
            band.handoff.Pick('A000', .1120608, 1.).result()


@unittest.skipUnless((PRE/'manifest.json').exists(), 'Acquisition snapshot unavailable')
class Snapshot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = band.snapshot(PRE)

    def test_exact_preflight(self):
        record = band.read(PRE/'preflight_only.json')
        self.assertEqual(record, dict(manifest_sha256=band.BAND, simulation_started=False))
        self.assertEqual(len(self.m['source_sha256']), 128)
        self.assertEqual(self.m['s1_collector']['rail']['half_width_m'], 1e-5)
        self.assertEqual(self.m['s1_quality_release'], band.qa.POLICY)
        with self.assertRaisesRegex(ValueError, 'Missing live wet join'):
            band.bind(PRE)

    def test_changed_or_extra_snapshot_files(self):
        original = self.m['source_sha256']
        for variant in (dict(original, unapproved='0'*64),
                        {**original, 'sim/materialflow/collector_band.py': '1'*64},
                        {k: v for k, v in original.items() if k != 'sim/materialflow/collector_band.py'}):
            with self.assertRaisesRegex(ValueError, 'inventory'):
                band._sources(PRE/'source', variant)

    def test_original_allowlists_preserved(self):
        with self.assertRaisesRegex(ValueError, 'Wrong V3 acquisition'):
            band.custody.bind(PRE, pin=band.BAND)
        with self.assertRaisesRegex(ValueError, 'Wrong run'):
            band.handoff.review(PRE, 120, 'A000', pin=band.BAND)
        with self.assertRaisesRegex(ValueError, 'Wrong variant'):
            band.proof.assess(PRE, 'A000', 120, pin=band.BAND)

    @unittest.skipUnless((PRIOR/'manifest.json').exists(), 'Historical point controls unavailable')
    def test_point_cannot_be_promoted(self):
        self.assertEqual(band.digest(PRIOR/'manifest.json'), band.custody.FORCE)
        with self.assertRaisesRegex(ValueError, 'registered plant03'):
            band.bind(PRIOR)
        with self.assertRaisesRegex(ValueError, 'registered plant03'):
            band.audit(PRIOR)
        with self.assertRaisesRegex(ValueError, 'registered plant03'):
            band.assess(PRIOR, 'A000', 27666)
        with self.assertRaisesRegex(ValueError, 'registered plant03'):
            band.review(PRIOR, 25806, 'A000', archive=HISTORICAL/'physical.json')

    @unittest.skipUnless((PRIOR/'native_line/join.json').exists(), 'Historical wet join unavailable')
    def test_join_identity_and_timing_controls(self):
        join = PRIOR/'native_line/join.json'
        self.assertEqual(band.digest(join), '057fd015e5eef80312a2c55b56bac996ad5ad247abb98ca3ef557c1ed29860d5')
        example = band.read(join)
        # Instrument schema only. An archived join cannot grant a live bind.
        band._join(self.m, example)
        for change in [dict(join_tick=29319), dict(join_native_time_s=2931.7), dict(released=[1, 0]),
                       dict(join_rule='wrong'), dict(lane_heads={'A': [2, 'B'], 'B': [1, 'A']})]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                band._join(self.m, {**example, **change})
        wrong = deepcopy(example)
        wrong['lines'][1]['receiver_kg'] = 0.
        with self.assertRaises(ValueError):
            band._join(self.m, wrong)

    @unittest.skipUnless((RUN/'native_line/join.json').exists(), 'Live wet join not yet published')
    def test_actual_acquisition_join(self):
        self.assertEqual(band.bind(RUN), self.m)


if __name__ == '__main__':
    unittest.main()
