"""Pre-acquisition checks, using historical physics and a synthetic algebra witness only."""
import ast
import copy
import inspect
import math
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'setup'))
import run_s1_rail_force as rail


def synthetic(cfg, packets):
    # Algebra-only test particle. It validates the review implementation.
    # No PhysX contacts or rendering are modeled here.
    f = rail.compare.f32
    y, speed, mass = rail.MIN_Y, 0., f(.12)
    contents = [0., 0., 0.]
    rows, commands = [], []
    local = rail.base.body_properties(cfg['outer_m'], cfg['wall_m'], cfg['tare_kg'], 0.)[1]
    for n in range(2881):
        target = f(rail.base.displacement(cfg,n))
        if n:
            p, q, v = (rows[-1][k] for k in ('p','q','v'))
            world = rail.point(p,q,local)
            free, force = rail.spring(y, speed, mass, target)
            commands.append(dict(frame=n, p=p, q=q, v=v, com_local=local, world=world, free_N=free, force_N=force))
            speed = f(speed+rail.DT*force/mass)
            y = f(y+rail.DT*speed)
        if n in packets:
            _, delta, rho = packets[n]
            contents = [a+b for a,b in zip(contents,delta)]
            mass, local, _ = rail.base.body_properties(cfg['outer_m'],cfg['wall_m'],cfg['tare_kg'],contents[0],rho)
            mass = f(mass)
        rows.append(dict(p=[3.15,y,.92], q=[1.,0.,0.,0.], v=[0.,speed,0.],
                         drive_readback=[target,0.], mass_kg=mass, contents=contents))
    return rows, commands


class Formula(unittest.TestCase):
    def test_implicit_stationary_and_clipped_forces(self):
        self.assertEqual(rail.spring(rail.MIN_Y, 0., .12, 0.), (0.,0.))
        self.assertEqual(rail.spring(rail.MIN_Y, 0., .12, .27)[1], 15.)
        self.assertEqual(rail.spring(rail.MIN_Y+.27, 0., .12, 0.)[1], -15.)
        for m in (.12, .3757421358990462, .47):
            for v in (-.08, 0., .03):
                with self.subTest(m=m, v=v):
                    x, r = .023, .022
                    F, applied = rail.spring(rail.MIN_Y+x, v, m, r)
                    next_speed = v + rail.DT*F/m
                    self.assertAlmostEqual(F, 5000*(r-x-next_speed/120.)-100*next_speed, places=10)
                    self.assertEqual(applied, rail.compare.f32(F))

    def test_invalid_control_inputs(self):
        for args in [(0.,0.,0.,0.), (0.,float('nan'),.12,0.), (0.,0.,.12,.28),
                     (0.,0.,float('inf'),.2), (0.,0.,True,.2), (0.,0.,.12,-.01)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                rail.spring(*args)

    def test_world_point(self):
        q = [math.sqrt(.5), 0., 0., math.sqrt(.5)]
        p = rail.point([.1,.2,.3], q, [.04,0.,-.01])
        self.assertLess(math.dist(p,[.1,.24,.29]),1e-7)
        with self.assertRaises(ValueError):
            rail.point([0.,0.,0.],[0.,0.,0.,0.],[0.,0.,0.])

    def test_no_kinematic_writes(self):
        tree = ast.parse(inspect.getsource(rail.force_run))
        setters = [n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call)
                   and isinstance(n.func, ast.Attribute) and isinstance(n.func.value,ast.Name)
                   and n.func.value.id == 'body' and n.func.attr.startswith(('set_', 'apply_'))]
        self.assertCountEqual(setters, ['set_masses', 'set_coms', 'set_inertias',
                                       'apply_forces_and_torques_at_pos'])

    def test_no_unlocked_acquisition(self):
        with patch.dict(os.environ, {'S1_RAIL_LOCK_HELD':'0'}), self.assertRaisesRegex(ValueError, 'lock'):
            rail.acquire(ROOT, 'joint', {}, {})

    def test_velocity_integrals_reject_signed_cancellation(self):
        rows = [{'p':[0.,0.,0.], 'v':[0.,0.,0.]} for _ in range(2881)]
        for n,row in enumerate(rows):
            row['p'][1] = min(1.,n/240, max(0.,(2760-n)/360))*.27
        result = rail.compare.consistency(rows)
        self.assertFalse(result['velocity_passed'])
        for leg in result['legs'].values():
            self.assertAlmostEqual(leg['trapezoid_error_m'],.27)


