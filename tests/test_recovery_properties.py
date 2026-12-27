"""Synthetic unit and evidence tests, requiring only the standard library."""
import importlib.util
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    'recovery_properties', Path(__file__).resolve().parents[1]/'setup/check_recovery_properties.py')
rp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rp)


def saturation(pa):
    # SI density, IF97 API enthalpy and internal energy in kJ/kg.
    return (SimpleNamespace(rho=900., u=200., h=200.+pa/900000, T=323.15),
            SimpleNamespace(rho=.2, u=2400.))


def state():
    row = dict(time=.2, evapP=20000., condP=15000., evapVol=.001, condVol=.001,
               evapKg=.9, condKg=.9, evapTotal=.9008, condTotal=.9018, evapT=323.15,
               condT=323.15, evapJ=231920., condJ=234320., liquidH=200000+20000/900,
               hOpening=105000., stockKg=100., bKg=.1, bH=105000., bJ=10500., bT=298.,
               outT=298., outH=105000., accepted=.01, transfer=.01, stockPressure=106540.,
               admittedPressure=106540.)
    row.update({'evap.p': 20000., 'cond.p': 15000., 'evap.V_l': .001, 'cond.V_l': .001,
                'returnLine.h': 105000., 'pumpSpecific[1]': 80000/(.65*900),
                'pumpSpecific[2]': 85000/(.65*900), 'pumpSpecific[3]': 6540/(.65*997)})
    return row


class Physics(unittest.TestCase):
    def test_volume_energy_and_liquid_exit(self):
        row = state()
        errors, model = rp.drum(row, 'evap', .005, saturation)
        self.assertAlmostEqual(model['vapour_m3'], .004)
        self.assertAlmostEqual(model['vapour_kg'], .0008)
        self.assertAlmostEqual(model['fluid_internal_J'], 181920)
        self.assertAlmostEqual(model['metal_J'], 50000)
        self.assertAlmostEqual(model['liquid_h_J_kg'], row['liquidH'])
        self.assertLess(max(map(abs, errors.values())), 1e-8)
        row['evapJ'] += 30.
        self.assertAlmostEqual(rp.drum(row, 'evap', .005, saturation)[0]['stored_J'], -30.)

    def test_drum_alias_and_two_phase_domain(self):
        for bad in ({'evap.p': 20001.}, {'evap.V_l': .005, 'evapVol': .005}, {'evapKg': .91}):
            with self.assertRaises(ValueError):
                rp.drum(state() | bad, 'evap', .005, saturation)

    def test_receiving_pressure_preserves_outlet_enthalpy(self):
        def temperatures(pa, h):
            self.assertEqual(h, 105000.)
            return 298.-(pa-100000)*1e-6, 298.
        def linear(pa, h):
            self.assertEqual((pa, h), (106540., 105000.))
            return 298.01
        for accepted in (0., .01):
            report = dict(max_abs={}, peak_at_s={}, ranges={}, accepted_raw_rows=0)
            rp.observe(state() | dict(accepted=accepted),
                       (saturation, temperatures, linear, 105000.), report)
            self.assertAlmostEqual(report['ranges']['projected_pressure_shift_K'][0], -.00654)
            self.assertEqual(report['accepted_raw_rows'], int(accepted > 0))
            if accepted:
                self.assertAlmostEqual(report['max_abs'].pop('accepted_bridge_K'), .01654)
            else:
                self.assertNotIn('accepted_bridge_K', report['max_abs'])
            self.assertLess(max(report['max_abs'].values()), 1e-8)

    def test_linear_inverse_and_reference_table_failure(self):
        points = [dict(temperature_K=t, pressure_Pa=p, receiverH=4000*(t-273.15)+.001*(p-100000),
                       upstreamH=100000., mappedT=298.15-.001*(p-100000)/4000)
                  for t in [293.15, 298.15, 303.15, 308.15, 313.15] for p in [100000, 103000, 106000]]
        linear, _ = rp.linear_reference(points)
        self.assertAlmostEqual(linear(106540., 100000.), 298.15-6.54/4000)
        points[-1]['mappedT'] += .1
        with self.assertRaises(ValueError):
            rp.linear_reference(points)
        with self.assertRaises(ValueError):
            rp.table_checks(lambda **kw: SimpleNamespace(P=1., T=300.))


