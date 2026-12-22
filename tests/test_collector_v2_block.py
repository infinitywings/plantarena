"""Regress pinned native V2 function-block observations. No PLC owner is loaded.

python -I -S -B tests/test_collector_v2_block.py --evidence outputs/plantarena_plc_20261221/block_v2/trial01
Without --evidence the native checks skip when local build products are absent.
"""
import json
from pathlib import Path
import sys
import unittest

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from setup import check_collector_v2_block as v2

FOLDER = v2.TESTS/'trial01'
EXPLICIT = __name__ == '__main__' and sys.argv[1:2] == ['--evidence']
if EXPLICIT:
    FOLDER = Path(sys.argv[2]).resolve()
    del sys.argv[1:3]


class PublicFixtures(unittest.TestCase):
    def test_original_bytes_after_removing_new_instruments(self):
        full = v2.wire(v2.legacy_inputs()).splitlines()
        original = [line.rsplit(b' ', 2)[0] if b' ' in line else line for line in full]
        self.assertEqual(v2.sha(b'\n'.join(original)+b'\n'), v2.V1_INPUTS)
        self.assertEqual((int(original[0]), len(original)-39), (38, 7108))

    def test_gram_attribution_and_rounding(self):
        cases = v2.fixtures()
        self.assertEqual((len(cases), sum(map(len, cases.values()))), (62, 12862))
        for key, holds in [('nominal', range(0)), ('full_receiver',range(230,280)),
                           ('pump_failure',range(250,260)), ('held_drain',range(270,275))]:
            completed = 0
            for n, row in enumerate(cases[key]):
                if n < 230:
                    self.assertEqual((row['CupG'],row['DrawG']), (round(1000*row['TotalKg']),0))
                    continue
                removed = min(235.742, 2.5*completed)
                self.assertEqual(row['CupG'], round(255.742-removed))
                self.assertEqual(row['DrawG'], round(removed))
                if n not in holds and completed < 95:
                    completed += 1
            self.assertEqual(completed, 95)

    def test_unsigned_readings_only(self):
        row = v2.fixtures()['nominal'][0]
        for key in v2.MEASUREMENTS:
            for bad in (True, 0., -1, 65536, None):
                with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                    v2.wire({'x':[row | {key:bad}]})

    def test_false_low_is_not_a_perfectly_empty_initial_cup(self):
        scenarios = v2.fixtures()
        for name, expected in [('premature_low',(256,0)), ('low_after_one_stroke',(253,2)),
                               ('low_before_any_draw',(256,0))]:
            row = scenarios[name][231]
            self.assertTrue(row['CupLow'])
            self.assertEqual((row['CupG'],row['DrawG']), expected)

    def test_cannot_overwrite_archive_or_build(self):
        for p in (v2.LEGACY,v2.TESTS,v2.BUILD,v2.ROOT):
            with self.assertRaises(ValueError):
                v2.run(p)


def read_native(cases):
    """Read decimal observations independently of the producer's decode function."""
    records = iter((FOLDER/'run.stdout').read_bytes().splitlines())
    values = {}
    for i, (name, inputs) in enumerate(cases.items()):
        rows = values[name] = []
        for n in range(len(inputs)):
            idx, scan, phase, move, fault, dest, doses, blocked, age, dose, drain, permit = map(int, next(records).split())
            if (idx,scan) != (i,n):
                raise ValueError('Scan order')
            rows.append(dict(Phase=phase, Move=move, Failure=fault, Destination=dest,
                             CupDoses=doses, Blocked=blocked, Age=age, Dose=dose, Drain=drain, Permit=permit))
    if next(records, None) is not None:
        raise ValueError('Trailing observations')
    return values


@unittest.skipUnless(EXPLICIT or all(path.is_dir() for path in (v2.LEGACY, FOLDER, v2.BUILD)),
                     'Unversioned native evidence unavailable')
class NativeChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((FOLDER/'report.json').read_bytes())
        cls.cases = v2.fixtures()
        cls.rows = read_native(cls.cases)
        cls.earlier = v2.previous()

    def test_source_and_execution_binding(self):
        block, pins = v2.verified_sources()
        self.assertEqual(len(block), 6420)
        self.assertEqual(block.count(b'::operator()()'), 1)
        self.assertNotIn(b'Program_PLANTCONTROL', block)
        self.assertEqual((FOLDER/'isolated.cpp').read_bytes(), v2.translation_unit(block))
        build = self.report['build']
        self.assertEqual({k:build[k] for k in pins}, pins)
        self.assertEqual(v2.sha((FOLDER/'isolated').read_bytes()), build['binary_sha256'])
        self.assertEqual((FOLDER/'run.stderr').read_bytes(), b'')
        self.assertEqual(v2.sha(Path(v2.__file__).read_bytes()), self.report['harness_sha256'])
        self.assertEqual(v2.sha(Path(v2.prior.__file__).read_bytes()), self.report['prior_harness_sha256'])

    def test_recompute_reports(self):
        data = (FOLDER/'scans.txt').read_bytes()
        outputs = (FOLDER/'run.stdout').read_bytes()
        self.assertEqual(data, v2.wire(self.cases))
        self.assertEqual(v2.sha(data), self.report['data_sha256'])
        self.assertEqual(v2.sha(outputs), self.report['results_sha256'])
        self.assertEqual(list(self.cases), self.report['wire_order'])
        results, errors = v2.analyze(self.cases, outputs, self.earlier)
        self.assertEqual(errors, {})
        self.assertEqual(results, self.report['cases'])
        self.assertTrue(self.report['checks_passed'])
        self.assertFalse(self.report['physical_qualification'])
        self.assertFalse(self.report['whole_testbed_qualified'])
        self.assertTrue(set(range(17,25)).issubset(self.report['failure_codes']))

    def test_unchanged_histories(self):
        same = [name for name in self.earlier if self.rows[name] == self.earlier[name]]
        self.assertEqual(len(same), 22)
        self.assertEqual(same, self.report['earlier']['identical_outputs'])
        for key, scan in [('nominal',325), ('pump_failure',335), ('full_receiver',375), ('held_drain',330)]:
            self.assertIn(key, same)
            rows = self.rows[key]
            self.assertEqual(sum(r['Dose'] for r in rows),90)
            self.assertEqual(sum(r['Drain'] for r in rows),95)
            self.assertEqual(next(i for i,r in enumerate(rows) if r['Permit']),scan)
            self.assertEqual((self.cases[key][scan]['CupG'],self.cases[key][scan]['DrawG']), (20,236))

    def test_v1_findings(self):
        for name, scan in [('dose_no_flow',200),('lost_tail_position',155),('lost_at_fill',70)]:
            self.assertEqual(self.earlier[name][scan]['Destination'],1)
            self.assertEqual(self.rows[name][scan]['Destination'],0)
        self.assertEqual(self.earlier['premature_low'][231]['Permit'],1)
        self.assertEqual(self.earlier['meter_moves_on_quiet_return'][325]['Permit'],1)
        self.assertEqual(self.earlier['low_stuck_false'][370]['Failure'],14)
        for name, scan, code in [('meter_moves_on_quiet_return',210,20), ('premature_low',231,21),
                                 ('low_before_any_draw',231,23), ('low_after_one_stroke',231,23),
                                 ('low_one_scan_early',324,23), ('low_stuck_false',325,24)]:
            self.assertEqual(self.rows[name][scan]['Failure'], code)
            self.assertFalse(any(r['Permit'] for r in self.rows[name]))

    def test_all_latches_remove_authority(self):
        for name, rows in self.rows.items():
            seen = 0
            for n, row in enumerate(rows):
                if row['Failure'] and not seen:
                    seen = row['Failure']
                if seen:
                    self.assertEqual((row['Failure'], row['Phase']), (seen,9))
                    self.assertFalse(any(row[k] for k in ('Move','Permit','Dose','Drain')))
                    if row['Destination']:
                        x = self.cases[name][n]
                        self.assertTrue(x['Enabled'] and x['Valid'] and x['AtFill'] and x['Raised']
                                        and x['StationFree'] and not x['AtHome'])
                        self.assertTrue(x['HeadState'] in (2,4) or not x['HeadQuiet'])

    def test_permit_remains_specific_to_parked_collector(self):
        for name in ('next_package','head_active_after_drain','pump_fault_after_drain',
                     'waste_full_after_drain','head_not_ready_after_permit'):
            for r in self.rows[name][325:]:
                self.assertEqual((r['Permit'], r['Destination'], r['Dose'], r['Drain']), (1,0,0,0))
        self.assertAlmostEqual(self.cases['next_package'][-1]['TotalKg'], .305742)
        for name in ('cup_refills_switch_still_low','meter_increases_after_drain','meter_resets_after_drain'):
            self.assertTrue(self.rows[name][336]['Permit'])
            self.assertFalse(self.rows[name][337]['Permit'])
            self.assertEqual(self.rows[name][337]['Failure'],21)

    def test_suction_changes_while_pump_off(self):
        rows = self.rows['meter_moves_while_off']
        self.assertEqual(rows[231]['Blocked'],5)
        self.assertFalse(rows[231]['Drain'])
        self.assertEqual(rows[232]['Failure'],22)

    def test_malformed_or_mutated_trace(self):
        data = (FOLDER/'run.stdout').read_bytes()
        with self.assertRaises(ValueError):
            v2.analyze(self.cases, data.split(b'\n',1)[1], self.earlier)
        for name, n, patch in [('premature_low',231,dict(Permit=1)), ('lost_at_fill',70,dict(Destination=1)),
                               ('next_package',338,dict(Permit=0)),('full_receiver',245,dict(Drain=1))]:
            rows = list(self.rows[name])
            rows[n] = rows[n] | patch
            with self.subTest(name=name), self.assertRaises(ValueError):
                summary = v2.summarize(self.cases[name], rows)
                v2.check(name, self.cases[name], rows, summary)


if __name__ == '__main__':
    unittest.main()
