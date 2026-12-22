"""Arithmetic and failure-preservation tests for the archived wet ledger."""
from pathlib import Path
import importlib.util
import os
import unittest

SCRIPT=Path(__file__).resolve().parents[1]/'setup/review_wet_release.py'
spec=importlib.util.spec_from_file_location('release',SCRIPT)
r=importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)


class Ledgers(unittest.TestCase):
    def test_ownership(self):
        graph=r.zones()
        names=[n for z in graph.values() for n in z['stores']]
        self.assertEqual(len(set(names)),46)
        self.assertEqual(len(names),46)
        self.assertIn('wet.line[1].waterFeed',graph['water']['stores'])
        self.assertIn('wet.line[1].toWaste',graph['reactor1']['stores'])
        self.assertIn('wet.line[2].toReceiver',graph['buffer2']['stores'])
        self.assertIn('wet.line[1].fillB',graph['receiver1']['stores'])
        self.assertEqual(sorted(n for z in graph.values() for n in z['outlets']),
                         sorted([n for z in graph.values() for n in z['inlets']]+r.HEADS))

    def test_control_volumes_and_internal_meter(self):
        graph=r.zones()
        zones=[r.paths(graph[name]) for name in ('buffer1','receiver1')]
        blank={key:0. for z in zones for names in z.values() for key in names}
        p='wet.line[1].'
        sample=dict(blank)
        sample.update({p+'buffer.energy':25,p+'toReceiver.energy':4,p+'buffer.mechanicalExchange':-1,
                       p+'toReceiver.transferredEnthalpy':40,p+'toBuffer.transferredEnthalpy':70,
                       p+'receiver.energy':24,p+'fillA.energy':1,p+'fillA.transferredEnthalpy':15,
                       p+'toBuffer.transferredMass':5,p+'toReceiver.transferredMass':4,
                       p+'buffer.mass':1,p+'receiver.mass':3,p+'fillA.transferredMass':1})
        for z in zones:
            self.assertEqual(r.ledger(sample,blank,z)['J'],0)
            self.assertEqual(r.ledger(sample,blank,z)['kg'],0)
        sample[p+'toReceiver.transferredEnthalpy']+=3
        self.assertEqual([r.ledger(sample,blank,z)['J'] for z in zones],[3,-3])

    def test_admission_and_shaft(self):
        supply=r.paths(r.zones()['stock'],stock=True)
        baseline={name:0. for names in supply.values() for name in names}
        z=dict(baseline)
        z['wet.admittedEnthalpy']=10
        z['wet.stock.pump.work']=2
        z['wet.stock.header.mechanicalExchange']=-.5
        z['wet.stock.raw.energy']=11.5
        self.assertEqual(r.ledger(z,baseline,supply)['J'],0.)
        del z['wet.admittedEnthalpy']
        with self.assertRaises(KeyError):
            r.ledger(z,baseline,supply)

    def test_stationary_outlet_requires_each_channel(self):
        for name in r.block(r.LANES[0],'receiver'):
            with self.subTest(name=name):
                vessel=r.ClosedExit('receiver',1)
                init={n:0. for values in vessel.channels.values() for n in values}
                init.update(dict.fromkeys(vessel.names,0.))
                init[vessel.key+'level']=.02
                init[vessel.key+'mass']=.997
                vessel.add(0,init,init)
                vessel.add(1,dict(init,**{name:1e-29}),init)
                vessel.add(2,init,init)
                self.assertEqual(vessel.result['latest']['tick'],0)
                self.assertEqual(vessel.result['first_outlet_change'],dict(tick=1,fields=[name]))

    def test_midpoint_curvature(self):
        a=r.tank(.002,.002*996)
        b=r.tank(.004,.004*994)
        mid=r.tank(.003,.003*995)
        ratio=(a['U']+b['U']-2*mid['U'])/(.002*996+.004*994-2*.003*995)
        self.assertAlmostEqual(r.curvature(a,b)/ratio,1.,places=10)
        self.assertIsNone(r.curvature(a,a))
        with self.assertRaises(ValueError):
            r.tank(0,1)

    def test_opposite_signed_terms(self):
        first=dict.fromkeys(r.PHASE+r.UTILITY,0.)
        z=dict(first)
        z['rec.condJ']=5
        wet=dict(J=-4,stored_J=-4,outlet_J=0,work_J=0,mechanical_J=0)
        result=r.context(z,first,wet)
        self.assertEqual(result['whole_J'],1)
        self.assertGreater(abs(result['wet_J']),2)
        self.assertGreater(abs(result['phase_J']),2)

    @unittest.skipUnless(os.getenv('PLANTARENA_WET_OBSERVE')=='1','Optional 40,101-row archive replay')
    def test_live05_archive(self):
        out=r.inspect()
        self.assertFalse(out['verified'])
        self.assertEqual(out['first_excess']['wet_J']['tick'],34199)
        self.assertEqual(out['signed_extrema']['wet_J']['tick'],37489)
        self.assertLess(out['maximum_partition_difference']['J'],1.e-7)
        self.assertLess(out['maximum_partition_difference']['kg'],1.e-11)
        crossing=next(a for a in out['records'] if a['tick']==34199)
        self.assertAlmostEqual(crossing['downstream_J'],-1.95339318338)
        self.assertGreater(crossing['totals']['phase_J'],6.)
        windows=out['unchanged_outlet_windows']
        self.assertEqual(windows['receiver1']['first_outlet_change']['tick'],39029)
        self.assertEqual(windows['receiver2']['first_outlet_change']['tick'],38623)
        self.assertEqual(windows['buffer1']['first_outlet_change']['tick'],33690)
        self.assertEqual(windows['buffer2']['first_outlet_change']['tick'],34141)
        for obs in windows.values():
            self.assertLess(obs['peak_state_reconstruction_J'],1e-6)


if __name__=='__main__':
    unittest.main(verbosity=2)
