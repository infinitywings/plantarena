"""Independent signed ledgers and onset boundaries. Optional live05 and IF97 readback."""
from pathlib import Path
import importlib.util
import os
import unittest

SCRIPT=Path(__file__).resolve().parents[1]/'setup/review_phase_residual.py'
spec=importlib.util.spec_from_file_location('_diagnosis',SCRIPT)
r=importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)


def row(**changes):
    initial=dict.fromkeys(r.PHASE,0.)
    state=dict(initial,**changes)
    result=r.terms(state,initial,changes.pop('wet_delta',0.))
    return dict(state,**result,nonphase_J=result['whole_J']-result['phase_J'])


class Calculations(unittest.TestCase):
    def test_internal_heat_and_vapor_cancel(self):
        z=row(evapJ=-190,condJ=170,evaporatedJ=210,hotJ=20,coldJ=-40,wet_delta=20)
        self.assertEqual(z['phase_J'],0.)
        self.assertEqual(z['whole_J'],0.)
        self.assertEqual(z['evap_before_liquid_out_J'],0.)
        self.assertEqual(z['cond_with_purge_J'],0.)
        # Misrouting the steam meter shifts the split without changing either total.
        z=row(evapJ=-190,condJ=170,evaporatedJ=200,hotJ=20,coldJ=-40,wet_delta=20)
        self.assertEqual(z['evap_before_liquid_out_J'],-10.)
        self.assertEqual(z['cond_with_purge_J'],10.)
        self.assertEqual(z['phase_J'],z['whole_J'])

    def test_shaft_and_admission_exactly_once(self):
        z=row(evapJ=-8800,condJ=-800,lineJ=7000,bJ=201,acceptedJ=400,rejectJ=1200,
              condensateJ=801,shaftJ=2,wet_delta=400)
        self.assertEqual(z['phase_J'],0.)
        self.assertEqual(z['whole_J'],0.)
        # Changing only the junction record must leave the whole balance invariant.
        self.assertEqual(row(acceptedJ=8)['phase_J'],8)
        self.assertEqual(row(acceptedJ=8)['whole_J'],0)

    def test_opening_mass_and_meter(self):
        z=row(rawKg=-1,evapTotal=.9,evapJ=r.RAW_H,vaporKg=.1,condTotal=.06,condensateKg=.04)
        self.assertAlmostEqual(z['evaporator_kg'],0)
        self.assertAlmostEqual(z['condenser_kg'],0)
        self.assertEqual(z['phase_J'],0)

    def test_signed_crossing_and_exact_gate(self):
        records=[row(condJ=d) for d in (0,-2,2,-2.001,-2.1,2.002,1)]
        info=r.crossing(records,'phase_J',2.)
        self.assertEqual(info['first_tick'],3)
        self.assertEqual(info['peak_signed_J'],-2.1)
        self.assertEqual(info['exceeded_samples'],3)
        self.assertIsNone(r.crossing(records[:3],'phase_J',2.)['first_tick'])

    def test_quiet_condenser_needs_every_row(self):
        records=[row(),row(condJ=-1,coldJ=-1.2),row(condJ=-1.4,coldJ=-2)]
        result=r.segment(0,2,records)
        self.assertTrue(result['sampled_no_flow'])
        self.assertAlmostEqual(result['raw_cond_dU_minus_Q_J'],.6)
        self.assertAlmostEqual(result['phase_mean_W'],3.)
        self.assertAlmostEqual(result['even_endpoint_J']+result['odd_endpoint_J'],.6)
        for signal in r.WITNESSES:
            with self.subTest(signal=signal):
                modified=[records[0],dict(records[1],**{signal:1e-14}),records[2]]
                sample=r.segment(0,2,modified)
                self.assertFalse(sample['sampled_no_flow'])
                self.assertIsNone(sample['raw_cond_dU_minus_Q_J'])

    def test_bad_pins_and_traversal(self):
        with self.assertRaises(ValueError):
            r.exact(b'changed',r.SNAPSHOT)
        with self.assertRaises(ValueError):
            r.diagnose('../margin3000.json')
        with self.assertRaises(ValueError):
            r.project(['time']*618)


class Original(unittest.TestCase):
    @unittest.skipUnless(os.getenv('PLANTARENA_WET_OBSERVE')=='1','Optional live05 native.csv')
    def test_original(self):
        properties=os.environ.get('PLANTARENA_RESIDUAL_IF97')=='1'
        data=r.diagnose(properties=properties)
        self.assertFalse(data['verified'])
        self.assertTrue(data['diagnosis_complete'])
        self.assertEqual(data['boundaries']['phase_J']['first_tick'],28787)
        self.assertEqual(data['boundaries']['whole_J']['first_tick'],28791)
        self.assertEqual(data['model']['kinds']['rec.cond.U']['kind'],'dummy state')
        self.assertAlmostEqual(data['boundaries']['phase_J']['peak_signed_J'],3.68837211)
        last=data['intervals'][-1]
        self.assertTrue(last['sampled_no_flow'])
        self.assertAlmostEqual(last['raw_cond_dU_minus_Q_J'],1.712939517,places=6)
        self.assertLess(abs(last['other_phase_change_J']),1.e-4)
        if properties:
            self.assertLess(abs(data['if97']['peaks']['phase_correction_J']['signed_error']),1.e-4)
            self.assertEqual(data['if97']['first_sampled_phase_exceedance_tick'],28787)
        else:
            self.assertIsNone(data['if97'])


if __name__=='__main__':
    unittest.main(verbosity=2)
