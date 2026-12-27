"""Dwell preflight and independent negative controls. No simulator launched."""
import ast
import inspect
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import run_rail_dwell as d


class Rules(unittest.TestCase):
    def test_fixed_window_lengths(self):
        self.assertEqual(d.END-d.CLEAR,14400)
        self.assertEqual(d.WINDOWS['index'],(12,252))
        self.assertEqual(d.WINDOWS['retract'],(2052,2412))
        self.assertEqual(d.WINDOWS['cleared_hold'],(3552,17952))

    def test_deadband_is_symmetric_and_only_held_endpoints(self):
        for target in [0.,d.rail.f32(.27)]:
            for shift in [-11e-6,-9e-6,0.,9e-6,11e-6]:
                y = d.rail.BASE_Y+target+shift
                for held in [False,True]:
                    prior = target if held else .14
                    state = (y,.0002,.14,target,prior)
                    actual = d.request('band',*state)
                    control = d.request('point',*state)
                    with self.subTest(target=target,shift=shift,held=held):
                        expected = abs(shift)<10e-6 and held
                        self.assertIs(actual[2],expected)
                        self.assertFalse(control[2])
                        if expected:
                            self.assertLess(actual[1],0.)
                            self.assertAlmostEqual(actual[0],-.02/(1+d.DT*100/.14))
                        else:
                            self.assertEqual(actual,control)
        self.assertFalse(d.request('band',d.rail.BASE_Y+.13,.1,.12,.13,.13)[2])
        self.assertEqual(d.request('band',d.rail.BASE_Y,0.,.12,.27,.27)[1],15.)

    def test_bad_inputs_and_unlocked_call(self):
        for value in (0.,.11,.5,float('inf'),float('nan'),True):
            with self.subTest(value=value),self.assertRaises(ValueError):
                d.request('point',-1.02,0.,value,0.,0.)
        with patch.dict(os.environ,{'S1_DWELL_LOCK_HELD':'0'}),self.assertRaisesRegex(ValueError,'exclusive'):
            d.acquire(ROOT,'point',{})

    def test_damping_converges_without_kinematic_assignment(self):
        for mass in (.12,.14,.375742,.47):
            speed = -.00013042899081483483
            for _ in range(12):
                _,force,active = d.request('band',-1.0199962854385376,speed,mass,0.,0.)
                self.assertTrue(active)
                self.assertLessEqual(speed*force,0)
                speed += d.DT*force/mass
            self.assertLess(abs(speed),1e-8)
        tree = ast.parse(inspect.getsource(d.acquire_run))
        writes = [node.func.attr for node in ast.walk(tree) if isinstance(node,ast.Call)
                  and isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Name)
                  and node.func.value.id=='body' and node.func.attr.startswith(('apply_','set_'))]
        self.assertCountEqual(writes,['apply_forces_and_torques_at_pos','set_masses','set_coms','set_inertias'])

    def test_prefix_violations_cannot_cancel(self):
        rows = [dict(frame=i,target=0.,p=[0.,0.,0.],v=[0.,.0001 if i<=d.CLEAR+7200 else -.0001,0.])
                for i in range(d.CLEAR,d.END+1)]
        result = d.parked(rows)
        self.assertLess(abs(result['signed_right_m']),1e-12)
        self.assertGreater(result['peak_error_m'],.005)
        self.assertFalse(result['passed'])
        with self.assertRaises(ValueError):
            d.parked(rows[:-1])
        rows[10]['target'] = .01
        with self.assertRaises(ValueError):
            d.parked(rows)


