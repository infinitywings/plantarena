"""Inverse diagnostics. The original 1301-row readback is opt-in."""
import importlib.util
import os
from pathlib import Path
import unittest

SCRIPT=Path(__file__).resolve().parents[1]/'setup/phase_flash_check.py'
spec=importlib.util.spec_from_file_location('flash',SCRIPT)
flash=importlib.util.module_from_spec(spec)
spec.loader.exec_module(flash)


def quiet_fixture():
    z=dict.fromkeys(flash.KEYS,0.)
    for stem in flash.DRUMS:
        z['rec.'+stem+'Total']=1.
        z['rec.'+stem+'P']=20000.
        z['rec.'+stem+'Vol']=.001
    return [dict(z,time=i/10) for i in range(3)]


class ClosedDwell(unittest.TestCase):
    def test_midpoint_pulse_cannot_hide(self):
        rows=quiet_fixture()
        self.assertEqual(flash.quiet(rows,0,2)['ticks'],3)
        for name in (*flash.FIXED,*flash.ZERO,'wet.recoveryHeat[1]','wet.recoveryHeat[2]'):
            with self.subTest(name=name),self.assertRaises(ValueError):
                z=[dict(y) for y in rows]
                z[1][name]=1e-14
                flash.quiet(z,0,2)

    def test_incomplete_or_repeated(self):
        with self.assertRaises(ValueError):
            flash.quiet(quiet_fixture(),0,3)
        z=quiet_fixture()
        z[1]['time']=z[2]['time']
        with self.assertRaises(ValueError):
            flash.quiet(z,0,2)

    def test_nonfinite_or_unsafe(self):
        for key,value in (('rec.condJ',float('nan')),('rec.evapP',50000),('rec.condVol',1e-6)):
            with self.subTest(key=key),self.assertRaises(ValueError):
                z=quiet_fixture()
                z[1][key]=value
                flash.quiet(z,0,2)

    def test_independent_signs(self):
        estimate=dict(pressure_Pa=2,liquid_m3=.005,temperature_K=308,target_J=90,opening_mass_kg=1,
                      numerical_closure_J=.001,numerical_closure_kg=0.)
        z={'rec.condP':3,'rec.condVol':.006,'rec.condT':307,'rec.condJ':102,'rec.condTotal':.75}
        obs=flash.compare(estimate,z,'cond')
        self.assertEqual(obs['native_inventory_error_J'],12)
        self.assertEqual(obs['pressure_Pa'],-1)
        self.assertAlmostEqual(obs['liquid_m3'],-.001)
        self.assertEqual(obs['temperature_K'],1)
        self.assertEqual(obs['native_inventory_error_kg'],-.25)


class Inversion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sat,cls.solver,cls.metadata=flash.reference()

    def test_known_two_phase_state_and_metal(self):
        p=15000.
        vl=.001
        rl,rv,ul,uv,T=type(self).sat(p)
        mass=rl*vl+rv*(.01-vl)
        energy=ul*rl*vl+uv*rv*(.01-vl)+2*500*(T-273.15)
        estimate=flash.inverse(.01,mass,energy,type(self).sat,type(self).solver)
        self.assertAlmostEqual(estimate['pressure_Pa'],p,places=6)
        self.assertAlmostEqual(estimate['liquid_m3'],vl,places=13)
        self.assertAlmostEqual(estimate['temperature_K'],T,places=9)
        self.assertAlmostEqual(estimate['metal_J'],1000*(T-273.15),places=5)

    def test_invalid_branch_or_failed_closure(self):
        for mass,target in [(1.,-100000.),(1.,4e8),(.00001,300000.),(20.,300000.)]:
            with self.subTest(mass=mass,target=target),self.assertRaises(ValueError):
                flash.inverse(.01,mass,target,type(self).sat,type(self).solver)
        with self.assertRaisesRegex(ValueError,'Unresolved'):
            flash.inverse(.01,1.,250000.,type(self).sat,lambda *a,**k:1000.)

    def test_meter_only_after_opening(self):
        z={'rec.condTotal':1.,'rec.condJ':250000.,'wet.recoveryHeat[2]':-14000.}
        # A pressure, liquid volume or temperature key is intentionally absent.
        a=flash.reconstruct(z,'cond',-15000.,type(self).sat,type(self).solver)
        self.assertEqual(a['target_J'],249000.)
        b=flash.reconstruct(z,'cond',-16000.,type(self).sat,type(self).solver)
        self.assertLess(b['pressure_Pa'],a['pressure_Pa'])
        self.assertLess(b['temperature_K'],a['temperature_K'])

    @unittest.skipUnless(os.getenv('PLANTARENA_WET_OBSERVE')=='1','Optional native.csv')
    def test_observed_dwell(self):
        data=flash.analyze()
        self.assertFalse(data['verified'])
        self.assertEqual(data['closed_dwell']['ticks'],1301)
        self.assertEqual(data['drums']['evap']['predicted_points'],1301)
        final=data['drums']['cond']['selected'][-1]['departures']
        self.assertAlmostEqual(final['pressure_Pa'],-.110222238,places=7)
        self.assertAlmostEqual(final['native_inventory_error_J'],1.712939517,places=6)
        self.assertLess(abs(final['numerical_closure_J']),1e-7)


if __name__=='__main__':
    unittest.main(verbosity=2)
