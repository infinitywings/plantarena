"""Self-checks on one synthetic elevated tank, independent of all native records."""
import math
import unittest
from unittest.mock import patch

from sim.profile_demo import gravity_reference as reference


SYNTHETIC = dict(layout='trunk', outlets=2, demand_lps='4.123457', capacity_m3=13.375, split='equal')
REQUEST = 4.123457 / 2000.


def difference(a, b):
    return max(abs(x-y) for x, y in zip(a, b, strict=True))


def loss(q, length, diameter, minor=0.):
    """Independent calculation in the conventional US units of the published coefficients."""
    cfs, ft = q/.028317, diameter/.3048
    wall = 4.727*(length/.3048)*cfs**1.852/(120**1.852*ft**4.871)
    local = .02517*minor*cfs*cfs/ft**4
    return .3048*(wall+local)


def bisection(residual, upper):
    lower = 0.
    for _ in range(60):
        mid = (lower+upper)*.5
        if residual(mid) > 0:
            upper = mid
        else:
            lower = mid
    return .5*(lower+upper)


class Equations(unittest.TestCase):
    def test_shape_and_unsupported_inputs(self):
        self.assertEqual(reference._spec(SYNTHETIC)[:2], (2, 13.375))
        for changes in (dict(layout='trunk', outlets=1), dict(layout='reserve'), dict(outlets=True),
                        dict(capacity_m3=12), dict(capacity_m3=float('nan')), dict(capacity_m3=16.1),
                        dict(demand_lps='3.749999'), dict(demand_lps='5.000001'),
                        dict(demand_lps='4.0000001'), dict(demand_lps='4e0'), dict(split='unequal'),
                        dict(additional=1)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                reference.solve(dict(SYNTHETIC, **changes), True)
        for bad in (0., -1., .6, 2., True, None, math.inf, math.nan):
            with self.subTest(step=bad), self.assertRaises(ValueError):
                reference.solve(SYNTHETIC, False, bad)
        with self.assertRaises(ValueError):
            reference.solve(SYNTHETIC, 1)

    def test_pump_curve_and_series_resistance(self):
        for q, h in [(0., 11.3), (.004, 9.4), (.009, 3.)]:
            self.assertAlmostEqual(reference._pump_head(q), h, places=12)
        table = [reference._feed(h) for h in (6., 7., 8., 9., 10., 11.3, 12.)]
        self.assertEqual(table[-2:], [0., 0.])
        self.assertEqual(table, sorted(table, reverse=True))
        for h in (6., 7., 8., 9., 10.):
            expected = bisection(lambda q: h+loss(q, 15., .12, 3.)-reference._pump_head(q), .009)
            self.assertAlmostEqual(reference._feed(h), expected, delta=2e-15)

    def test_common_trunk_carries_total_flow_and_saturation(self):
        shared = reference.BRANCH + reference.TRUNK*2**reference.HW
        for h in (6., 7., 8., 8.2, 8.6, 9.):
            expected = bisection(lambda q: 8*(q/REQUEST)**2+loss(q, 12., .12)+loss(2*q, 45., .09)-h,
                                 REQUEST)
            self.assertAlmostEqual(reference._tap(h, REQUEST, shared), expected, delta=2e-15)
        self.assertLess(reference._tap(8., REQUEST, shared),
                        reference._tap(8., REQUEST, reference.BRANCH))
        onset = 8.+loss(REQUEST, 12., .12)+loss(2*REQUEST, 45., .09)
        self.assertEqual(reference._tap(onset+1e-6, REQUEST, shared), REQUEST)
        self.assertLess(reference._tap(onset-1e-6, REQUEST, shared), REQUEST)
        self.assertEqual(reference._tap(0., REQUEST, shared), 0.)


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch('subprocess.Popen', side_effect=AssertionError('No native runtime')):
            cls.runs = [reference.solve(SYNTHETIC, True, dt) for dt in (1., .5, .25)]
            cls.normal = reference.solve(SYNTHETIC, False)

    def test_interval_boundaries_and_pump_clock(self):
        case = self.runs[0]
        self.assertEqual(case['storage_m3'][:361], self.normal['storage_m3'][:361])
        self.assertLess(case['storage_m3'][361], self.normal['storage_m3'][361])
        self.assertEqual(len(case['storage_m3']), 3601)
        self.assertEqual(case['storage_m3'][0], 13.375*.75)
        self.assertEqual(case['metrics']['pumped_seconds'], 2160)
        self.assertEqual(self.normal['metrics']['pumped_seconds'], 3600)
        for role in ('pump_m3_s', 'instant_pump_m3_s'):
            q = case[role]
            self.assertEqual(len(q), 3600)
            self.assertGreater(q[359], 0.)
            self.assertEqual(q[360:1800], [0.]*1440)
            self.assertGreater(q[1800], 0.)
        # While the taps are saturated the tank drains at exactly the total request.
        self.assertAlmostEqual(case['storage_m3'][460], case['storage_m3'][360]-2*REQUEST*100,
                               delta=3e-12)

    def test_all_balances_and_meters(self):
        for result in self.runs+[self.normal]:
            stores, feed = result['storage_m3'], result['pump_m3_s']
            taps = result['delivery_m3_s']
            self.assertEqual(set(taps), {'CUSTOMER', 'CUSTOMER2'})
            self.assertEqual(taps['CUSTOMER'], taps['CUSTOMER2'])
            self.assertIsNot(taps['CUSTOMER'], taps['CUSTOMER2'])
            for name in taps:
                self.assertEqual(len(taps[name]), 3600)
                self.assertEqual(len(result['instant_m3_s'][name]), 3600)
                self.assertGreater(min(taps[name]), 0.)
                self.assertLessEqual(max(taps[name]), REQUEST+1e-17)
            for tick in range(3600):
                net = feed[tick]-sum(t[tick] for t in taps.values())
                self.assertAlmostEqual(stores[tick+1]-stores[tick], net, delta=1e-13)
            m = result['metrics']
            self.assertTrue(m['level_screen_passed'])
            self.assertIsNone(m['first_level_outside_s'])
            self.assertLess(abs(m['global_residual_m3']), 1e-10)
            self.assertLess(abs(m['energy_residual_J']), 1e-5)
            self.assertLess(m['pump_head_residual_m'], 5e-13)
            self.assertLess(m['pda_residual_m3_s'], 1e-15)
            self.assertAlmostEqual(m['hydraulic_kWh']/m['electric_kWh'], .75, places=13)
            expected = 9810*(6.*(stores[-1]-stores[0])+(stores[-1]**2-stores[0]**2)/(2*13.375/4.))
            self.assertAlmostEqual(m['storage_change_J'], expected, delta=1e-8)

    def test_instantaneous_and_integrated_delivery_diverge_while_draining(self):
        case = self.runs[0]
        q0 = case['instant_m3_s']['CUSTOMER']
        qm = case['delivery_m3_s']['CUSTOMER']
        self.assertLess(q0[1700], REQUEST)
        self.assertGreater(q0[1700], qm[1700])
        self.assertGreater(qm[1700], q0[1701])
        self.assertLess(q0[1800], qm[1800])

    def test_refinement_is_measured_without_assuming_smooth_saturation(self):
        for coarse, fine in zip(self.runs, self.runs[1:]):
            self.assertLess(difference(coarse['storage_m3'], fine['storage_m3']), 1e-7)
            self.assertLess(difference(coarse['delivery_m3_s']['CUSTOMER'],
                                       fine['delivery_m3_s']['CUSTOMER']), 1e-8)
            self.assertLess(difference(coarse['pump_m3_s'], fine['pump_m3_s']), 1e-10)


if __name__ == '__main__':
    unittest.main()
