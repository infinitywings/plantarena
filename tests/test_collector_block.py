"""Check StartupCollector test protocol and native receipts without starting a PLC.

python -I -S -B tests/test_collector_block.py --evidence outputs/plantarena_plc_20261221/block_tests/trial02
The evidence argument requires all native records. Without it, archive checks
are skipped if this checkout lacks the unversioned build or results.
"""
import json
import math
from pathlib import Path
import sys
import unittest

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from setup import check_collector_block as block

FOLDER = block.TESTS/'trial02'
EXPLICIT = __name__ == '__main__' and sys.argv[1:2] == ['--evidence']
if EXPLICIT:
    FOLDER = Path(sys.argv[2]).resolve()
    del sys.argv[1:3]


class Protocol(unittest.TestCase):
    def test_boolean_inputs_and_one_fixed_case_order(self):
        cases = block.fixtures()
        self.assertEqual(len(cases), 38)
        self.assertEqual(sum(map(len, cases.values())), 7108)
        for row in cases['nominal']:
            self.assertEqual(set(row), set(block.INPUTS))
            self.assertTrue(all(type(row[k]) is bool for k in block.BOOLS))
        self.assertEqual(block.wire(cases), block.wire(block.fixtures()))

    def test_rejects_invalid_inputs(self):
        for bad in [dict(AtHome=1), dict(HeadState=True), dict(HeadState=5),
                    dict(TotalKg=math.nan), dict(TotalKg=math.inf), dict(Truth=1)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                block.wire({'case': [block.normal(0) | bad]})

    def test_output_transport(self):
        good = b'0 0 1 1 0 0 0 1 1 0 0 0\n'
        cases = {'x': [block.normal(0)]}
        self.assertEqual(block.decode(cases, good)['x'][0]['Phase'], 1)
        for bad in (b'', good+good, b'1'+good[1:], good.replace(b'0 0 1', b'0 1 1'),
                    good[:-4], good[:-2]+b'2\n'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                block.decode(cases, bad)

    def test_refuse_existing_or_unscoped_folder(self):
        for path in [block.ROOT, block.BUILD, block.TESTS, block.TESTS/'../unscoped']:
            with self.assertRaises(ValueError):
                block.run(path)


@unittest.skipUnless(EXPLICIT or (block.BUILD.is_dir() and FOLDER.is_dir()), 'Native evidence unavailable')
class NativeReadback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = block.fixtures()
        cls.report = json.loads((FOLDER/'report.json').read_bytes())
        cls.output = (FOLDER/'run.stdout').read_bytes()
        cls.rows = block.decode(cls.cases, cls.output)

    def test_exact_emission_and_native_binary(self):
        fragment, bindings = block.verified_sources()
        pins = self.report['build']
        self.assertEqual({k:pins[k] for k in bindings}, bindings)
        self.assertEqual(block.translation_unit(fragment), (FOLDER/'isolated.cpp').read_bytes())
        self.assertEqual(len(fragment), 4576)
        self.assertEqual(fragment.count(b'::operator()()'), 1)
        self.assertNotIn(b'Program_PLANTCONTROL', fragment)
        binary = (FOLDER/'isolated').read_bytes()
        self.assertEqual(binary[:4], b'\x7fELF')
        self.assertEqual(block.sha(binary), pins['binary_sha256'])
        self.assertEqual(block.sha(Path(block.__file__).read_bytes()), self.report['source_sha256'])
        self.assertEqual((FOLDER/'run.stderr').read_bytes(), b'')

    def test_exact_scan_ledger_and_results(self):
        data = (FOLDER/'scans.txt').read_bytes()
        self.assertEqual(data, block.wire(self.cases))
        self.assertEqual(block.sha(data), self.report['data_sha256'])
        self.assertEqual(block.sha(self.output), self.report['results_sha256'])
        self.assertEqual(self.report['wire_order'], list(self.cases))
        self.assertEqual(self.report['scans'], 7108)
        for name, inputs in self.cases.items():
            self.assertEqual(block.check_case(name, inputs, self.rows[name]), self.report['cases'][name])

    def test_no_actuation_on_latched_trips(self):
        observed = set()
        for name, rows in self.rows.items():
            first = next((n for n, r in enumerate(rows) if r['Failure']), None)
            if first is None:
                continue
            code = rows[first]['Failure']
            observed.add(code)
            self.assertGreaterEqual(len(rows)-first, 4)
            for r in rows[first:]:
                self.assertEqual((r['Failure'], r['Phase']), (code, 9))
                self.assertEqual((r['Dose'], r['Drain'], r['Permit'], r['Move']), (0, 0, 0, 0))
        self.assertEqual(observed, set(range(1, 16)))

    def test_nominal_arrival_dwell_and_tail(self):
        nominal = self.rows['nominal']
        self.assertEqual([i for i, r in enumerate(nominal) if r['Dose']], list(range(50, 140)))
        self.assertEqual([i for i, r in enumerate(nominal) if r['Destination']], list(range(50, 200)))
        self.assertEqual([i for i, r in enumerate(nominal) if r['Drain']], list(range(230, 325)))
        self.assertEqual([i for i, r in enumerate(nominal) if r['Permit']], list(range(325, 350)))
        self.assertTrue(all(r['Blocked'] == 3 for r in nominal[20:50]))

    def test_availability_recovery_and_holds(self):
        for name, a, b, code in [('full_receiver',230,280,6), ('pump_failure',250,260,5),
                                 ('held_drain',270,275,4)]:
            rows = self.rows[name]
            for r in rows[a:b]:
                self.assertEqual((r['Phase'], r['Blocked'], r['Drain'], r['Permit']), (7,code,0,0))
            self.assertEqual(rows[b]['Drain'], 1)
            self.assertEqual(sum(r['Drain'] for r in rows), 95)
            self.assertEqual(next(i for i, r in enumerate(rows) if r['Permit']), 325+b-a)
        self.assertEqual([r['Permit'] for r in self.rows['held_permit'][327:334]], [1,0,0,0,0,0,1])

    def test_no_flow_and_missing_switch_timeouts(self):
        for name, scan, code in [('no_at_fill',100,5), ('dose_no_flow',200,7), ('no_tail_clear',240,9),
                                 ('missing_return',260,11), ('low_stuck_false',370,14)]:
            rows = self.rows[name]
            self.assertTrue(all(r['Failure'] == 0 for r in rows[:scan]))
            self.assertEqual(rows[scan]['Failure'], code)
            self.assertFalse(any(r['Permit'] for r in rows))

    def test_refill_or_position_loss_revokes_permission(self):
        for name, scan in [('refill_after_permit',332), ('both_levels_after_permit',332),
                           ('lost_home_after_permit',339)]:
            rows = self.rows[name]
            self.assertEqual(rows[scan-1]['Permit'], 1)
            self.assertEqual(rows[scan]['Failure'], 15)
            self.assertFalse(any(r['Permit'] for r in rows[scan:]))

    def test_keep_negative_safety_results(self):
        self.assertEqual(self.report['overall'], 'open_findings')
        self.assertFalse(self.report['no_quiet_failure_destination'])
        self.assertFalse(self.report['physical_qualification'])
        self.assertEqual(self.report['quiet_failure_destination'],
                         {'dose_no_flow': [200], 'lost_tail_position': [155]})
        self.assertEqual(self.rows['lost_tail_position'][155]['Destination'], 1)
        self.assertEqual(self.rows['lost_tail_position'][156]['Destination'], 0)
        self.assertEqual(self.rows['premature_low'][231]['Permit'], 1)
        self.assertEqual(sum(r['Drain'] for r in self.rows['premature_low']), 1)
        self.assertEqual(self.rows['head_not_ready_after_permit'][327]['Permit'], 1)
        self.assertEqual(self.rows['meter_moves_on_quiet_return'][325]['Permit'], 1)

    def test_mutated_observations_fail_readback(self):
        for name, scan, patch in [('nominal', 50, dict(Dose=0)), ('nominal', 151, dict(Destination=0)),
                                  ('lost_at_fill',70,dict(Move=1)), ('full_receiver',232,dict(Drain=1)),
                                  ('pump_failure',251,dict(Permit=1)), ('dose_no_flow',203,dict(Failure=0))]:
            rows = list(self.rows[name])
            rows[scan] = rows[scan] | patch
            with self.subTest(name=name, scan=scan), self.assertRaises(ValueError):
                block.check_case(name, self.cases[name], rows)


if __name__ == '__main__':
    unittest.main()
