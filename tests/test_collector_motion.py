"""Controls for the independent startup carriage and waste reader. No simulation."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
POOL = ROOT/'outputs/plantarena_plc_20261221'
SPEC = importlib.util.spec_from_file_location('collector_measurements', ROOT/'setup/audit_collector_motion.py')
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)
DOSE = [.2557421358990462, 2.600718896763944e-7, 35555.77379207185]


class Withdrawal(unittest.TestCase):
    def test_service_budget_uses_partial_last_stroke(self):
        budget = audit.clearance_budget(.256, 95, 388)
        self.assertEqual(budget['observed_nonpumping_scans'], 63)
        self.assertEqual(budget['available_pause_scans'], 43)
        self.assertEqual(budget['late_scans'], 20)
        self.assertEqual(audit.clearance_budget(.255, 94, 368)['margin_if_one_scan_later_s'], -.1)
        with self.assertRaises(ValueError):
            audit.clearance_budget(.256, 94, 388)

    def test_line_must_prime_before_output(self):
        records = list(audit.waste_schedule(DOSE, False))
        self.assertEqual(len(records), 190)
        for n, row, exchange, sealed in records[:4]:
            self.assertIsNone(exchange)
            self.assertEqual(sealed, audit.ZERO)
            self.assertAlmostEqual(row['line'][0], .0025*(n-229))
            self.assertAlmostEqual(row['delta'][0], .0025)
            self.assertAlmostEqual(row['flow_kg_s'], .025)
            self.assertEqual(row['received'], audit.ZERO)
        self.assertAlmostEqual(records[4][1]['received'][0], .0025)
        self.assertAlmostEqual(records[4][1]['line'][0], .01)

    def test_partial_stroke_and_custody(self):
        for recovery in (False, True):
            records = list(audit.waste_schedule(DOSE, recovery))
            active = [(n, row) for n, row, _, _ in records if row['drain']]
            self.assertEqual(len(active), 95)
            self.assertEqual(active[-1][0], 387 if recovery else 324)
            self.assertAlmostEqual(active[-1][1]['delta'][0], DOSE[0]-.02-.0025*94)
            for n, row, _, sealed in records:
                total = audit.plus(row['cup'], row['line'], row['receiver'], sealed)
                target = audit.plus(DOSE, [.43, 0., 43000.] if recovery else audit.ZERO)
                audit.close(total, target, str(n))
            _, final, _, _ = records[-1]
            self.assertAlmostEqual(final['cup'][0], .020)
            self.assertAlmostEqual(final['line'][0], .010)
            self.assertAlmostEqual(final['receiver'][0], DOSE[0]-(.05 if recovery else .03))
            self.assertTrue(final['switches']['low'])
            self.assertFalse(final['drain'])

    def test_exchange_and_pump_interruption(self):
        records = list(audit.waste_schedule(DOSE, True))
        draws = [n for n, row, _, _ in records if row['drain']]
        self.assertEqual(audit.runs(draws), [[233, 245], [295, 300], [310, 388]])
        exchange, = [x for _, _, x, _ in records if x]
        self.assertEqual(exchange['tick'], audit.JOIN+295)
        self.assertEqual(exchange['service_since'], audit.JOIN+245)
        self.assertAlmostEqual(exchange['stock'][0], .45)
        self.assertEqual(exchange['recipient_id'], 'sealed-storage')
        for n, row, _, _ in records:
            self.assertEqual(row['switches']['high'], 245 <= n < 295)
            self.assertEqual(row['switches']['fault'], 300 <= n < 310)
            if 245 <= n < 295 or 300 <= n < 310:
                self.assertFalse(row['drain'])
                self.assertEqual(row['delta'], audit.ZERO)
                self.assertAlmostEqual(row['line'][0], .01)
            if n < 233:
                self.assertTrue(row['switches']['parked'])
                self.assertFalse(row['drain'])

    def test_wrong_composition_recipient_and_balance(self):
        _, expected, _, _ = next(audit.waste_schedule(DOSE, False))
        audit.match_event(expected, expected, 'reference')
        for k, v in [('tick', 230), ('receiver_id', 'replacement'), ('via', 'A'),
                     ('cup', [.253, 0., 10.]), ('residual', [0., 0., .001]),
                     ('line', audit.ZERO), ('flow_kg_s', .0025), ('drain', 1)]:
            with self.subTest(field=k), self.assertRaises(ValueError):
                audit.match_event(dict(expected, **{k: v}), expected, 'mutation')

    def test_wrong_sealed_receiver(self):
        expected, = [x for _, _, x, _ in audit.waste_schedule(DOSE, True) if x]
        for k, value in [('stock', [.43, 0, 43000]), ('replacement_id', 'WASTE-B-001'),
                         ('service_since', audit.JOIN+246)]:
            with self.subTest(field=k), self.assertRaises(ValueError):
                audit.match_event(dict(expected, **{k: value}), expected, 'custody change')


class Feedback(unittest.TestCase):
    def test_clock_registry_and_callback(self):
        interval = audit.travel.f32(1/120)
        row = dict(frame=1, steps=1, time_s=1/120, pre_s=[interval], post_s=[interval])
        audit.callback(row, 1)
        for change in (dict(steps=True), dict(steps=2), dict(frame=0), dict(time_s=1/60),
                       dict(pre_s=[]), dict(pre_s=[1/60], post_s=[1/60]), dict(post_s=[interval]*2)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.callback(dict(row, **change), 1)

    def test_suppressed_signal_is_not_physical_undocking(self):
        frame = dict(p=audit.rigid.BASE, v=[0., 0., 0.], mass_kg=.37574)
        sample = {audit.FILL+'.massFlow': 0., audit.FILL+'.drive.position': 0.}
        _, waste, _, _ = next(audit.waste_schedule(DOSE, True))
        self.assertTrue(audit.at(frame, audit.rigid.BASE))
        self.assertFalse(audit.switches(230, frame, sample, True, waste)['home'])
        self.assertTrue(audit.switches(233, frame, sample, True, waste)['home'])
        self.assertTrue(audit.switches(230, frame, sample, False, waste)['home'])
        sample[audit.FILL+'.massFlow'] = 1e-6
        self.assertFalse(audit.quiet(sample))

    def test_duplicate_arm_rejected(self):
        with self.assertRaises(ValueError):
            audit.pair(dict(arm='matched'), dict(arm='matched'))


def complete(name):
    path = POOL/name/'result.json'
    return path.exists() and audit.read(path).get('status') == 'complete'


@unittest.skipUnless(complete('live01'), 'requires local completed recovery trial')
class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from replay_carriage_archive import historical_inputs
        cls.enterClassContext(historical_inputs(audit.rigid))
        folder = POOL/'live01'
        cls.frames = list(audit.lines(folder/'frames.jsonl'))
        cls.receipts = list(audit.lines(folder/'receipts.jsonl'))
        cls.waste = list(audit.lines(folder/'waste.jsonl'))
        cls.summary = audit.read(folder/'waste_summary.json')
        cls.clock = audit.read(folder/'clock.json')
        cls.path = folder/'native_line/line_res.csv'
        cls.packets, cls.meter, _ = audit.deposits(cls.path, cls.receipts)
        cls.fixed = audit.rigid.station(audit.read(ROOT/audit.rigid.CONFIG))

    def test_all_native_callbacks_and_wet_edges(self):
        result = audit.audit(POOL/'live01')
        self.assertEqual(result['motion']['frames'], 5041)
        self.assertEqual(result['motion']['callback_pairs'], 5040)
        self.assertTrue(result['motion']['velocity']['velocity_passed'])
        self.assertEqual(result['wet']['packet_count'], 150)
        self.assertEqual(result['waste']['pumping_scans'], 95)
        self.assertEqual(result['waste']['permit_scan'], 388)
        self.assertFalse(result['waste']['ready_by_reference'])
        view = result['waste']['observability']
        self.assertEqual(view['measured_parked_scans'], [[0, 1], [226, 420]])
        self.assertEqual(view['reported_home_scans'], [[0, 1], [226, 230], [233, 420]])
        self.assertEqual(view['dock_low_scans'], [[388, 420]])
        self.assertEqual(view['rigid_only_disagreements'], 32)
        self.assertEqual(view['rigid_with_allowance_disagreements'], 0)

    def test_invalid_wet_edge(self):
        changed = self.receipts.copy()
        changed[50] = dict(changed[50], delta=changed[51]['delta'])
        with self.assertRaisesRegex(ValueError, 'deposit'):
            audit.deposits(self.path, changed)

    def test_mid_scan_docking_loss_missing_callback_or_wrong_mass(self):
        for i, change in ((3101, dict(p=audit.rigid.COLLECT)), (5040, dict(pre_s=[])),
                          (4800, dict(mass_kg=.8)), (2808, dict(withdrawal_shift_m=2e-6))):
            rows = self.frames.copy()
            rows[i] = dict(rows[i], **change)
            with self.subTest(i=i), self.assertRaises(ValueError):
                audit.pose_audit(rows, self.clock, self.packets, self.fixed)

    def test_draw_during_inhibition(self):
        waste = self.waste.copy()
        waste[300-audit.START] = dict(waste[300-audit.START], drain=True)
        with self.assertRaisesRegex(ValueError, 'waste scan 300'):
            audit.waste_check(self.frames, self.receipts, waste, self.summary, self.meter, True)

    def test_early_permission_and_missing_exchange(self):
        for n in (295, 387):
            receipts = deepcopy(self.receipts)
            if n == 295:
                receipts[n]['exchange'] = None
            else:
                receipts[n]['command']['permit'] = 1
            with self.subTest(n=n), self.assertRaises(ValueError):
                audit.waste_check(self.frames, receipts, self.waste, self.summary, self.meter, True)

    def test_shifted_withdrawal_and_duplicated_packet(self):
        for index, change in ((2807, dict(withdrawal=self.frames[2808]['withdrawal'])),
                              (2808, dict(withdrawal=None)), (4968, dict(transfer=self.frames[612]['transfer']))):
            frames = self.frames.copy()
            frames[index] = dict(frames[index], **change)
            with self.subTest(index=index), self.assertRaises(ValueError):
                audit.waste_check(frames, self.receipts, self.waste, self.summary, self.meter, True)

    @unittest.skipUnless(complete('live02'), 'requires both local studies')
    def test_paired(self):
        result = audit.report([POOL/'live01', POOL/'live02'])
        self.assertTrue(result['paired'])
        self.assertTrue(result['contrast']['readiness_changed'])
        self.assertEqual(result['contrast']['permit_shift_s'], 6.3)
        self.assertEqual(result['contrast']['matched_margin_s'], 4.3)
        self.assertEqual(result['contrast']['recovery_margin_s'], -2.)
        self.assertFalse(result['whole_testbed_qualified'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
