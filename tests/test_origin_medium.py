"""Offline source and graph invariants. No Modelica runtime or native processes required."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('origin_generator', ROOT/'setup/generate_origin_medium.py')
gen = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gen)


class GeneratedOrigin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = gen.generate()
        cls.info = json.loads(cls.files[gen.MANIFEST])
        cls.top = cls.files[gen.TOP].decode()

    def test_deterministic_inputs_and_output_pins(self):
        self.assertEqual(self.files, gen.generate())
        self.assertEqual(len(self.info['source_sha256']), 15)
        self.assertEqual(len(self.info['load_order']), 16)
        self.assertEqual(self.info['load_order'][-1], 'CPSOriginHFix.mo')
        self.assertEqual(self.info['load_order'][:-1], list(gen.PINS))
        for relative, pin in self.info['source_sha256'].items():
            raw = (ROOT/relative).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), pin)
            name = Path(relative).name
            self.assertEqual(self.files[name] != raw, name in self.info['changed'])
        for name, pin in self.info['files'].items():
            self.assertEqual(hashlib.sha256(self.files[name]).hexdigest(), pin)
        self.assertFalse(self.info['admitted'])

    def test_reject_changed_inputs_duplicated_and_missing_anchors(self):
        for name in gen.PINS:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Original bytes changed'):
                gen.shadow(name, (ROOT/gen.path_for(name)).read_bytes()+b' ')
        for raw in ('', 'double double'):
            with self.assertRaisesRegex(ValueError,'anchor'):
                gen.replace(raw, 'double','changed')

    def test_vector_starts_and_free_initial_states(self):
        medium = self.files['CPSWetMaterial.mo'].decode()
        self.assertIn('extraPropertiesNames={"passive_T","origin_1","origin_2"}', medium)
        self.assertIn('C_nominal={1e-6,1,1}',medium)
        self.assertIn('final C_nominal={1e-6,1,1}', self.files['CPSWetBuildings.mo'].decode())
        merged = '\n'.join(v.decode() for k,v in self.files.items() if k.endswith('.mo'))
        self.assertEqual(merged.count('C_start={initialFraction,0,0}'), 7)
        self.assertNotIn('C_start={initialFraction}',merged)
        self.assertNotIn('C={0}',merged)
        self.assertNotIn('C={2e-6}',merged)
        self.assertIn('pipe.Cs[i,1]=initialFraction;',merged)
        self.assertIn('pipe.Cs[i,2:3]=zeros(2);',merged)
        self.assertIn('storedOrigin[2](each unit="kg")=vol.mC[2:3]',merged)
        self.assertIn('connect(stored.originMass,observed[5:6])',merged)
        self.assertIn('Constant absent[6]',merged)
        self.assertIn('originMass[2](each unit="kg")=stock.mC[2:3]',merged)
        self.assertIn('sum(pipe.mCs[:,j]) for j in 2:3',merged)

    def test_two_meter_types_signed_sums(self):
        for name in ('CPSWetProduction.mo','CPSWetSmoothCheck.mo'):
            unit = self.files[name].decode().split('  model MeteredPipe')[1].split('  end MeteredPipe;')[0]
            self.assertEqual(unit.count('der(transferredOrigin[j])=noEvent(massFlow*actualStream(check.port_b.C_outflow[j+1]));'),1)
            self.assertIn('der(transferredTracer)=noEvent(massFlow*actualStream(check.port_b.C_outflow[1]));', unit)
            self.assertIn('output Real massFlow=-check.port_b.m_flow;',unit)
            self.assertIn('transferredOrigin[2](each unit="kg",each start=0,each fixed=true',unit)
            self.assertIn('originMass[2](each unit="kg")=retained.originMass;',unit)

    def test_all_physical_stores_counted_once(self):
        observed = re.findall(r'([\w.\[\]]+)\.originMass\[j\]',self.top)
        self.assertEqual(len(observed),46)
        self.assertEqual(len(set(observed)),46)
        self.assertEqual(set(observed),set(self.info['stores']))
        frozen = ROOT/'outputs/rq_hfix_20261204/dual_build_v2'
        if (frozen/'manifest.json').exists():
            original=json.loads((frozen/'manifest.json').read_bytes())
            self.assertEqual(dict({'CPSProcess.mo':original['source_sha256']},**original['extra_source_sha256']),gen.PINS)
        supply = {'raw','suction','header','pump','bypass'}
        line = {'mix1','mix2','buffer','reactor','receiver','waste','recirculation','suction','circulation',
                'equalizer','waterFeed','stockFeed','toReactor','toBuffer','toReceiver','toWaste','fillA','fillB'}
        for group, components in [('water',supply),('stock',supply),('line[1]',line),('line[2]',line)]:
            self.assertEqual({v.split('.')[1] for v in observed if v.startswith(group+'.')},components)
        self.assertEqual(set(re.findall(r'([\w.\[\]]+)\.transferredOrigin\[j\]',self.top)),
                         {f'line[{i}].fill{k}' for i in (1,2) for k in 'AB'})
        self.assertEqual(len(self.info['metered']),18)
        self.assertIn('originResidual[j]=storedOrigin[j]+exportedOrigin[j]-admittedOrigin[j];', self.top)

    def test_boundary_orientation_and_no_admission_to_controller(self):
        plant = self.files['CPSWetProduction.mo'].decode()
        self.assertIn('Inventory raw(nPorts=2+nRecovery,',plant)
        self.assertIn('connect(recovery[j],raw.ports[2+j]);',plant)
        self.assertIn('stock(final nRecovery=1)',self.top)
        self.assertIn('connect(recovery,stock.recovery[1]);',self.top)
        self.assertIn('connect(seal.ports[1],stock.recovery[1]);',self.top)
        self.assertIn('nPorts=1,m_flow=0,T=298.15,C={0,0,0}',self.top)
        self.assertIn('der(admittedOrigin[j])=noEvent(admissionFlow*actualStream(stock.recovery[1].C_outflow[j+1]))',self.top)
        self.assertIn('der(reverseMass)=noEvent(max(-admissionFlow,0))',self.top)
        self.assertEqual(self.info['controller_origin_grants'],[])
        self.assertEqual(self.info['existing_commands'],28)
        channels = self.info['evaluator_only']
        self.assertEqual(len(set(channels)),141)
        self.assertTrue(all(not k.startswith(('requested','applied','measured')) for k in channels))
        for name in ('CPSNativeLine.mo','CPSNativeIO.mo','CPSWetHFix.mo','CPSProcess.mo'):
            self.assertNotIn(name,self.info['changed'])

    def test_thermal_branch_assignment(self):
        thermal = self.files['CPSWetThermal.mo'].decode()
        self.assertIn('nBranches=if recoveryLoads then 5 else 3',thermal)
        self.assertIn('nLines+1:(if recoveryLoads then 2 else 3)',thermal)
        self.assertIn('cold.loadTemperature=fill(298.15,cold.nBranches)', thermal)
        self.assertIn('extends OpenDual(final recoveryLoads=true)',self.top)
        self.assertIn('connect(cold.loadPort[4],idleCold[3].port)',self.top)
        self.assertIn('cold.branchCommand[4]=0;',self.top)
        self.assertIn('cold.wettedFraction[4]=0;',self.top)
        for idx,(circuit,k,port) in enumerate((('hot',3,'evaporatorHeat'), ('cold',3,'condenserHeat'),
                                               ('cold',5,'receiverHeat')),1):
            self.assertIn(f'connect({circuit}.loadPort[{k}],{port})',self.top)
            self.assertIn(f'{circuit}.branchCommand[{k}]=recoveryValve[{idx}]',self.top)
            self.assertIn(f'{circuit}.wettedFraction[{k}]=recoveryWet[{idx}]',self.top)
            self.assertIn(f'{circuit}.deliveredHeat[{k}]',self.top)
        self.assertEqual(len(self.info['thermal_only']),6)

    def test_write_once_and_independent_rebuild(self):
        scratch = ROOT/'outputs/plantarena_recovery_20261222/origin_preview'
        scratch.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as folder, patch('subprocess.Popen',side_effect=AssertionError('native launch')):
            first, second = Path(folder)/'a', Path(folder)/'b'
            pin = gen.write(first)
            self.assertEqual(gen.write(second), pin)
            self.assertEqual(gen.verify(first), pin)
            with self.assertRaises(FileExistsError):
                gen.write(first)
            (second/gen.TOP).write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'Changed generated file'):
                gen.verify(second)
            (first/'extra').write_bytes(b'')
            with self.assertRaisesRegex(ValueError,'Missing or extra'):
                gen.verify(first)
            with self.assertRaisesRegex(ValueError,'outside models'):
                gen.write(ROOT/'models')


if __name__ == '__main__':
    unittest.main()
