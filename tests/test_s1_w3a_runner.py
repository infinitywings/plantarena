"""Goal 2 M1 W3a: S1 campaign admission (caps, wet provenance, horizon-only rebuild, frozen profiles, plan validity).

docs/scenarios/S1_W3A_RUNNER_CAMPAIGN_20261204_EN.md. No Isaac, no native run: the admission module is pure and the
driver is checked by its source text (it parses arguments and starts Isaac at import).
"""
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest

from sim.materialflow import boundary_supply as bsup
from sim.materialflow import s1_campaign as s1
from sim.materialflow import wet_plc

ROOT = Path(__file__).resolve().parents[1]
S1_PLAN = 'configs/design/robot_packaging_native_line_hfix_s1_v1.json'
load = lambda name: json.loads((ROOT / name).read_text(encoding='utf-8'))
source = lambda name: (ROOT / name).read_text(encoding='utf-8')
EARLIER_PLANS = ('robot_packaging_native_line_v1', 'robot_packaging_native_line_v2', 'robot_packaging_native_line_v3',
                 'robot_packaging_native_line_dual_v1', 'robot_packaging_native_line_hfix_v1', 'robot_packaging_commissioning_v3')


def s1_args(**over):
    plan = load(S1_PLAN)['s1_campaign']
    a = dict(plan['control'], **{k: ROOT / v for k, v in plan['profiles'].items()}, **plan['flags'])
    a.update(over)
    return SimpleNamespace(**a)


class Caps(unittest.TestCase):
    def test_every_earlier_plan_keeps_the_historical_caps(self):
        for name in EARLIER_PLANS:
            plan = load(f'configs/design/{name}.json')
            self.assertEqual(s1.horizon_caps(plan), (3600., 36000.), name)
            s1.check_horizon(3600, 36000, 4, plan)
            for sim_s, wall_s in ((3600.5, 36000), (3600, 36001), (10800, 129600), (0, 100)):
                with self.assertRaisesRegex(ValueError, 'Predeclare bounded'):
                    s1.check_horizon(sim_s, wall_s, 4, plan)

    def test_a_development_run_may_raise_only_the_wall_cap(self):
        # M1e-a completion run: --development-unadmitted on a plan that is not an S1 plan admits wall up to 64,800 s.
        for name in (*EARLIER_PLANS, 'robot_packaging_native_line_hfix_s1_dev1'):
            plan = load(f'configs/design/{name}.json')
            self.assertEqual(s1.horizon_caps(plan, development_unadmitted=True), (3600., 64800.), name)
            s1.check_horizon(3600, 64800, 20, plan, development_unadmitted=True)
            for sim_s, wall_s in ((3600.5, 36000), (3600, 64801), (10800, 129600)):
                with self.assertRaisesRegex(ValueError, 'Predeclare bounded'):
                    s1.check_horizon(sim_s, wall_s, 20, plan, development_unadmitted=True)
            with self.assertRaisesRegex(ValueError, 'Predeclare bounded'):
                s1.check_horizon(3600, 64800, 20, plan)
        self.assertEqual(s1.horizon_caps(load(S1_PLAN), development_unadmitted=True), (10800., 129600.))

    def test_s1_plan_raises_the_caps_to_the_declared_values_only(self):
        plan = load(S1_PLAN)
        self.assertEqual(s1.horizon_caps(plan), (10800., 129600.))
        s1.check_horizon(10800, 129600, 56, plan)
        for sim_s, wall_s, orders in ((10800.1, 129600, 56), (10800, 129601, 56), (10800, 129600, 0)):
            with self.assertRaises(ValueError):
                s1.check_horizon(sim_s, wall_s, orders, plan)

    def test_an_incomplete_s1_declaration_is_refused_not_downgraded(self):
        base = load(S1_PLAN)
        cases = {
            'declaration': lambda p: p['s1_campaign'].update(declaration='docs/other.md'),
            'caps': lambda p: p['s1_campaign'].update(maximum_simulation_s=14400.),
            'plant': lambda p: p['native_line'].update(steady_local='SLT'),
            'one line': lambda p: p['native_line'].update(lines=p['native_line']['lines'][:1]),
            'no rebuild': lambda p: p['native_line'].pop('qualified_build'),
            'rebuild is the build': lambda p: p['native_line'].update(qualified_build=p['native_line']['build']),
            'control': lambda p: p['s1_campaign']['control'].update(cell_control='python'),
            'profiles': lambda p: p['s1_campaign']['profiles'].pop('grip_hold_lock'),
            'flags': lambda p: p['s1_campaign']['flags'].pop('scrap_tray_exchange'),
        }
        for name, mutate in cases.items():
            plan = copy.deepcopy(base)
            mutate(plan)
            with self.assertRaises(ValueError, msg=name):
                s1.horizon_caps(plan)

    def test_a_campaign_rebuild_is_declared_for_s1_plans_only(self):
        plan = load('configs/design/robot_packaging_native_line_hfix_v1.json')
        plan['native_line']['qualified_build'] = 'outputs/rq_hfix_20261130/dual_build_v1'
        with self.assertRaisesRegex(ValueError, 'S1 campaign plans only'):
            s1.admitted_build(plan, ROOT, None)
        self.assertEqual(s1.admitted_build(load('configs/design/robot_packaging_native_line_hfix_v1.json'), ROOT, None),
                         'outputs/rq_hfix_20261130/dual_build_v1')

    def test_the_build_must_cover_the_latest_join_plus_the_isaac_horizon(self):
        plan = load(S1_PLAN)
        self.assertEqual(s1.required_join_s(plan, 10800), 14800.)
        self.assertLess(7200, s1.required_join_s(plan, 10800))  # the qualified 7,200 s build does not


