"""Admission of M1e-a revision 14 (docs/scenarios/S1_M1EA_D3_FEEDFORWARD_20261205_EN.md section 9): the optional S1 flag
s1_campaign.flags.ros2_arm_velocity_feedforward, the S1 plan v4 that pins it, and the coupled-run launcher switch."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from sim.materialflow import s1_campaign as s1

ROOT = Path(__file__).resolve().parents[1]
load = lambda name: json.loads((ROOT / name).read_text(encoding='utf-8'))
source = lambda name: (ROOT / name).read_text(encoding='utf-8')
PLAN = 'configs/design/robot_packaging_native_line_hfix_s1_v{}.json'
V4 = PLAN.format(4)
KEY = 'ros2_arm_velocity_feedforward'


def run_args(plan, **over):
    """The pinned arguments of an S1 plan, with the revision-14 flag as the run sets it."""
    c = plan['s1_campaign'];a = dict(c['control'], **{k: ROOT / v for k, v in c['profiles'].items()})
    a.update({k: c['flags'][k] for k in s1.FLAG_ARGUMENTS});a[KEY] = False;a.update(over)
    return SimpleNamespace(**a)


class OptionalFlag(unittest.TestCase):
    def test_frozen_flag_tuple_is_unchanged_and_the_key_is_optional(self):
        self.assertEqual(s1.FLAG_ARGUMENTS, ('surface_rest_off', 'scrap_tray_exchange', 'arm_velocity_feedforward'))
        self.assertEqual(s1.OPTIONAL_FLAG_ARGUMENTS, (KEY,))

    def test_earlier_s1_plans_do_not_name_it_and_refuse_the_flag(self):
        for v in (1, 2, 3):
            plan = load(PLAN.format(v))
            self.assertNotIn(KEY, plan['s1_campaign']['flags'])
            s1.check_s1_plan(plan)
            if v > 1:  # v1 is refused for its join rule elsewhere; the profile pins are what is judged here
                self.assertEqual(s1.check_profiles(plan, run_args(plan), ROOT)['declaration'], s1.S1_DECLARATION)
            with self.assertRaisesRegex(ValueError, '--ros2-arm-velocity-feedforward to False'):
                s1.check_profiles(plan, run_args(plan, **{KEY: True}), ROOT)

    def test_args_without_the_attribute_are_pinned_off(self):
        plan = load(PLAN.format(3));a = run_args(plan);del a.__dict__[KEY]
        self.assertEqual(s1.check_profiles(plan, a, ROOT)['declaration'], s1.S1_DECLARATION)

    def test_non_boolean_or_unknown_flags_are_refused(self):
        for bad in ({KEY: 'true'}, {KEY: 1}, {'some_other_flag': True}):
            plan = load(V4);plan['s1_campaign']['flags'].update(bad)
            if KEY in bad:plan['s1_campaign']['flags'][KEY] = bad[KEY]
            with self.assertRaises(ValueError, msg=str(bad)):s1.check_s1_plan(plan)
        plan = load(V4);del plan['s1_campaign']['flags']['arm_velocity_feedforward']
        with self.assertRaises(ValueError):s1.check_s1_plan(plan)


class PlanV4(unittest.TestCase):
    def test_v4_is_v3_plus_the_pin(self):
        v3, v4 = load(PLAN.format(3)), load(V4)
        self.assertEqual({k for k in set(v3) | set(v4) if v3.get(k) != v4.get(k)}, {'id', 'lineage', 's1_campaign'})
        a, b = copy.deepcopy(v3['s1_campaign']), copy.deepcopy(v4['s1_campaign'])
        self.assertIs(b['flags'].pop(KEY), True);self.assertEqual(a, b)
        self.assertEqual(v4['id'], 'robot_packaging_native_line_hfix_s1_v4')
        self.assertIs(v4['s1_campaign']['flags']['arm_velocity_feedforward'], False)

    def test_v4_passes_the_s1_checks_and_pins_the_flag_on(self):
        v4 = load(V4)
        self.assertEqual(s1.check_s1_plan(v4)['declaration'], s1.S1_DECLARATION)
        self.assertEqual(s1.horizon_caps(v4), (s1.S1_MAXIMUM_SIM_S, s1.S1_MAXIMUM_WALL_S))
        self.assertEqual(s1.check_batch_coupling(v4), 'first_batch')
        self.assertEqual(s1.check_profiles(v4, run_args(v4, **{KEY: True}), ROOT)['declaration'], s1.S1_DECLARATION)
        with self.assertRaisesRegex(ValueError, '--ros2-arm-velocity-feedforward to True'):
            s1.check_profiles(v4, run_args(v4), ROOT)
        with self.assertRaises(ValueError):  # the native feedforward stays pinned off
            s1.check_profiles(v4, run_args(v4, **{KEY: True, 'arm_velocity_feedforward': True}), ROOT)

    def test_frozen_plans_are_untouched(self):
        for v in (1, 2, 3):
            self.assertEqual(load(PLAN.format(v))['id'], f'robot_packaging_native_line_hfix_s1_v{v}')


class Driver(unittest.TestCase):
    def test_s1_refusal_follows_the_pin(self):
        s = source('sim/materialflow/native_robot_cycle.py')
        check = s.index('s1_plan=s1_campaign.check_profiles(plan,args,ROOT)')
        guard = s.index("if s1_plan is not None and s1_plan['flags'].get('ros2_arm_velocity_feedforward') is not True:raise ValueError(")
        self.assertLess(check, guard)
        self.assertNotIn("if s1_campaign.is_s1_plan(plan):raise ValueError('The ROS 2 arm velocity feedforward is development only", s)


class CoupledLauncher(unittest.TestCase):
    def test_feedforward_switch_is_opt_in(self):
        s = source('setup/launch_m1ea_20261204.ps1')
        # Revision 15 and the completion run appended opt-in parameters after -Feedforward.
        self.assertIn("[string]$Readers='',[switch]$Feedforward,", s)
        self.assertIn("if ($Feedforward) { $Common += '--ros2-arm-velocity-feedforward' }", s)
        common = s.split('$Common=@(')[1].split("'--cell-plc-build',$B)")[0]
        self.assertNotIn('feedforward', common)  # the default argument list is the earlier one
        self.assertIn("'--plan','configs/design/robot_packaging_native_line_hfix_s1_dev1.json'", common)
        self.assertNotIn('s1_campaign', load('configs/design/robot_packaging_native_line_hfix_s1_dev1.json'))
        self.assertIn('setup/diag_d3_feedforward.py $C --readback "$R/filled_grip_readback.json"', s)

    def test_wall_limit_defaults_to_the_earlier_values(self):
        # M1e-a completion run: -MaxWallS defaults to 36000 (wrapper timeout 39000), -MinFreeGB to no check.
        s = source('setup/launch_m1ea_20261204.ps1')
        self.assertIn('[double]$MaxWallS=36000,[double]$MinFreeGB=0)', s)
        self.assertIn("'--maximum-wall-s',[string]$MaxWallS,", s)
        self.assertIn('--wall-timeout-s ([string]($MaxWallS+3000))', s)
        self.assertNotIn("'--maximum-wall-s','36000'", s)


if __name__ == '__main__':
    unittest.main()
