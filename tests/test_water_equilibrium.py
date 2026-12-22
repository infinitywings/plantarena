"""Analytical controls, contract checks and pinned native replay for the reserve graph."""
from dataclasses import replace
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'setup'))
import reference_water_equilibrium as ref


def network(upstream=False):
    reserve = ref.Pipe.convert(80, 80, 120, 0)
    if upstream:
        reserve += ref.Pipe.convert(15, 120, 120, 3)
    return ref.Network(3.97, ref.Pipe.convert(4, 150, 120, 0), reserve,
                       ref.Pipe.convert(12, 120, 120, 0))


class Reference(unittest.TestCase):
    def test_source_units(self):
        pipe = ref.Pipe.convert(15, 120, 120, 3)
        q, d = 4/28.317, .120/.3048
        feet = 4.727 * (15/.3048) * (q/120)**1.852 / d**4.871 + .02517 * 3 * q**2 / d**4
        self.assertAlmostEqual(pipe(4.), .3048*feet, places=13)
        self.assertGreater(pipe(4.), ref.Pipe.convert(15, 120, 120, 0)(4.))
        self.assertAlmostEqual(ref.DELTA_HEAD, .0003999978329696057, places=15)

    def test_high_tank_forward_limit(self):
        net = network()
        a = net.solve(9.)
        self.assertEqual(a.q, net.demand)
        self.assertEqual(a.tank, a.q)
        self.assertEqual(a.reserve, 0.)
        self.assertGreater(a.pressure, 8.)
        self.assertAlmostEqual(a.pressure, 9 - net.outlet(a.q) - net.tank_return(a.q), places=13)
        self.assertLess(ref.inspect(net, a, 9.), 1e-10)

    def test_construct_known_partial_no_reserve(self):
        net = network()
        p = 7.82
        q = net.demand * math.sqrt(p/8.)
        h = p + net.outlet(q) + net.tank_return(q)
        ref_state = net.solve(h)
        self.assertAlmostEqual(ref_state.q, q, places=11)
        self.assertAlmostEqual(ref_state.pressure, p, places=11)
        self.assertEqual(ref_state.reserve, 0.)

    def test_construct_known_supply_split(self):
        # Fix customer pressure and resulting total flow, then construct heads
        # from one prescribed reserve flow. Recover all four unknowns.
        for upstream in (False, True):
            net = network(upstream)
            p = 7.4
            q = net.demand * math.sqrt(p/8.)
            split = 1.5
            tee = p + net.outlet(q)
            h = tee + net.tank_return(q-split)
            model = replace(net, head=tee + net.reserve_pipe(split))
            state = model.solve(h)
            self.assertAlmostEqual(state.q, q, places=9)
            self.assertAlmostEqual(state.tank, q - split, places=9)
            self.assertAlmostEqual(state.reserve, split, places=9)
            self.assertAlmostEqual(state.pressure, p, places=10)
            self.assertLess(ref.inspect(model, state, h), 1e-9)

    def test_filter_at_fixed_tank_head(self):
        a, b = network(), network(True)
        self.assertEqual(a.solve(8.6), b.solve(8.6))
        down, up = a.solve(7.3), b.solve(7.3)
        self.assertGreater(down.reserve, up.reserve)
        self.assertGreater(down.q, up.q)
        self.assertGreater(up.tank, down.tank)
        self.assertLess(down.q - up.q, down.reserve - up.reserve)

    def test_check_valve_band(self):
        net = network()
        h = 7.602
        ideal = net.solve(h)
        self.assertLess(abs(ideal.closed_tee - net.head), ref.HEAD_BAND_M)
        closed = net.solve(h, hold_closed=True)
        limits = ref.boundary_limits(net)
        self.assertGreater(ideal.reserve, 0)
        self.assertEqual(closed.reserve, 0)
        self.assertLessEqual(ideal.reserve, limits['reserve_lps'])
        self.assertLessEqual(ideal.q - closed.q, limits['customer_lps'])
        with self.assertRaisesRegex(ValueError, 'outside the check-valve'):
            net.solve(7.4, hold_closed=True)

    def test_unavailable_states(self):
        net = network()
        for h in (float('nan'), 6., 10., 12.):
            with self.assertRaises(ValueError):
                net.solve(h)
        with self.assertRaisesRegex(ValueError, 'discharging tank'):
            net.solve(6.01)
        with self.assertRaises(ValueError):
            ref.inspect(net, replace(net.solve(7.5), q=2.), 7.5)

    def test_accounting_uses_whole_blocks(self):
        flow = [3.] * (ref.END - ref.START)
        flow[0], flow[1] = 2., 4.
        self.assertEqual(ref.loss(3., flow), 0.)
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            ref.loss(3., flow[1:])
        self.assertEqual(ref.spans([1, 2, 4]), [[1, 3], [4, 5]])


@unittest.skipUnless((ref.VERSIONS/'report.json').is_file(), 'Pinned version study unavailable')
class Historical(unittest.TestCase):
    def test_reject_changed_graph_and_checksum(self):
        path = ref.ORIGINAL / 'litres_downstream/pair/case/hydraulic.inp'
        with self.assertRaises(ValueError):
            ref.pinned(path, '0'*64)
        text = path.read_text(encoding='ascii')
        for before, after in [('3.97', '3.970000000000000001'), ('AT TIME 0.1', 'AT TIME 0.2'),
                              ('RESERVE_PIPE', 'INJECTION'), ('PDA', 'DDA')]:
            with self.subTest(token=before), self.assertRaises(ValueError):
                ref.read_graph(text.replace(before, after), 'litres_downstream')
        with self.assertRaises(ValueError):
            ref.read_graph(text, 'litres_upstream')

    def test_all_pinned_conditions(self):
        data = ref.audit()
        self.assertEqual(len(data['runs']), 36)
        self.assertFalse(data['admitted'])
        self.assertIsNone(data['formal_rank'])
        self.assertEqual(data['new_hydraulic_runs'], 0)
        for variant, expected in zip(ref.ARMS, [1780, 0, 28], strict=True):
            result = data['comparisons'][variant]
            self.assertEqual(result['standby_samples'], 17280)
            self.assertEqual(result['customer_screen_s'], expected)
            self.assertEqual(result['one_step_screen_s'], expected)
            self.assertEqual(result['reserve_closed_screen_s'], expected)
            self.assertTrue(result['law_and_equilibrium_same'])
            self.assertLess(result['max_customer_bracket_lps'], 1e-8)
            self.assertEqual(result['ambiguities_outside_band'], 0)
        for row in data['runs']:
            key = row['cell']
            if row['variant'] == 'original_22':
                self.assertEqual(data['original_structure'][key]['intervals'], row['customer_intervals'])
            if row['variant'] == 'min_two_22':
                self.assertLess(abs(row['from_initial_head']['reference_minus_measured_L']), .002)
            if row['reserve_flow_presence_difference_s']:
                self.assertEqual(row['reserve_flow_presence_difference_s'], [1279])
                self.assertTrue(key.startswith('litres_'))


if __name__ == '__main__':
    unittest.main()