@unittest.skipUnless((d.PLANT/'collector_frames.jsonl').exists(), 'Requires bounded plant02 source')
class Original(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan,cls.inputs,cls.frames = d.definition()
        cls.forces = d.prefix('collector_forces.jsonl')

    def test_scope_and_loading(self):
        self.assertEqual(self.plan['iterations'],[32,8])
        self.assertFalse(self.plan['live_wet'])
        self.assertFalse(self.plan['production_scene'])
        changes = self.inputs['mirrors']
        self.assertEqual(len(changes),245)
        self.assertEqual([n for n,x in changes.items() if x['kind']=='fill'],list(range(252,2041,12)))
        self.assertEqual([n for n,x in changes.items() if x['kind']=='drain'],list(range(2412,3541,12)))
        self.assertEqual(changes[3540]['contents'][0],.02)
        self.assertAlmostEqual(changes[3540]['delta'][0],-.0007421348891623603)
        targets = self.inputs['targets']
        self.assertEqual(len(targets),17953)
        self.assertEqual(targets[:3721],[r['target'] for r in self.frames])
        self.assertEqual(set(targets[2364:]),{0.})

    def test_recompute_all_3720_historical_force_commands(self):
        frames = self.frames
        inputs = self.inputs
        local = d.props(0.,1000.)[1]
        maxima = [0.,0.]
        gaps,bounds = {},{}
        fixed = d.ref.station(d.read(d.ref.base.CONFIG))
        for n,row in enumerate(frames):
            mirror = inputs['mirrors'].get(n)
            bounds = d.ref.reader.check_geometry(row['p'],row['q'],fixed,d.FILL<=n<=d.BACK,bounds,gaps)
            if n:
                old = dict(frames[n-1],mirror=inputs['mirrors'].get(n-1),post_mass_kg=row['mass_kg'])
                cmd = dict(self.forces[n-1],inside=False)
                free,force,inside = d.request('point',cmd['p'][1],cmd['v'][1],cmd['mass_kg'],row['target'],old['target'])
                self.assertEqual((free,force,inside),(cmd['free_N'],cmd['force_N'],False))
                err = d.force_check(cmd,'point',old,row,local)
                leg = int(n>d.BACK)
                maxima[leg] = max(maxima[leg],err or 0.)
            if mirror:
                local = d.props(mirror['contents'][0],mirror['density'])[1]
        self.assertEqual(maxima,[2.127008471575209e-7,3.3172817381910136e-7])

    def test_unmodified_velocity_extrapolation_is_only_an_oracle(self):
        # This deliberately repeated measurement is used only in this test.
        held = self.frames[-1]
        rows = [dict(held,frame=i) for i in range(d.CLEAR,d.END+1)]
        check = d.parked(rows)
        self.assertEqual(check['first_breach'],5393)
        self.assertAlmostEqual(check['peak_error_m'],.015651478897778025)
        self.assertFalse(check['passed'])
        clean = [dict(r,v=[0.,0.,0.]) for r in rows]
        self.assertTrue(d.parked(clean)['passed'])

    def test_readback_rejects_hidden_forces(self):
        n = 3553
        now = self.frames[n]
        prev = dict(self.frames[n-1],mirror=None,post_mass_kg=now['mass_kg'])
        cmd = dict(self.forces[n-1],inside=False)
        com = d.props(.02,self.inputs['mirrors'][3540]['density'])[1]
        self.assertIsNone(d.force_check(cmd,'point',prev,now,com))
        with self.assertRaises(ValueError):
            d.force_check(cmd,'band',prev,now,com)
        f,applied,inside = d.request('band',prev['p'][1],prev['v'][1],prev['mass_kg'],0.,0.)
        cmd.update(free_N=f,force_N=applied,inside=inside)
        self.assertIsNone(d.force_check(cmd,'band',prev,now,com))
        for key,value in [('force_N',-16.),('world',[0.,0.,0.]),('inside',False),('mass_kg',.12)]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                d.force_check(dict(cmd,**{key:value}),'band',prev,now,com)

    def test_stage_changes_limited_to_iteration_settings(self):
        original = d.ref.scene('point')
        settings = ('        int physxRigidBody:solverPositionIterationCount = 32\n'
                    '        int physxRigidBody:solverVelocityIterationCount = 8\n')
        line = '        float physxRigidBody:sleepThreshold = 0\n'
        changed = original.replace(line,line+settings)
        d.verify_stage(changed)
        for wrong in (original,changed.replace('Count = 32','Count = 4'),
                      changed.replace('maxForce = 15','maxForce = 16')):
            with self.assertRaises(ValueError):
                d.verify_stage(wrong)


if __name__=='__main__':
    unittest.main()
