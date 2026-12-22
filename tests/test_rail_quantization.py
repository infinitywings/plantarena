"""Negative controls and measured regressions for the rail rounding diagnostic."""
from __future__ import annotations

import ast
import copy
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import review_rail_quantization as q


class NumericalRules(unittest.TestCase):
    def test_invalid_model(self):
        for count in (-1,0,True,1.5):
            with self.subTest(count=count),self.assertRaises(ValueError):
                q.additions(-1.,.01,count)
        with self.assertRaises(ValueError):
            q.additions(-1.,float('inf'),32)

    def test_quantization_can_leave_pose_constant(self):
        y = q.ANCHOR+31*2**-23
        v = -.00013042899081483483
        self.assertEqual(q.additions(y,v,32),y)
        self.assertNotEqual(q.additions(y,v,1),y)
        self.assertNotEqual(q.additions(y,v,16),y)
        self.assertNotEqual(q.additions(y,-.00023,32),y)

    def test_clock_and_terminal_limit(self):
        row = dict(frame=1,steps=1,time_s=1/120,pre=[q.f32(1/120)],post=[q.f32(1/120)],
                   p=[0.,0.,0.],v=[0.,0.,0.],mass_kg=.14)
        q.check_frame(row,1)
        for name,value in [('frame',2),('time_s',.01),('pre',[]),('post',[1/60]),('mass_kg',math.nan)]:
            with self.subTest(name=name),self.assertRaises(ValueError):
                q.check_frame(dict(row,**{name:value}),1)

    def test_bounds_do_not_promote_short_pass(self):
        tests = q.bounds(.14,-.00013043,{'short':149.6,'full':900.,'extended':10800.})
        self.assertLess(tests['trapezoid_zero_disturbance_bound_m'],1e-6)
        self.assertAlmostEqual(tests['alpha'],.14/(.14+100/120))
        small,large,longest = tests['durations'].values()
        self.assertEqual(small['post_clearance_steps'],14400)
        self.assertEqual(large['post_clearance_steps'],104448)
        self.assertEqual(longest['post_clearance_steps'],1292448)
        self.assertLess(small['example_40uN_bias_asymptotic_drift_m'],.002)
        self.assertGreater(large['example_40uN_bias_asymptotic_drift_m'],.002)
        self.assertLess(longest['constant_pose_mean_bias_limit_m_s'],2e-7)

    def test_no_runtime_or_state_access(self):
        tree = ast.parse(Path(q.__file__).read_bytes())
        for node in ast.walk(tree):
            if isinstance(node,ast.Import):
                self.assertTrue(all(mod.name in sys.stdlib_module_names for mod in node.names))
            if isinstance(node,ast.ImportFrom):
                self.assertIn(node.module,sys.stdlib_module_names)
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute):
                self.assertFalse(node.func.attr.startswith(('set_world_pose','set_velocity','set_joint',
                                                            'apply_force','apply_torque')))

    def test_open_recurrence_does_not_read_future_poses(self):
        first=dict(p=[0.,q.ANCHOR,0.],v=[0.,0.,0.],target=0.)
        rows = [copy.deepcopy(first) for _ in range(254)]
        commands = [dict(mass_kg=.12,target=0.) for _ in range(253)]
        saved = copy.deepcopy(rows)
        original = q.predict(rows,commands,True)
        self.assertEqual(saved,rows)
        rows[23]['p'][1]=0.
        rows[23]['v'][1]=1.
        changed=q.predict(rows,commands,True)
        self.assertEqual(original['samples'],changed['samples'])
        self.assertEqual(changed['first_different_y_frame'],23)
        self.assertEqual(changed['count_different_positions'],1)


@unittest.skipUnless(q.REFERENCE.is_file(), 'Requires original acquisition host')
class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=q.audit()

    def test_motion_control_and_transfer(self):
        r = self.report
        cases = r['observed_endpoint_conditioned']
        self.assertEqual([i for i,row in cases.items() if row['matched']==q.SHORT],[32])
        self.assertEqual(cases[32]['matched_travel'],600)
        self.assertEqual(cases[32]['max_error_m'],0.)
        self.assertEqual(cases[1]['matched_travel'],18)
        self.assertEqual(cases[31]['matched_travel'],85)
        self.assertEqual(cases[33]['matched_travel'],84)
        isolated=r['controls']['rail01_point']
        joint=r['controls']['plant01_joint']
        self.assertEqual(isolated[32]['matched_travel'],325)
        self.assertEqual(isolated[16]['matched_travel'],600)
        self.assertEqual(joint[32]['matched_travel'],78)

    def test_signed_error_preserved(self):
        row = self.report['measured']
        self.assertEqual(row['constant_endpoints'],66049)
        self.assertEqual(row['net_y_m'],0.)
        self.assertEqual(row['first_exceedance'],5393)
        self.assertEqual(row['offset_ulps'],31)
        self.assertAlmostEqual(row['signed_right_m'],-.07178811654454109)
        self.assertFalse(row['passed'])
        self.assertFalse(self.report['accepted'])
        self.assertIsNone(self.report['formal_rank'])

    def test_alternative_is_model_only(self):
        baseline = self.report['model_only']['control']
        variant = self.report['model_only']['band']
        self.assertEqual(baseline['count_different_positions'],0)
        self.assertLess(baseline['peak_velocity_delta_m_s'],1e-11)
        self.assertEqual(variant['first_different_y_frame'],232)
        self.assertNotEqual(variant['count_different_positions'],0)
        self.assertEqual(variant['samples']['3552']['v_m_s'],0.)
        self.assertLess(variant['samples']['3552']['position_error_m'],1e-5)


if __name__=='__main__':
    unittest.main()
