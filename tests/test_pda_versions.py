"""Standalone readback checks. They do not load EPANET, WNTR, a producer, or a detector."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import audit_pda_versions as a


class Independence(unittest.TestCase):
    def test_single_source_condition(self):
        source = b'a\n'+a.CHANGE+b'\nb\n'
        intended = b'a\n'+a.REPLACEMENT+b'\nb\n'
        a.isolated_change(source,intended)
        for bad in [source,intended+b'x',intended.replace(b'>= 2',b'> 2'), intended[:-1]]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                a.isolated_change(source,bad)
        with self.assertRaises(ValueError):
            a.isolated_change(source+source,intended+source)

    def test_nested_index(self):
        a_blob = a.blob(b'blob',b'123')
        inner = a.blob(b'tree',b'100644 test\0'+a_blob)
        outer = a.blob(b'tree',b'40000 dir\0'+inner+b'100644 z\0'+a_blob)
        self.assertEqual(a.tree_hash({'z':(b'100644',a_blob),'dir/test':(b'100644',a_blob)}),outer)
        self.assertNotEqual(a.tree_hash({'z':(b'100755',a_blob),'dir/test':(b'100644',a_blob)}),outer)

    def test_clock_and_iteration_guard(self):
        baseline = [1.,0.,0.,0.,3.,1e-6]
        a.check_timing(baseline,1,1e-5)
        for ix,value in [(0,2.),(1,float('nan')),(4,2.5),(4,0.),(4,201.),(5,-1.),(5,.000011)]:
            row = baseline.copy()
            row[ix] = value
            with self.subTest(ix=ix,value=value),self.assertRaises(ValueError):
                a.check_timing(row,1,1e-5)
        a.check_timing([1.,0.,0.,0.,201.,.00012],1,1e-8,True)
        with self.assertRaises(ValueError):
            a.check_timing(baseline,1,1e-5,True)

    def test_aligned_ideal_law_and_release_tolerance(self):
        self.assertEqual([a.ideal(t,4.) for t in (-.5,0.,2.,8.,9.)],[0.,0.,2.,4.,4.])
        self.assertAlmostEqual(a.QTOL,.0028317)
        rows = [[t,2.,2.,2.,2.,1e-5,2.] for t in range(3601)]
        for t in (20,59,60,3600):
            rows[t][2] += .002
        rows[60][4] = 1.
        rows[61][2] += .003
        pairs = [(r[2],r[1]) for r in rows]
        metrics = a.pressure_metrics(rows,pairs,4.)
        self.assertEqual((metrics['bad'],metrics['bad_single'],metrics['bad_later'],
                          metrics['above_23_qtol']),(2,1,1,1))
        pairs[60] = (2.,2.)
        pairs[62] = (2.002,2.)
        with self.assertRaises(ValueError):
            a.pressure_metrics(rows,pairs,4.)

    def test_link_and_tank_drift(self):
        sample = [[0.,8.,3.,3.,1.,.0001,3.,7.5,1.,0.,.2]]
        binary = [0.]*84
        for i,x in [(16,8.),(2,3.),(29,3.),(20,3.),(33,1.),(30,.2)]:
            binary[i] = x
        self.assertEqual(a.compare_native(sample,[binary],False),[0.]*7)
        for i in (16,2,29,20,33,31,30):
            row = binary.copy()
            row[i] += 1e-5
            with self.subTest(i=i),self.assertRaises(ValueError):
                a.compare_native(sample,[row],False)

    def test_blocks_and_censored_recovery(self):
        ref = [4.]*3601
        case = ref.copy()
        case[400],case[401] = 3.,5.
        case[520],case[521] = 2.,5.
        case[3580:] = [3.]*21
        report = a.paired(a.losses(4.,ref),a.losses(4.,case),{400,525,526})
        self.assertEqual(report['extra_L'],21.)
        self.assertEqual(report['first_bin'],520)
        self.assertEqual(report['effect_blocks'],3)
        self.assertEqual(report['active_s'],2)
        self.assertEqual(report['shortage_recovery_s'],1800)
        case[1800:] = [3.]*1801
        report = a.paired(a.losses(4.,ref),a.losses(4.,case),{400,525})
        self.assertIsNone(report['shortage_recovery_s'])
        self.assertIsNone(report['recovery'])
        self.assertRaises(ValueError,a.losses,4.,case[:-1])

    def test_undefined_loss_coverage(self):
        empty = [0.]*354
        report = a.paired(empty,empty,{60,90})
        self.assertIsNone(report['first_bin'])
        self.assertIsNone(report['active_fraction'])
        self.assertEqual(report['recovery'],1800)
        self.assertIsNone(report['shortage_recovery_s'])

    def test_detector_causality(self):
        sample = [7.5]*3601
        sample[28] = 7.
        sample[30] = 7.44
        sample[60] = 7.40
        sample[3600] = 7.
        self.assertEqual(a.alarms(sample),{30})


@unittest.skipUnless((a.TRIAL/'report.json').exists(), 'Requires acquisition archives')
class Archived(unittest.TestCase):
    def test_release_source_and_variant(self):
        current, prior, sources = a.bindings()
        self.assertEqual(len(current['results']),36)
        self.assertEqual(prior['attempted'],48)
        self.assertEqual(sources['changed'],['src/hydsolver.c'])
        self.assertEqual([x['tracked'] for x in sources['releases'].values()],[138,143])
        self.assertEqual(sources['file_version'],20012)
        self.assertFalse(sources['independent_rebuild'])

    def test_end_to_end_archive(self):
        r = a.audit()
        self.assertTrue(r['verified'])
        self.assertFalse(r['physical_service_validity_established'])
        self.assertIsNone(r['formal_rank'])
        self.assertEqual(r['complete_pairs'],54)
        self.assertEqual(r['observed_iterations_different'],0)
        self.assertEqual(r['changed_service_endpoints'],0)
        self.assertLess(r['max_service_abi_delta_L'],.001)
        self.assertEqual(r['summary']['installed/api_1e-8']['warning_arms'],10)
        self.assertEqual(r['summary']['installed/api_1e-8']['incomplete_pairs'],6)
        for level, n in [('1e-4',3614),('1e-5',890)]:
            self.assertEqual(r['summary']['original_22/'+level]['outside'],n)
            self.assertEqual(r['summary']['min_two_22/'+level]['outside'],0)
            self.assertEqual(r['summary']['original_23/'+level]['outside'],77)
            self.assertEqual(r['summary']['original_23/'+level]['above_23_qtol'],0)
        original = r['results']['original_22/1e-4']['litres_downstream']['service']
        fixed = r['results']['min_two_22/1e-4']['litres_downstream']['service']
        published = r['results']['original_23/1e-4']['litres_downstream']['service']
        self.assertEqual([s['first_bin'] for s in (original,fixed,published)],[1270,1040,1040])
        self.assertEqual([s['active_s'] for s in (original,fixed,published)],[340,574,574])


if __name__=='__main__':
    unittest.main()