@unittest.skipUnless((rail.PREVIOUS/'frames.jsonl').is_file(), 'Historical acquisition host required')
class Archive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registration, cls.packets = rail.registration()
        cls.cfg = cls.registration['config']
        cls.rows, cls.commands = synthetic(cls.cfg, cls.packets)

    def test_original_hardware_and_wet_ledger(self):
        self.assertEqual(self.registration['arms'], ['joint','point'])
        self.assertEqual(self.registration['solver'], 'TGS')
        original, measured = rail.reader.source(self.cfg)
        self.assertEqual(len(original),150)
        self.assertEqual({k:v[:2] for k,v in self.packets.items()},original)
        self.assertAlmostEqual(measured['delivered_kg_marker_J'][0],.2557421358990462)
        self.assertEqual(self.registration['config']['force_limit_N'],15)
        self.assertEqual(self.registration['config']['damping_N_s_m'],rail.D)
        self.assertEqual(self.registration['config']['stiffness_N_m'],rail.K)

    def test_historical_rejection_preserved(self):
        original, _ = rail.reader.source(self.cfg)
        report = rail.audit_arm(rail.PREVIOUS, 'joint', self.cfg, original, rail.station(self.cfg))
        self.assertTrue(report['baseline_matches'])
        self.assertTrue(report['clocks']['clock_consistent'])
        self.assertFalse(report['velocity']['velocity_passed'])
        self.assertAlmostEqual(report['velocity']['observed']['max_trapezoid_error_m'],
                               .03630801277964413)
        self.assertEqual(report['metrics']['transfer_count'],150)

    def test_scene_diff(self):
        before = rail.scene('joint').splitlines()
        after = rail.scene('point').splitlines()
        diff = [y.strip() for x,y in zip(before,after,strict=True) if x != y]
        self.assertEqual(diff,['float drive:linear:physics:damping = 0',
                               'float drive:linear:physics:stiffness = 0'])

    def test_bounded_one_dof_oracle(self):
        result = rail.check_forces(self.commands, self.rows, self.cfg, self.packets)
        self.assertEqual(result['clipped'],0)
        self.assertTrue(result['impulse_passed'])
        self.assertTrue(rail.compare.consistency(self.rows)['velocity_passed'])
        self.assertLess(result['max_request_N'],.09)
        self.assertGreater(result['max_request_N'],.08)
        self.assertAlmostEqual(self.rows[240]['p'][1],-.75,places=5)
        self.assertAlmostEqual(self.rows[-1]['p'][1],-1.02,places=5)

    def test_reject_mutated_force_and_evidence(self):
        for field, value in [('frame',111), ('free_N',0.), ('world',[0.,0.,0.]),
                             ('force_N',-16.), ('com_local',[0.,0.,0.]), ('v',[0.,0.,0.])]:
            commands = self.commands.copy()
            commands[94] = dict(commands[94], **{field:value})
            with self.subTest(field=field), self.assertRaises(ValueError):
                rail.check_forces(commands, self.rows, self.cfg, self.packets)
        with self.assertRaises(ValueError):
            rail.check_forces(self.commands[:-1], self.rows, self.cfg, self.packets)

    def test_impulse_rejection_even_with_correct_request(self):
        # Inspect an interior endpoint with a changed reported velocity.
        rows = copy.deepcopy(self.rows)
        commands = copy.deepcopy(self.commands)
        rows[98]['v'][1] += .01
        commands[98]['v'] = rows[98]['v']
        commands[98]['free_N'], commands[98]['force_N'] = rail.spring(
            rows[98]['p'][1],rows[98]['v'][1],rows[98]['mass_kg'],rows[99]['drive_readback'][0])
        self.assertFalse(rail.check_forces(commands, rows, self.cfg, self.packets)['impulse_passed'])


if __name__ == '__main__':
    unittest.main()
