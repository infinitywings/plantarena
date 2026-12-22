"""Independent arithmetic controls plus optional native 300-second closure check."""
import csv
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('balance',ROOT/'setup/recovered_balance.py')
b = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(b)
CFG = json.loads((ROOT/'configs/design/recovery_wet_control_v1.json').read_bytes())
NATIVE = os.getenv('PLANTARENA_RECOVERY_NATIVE')


def numeric(row):
    return {k:(v=='True' if v in ('True','False') else float(v)) for k,v in row.items()}


class Schema(unittest.TestCase):
    def test_stores_and_crossings(self):
        self.assertEqual(len(set(b.STORES)),46)
        self.assertEqual(len(b.HEADS),4)
        self.assertEqual(len(set(b.PASSIVE)),42)
        self.assertEqual(len(set(b.PUMPS)),4)
        self.assertFalse(set(b.PASSIVE)&set(b.PUMPS))
        self.assertEqual(set(b.PASSIVE+b.PUMPS),set(b.STORES))

    def test_fail_closed(self):
        audit = b.Balance(CFG)
        self.assertFalse(audit.report()['passed'])
        with self.assertRaises(ValueError):
            audit.add(dict(time=0))


@unittest.skipUnless(NATIVE,'Set PLANTARENA_RECOVERY_NATIVE to the closed live01 native.csv')
class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = Path(NATIVE)
        cls.data = []
        with cls.path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if digest != '71b98c2c478a2914a061bd23d170581526ecdf06ceac88666bc688982238fe2a':
            raise ValueError('Changed first stage')
        cls.audit = b.Balance(CFG)
        with cls.path.open(encoding='utf8',newline='') as stream:
            for i,row in enumerate(csv.DictReader(stream)):
                z = numeric(row)
                if i < 3:
                    cls.data.append(z)
                cls.audit.add(z)

    def test_full_closure(self):
        result = self.audit.report()
        self.assertEqual(result['samples'],3001)
        self.assertEqual(result['failures'],[])
        self.assertTrue(result['passed'])
        self.assertAlmostEqual(result['end']['time_s'],300)
        self.assertAlmostEqual(result['opening']['phase_kg'],b.PHASE0)
        self.assertLess(result['peaks']['whole_mass_kg'],1e-6)
        self.assertLess(result['peaks']['phase_energy_J'],2)
        self.assertGreater(result['peaks']['phase_energy_J'],.8)
        self.assertEqual(result['end']['admitted_kg'],0.)
        json.dumps(result,allow_nan=False)

    def errors(self, **mutations):
        a = b.Balance(CFG)
        a.add(self.data[0])
        for record in self.data[1:]:
            a.add(dict(record,**mutations))
        result = a.report()
        self.assertFalse(result['passed'])
        self.assertTrue(result['failures'])
        self.assertTrue(all(x['sample']==1 for x in result['failures']))
        return {f['check'] for f in result['failures']}

    def test_clock_and_invalid_channels(self):
        self.assertIn('clock_s',self.errors(time=.4))
        for fixture in ({'rec.outT':float('nan')},{'extra':0},{'rec.rawKg':True}):
            with self.assertRaises(ValueError):
                b.Balance(CFG).add(dict(self.data[0],**fixture))

    def test_wet_terms(self):
        for name,value,expected in [
                ('wet.stock.raw.tracerMass',0,'wet_marker_kg'),
                ('wet.water.raw.mass',100,'water_supply_kg'),
                ('wet.water.raw.mechanicalExchange',100,'wet_energy_J'),
                ('wet.line[2].recirculation.work',30,'wet_energy_J'),
                ('wet.line[2].fillB.transferredEnthalpy',40,'wet_energy_J'),
                ('wet.line[1].fillA.transferredMass',.2,'whole_mass_kg'),
                ('wet.line[1].fillA.transferredTracer',1e-8,'whole_marker_kg'),
                ('wet.hot.waterMass',41,'hot_water_kg'),('wet.cold.pumpWork',40,'cold_energy_J'),
                ('wet.recoveryHeat[1]',0,'evap_meter_J')]:
            with self.subTest(name=name):
                self.assertIn(expected,self.errors(**{name:value}))

    def test_phase_terms(self):
        for name,value,expected in [
                ('rec.condTotal',1.,'condenser_kg'),('rec.vaporKg',.1,'evaporator_kg'),
                ('rec.evapVol',.005,'evap_invalid_state'),('rec.lineJ',0,'phase_energy_J'),
                ('rec.shaftJ',10,'whole_energy_J'),('rec.bJ',100,'phase_energy_J'),
                ('rec.acceptedKg',.1,'junction_mass_kg'),('junctionJ',10,'junction_alias_energy_J'),
                ('wet.reverseMass',.01,'reverse_kg'),('rec.rawMarker',1.,'raw_marker_kg')]:
            with self.subTest(name=name):
                self.assertIn(expected,self.errors(**{name:value}))

    def test_origin_interior_and_boundary(self):
        for j in ('[1]','[2]'):
            with self.subTest(origin=j):
                self.assertIn('origin'+j+'_lane2_kg',
                              self.errors(**{'wet.line[2].fillB.transferredOrigin'+j:.001}))
                self.assertIn('origin'+j+'_whole_kg',self.errors(**{'rec.pumped'+j:.001}))
                self.assertIn('origin'+j+'_junction_kg',self.errors(**{'rec.acceptedOrigin'+j:.001}))
                self.assertIn('origin'+j+'_net_alias_kg',self.errors(**{'netOrigin'+j:.001}))

    def test_scope_temperature_control(self):
        off = dict(self.data[1],bridgeTemperatureError=10.)
        ledger = b.Balance(CFG)
        ledger.add(self.data[0])
        ledger.add(off)
        self.assertTrue(ledger.report()['passed'])
        failures = self.errors(**{'bridgeTemperatureError':10.,'rec.accepted':.01,'rec.outT':320.})
        self.assertTrue({'bridge_K','return_K_above','return_ppm_outside'} <= failures)


if __name__ == '__main__':
    unittest.main(verbosity=2)
