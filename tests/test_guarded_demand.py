"""Pressure-law admission tests. The archived runs are read only."""
from copy import deepcopy
from pathlib import Path
import math
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import check_guarded_demand as guard

GUEST=ROOT/'outputs/plantarena_dev5_guest_20261221'
ARCHIVE=ROOT/'docs/evidence/plantarena-controller-20261221/guest_dev5/GUEST-SHA256SUMS'
INDEX='c065dce71adc29128a4bf0103011519a321ddcbc157b1ecca40b3efe7e8b9dbb'
PINS={
    'study2':'998d82748bd5fcbe310c598bab9f3c967a109b5bb06229f9e8ba48b81b97ba29',
    'clean':'b686b5ab920a7181c2a45fff5f90c2229144078bb3285d9f528dcff421ef4642',
}
OUTPUT=ROOT/'docs/evidence/plantarena-controller-20261221/guard01'
REPORTS={'study2':'scheduled01.json','clean':'clean01.json'}


def fixture():
    return [(t,0.,0.) for t in range(3601)]


class PressureLaw(unittest.TestCase):
    def test_clamps_and_dimensions(self):
        for pressure,expected in [(-1.,0.),(0.,0.),(2.,.002),(8.,.004),(9.,.004)]:
            self.assertEqual(guard.law(.004,pressure),expected)
        for request,pressure in [(.004,float('nan')),(.004,float('inf')),(.004,True),
                                 (.001,0.),(.0061,4.),(.004,None),(True,4.),(4.,2.)]:
            with self.assertRaises(ValueError):
                guard.law(request,pressure)

    def test_strict_threshold_and_endpoints(self):
        rows=fixture()
        for t in (0,59,3600):
            rows[t]=(t,0.,.004)
        rows[60]=(60,0.,1e-6)
        self.assertTrue(guard.summarize(rows,.004)['within_tolerance'])
        for t in (60,61,3599):
            rows[t]=(t,0.,math.nextafter(1e-6,math.inf))
        r=guard.summarize(rows,.004)
        self.assertEqual((r['scored_ticks'],r['violations']),(3540,3))
        self.assertEqual(r['violating_half_open_s'],[[60,62],[3599,3600]])
        self.assertEqual(r['peak']['tick'],60)
        self.assertFalse(r['within_tolerance'])

    def test_negative_residual_is_absolute(self):
        rows=fixture()
        rows[90]=(90,8.,.003)
        rows[100]=(100,8.,.005)
        self.assertEqual(guard.summarize(rows,.004)['violations'],2)

    def test_clock_and_nonfinite(self):
        rows=fixture()
        for case in (rows[:-1],rows+[rows[-1]],rows[:150]+rows[151:]):
            with self.assertRaises(ValueError):
                guard.summarize(case,.004)
        for bad in ((59,0.,0.),(60,float('nan'),0.),(60,0.,float('inf')),(60,0.,-1.),(60.,0.,0.)):
            rows[60]=bad
            with self.assertRaises(ValueError):
                guard.summarize(rows,.004)


