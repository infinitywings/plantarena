"""Offline cold-decision and physical-record mutant tests for the guest study."""
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import audit_guest_pda as g


class GuestRule(unittest.TestCase):
    def test_cold_first_drop_first_quiet(self):
        level = [9.-min(i,6)*.002 for i in range(3600)]
        self.assertEqual(g.cold(level), set(range(6,11)))
        self.assertEqual(g.cold([9.]*3600),set())
        self.assertEqual(g.cold(level),set(range(6,11)))

    def test_short_run_and_interrupted_quiet(self):
        drops = set(range(1,6)) | set(range(10,16)) | {20}
        values = [8.]
        for t in range(1,3600):
            values.append(values[-1]-.002 if t in drops else values[-1])
        self.assertEqual(g.cold(values),set(range(15,25)))
        with self.assertRaises(ValueError):
            g.cold(values[1:])
        values[1] = float('nan')
        with self.assertRaises(ValueError):
            g.cold(values)

    def test_unchanged_detector_different_coverage(self):
        ref = [3.97]*3600
        active = set(range(366,1805))
        case = ref.copy()
        case[1800:2730] = [3.91]*930
        prior,_ = g.metrics(ref,case,active)
        case[1420:2720] = [3.91]*1300
        case[2720:2730] = [3.97]*10
        other,_ = g.metrics(ref,case,active)
        self.assertEqual((prior['active_s'],prior['qualifying_s']),(5,930))
        self.assertEqual((other['active_s'],other['qualifying_s']),(385,1300))
        self.assertEqual((prior['recovery'],other['recovery']),(2730,2720))

    def test_no_event_censoring_and_recovery_dwell(self):
        ref = [3.97]*3600
        clean,_ = g.metrics(ref,ref,set())
        self.assertIsNone(clean['coverage'])
        self.assertIsNone(clean['recovery'])
        case = ref.copy()
        case[500],case[501] = 2.97,4.97
        case[510:] = [3.9]*3090
        case[3580:3590] = [3.97]*10
        res,_ = g.metrics(ref,case,set())
        self.assertEqual(res['onset'],510)
        self.assertIsNone(res['recovery'])
        case[3590:] = [3.97]*10
        res,_ = g.metrics(ref,case,set())
        self.assertEqual(res['recovery'],3580)
        with self.assertRaises(ValueError):
            g.metrics(ref,case[:-1],set())


@unittest.skipUnless((g.RUN/'report.json').is_file(), 'Original native evidence required')
class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = g.RUN/'original_23/base/study2/case'
        cls.raw = (cls.folder/'hydraulic.bin').read_bytes()
        cls.rows = g.decode(cls.raw,12,True)
        cls.direct = list(g.states(cls.folder/'observed.csv'))

    def test_abi_and_source_tolerances(self):
        _,_,_,res = g.measurements(self.rows,self.direct,12,True,'original_23')
        self.assertEqual(res['outside'],23)
        self.assertEqual(res['one_iteration_outside'],22)
        self.assertGreater(res['peak_lps'],.001)
        self.assertLess(res['peak_lps'],.0028317)

    def test_wrong_diameter_wrong_role_or_header(self):
        with self.assertRaises(ValueError):
            g.decode(self.raw,16,True)
        with self.assertRaises(ValueError):
            g.decode(self.raw,12,False)
        for ix,kind,val in [(1332,'i',3),(1436,'f',0.),(1528,'f',100.),(-8,'i',1)]:
            corrupt = bytearray(self.raw)
            struct.pack_into('<'+kind,corrupt,ix,val)
            with self.subTest(offset=ix),self.assertRaises(ValueError):
                g.decode(corrupt,12,True)
        with self.assertRaises(ValueError):
            g.decode(self.raw[:-1],12,True)

    def test_direct_independent_pressure_and_effect(self):
        for i,value in [(0,0.),(1,0.),(2,0.)]:
            records = self.direct.copy()
            row = list(records[0])
            row[i] = value
            records[0] = tuple(row)
            with self.subTest(position=i), self.assertRaises(ValueError):
                g.measurements(self.rows,records,12,True,'original_23')
        with self.assertRaises(ValueError):
            g.measurements(self.rows,self.direct,12,True,'min_two_22')

    def test_native_tank_and_pump(self):
        for idx,field,value in [(1,20,2.7),(360,34,.05),(1,34,-1.),(0,29,2.),(0,62,2.)]:
            rows = self.rows.copy()
            x = list(rows[idx])
            x[field] = value
            rows[idx] = tuple(x)
            with self.subTest(field=field),self.assertRaises(ValueError):
                g.measurements(rows,self.direct,12,True,'original_23')

    def test_complete_archive(self):
        report = g.audit()
        self.assertEqual(report['raw_pairs'],24)
        self.assertEqual(report['unique_binary_traces'],24)
        self.assertEqual(report['logical_decisions'],172800)
        self.assertEqual(report['guest_recorded_decisions'],43200)
        self.assertEqual(report['scored_opportunities'],169920)
        self.assertEqual(report['changed_qualifying_blocks'],0)
        self.assertEqual(report['threshold_equal_count'],0)
        self.assertLess(report['max_abi_direct_volume_delta_L'],.001)
        self.assertFalse(report['physical_service_validity_established'])
        self.assertIsNone(report['formal_rank'])
        for engine,expected in zip(g.SOLVERS,(937,937,0,67),strict=True):
            self.assertEqual(report['solver_summary'][engine]['outside'],expected)
            self.assertTrue(report['solver_summary'][engine]['ordering_descends'])
        for key,delta in [('8',-180),('12',-280),('16',-380)]:
            for engine in ('min_two_22','original_23'):
                self.assertEqual(report['changes_vs_guest'][key][engine]['onset_shift_s'],delta)
                self.assertEqual(report['changes_vs_guest'][key][engine]['changed_decisions'],3 if key=='8' else 0)
        self.assertEqual(report['by_capacity']['16']['study2']['wheel22']['service']['active_s'],5)
        self.assertEqual(report['by_capacity']['16']['study2']['original_23']['service']['active_s'],385)


if __name__=='__main__':
    unittest.main()
