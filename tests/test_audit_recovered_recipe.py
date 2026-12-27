"""Offline controls for the original H-fix recipe and prospective recovery witness."""
from copy import deepcopy
import csv
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('recipe_review',ROOT/'setup/audit_recovered_recipe.py')
r=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(r)
DATA=ROOT/'outputs/plantarena_recovery_20261222'
PLAN=json.loads((ROOT/'configs/design/recovery_wet_control_v1.json').read_bytes())


def rows(folder):
    with (folder/'native.csv').open(newline='') as stream:
        for row in csv.DictReader(stream):
            yield {k:(v=='True' if v in ('True','False') else float(v)) for k,v in row.items()}


def sensors(i=1,**options):
    fields=dict(measuredMixMass=1.6,measuredReactorMass=1.,measuredBufferMass=1.,
                measuredReceiverMass=1.,measuredFraction1=0.,measuredFraction2=0.)
    fields.update(options)
    return {**{f'wet.line[{i}].'+k:v for k,v in fields.items()},
            f'wet.measuredReactorTemperature[{i}]':298.15,f'wet.reactorTemperature[{i}]':298.15,
            f'wet.hot.deliveredHeat[{i}]':0.,f'wet.cold.deliveredHeat[{i}]':0.}


class GuardTests(unittest.TestCase):
    def test_frozen_program_and_clock(self):
        self.assertIsInstance(r.RecipeWitness(PLAN),r.RecipeWitness)
        for part in ('program','gates','clock'):
            altered=deepcopy(PLAN)
            altered[part]=None
            with self.assertRaises(ValueError):
                r.RecipeWitness(altered)
        instance=r.RecipeWitness(PLAN)
        with self.assertRaises(ValueError):
            instance.add({'time':0})
        with self.assertRaises(ValueError):
            instance.report({'stages':[]})

    def test_three_rinses_have_independent_receipts(self):
        line=r._Line(1,PLAN)
        p=line.p
        line.batches=[dict(stock_equivalent_share=.3)]
        line.step=1
        line.cip=dict(start_s=0,rinses=[],true_hot_samples=600,complete=False)
        z=sensors()
        for name in ('waterFeed','stockFeed','toBuffer','toReactor','toWaste'):
            z[p+name+'.transferredMass']=0.
        z.update({p+'reactor.mass':.6,p+'reactor.tracerMass':6e-9})
        line.clean_start=z
        line.rinse(0,z)
        for j in (1,2,3):
            line.enters('cip_drain',100.*j-10)
            z=dict(z)
            for name in ('waterFeed','toReactor','toWaste'):
                z[p+name+'.transferredMass']=j*4.
            line.after_drain(1000*j,z)
        self.assertEqual(line.phase,'wait')
        self.assertEqual(line.step,2)
        self.assertTrue(line.cip['complete'])
        self.assertEqual(line.cip['hot_s'],60.)
        self.assertEqual(line.cip['drained_kg'],12.)
        self.assertEqual([x['waste_receipt_kg'] for x in line.cip['rinses']],[4.,4.,4.])
        self.assertFalse(line.faults)
        line.guard(59999,z)
        self.assertEqual(line.phase,'wait')
        line.guard(60000,z)
        self.assertEqual(line.phase,'water')
        self.assertEqual(line.batches[1]['planning_heel_kg'],1.75)
        self.assertEqual(line.batches[1]['recipe'],'R2')

    def test_failed_clean_does_not_skip_witness(self):
        line=r._Line(1,PLAN)
        line.step=1
        line.cip=dict(start_s=0,rinses=[{},{},{}],true_hot_samples=594)
        line.batches=[dict(stock_equivalent_share=.3)]
        z=sensors()
        for name in ('waterFeed','stockFeed','toBuffer','toReactor','toWaste'):
            z[line.p+name+'.transferredMass']=0.
        z[line.p+'reactor.mass']=.59
        z[line.p+'reactor.tracerMass']=6e-7
        line.rinse_start=line.clean_start=z
        line.after_drain(600,z)
        self.assertEqual(set(line.faults),{'rinse_marker','rinse_missing_receipt','rinse_hot_time','rinse_drain'})

    def test_held_cool_cannot_release_at_boundary_or_during_tail(self):
        line=r._Line(2,PLAN)
        line.step=2
        line.phase='cool'
        line.cold_open=100.
        line.batches=[{},dict(recipe='R1',stage_s={})]
        z=sensors(2,measuredReceiverMass=1.99775,measuredReactorMass=18.)
        line.guard(80000,z)
        self.assertTrue(line.blocked)
        self.assertEqual(line.phase,'cool')
        z[line.p+'measuredReceiverMass']=1.7
        line.tail=(8000.,0.)
        line.guard(80001,z)
        self.assertEqual(line.phase,'cool')
        line.tail=None
        line.guard(80002,z)
        self.assertEqual(line.phase,'release')
        self.assertEqual([event['held'] for event in line.holds],[True,False])

    def test_stall_cannot_satisfy_transfer(self):
        line=r._Line(1,PLAN)
        line.mark=(10.,7.)
        self.assertTrue(line.transfer(700,6.98))
        self.assertIn('transfer_stalled',line.faults)
        history=[{'line':1,'time_s':1.,'to':'heat','from':'transfer'}]
        self.assertIn('stalled',r._history([dict(history[0],why='TRANSFER STALLED')],history))

    def test_measured_dwell_does_not_supply_physical_credit(self):
        z=sensors()
        line=r._Line(1,PLAN)
        line.charge(2.,z)
        line.phase='hold'
        line.heat_open=0.
        z[line.sensor]=328.15
        z[line.true]=326.
        for i in range(1802):
            line.guard(10000+i,z)
        self.assertEqual(line.phase,'cool')
        self.assertEqual(line.batches[0]['true_band_samples'],0)
        self.assertGreaterEqual(line.batches[0]['controller_in_band_s'],180.)

    def test_switch_hysteresis(self):
        state=r._edge(True,False,(False,False,False))
        self.assertTrue(state[0])
        state=r._edge(False,False,state)
        self.assertTrue(state[0])
        self.assertFalse(r._edge(False,True,state)[0])