@unittest.skipUnless((GUEST/'study2/base/pair/case/hydraulic.bin').is_file(),'Requires original guest archives')
class GuestEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.input=GUEST/'study2'
        cls.pair=cls.input/'base/pair'
        cls.binary=(cls.pair/'case/hydraulic.bin').read_bytes()
        cls.record=guard.read(cls.input/'intake.json')
        cls.execution=guard.read(cls.input/'execution.json')

    def test_external_receipts_before_any_readback(self):
        self.assertEqual(guard.digest(ARCHIVE),INDEX)
        external={line.split('  ',1)[1]:line.split('  ',1)[0] for line in ARCHIVE.read_text().splitlines()}
        for label,pin in PINS.items():
            self.assertEqual(external[label+'/receipt.json'],pin)
            self.assertEqual(guard.digest(GUEST/label/'receipt.json'),pin)
        with patch.object(guard,'screen') as screen, patch.object(guard.dev5,'verify') as verifier:
            for pin in (None,'',PINS['clean'],'0'*64):
                with self.assertRaises(ValueError):
                    guard.guard(self.input,pin)
            screen.assert_not_called()
            verifier.assert_not_called()

    def test_cli_will_not_write_inside_analysis(self):
        from types import SimpleNamespace
        for output in (self.input/'receipt.json',self.input/'new-file.json'):
            with self.assertRaises(ValueError):
                guard.main(SimpleNamespace(study=self.input,output=output,receipt_sha256=PINS['study2']))
        self.assertFalse((self.input/'new-file.json').exists())

    def test_retained_bad_pin_cannot_count_as_clean(self):
        refusal=guard.read(OUTPUT/'wrong_receipt01.json')
        self.assertEqual(refusal['status'],'invalid_evidence')
        self.assertFalse(refusal['verified_original'])
        self.assertIsNone(refusal['physical_comparison'])
        self.assertNotIn('original_detector_report',refusal)
        self.assertNotIn('numerical_status',refusal)

    def test_scope_refuses_other_profiles_and_versions(self):
        guard.admission(self.record,self.execution)
        for key,value in [('version','plantarena.intake.water.v2'),('layout','original'),('service','quality')]:
            bad=deepcopy(self.record)
            bad[key]=value
            with self.assertRaises(ValueError):
                guard.admission(bad,self.execution)
        for key,value in [('version','plantarena.intake.water.v2'),('normal_control',1),
                          ('sources',{}),('source','archived_isaac_ros2')]:
            with self.assertRaises(ValueError):
                guard.admission(self.record,{**self.execution,key:value})
        for path,value in [(('manifest','backend'),'water.epanet_typed_reserve@0.5.0'),
                           (('scenario','end_tick'),4000),(('testbed','tick_ns'),500000000),
                           (('scenario','warmup_ticks'),0)]:
            bad=deepcopy(self.record)
            bad['candidates'][0]['profile']['objects'][path[0]][path[1]]=value
            with self.assertRaises(ValueError):
                guard.admission(bad,self.execution)

    def test_native_corruption_and_wrong_arm(self):
        raw=self.binary
        self.assertEqual(len(list(guard.decode(raw,12.,True))),3601)
        for case in (raw[:-4],raw+b'junk'):
            with self.assertRaises(ValueError):
                list(guard.decode(case,12.,True))
        for index,fmt,val in [(-8,'<i',1),(884,'<b',65),(1332,'<i',5),
                              (1556+60*336+16*4,'<f',float('nan')),
                              (1556+3599*336+29*4,'<f',.5),
                              (1556+1800*336+62*4,'<f',2.)]:
            changed=bytearray(raw)
            struct.pack_into(fmt,changed,index,val)
            with self.assertRaises(ValueError):
                list(guard.decode(changed,12.,True))
        for cap,standby in ((12.,False),(8.,True)):
            with self.assertRaises(ValueError):
                list(guard.decode(raw,cap,standby))

    def test_pressure_setting_and_native_warning(self):
        inp=self.pair/'case/hydraulic.inp'
        report=self.pair/'case/hydraulic.rpt'
        expected=guard.Fraction('0.00397')
        with tempfile.TemporaryDirectory() as tmp:
            dst=Path(tmp)/'hydraulic.inp'
            dst.with_suffix('.rpt').write_bytes(report.read_bytes())
            for a,b in [('PDA','DDA'),('8.00','7.90'),('0.5\nEMITTER','0.4\nEMITTER'),
                        ('0.0001','0.001'),('LPS','GPM'),('3.97 ','3.970001 ')]:
                raw=inp.read_text()
                self.assertIn(a,raw)
                dst.write_text(raw.replace(a,b))
                with self.assertRaises(ValueError):
                    guard.input_law(dst,expected)
            dst.write_bytes(inp.read_bytes())
            dst.with_suffix('.rpt').write_text(report.read_text()+'\nWARNING: pressure\n')
            with self.assertRaises(ValueError):
                guard.input_law(dst,expected)

    def test_pinned_standby_withheld_and_clean_undefined(self):
        for name,pin in PINS.items():
            root=GUEST/name
            previous=guard.inventory(root,'receipt.json')
            saved=guard.read(root/'independent.json')
            report=guard.guard(root,pin)
            self.assertEqual(report,guard.read(OUTPUT/REPORTS[name]))
            self.assertEqual(report['original_detector_report'],saved)
            self.assertEqual(report['original_report_sha256'],guard.digest(root/'independent.json'))
            self.assertEqual(guard.inventory(root,'receipt.json'),previous)
            self.assertEqual(report['checked_ticks'],21240)
            self.assertFalse(report['admitted'])
            self.assertIsNone(report['formal_rank'])
            self.assertIsNone(report['physical_comparison'])
            self.assertTrue(report['verified_original'])
            self.assertEqual([c['arms']['reference']['violations'] for c in report['cells']],[0,0,0])
            self.assertTrue(all(c['event_recall'] is None for c in report['cells']))
            if name=='study2':
                self.assertEqual(report['numerical_status'],'withheld')
                self.assertEqual(report['violating_ticks'],937)
                self.assertEqual([c['arms']['case']['violations'] for c in report['cells']],[314,209,414])
                self.assertTrue(all(c['comparison_status']=='withheld_numerical' for c in report['cells']))
                self.assertTrue(all(c['eligible'] for c in saved['cells']))
            else:
                self.assertEqual(report['numerical_status'],'within_tolerance')
                self.assertEqual(report['violating_ticks'],0)
                self.assertTrue(all(c['comparison_status']=='undefined_no_event' and c['original_reasons']==['NO_EVENTS']
                                    for c in report['cells']))
                self.assertTrue(all(c['physical']['first_incremental'] is None and not c['eligible']
                                    for c in saved['cells']))

    def test_invalid_input_never_recomputes_prior_scores(self):
        with patch.object(guard,'decode',side_effect=ValueError('unreadable')),patch.object(guard.dev5,'verify') as replay:
            with self.assertRaisesRegex(ValueError,'unreadable'):
                guard.guard(self.input,PINS['study2'])
            replay.assert_not_called()


if __name__=='__main__':
    unittest.main(verbosity=2)
