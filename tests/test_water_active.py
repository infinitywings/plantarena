"""Analytical branch controls and recorded pump-on comparison, stdlib only."""
import math
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'setup'))
import reference_water_active as active
from reference_water_active import old


OPEN = (True, True, True, True)


def model(demand, upstream):
    reserve = old.Pipe.convert(80, 80, 120, 0)
    filter_ = old.Pipe.convert(15, 120, 120, 3)
    return_pipe = old.Pipe.convert(4, 150, 120, 0)
    net = old.Network(demand, return_pipe, reserve + filter_ if upstream else reserve,
                      old.Pipe.convert(12, 120, 120, 0))
    return active.Layout(net, filter_, reserve, return_pipe, upstream)


class Analytical(unittest.TestCase):
    def test_pump_curve(self):
        for flow, pressure in active.PUMP_CURVE:
            self.assertAlmostEqual(11.3 - active.K * flow**active.C, pressure, places=12)
        self.assertGreater(active.C, 1.)
        self.assertGreater(active.K, 0.)

    def test_constructed_charging_and_discharge_at_full_service(self):
        # Prescribe the central pump point and infer two tank heads from
        # equal-magnitude flow through the two 4 m hydraulic paths.
        for upstream in (True, False):
            for demand, net in ((3., 1.), (5., -1.)):
                with self.subTest(upstream=upstream, net=net):
                    g = model(demand, upstream)
                    tee = 9.4 - g.filter(4.)
                    tank = tee - net * g.inlet(1.)
                    state = g.active(tank, OPEN)
                    self.assertAlmostEqual(state.pump, 4., places=10)
                    self.assertEqual(state.supply, 0.)
                    self.assertAlmostEqual(state.net, net, places=10)
                    self.assertEqual(state.flow, demand)
                    self.assertAlmostEqual(state.pressure, tee - g.net.outlet(demand), places=10)
                    self.assertEqual(active.power_guard(g, state, tank, OPEN), 0.)

    def test_partial_service_with_reserve_on_each_side(self):
        # Pick a physical pump flow. Compute reserve inflow and construct a
        # tank head and demand that must give exactly 2 L/s into storage.
        for upstream in (True, False):
            g = model(4., upstream)
            p = 5.8
            y = 11.3 - active.K * p**active.C
            injection = y if upstream else y - g.filter(p)
            reserve = ((7.6 - injection)/g.reserve.a)**(1/old.N)
            tee = y - g.filter(p + reserve if upstream else p)
            q = p + reserve - 2.
            tank = tee - g.inlet(2.)
            pressure = tee - g.net.outlet(q)
            demand = q / math.sqrt(pressure/8.)
            self.assertTrue(2 < demand < 6)
            rebuilt = model(demand, upstream).active(tank, OPEN)
            self.assertAlmostEqual(rebuilt.flow, q, places=10)
            self.assertAlmostEqual(rebuilt.pressure, pressure, places=10)
            self.assertAlmostEqual(rebuilt.pump, p, places=10)
            self.assertAlmostEqual(rebuilt.supply, reserve, places=10)
            self.assertAlmostEqual(rebuilt.net, 2., places=10)

    def test_gate_shut_with_independent_cv(self):
        g = model(2., False)
        for cv in (True, False):
            switches = (False, False, False, cv)
            state = g.active(9.8, switches)
            self.assertAlmostEqual(state.pump, 2., places=11)
            self.assertEqual(state.net, 0.)
            self.assertEqual(active.power_guard(g, state, 9.8, switches), 0.)
        self.assertGreater(g.active(9.8, OPEN).net, 0.)

    def test_cv_closure_comparison(self):
        g = model(5.9999999999, True)
        switches = (True, False, True, False)
        held = g.active(7.50990, switches)
        delta = active.power_guard(g, held, 7.50990, switches)
        self.assertTrue(0 < delta < active.HEAD_BAND)
        ideal = g.active(7.50990, OPEN)
        self.assertEqual(held.net, 0.)
        self.assertGreater(ideal.net, .001)
        self.assertLess(abs(ideal.flow-held.flow), active.SCREEN)
        self.assertGreater(active.power_guard(g, held, 7.4, switches), active.HEAD_BAND)

    def test_relay_looks_one_volume_increment_ahead(self):
        self.assertTrue(active.control(True, 9.7995, .0004))
        self.assertFalse(active.control(True, 9.7995, .0006))
        self.assertFalse(active.control(False, 9.5005, -.0004))
        self.assertTrue(active.control(False, 9.5005, -.0006))
        self.assertTrue(active.control(True, 9.65, 0.))
        self.assertFalse(active.control(False, 9.65, 0.))
        self.assertEqual([active.pumping('case', t) for t in (359, 360, 1799, 1800)], [True, False, False, True])

    def test_invalid_inputs(self):
        g = model(3.97, False)
        for head in (6., 10., float('nan')):
            with self.assertRaises(ValueError):
                g.active(head, OPEN)
        with self.assertRaises(ValueError):
            g.active(7., (True, False))
        with self.assertRaises(ValueError):
            next(active.output_records(bytes(128), False))
        with self.assertRaises(ValueError):
            active.bins(4., [4.] * 3599)

    def test_independent_no_event(self):
        g = model(2.0000000001, False)
        paths = {k: active.predicted(g, k)[0] for k in active.ROLES}
        first_closed = {k: next(i for i, row in enumerate(path) if not row[3]) for k, path in paths.items()}
        self.assertEqual(first_closed, {'case': 3598, 'reference': 1049})
        metrics = active.metrics(g.net.demand, {k: [r[0] for r in paths[k]] for k in active.ROLES})
        self.assertEqual(metrics['incremental_L'], 0.)
        self.assertIsNone(metrics['onset_s'])
        self.assertIsNone(metrics['recovery_s'])
        self.assertEqual(metrics['event_clear_s'], 1800)