class Provenance(unittest.TestCase):
    def test_earlier_plant_identities_keep_the_single_model_entry(self):
        for name in EARLIER_PLANS:
            plan = load(f'configs/design/{name}.json')
            if plan.get('native_line', {}).get('steady_local') != 'SLT-HFIX':
                self.assertEqual(s1.wet_model_sources(plan), ('models/materialflow/CPSWetThermal.mo',), name)

    def test_hfix_plans_name_the_hfix_closure_the_build_compiles(self):
        closure = ('models/materialflow/CPSWetThermal.mo', 'models/materialflow/CPSWetSmoothCheck.mo',
                   'models/materialflow/CPSWetSmoothFriction.mo', 'models/materialflow/CPSWetThermalSLM.mo',
                   'models/materialflow/CPSWetHFix.mo')
        for name in (S1_PLAN, 'configs/design/robot_packaging_native_line_hfix_v1.json'):
            self.assertEqual(set(s1.wet_model_sources(load(name))), set(closure))
        # The build wrapper adds exactly these files for a CPSWetHFix model.
        m = re.search(r"if model.startswith\('CPSWetHFix\.'\).*?\n.*?for name in \[(.*?)\]:", source('setup/build_native_io_bounded.py'), re.S)
        self.assertEqual({'models/materialflow/' + x.strip(" '") for x in m.group(1).split(',')}, set(closure))
        self.assertTrue(all((ROOT / n).is_file() for n in closure))

    def test_driver_hashes_the_plan_model_sources(self):
        s = source('sim/materialflow/native_robot_cycle.py')
        self.assertIn("ROOT/'sim/materialflow/recipe_plc.py',*[ROOT/n for n in s1_campaign.wet_model_sources(plan)]] if native_line else", s)
        self.assertNotIn("ROOT/'models/materialflow/CPSWetThermal.mo'] if native_line else", s)
        self.assertIn('s1_campaign.check_build_sources(plan,ROOT,built)', s)
        self.assertIn("p=ROOT/'sim/materialflow/s1_campaign.py';sources.append(p)", s)

    def test_source_match_tolerates_only_line_endings(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'm.mo'
            lf = b'model M\n  Real x;\nend M;\n'
            built = hashlib.sha256(lf).hexdigest()
            p.write_bytes(lf.replace(b'\n', b'\r\n'))
            self.assertTrue(s1.source_matches(p, built))
            p.write_bytes(lf.replace(b'x', b'y'))
            self.assertFalse(s1.source_matches(p, built))


def receipt(horizon, **over):
    r = {'status': 'terminal', 'exit_code': 0, 'model': 'CPSWetHFix.DualFillingLineInputSLT', 'horizon_s': horizon,
         'scope': 'native input fixture build/reference only', 'whole_testbed_qualified': False,
         'source_sha256': {'models/materialflow/CPSWetHFix.mo': 'a'},
         'command': ['/opt/py', '/mnt/x/setup/build_processnet.py', '--output', f'/mnt/x/b{horizon}', '--model', 'M',
                     '--seconds', str(horizon), '--tolerance', '1e-09', '--build-native', '--extra-source', '/mnt/x/models/A.mo']}
    r.update(over)
    return r


def manifest(**over):
    m = {'passed': True, 'model': 'M', 'source_sha256': {'x': 'a'}, 'compiler': 'omc 1.27.1', 'simulation_flags': ['-s', 'dassl']}
    m.update(over)
    return m


class HorizonOnlyRebuild(unittest.TestCase):
    def test_same_build_with_a_longer_horizon_is_admitted(self):
        self.assertEqual(s1.horizon_only_difference(receipt(7200), manifest(), receipt(18000), manifest(wall_s=57.5)), [])

    def test_any_other_difference_is_named(self):
        q, qm = receipt(7200), manifest()
        self.assertIn('receipt source_sha256', s1.horizon_only_difference(
            q, qm, receipt(18000, source_sha256={'models/materialflow/CPSWetHFix.mo': 'b'}), manifest()))
        tol = receipt(18000)
        tol['command'][tol['command'].index('--tolerance') + 1] = '1e-06'
        self.assertEqual(s1.horizon_only_difference(q, qm, tol, manifest()), ['command --tolerance'])
        self.assertIn('manifest compiler', s1.horizon_only_difference(q, qm, receipt(18000), manifest(compiler='omc 1.26')))
        self.assertIn('campaign horizon is not longer than the qualified horizon',
                      s1.horizon_only_difference(q, qm, receipt(7200), manifest()))
        self.assertIn('campaign build did not end terminal with exit 0',
                      s1.horizon_only_difference(q, qm, receipt(18000, exit_code=1), manifest()))
        self.assertIn('a build manifest is not passed', s1.horizon_only_difference(q, qm, receipt(18000), manifest(passed=False)))

    @unittest.skipUnless((ROOT / 'outputs/rq_hfix_20261204/dual_build_v2/manifest.json').is_file()
                         and (ROOT / 'outputs/rq_hfix_20261130/dual_build_v1/manifest.json').is_file(), 'builds not present')
    def test_stored_campaign_build_is_admitted(self):
        plan = load(S1_PLAN)
        self.assertEqual(s1.admitted_build(plan, ROOT, None), 'outputs/rq_hfix_20261130/dual_build_v1')
        built, _ = s1.load_build(ROOT, plan['native_line']['build'])
        self.assertGreaterEqual(built['horizon_s'], s1.required_join_s(plan, 10800))
        s1.check_build_sources(plan, ROOT, built)

    def test_receipt_summary_is_committed_and_path_clean(self):
        name = 'docs/evidence/s1-w3a-20261204/dual_build_v2_receipt_summary.json'
        text = source(name)
        self.assertNotIn('Users', text)
        d = json.loads(text)
        self.assertEqual((d['receipt']['horizon_s'], d['qualified_receipt']['horizon_s'], d['admitted']), (18000, 7200, True))
        self.assertTrue(d['source_sha256_equal_to_qualified'] and d['variable_filter_equal_to_qualified'])
        self.assertEqual(d['manifest_keys_differing'], ['artifact_sha256', 'runtime_members', 'wall_s'])


class BuildWrapper(unittest.TestCase):
    def test_campaign_horizon_is_gated_to_the_dual_hfix_plant(self):
        s = source('setup/build_native_io_bounded.py')
        self.assertIn("p.add_argument('--campaign-horizon',action='store_true'", s)
        self.assertIn("if a.campaign_horizon and a.profile!='filling-slt-hfix-dual-input':raise ValueError", s)
        self.assertIn('longest=18000 if a.campaign_horizon else 7200', s)
        self.assertIn('not (a.seconds and 30<=a.seconds<=longest)', s)


class FrozenProfiles(unittest.TestCase):
    def test_the_pinned_run_is_admitted(self):
        self.assertEqual(s1.check_profiles(load(S1_PLAN), s1_args(), ROOT)['declaration'], s1.S1_DECLARATION)

    def test_any_other_profile_flag_or_control_is_refused(self):
        plan = load(S1_PLAN)
        for over in ({'unload_profile': ROOT / 'configs/design/robot_unloading_v2.json'}, {'boundary_supply': None},
                     {'grip_hold_lock': ROOT / 'configs/design/grip_hold_lock_v1.json'}, {'surface_rest_off': False},
                     {'arm_velocity_feedforward': True}, {'cell_control': 'plc_dry'}, {'dose_coupling': False},
                     {'robot_jobs': 'adapter'}, {'robot_control': 'native_motor_targets'}):
            with self.assertRaises(ValueError, msg=str(over)):
                s1.check_profiles(plan, s1_args(**over), ROOT)

    def test_non_s1_plans_are_not_pinned(self):
        self.assertIsNone(s1.check_profiles(load('configs/design/robot_packaging_native_line_hfix_v1.json'),
                                            s1_args(cell_control='python'), ROOT))

    def test_pins_are_the_frozen_g0_tuple(self):
        s = load(S1_PLAN)['s1_campaign']
        unload = load(s['profiles']['unload_profile'])
        self.assertEqual(unload['outbound_profile'], 'configs/design/outbound_receiving_v4.json')
        self.assertIsNotNone(load(unload['outbound_profile']).get('boundary_collection'))
        self.assertEqual(load(s['profiles']['inspection_profile'])['maximum_recoverable_lid_offset_y_m'], .0016)
        self.assertEqual(s['flags'], {'surface_rest_off': True, 'scrap_tray_exchange': True, 'arm_velocity_feedforward': False})
        for path in s['profiles'].values():
            self.assertTrue((ROOT / path).is_file(), path)


class S1Plan(unittest.TestCase):
    def test_lineage_changes_only_the_campaign_keys(self):
        old, new = load('configs/design/robot_packaging_native_line_hfix_v1.json'), load(S1_PLAN)
        self.assertEqual({k for k in set(old) | set(new) if old.get(k) != new.get(k)},
                         {'id', 'lineage', 'maximum_simulation_s', 'maximum_wall_s', 'native_line', 's1_campaign'})
        a, b = old['native_line'], new['native_line']
        self.assertEqual({k for k in set(a) | set(b) if a.get(k) != b.get(k)},
                         {'build', 'qualified_build', 'lines', 'join_rule', 'basis'})
        self.assertEqual(b['lines'], [{'program': 'R1,CIP,R2', 'start_s': 2.0}, {'program': 'R2,CIP,R1', 'start_s': 60.0}])
        self.assertEqual(new['capper_plan'], 'configs/design/capping_commissioning_v3.json')

    def test_programmes_fit_the_wet_plc_step_words(self):
        cfg = wet_plc.config({'n_lines': 2, 'lines': load(S1_PLAN)['native_line']['lines']})
        self.assertEqual(cfg['steps'], [1 | 3 << 4 | 2 << 8, 2 | 3 << 4 | 1 << 8])

    def test_demand_and_supply_counts(self):
        s = load(S1_PLAN)['s1_campaign']
        self.assertEqual(s['order_count'], math.ceil(s['demand_packages_per_h'] * s['campaign_simulation_s'] / 3600))
        per_lane = s['order_count'] // 2
        supply = bsup.load_profile(ROOT / s['profiles']['boundary_supply'])
        cap, plan = load('configs/design/capping_commissioning_v3.json'), load(S1_PLAN)
        for L in plan['lanes']:
            bodies = plan['bodies_per_lane'] + supply['container_ingress']['external_stock_per_lane'][L]
            lids = cap['lids_per_lane'] + supply['lid_refill']['pool_per_lane'][L]
            self.assertGreaterEqual(bodies, per_lane)
            self.assertGreaterEqual(lids, per_lane)
            self.assertEqual((bodies, lids), (s['supply_counts']['bodies_per_lane']['total'], s['supply_counts']['lids_per_lane']['total']))
            bsup.body_pool_ids(L, plan['bodies_per_lane'], supply['container_ingress']['external_stock_per_lane'][L])  # <= 998

    def test_supply_profile_changes_only_the_counts(self):
        old, new = load('configs/design/boundary_supply_v1.json'), load('configs/design/boundary_supply_s1_v1.json')
        self.assertEqual({k for k in set(old) | set(new) if old.get(k) != new.get(k)},
                         {'profile', 'lineage', 'container_ingress', 'lid_refill'})
        for sec, key in (('container_ingress', 'external_stock_per_lane'), ('lid_refill', 'pool_per_lane')):
            self.assertEqual({k for k in old[sec] if old[sec][k] != new[sec][k]}, {key})

    def test_recorded_wet_margins_are_consistent(self):
        w = load(S1_PLAN)['s1_campaign']['wet_margins']
        for k in ('water_kg', 'stock_kg'):
            self.assertAlmostEqual(w[k]['initial'] - w[k]['used_line_1'] - w[k]['used_line_2'], w[k]['final'], delta=.02)
            self.assertGreater(w[k]['margin'], 0)
        waste = w['waste_kg_per_line']
        self.assertAlmostEqual(waste['high_alarm'] - waste['final_line_1'], waste['margin_line_1'], places=6)
        self.assertLess(w['receiver_kg_per_line']['whole_programme_before_join_line_1'], w['receiver_kg_per_line']['high_alarm'])
        for L in 'AB':
            self.assertGreaterEqual(w['packages_per_lane_from_product'][L], w['packages_per_lane_from_product']['demand'])


class BatchCoupling(unittest.TestCase):
    def test_multi_batch_programmes_are_refused_until_a_per_batch_join_exists(self):
        self.assertEqual(s1.SUPPORTED_JOIN_RULES, ('first_batch',))  # W3b; v1 declares no release hold and stays refused
        with self.assertRaisesRegex(ValueError, 'per-batch join'):
            s1.check_batch_coupling(load(S1_PLAN))
        for name in EARLIER_PLANS:
            self.assertIsNone(s1.check_batch_coupling(load(f'configs/design/{name}.json')), name)
        self.assertEqual(s1.product_batches('R1,CIP,R2'), 2)
        self.assertEqual(s1.product_batches('R1'), 1)

    def test_driver_order(self):
        s = source('sim/materialflow/native_robot_cycle.py')
        self.assertNotIn('maximum_sim_s<=3600', s)
        self.assertIn('s1_caps=s1_campaign.check_horizon(args.maximum_sim_s,args.maximum_wall_s,args.order_count,plan,'
                      'development_unadmitted=args.development_unadmitted)', s)
        self.assertIn("endswith(s1_campaign.admitted_build(plan,ROOT,f1_plan['build']))", s)
        # W4 (merged after W3a) lifted the container-ingress refusal and binds a PLC slot on entry instead;
        # the batch refusal comes after the manifest, before Isaac.
        self.assertNotIn('if dry_mode and any(stock.values()):', s)
        self.assertIn('dry_loop.bind_entry(L,uid)', s)
        i, j, k = s.index("write('manifest.json',manifest)"), s.index('s1_campaign.check_batch_coupling(plan)'), s.index('from isaacsim import SimulationApp')
        self.assertLess(i, j)
        self.assertLess(j, k)


if __name__ == '__main__':
    unittest.main()