class Evidence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.path = self.base/'trace.csv'
        self.header = ('time,rec.scanNumber,'+','.join(f'x{i}' for i in range(128))+'\n').encode()
        self.header_pin = patch.object(rp, 'HEADER', rp.digest(self.header.rstrip()))
        self.header_pin.start()
        self.addCleanup(self.header_pin.stop)
        self.opening = self.header+self.line(0, -1)+self.line(0, 0)
        self.complete = self.opening+self.line(.2, 1)+self.line(.4, 2)

    @staticmethod
    def line(t, seq):
        return (f'{t},{seq}'+',0'*128+'\n').encode()

    def scan(self, data, through=.2):
        self.path.write_bytes(data)
        evidence = {}
        list(rp.frames(self.path, through, evidence))
        return evidence

    def test_same_clock_cut_and_hash(self):
        meta = self.scan(self.complete)
        self.assertEqual(meta['sha256'], rp.digest(self.opening+self.line(.2, 1)))
        self.assertEqual((meta['raw_rows'], meta['unique_grid'], meta['extra_same_clock_rows']), (3, 2, 1))
        self.assertEqual(meta['next_grid_witness_s'], .4)

    def test_reject_incomplete_and_bad_time(self):
        for bad in [self.opening, self.opening+self.line(.2, 1), self.opening+self.line(.4, 2),
                    self.complete[:-1], self.complete.replace(b'0.2,1', b'0.22,1'),
                    self.complete.replace(b'0.2,1', b'0.2,3'), self.complete.replace(b'0.2,1', b'nan,1'),
                    self.opening+self.line(.2, 1)+self.line(.2, 1)+self.line(.4, 2)]:
            with self.subTest(end=bad[-25:]), self.assertRaises(ValueError):
                self.scan(bad)
        for t in [-1, .11, 7200, float('inf'), None]:
            with self.assertRaises(ValueError):
                self.scan(self.complete, t)

    def test_completed_grid_and_extra_tick(self):
        with patch.object(rp, 'END', 2):
            self.assertEqual(self.scan(self.complete, None)['unique_grid'], 3)
            with self.assertRaises(ValueError):
                self.scan(self.complete+self.line(.6, 3), None)

    def test_duplicate_json_or_changed_header(self):
        self.path.write_bytes(b'{"name":"normal","name":"refined"}')
        with self.assertRaises(ValueError):
            rp.read(self.path)
        with self.assertRaises(ValueError):
            self.scan(self.complete.replace(b'x1,', b'x0,'))

    def test_arm_and_receipt_binding(self):
        job = dict(max_step_s=.1, overrides={})
        cmd = ['../recover', '-f=../recover_init.xml', '-s=dassl', '-noEventEmit',
               '-r=trace.csv', '-maxStepSize=0.1']
        for name in ['plan.json', 'recover_JacA.bin', 'trace.csv']:
            (self.base/name).write_bytes(b'original')
        (self.base/'simulation.log').write_text('simulation finished successfully')
        def issue(status, elapsed):
            (self.base/'simulation-exit.json').write_text(json.dumps(dict(
                status=status, elapsed_s=elapsed, command=cmd)))
            receipt = self.base/'receipt.json'
            receipt.write_text(json.dumps({p.name: rp.sha(p) for p in self.base.iterdir() if p != receipt}))
            return rp.sha(receipt)
        for status, elapsed in [(1, 1.), (0, 7201.)]:
            pin = issue(status, elapsed)
            with self.assertRaises(ValueError):
                rp.verify_receipt(self.base, pin, job)
        pin = issue(0, 3.)
        self.assertEqual(rp.verify_receipt(self.base, pin, job), rp.sha(self.path))
        with self.assertRaises(ValueError):
            rp.verify_receipt(self.base, '0'*64, job)
        with self.assertRaises(ValueError):
            rp.verify_receipt(self.base, pin, job | dict(max_step_s=.05))
        self.path.write_bytes(b'altered')
        with self.assertRaises(ValueError):
            rp.verify_receipt(self.base, pin, job)
        with self.assertRaises(ValueError):
            rp.bind(rp.POOL/'bench04'/'refined', 'normal', pin)

    def test_full_command_for_all_runner_variants(self):
        # Use the real protocol's native invocation shape, tiny synthetic
        # horizon and mocked build/IF97 providers. Exercise actual file and
        # receipt verification, property calculations, output and status.
        expected = {
            'normal': ['-maxStepSize=0.1'],
            'refined': ['-maxStepSize=0.05'],
            'full': ['-maxStepSize=0.1', '-override=blocked=1'],
            'unheated': ['-maxStepSize=0.1', '-override=noHeat=1'],
        }
        protocol = rp.read(rp.ROOT/'configs/design/recovery_gate_v1.json', rp.GATE)
        criteria = rp.read(rp.ROOT/rp.CRITERIA, rp.PINS[rp.CRITERIA])['criteria']
        reference = (saturation, lambda p, h: (298., 298.), lambda p, h: 298.01, 105000.)
        row = state()
        columns = ['time', 'scanNumber'] + [k for k in row if k != 'time']
        columns.extend('pad'+str(i) for i in range(130-len(columns)))
        header = ','.join(columns).encode()
        trace = [header]
        for tick, seq in [(0, -1), (0, 0), (1, 1), (2, 2), (2, 2)]:
            values = dict(row, time=tick/5, scanNumber=seq)
            trace.append(','.join(str(values.get(k, 0)) for k in columns).encode())
        for job in protocol['runs']:
            arm = job['name']
            base = self.base/'bench04'/arm
            base.mkdir(parents=True)
            (base/'trace.csv').write_bytes(b'\n'.join(trace)+b'\n')
            (base/'recover_JacA.bin').write_bytes(b'fixture')
            (base/'plan.json').write_text(json.dumps(job))
            (base/'simulation.log').write_text('The simulation finished successfully.')
            cmd = ['../recover', '-f=../recover_init.xml', '-s=dassl', '-noEventEmit', '-r=trace.csv',
                   *expected[arm]]
            (base/'simulation-exit.json').write_text(json.dumps(dict(command=cmd, status=0, elapsed_s=4.)))
            receipt = base/'receipt.json'
            receipt.write_text(json.dumps({p.name: rp.sha(p) for p in base.iterdir()}))
            def bind(folder, selected, pin):
                self.assertEqual((folder, selected), (base, arm))
                return rp.verify_receipt(folder, pin, job)
            args = ['check_recovery_properties.py', '--arm', arm, '--receipt-sha256',
                    rp.sha(receipt), '--output', arm+'.json']
            with self.subTest(arm=arm), patch.object(sys, 'argv', args), patch.multiple(
                    rp, POOL=self.base, HEADER=rp.digest(header), END=2, bind=bind,
                    reference=lambda: (reference, dict(criteria=criteria))), redirect_stdout(StringIO()):
                rp.main()
                result = rp.read(self.base/'audit'/(arm+'.json'))
                self.assertTrue(result['full_record_verified'])
                self.assertTrue(result['observed_checks_passed'])
                self.assertFalse(result['whole_plant_qualified'])
                self.assertFalse(result['prefix'])
                self.assertEqual(result['trace']['raw_rows'], 5)
                with self.assertRaises(FileExistsError):
                    rp.main()


if __name__ == '__main__':
    unittest.main()
