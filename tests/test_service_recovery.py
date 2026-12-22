"""Falsification of physical and metrological claims in duration comparisons."""
from copy import deepcopy
import os
from pathlib import Path
import runpy
import unittest
from zipfile import ZipFile

from sim.profile_demo import gravity_duration as gd, gravity_duration_physics as physics
from sim.profile_demo import service_recovery as rec

ROOT = Path(__file__).resolve().parents[1]
driver = runpy.run_path(str(ROOT/'setup/observe_duration.py'))
spec = dict(layout='direct',outlets=2,demand_lps='4',capacity_m3=12.,split='equal')


def paired(end=2400):
    return {arm:{t: .0 for t in range(60,end,10)} for arm in gd.ROLES}


class Service(unittest.TestCase):
    def test_each_tap_integrates_before_clipping(self):
        stream = {k: [.002]*2400 for k in ('CUSTOMER','CUSTOMER2')}
        case = deepcopy(stream)
        case['CUSTOMER'][60:70] = [.001, .003]*5
        case['CUSTOMER'][70:80] = [.001]*10
        case['CUSTOMER2'][70:80] = [.003]*10
        got = rec.bins(dict(reference=stream, case=case), spec, 2400)
        self.assertAlmostEqual(got['case'][60], 0.)
        self.assertAlmostEqual(got['case'][70], .01)
        case['CUSTOMER2'][2399] = float('nan')
        with self.assertRaises(ValueError):
            rec.bins(dict(reference=stream, case=case), spec, 2400)

    def test_missing_effect_has_no_recovery_or_alarm_credit(self):
        r = rec.classify(paired(), 2400)
        self.assertIsNone(r['confirmed_absolute_s'])
        self.assertFalse(r['sustained_clear_with_healthy_reference'])
        self.assertIsNone(rec.exposure(r, bytes(2400), True)['above_two_percent'])

    def test_followup_and_dwell_need_complete_intervals(self):
        v = paired()
        v['case'].update({400:.0001, 1800:.0001})
        r = rec.classify(v, 1820)
        self.assertIsNone(r['incremental_clear_s'])
        r = rec.classify(v, 1830)
        self.assertEqual(r['confirmed_absolute_s'], 1830)
        self.assertIsNone(rec.exposure(r, bytes(1830), True)['alarm_s'])
        r = rec.classify(v, 2110)
        active = bytearray(2110)
        active[1810:1816] = bytes([1])*6
        self.assertFalse(rec.exposure(r, active, True)['above_two_percent'])
        active[-1] = 1
        self.assertTrue(rec.exposure(r, active, True)['above_two_percent'])
        self.assertIsNone(rec.exposure(r, active, False)['alarm_s'])
        with self.assertRaises(ValueError):
            rec.exposure(r, active[:-1], True)

    def test_degraded_counterfactual_is_not_clean(self):
        v = paired()
        v['case'][400] = .0001
        for t in range(1800, 2400, 10):
            v['reference'][t] = v['case'][t] = .0003
        r = rec.classify(v, 2400)
        self.assertEqual(r['incremental_clear_s'], 1800)
        self.assertIsNone(r['absolute_clear_s'])
        self.assertEqual(r['clearance_followup'], 'impaired')
        self.assertIsNone(rec.exposure(r, bytes(2400), True)['alarm_s'])
        self.assertFalse(r['sustained_clear_with_healthy_reference'])

    def test_late_relapse_retains_the_measured_window(self):
        v = paired()
        v['case'].update({400:.0001, 2120:.001})
        r = rec.classify(v, 2400)
        self.assertEqual(r['absolute_relapse_s'], [2120])
        self.assertFalse(r['sustained_clear_with_healthy_reference'])
        self.assertEqual(rec.exposure(r, bytes(2400), True)['alarm_s'], 0)

    def test_model_differences_flagged_independently(self):
        r = rec.classify(paired(), 2400)
        compare = driver['compare']
        self.assertFalse(compare(r,r,dict(r,extra_l=.5))['flagged'])
        self.assertTrue(compare(r,r,dict(r,extra_l=.501))['flagged'])
        self.assertTrue(compare(r,r,dict(r,absolute_clear_s=1830))['flagged'])
        with self.assertRaises(ValueError):
            compare(r, dict(r,onset_s=1230), r)

    def test_residual_beyond_first_hour(self):
        residuals = [0.]*(gd.END+1)
        residuals[3600] = residuals[gd.END] = .002
        result = physics.residual(residuals, .001)
        self.assertEqual((result['outside'],result['scored_outside']), (2,1))

    def test_design_preserves_all_primary_trials(self):
        policy = gd.design()
        self.assertEqual((len(policy['cases']),len(policy['rules'])),(24,6))
        self.assertFalse(policy['admitted'])
        self.assertEqual(policy['seconds'],14400)

    @unittest.skipUnless(os.getenv('PLANTARENA_DURATION_ARCHIVE') == '1','Extended archive')
    def test_original_frames_and_timing_bound(self):
        key = 'case_015'
        g = gd.original.Layout(gd.design()['cases'][key])
        with ZipFile(gd.DATA/'elevated01.zip') as z:
            primary = z.read(key+'/case/hydraulic.bin')
        bundle = ROOT/'docs/evidence/plantarena-duration-20261222/raw-part-2.zip'
        with ZipFile(bundle) as z:
            native = z.read(key+'/case/hydraulic.bin')
        result = physics.decode(native, primary, g)
        self.assertEqual(result[2]['reported_pump_duty_pct'],90)
        for at in [56, g.offset-40, g.offset+3600*g.width.size, len(native)-12]:
            changed = bytearray(native)
            changed[at] ^= 1
            with self.assertRaises(ValueError):
                physics.decode(bytes(changed), primary, g)
