"""Readback controls for the local PDA convergence patch, no solver calls."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'setup'))
import audit_pda_limit as audit


class Controls(unittest.TestCase):
    def test_only_convergence_can_change(self):
        before = (b'const double QTOL = 0.0001;\n'
                  b'if (fabs(q - hyd->DemandFlow[i]) > QTOL)\n'
                  b'if (hyd->DemandFlow[i] + QTOL < hyd->FullDemand[i])\n')
        after = before.replace(b'> QTOL)', b'> 1.0e-5)')
        self.assertEqual(audit.change(before,after),2)
        for invalid in (before, after+b' ', after.replace(b'0.0001;',b'0.00001;'),
                        after.replace(b'+ QTOL', b'+ 1.0e-5'),
                        after.replace(b'1.0e-5)',b'1.0e-6)')):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                audit.change(before,invalid)

    def test_null_exposure_undefined(self):
        result = dict(extra_L=.00004,first_bin=None,effect_blocks=0,active_s=0,recovery=1800,
                      shortage_recovery_s=None)
        view = audit.service_view(result,False)
        self.assertEqual(view['extra_L'],.00004)
        self.assertIsNone(view['shortage_recovery_s'])
        self.assertNotIn('recovery',view)
        audit.check_null(view,True)
        for k,value in [('first_bin',360),('effect_blocks',1),('active_s',1),('shortage_recovery_s',1800)]:
            with self.subTest(k=k),self.assertRaises(ValueError):
                audit.check_null(dict(view,**{k:value}),True)
        with self.assertRaises(ValueError):
            audit.check_null(view,False)

    def test_measurement_status_distinct_from_volume(self):
        a = dict(extra_L=12.,first_bin=380,effect_blocks=12,active_s=18,shortage_recovery_s=2050)
        b = dict(a, extra_L=14.,first_bin=370,effect_blocks=13,active_s=18,shortage_recovery_s=2060)
        diff = audit.compare(a,b)
        self.assertEqual(diff['extra_L'],-2.)
        self.assertFalse(diff['same_onset'])
        self.assertFalse(diff['same_affected_blocks'])
        self.assertTrue(diff['same_alarm_overlap'])
        self.assertFalse(diff['same_recovery'])

    def test_guest_role_is_not_an_engine(self):
        self.assertNotEqual(audit.NEW,audit.ALIAS)
        self.assertAlmostEqual(audit.RAW_LIMIT,.00028317)
        self.assertLess(audit.RAW_LIMIT,audit.GUARD)
        self.assertLess(audit.GUARD,audit.versions.QTOL)
        row = audit.service_view(dict(excess_L=16.,onset=850,qualifying_s=2750,active_s=112,
                                      recovery=None),True)
        self.assertEqual(row['effect_blocks'],275)
        self.assertIsNone(row['shortage_recovery_s'])
        audit.check_null(row,False)


@unittest.skipUnless((audit.TRIAL/'report.json').is_file(), 'Requires the original isolated archive')
class Archive(unittest.TestCase):
    def test_alias_binding(self):
        _,_,_,source = audit.provenance()
        self.assertEqual(source['diagnostic'],audit.NEW)
        self.assertEqual(source['driver_selector'],'original_23')
        self.assertNotEqual(source['original_dll'],source['diagnostic_dll'])
        self.assertEqual(source['files'],144)
        self.assertEqual(source['line'],734)
        self.assertFalse(source['independent_rebuild'])

    def test_wrong_binary(self):
        buf = (audit.TRIAL/audit.ALIAS/'1e-4/litres_downstream/case/hydraulic.bin').read_bytes()
        self.assertEqual(len(list(audit.base_rows(buf))),3601)
        changed = bytearray(buf)
        changed[-8] = 1
        for raw in (changed,buf[:-1]):
            with self.assertRaises(ValueError):
                audit.base_rows(raw)

    def test_all_arms(self):
        report = audit.audit()
        self.assertTrue(report['verified'])
        self.assertFalse(report['reported_as_official'])
        self.assertFalse(report['physical_service_validity_established'])
        self.assertIsNone(report['formal_rank'])
        self.assertEqual(report['pairs'],18)
        self.assertEqual(report['below_threshold_pairs'],7)
        self.assertEqual(report['endpoints'],129636)
        self.assertEqual(report['scored_steps'],127440)
        self.assertLess(report['max_direct_L_s'],audit.RAW_LIMIT)
        self.assertLess(report['max_reported_L_s'],audit.GUARD)
        self.assertEqual(report['single_iteration_steps'],71301)
        for key,v in report['contrasts'].items():
            with self.subTest(scope=key):
                self.assertEqual(sum(x for k,x in v.items() if k.startswith('changed_')),0)
        for name,p in report['panels'].items():
            if name.startswith('guest/clean'):
                self.assertEqual(p['service']['extra_L'],0.)
            if 'lower_' in name:
                self.assertIsNone(p['service']['first_bin'])
                self.assertGreater(p['service']['extra_L'],0.)
                self.assertLess(p['service']['extra_L'],.00005)


if __name__=='__main__':
    unittest.main()