@unittest.skipUnless((DATA/'live03/history.json').is_file(),'Requires retained native wet recordings')
class FrozenPrefixes(unittest.TestCase):
    def test_header_clock_and_immutable_rows(self):
        x=r.RecipeWitness(PLAN)
        z=next(rows(DATA/'live03'))
        entered=deepcopy(z)
        x.add(z)
        self.assertEqual(z,entered)
        with self.assertRaises(ValueError):
            x.add(z)
        with self.assertRaises(ValueError):
            r.RecipeWitness(PLAN).add(dict(z,time=float('nan')))

    def test_fail_effective_valve_dual_utility_and_origin_mutations(self):
        z=next(rows(DATA/'live03'))
        mutations=[('wet.line[1].effective[1]',1.,'line1.interlock.1'),
                   ('wet.line[1].waste.mass',.7,'line1.waste_stock'),
                   ('wet.line[2].stockFeed.transferredOrigin[1]',1e-3,'line2.draw_before_admission[1]'),
                   ('wet.admittedMass',.01,'wet.admittedMass')]
        for key,value,reason in mutations:
            x=r.RecipeWitness(PLAN)
            x.add(dict(z,**{key:value}))
            result=x.report({'stages':[[],[]]})
            self.assertIn(reason,result['failures'])
        x=r.RecipeWitness(PLAN)
        x.add(dict(z,**{'applied[19]':1.,'applied[20]':1.}))
        self.assertIn('line1.simultaneous_heating_and_cooling_commands',x.report({'stages':[[],[]]})['failures'])

    def test_original_connection_and_shared_history(self):
        for trial,seconds,stage in [('live02',300,'mix'),('live03',1200,'heat')]:
            with self.subTest(trial=trial), patch('subprocess.Popen',side_effect=AssertionError('Unexpected launch')):
                path=DATA/trial
                history=json.loads((path/'history.json').read_bytes())
                witness=r.RecipeWitness(PLAN)
                for z in rows(path):
                    witness.add(z)
                result=witness.report(history)
                self.assertTrue(result['observed_checks_passed'],result['failures'])
                self.assertFalse(result['passed'] or result['complete'])
                self.assertEqual(result['rows'],seconds*10+1)
                self.assertEqual([v['stage'] for v in result['lines']],[stage,stage])
                self.assertTrue(all(x['stock_meter_kg']>1 for x in result['lines']))
                self.assertEqual(result['stock_receipts_s'],[None,None])
                if trial=='live03':
                    self.assertEqual([v['batches'][0]['stage_s']['heat'] for v in result['lines']],[693.1,653.8])
                history['stages'][0][0]['planned_batch_share'] += .01
                self.assertIn('line1.recorded_history',witness.report(history)['failures'])
                history['stages'][1].pop()
                self.assertIn('line2.recorded_history',witness.report(history)['failures'])


if __name__=='__main__':
    unittest.main()