@unittest.skipUnless((active.LIMIT / 'report.json').exists(), 'Missing local archived measurements')
class Archive(unittest.TestCase):
    def test_binary_and_curve_mutations(self):
        raw = (old.ORIGINAL / 'litres_downstream/pair/case/hydraulic.bin').read_bytes()
        with self.assertRaisesRegex(ValueError, 'topology'):
            next(active.output_records(raw, True))
        shifted = bytearray(raw)
        struct.pack_into('<f', shifted, 1556 + 4*62, 4.)
        with self.assertRaisesRegex(ValueError, 'link state'):
            next(active.output_records(shifted, False))
        source = (old.ORIGINAL / 'litres_downstream/pair/case/hydraulic.inp').read_text()
        with self.assertRaisesRegex(ValueError, 'Pump curve'):
            active.layout(source.replace('9.400000', '9.410000'), 'litres_downstream')

    def test_closed_run_reconstruction(self):
        data = active.audit()
        self.assertEqual(len(data['runs']), 48)
        self.assertFalse(data['admitted'])
        self.assertIsNone(data['formal_rank'])
        self.assertEqual(data['new_physical_pairs'], 0)
        for engine, counts in zip(active.ENGINES, ((2722, 0), (0, 0), (61, 61), (0, 0)), strict=True):
            for setting, n in zip(old.SETTINGS, counts, strict=True):
                report = data['summaries'][engine][setting]
                self.assertEqual(report['pump_on'], 34560)
                self.assertEqual(report['customer_screen_s'], n)
                self.assertEqual(report['free_gate_difference_s'], 0)
                self.assertEqual(report['cv_outside_head_band'], 0)
                self.assertLess(report['peak']['level_step_m'], 1e-9)
                if engine in ('original_23', 'limit01'):
                    self.assertEqual(report['inlet_cv_switches'], 408)
                    self.assertEqual(report['closed_cv_forward_s'], 385)
                if engine in ('limit01', 'min_two_22'):
                    self.assertLess(report['max_incremental_difference_L'], .004)
        self.assertEqual(data['ideal']['litres_downstream']['onset_s'], 1040)
        self.assertEqual(data['ideal']['litres_upstream']['recovery_s'], 2770)
        self.assertAlmostEqual(data['ideal']['upper_downstream']['reference_L'], 78.1994574, places=5)
        self.assertIsNone(data['ideal']['upper_upstream']['recovery_s'])


if __name__ == '__main__':
    unittest.main()
