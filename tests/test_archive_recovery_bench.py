"""Standard-library tests for offline bench04 data packaging. No native outputs required."""
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile

SPEC = importlib.util.spec_from_file_location(
    'archive_recovery_bench', Path(__file__).resolve().parents[1]/'setup/archive_recovery_bench.py')
ar = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ar)
a = ar.audit


def native(obj):
    return (json.dumps(obj, indent=2)+'\n').encode()


def row(t, seq, marker):
    return (f'{t},{seq},{marker}'+',0'*127+'\n').encode()


class Archive(unittest.TestCase):
    def setUp(self):
        # The synthetic traces include distinct raw pre/post images at two
        # clocks. The 400 ms row witnesses the right edge of a 200 ms cut.
        self.header = ('time,rec.scanNumber,marker,'+','.join('v'+str(i) for i in range(127))).encode()
        self.enterContext(patch.object(a, 'V2_HEADER', ar.digest(self.header)))
        self.jac = '1'*64
        self.files = {}
        self.jobs = []
        self.receipts = []
        for i, (arm, suffix) in enumerate(zip(ar.ORDER, [None, None, 'blocked', 'noHeat'])):
            job = dict(name=arm, max_step_s=.05 if i == 1 else .1, overrides={suffix: 1} if suffix else {})
            self.jobs.append(job)
            cmd = ['../recover', '-f=../recover_init.xml', '-s=dassl', '-noEventEmit', '-r=trace.csv',
                   '-maxStepSize='+str(job['max_step_s'])]
            if suffix:
                cmd.append('-override='+suffix+'=1')
            self.files[arm+'/simulation.log'] = ar.SUCCESS
            self.files[arm+'/simulation-exit.json'] = native(dict(command=cmd, status=0, elapsed_s=4.))
            self.files[arm+'/plan.json'] = native(dict(job, build=a.V2, control=a.CONTROL,
                                                       admitted=False, formal_rank=None))
            self.files[arm+'/trace.csv'] = (self.header+b'\n'+row(0, -1, i)+row(0, 0, i)
                                            +row(.2, 0, i)+row(.2, 1, i)+row(.4, 2, i))
            self.receipts.append((arm, self.issue(arm)))
        for name in ar.HEAD:
            self.files[name] = native({})
        self.get = self.files.__getitem__
        self.enterContext(patch.object(ar, 'protocol', return_value=(
            dict(jacobian=self.jac), dict(runs=self.jobs, gates={}), {})))

    def issue(self, name):
        data = {k: ar.digest(self.files[name+'/'+k]) for k in ar.ARM[1:]}
        data[ar.JAC] = self.jac
        body = native(data)
        self.files[name+'/receipt.json'] = body
        return ar.digest(body)

    def completed_fixture(self):
        # Stub only the long-horizon calculations for packaging tests.
        # Separate tests below exercise the actual time parser.
        def read(path, through, meta, v2):
            self.assertTrue(v2)
            self.assertIsNone(through)
            raw = path.open('rb').read()
            meta.update(through_s=7200, unique_grid=36001, sha256=ar.digest(raw))
            return raw
        def arm(raw, name, gates, full, v2, trial):
            self.assertTrue(full and v2)
            self.assertEqual(raw, self.files[name+'/trace.csv'])
            trial.update(complete=True, observed_checks_passed=True)
        self.enterContext(patch.object(a, 'records', side_effect=read))
        self.enterContext(patch.object(a, 'arm_trace', side_effect=arm))
        self.enterContext(patch.object(a, 'refinement', return_value={'passed': True}))

    def test_roundtrip_all_raw_images_and_stable_hash(self):
        self.completed_fixture()
        data, result = ar.pack(self.get, a.V2, self.receipts)
        self.assertEqual(data, ar.pack(self.get, a.V2, self.receipts)[0])
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertEqual(tuple(z.namelist()), ar.MEMBERS)
            self.assertEqual(z.read('normal/trace.csv'), self.files['normal/trace.csv'])
            if ar.lzma:
                self.assertEqual(z.getinfo('normal/trace.csv').compress_type, zipfile.ZIP_LZMA)
        with patch.object(ar, 'originals', side_effect=AssertionError('Read local acquisition')):
            self.assertEqual(ar.unpack(data, ar.digest(data), a.V2, self.receipts), result)
        for field in ('production_credit', 'admitted', 'whole_plant_qualified',
                      'independent_properties_replayed'):
            self.assertIs(result[field], False)
        self.assertIsNone(result['formal_rank'])
        with self.assertRaises(ValueError):
            ar.unpack(data, 'f'*64, a.V2, self.receipts)

    def test_pre_post_images_preserved_but_prefix_cannot_pass(self):
        self.completed_fixture()
        data, _ = ar.pack(self.get, a.V2, self.receipts)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            trace = ar.RawTrace(archive.read('normal/trace.csv'))
        # Invoke the unmodified reader against the bytes in the archive.
        real = ar.reader()
        with patch.object(real, 'V2_HEADER', ar.digest(self.header)):
            meta = {}
            frames = list(real.records(trace, .2, meta, v2=True))
            self.assertEqual([(t, z['scanNumber']) for t, z in frames],
                             [(0, -1), (0, 0), (1, 0), (1, 1)])
            self.assertEqual(meta['extra_rows'], 2)
            self.assertEqual(meta['raw_rows'], 4)
            self.assertEqual(meta['unique_grid'], 2)
            self.assertEqual(meta['sha256'], ar.digest(self.files['normal/trace.csv'][:-len(row(.4, 2, 0))]))
            with self.assertRaisesRegex(ValueError, 'complete right edge'):
                list(real.records(trace, None, {}, v2=True))
            with patch.object(a, 'records', real.records), patch.object(a, 'arm_trace',
                    side_effect=lambda frames, *args: list(frames)), self.assertRaisesRegex(
                    ValueError, 'complete right edge'):
                ar.unpack(data, ar.digest(data), a.V2, self.receipts)

    def test_unexpected_fields_and_sensitive_data_even_if_rehashed(self):
        for field, data in [('simulation.log', ar.SUCCESS+b'local path\n'),
                            ('plan.json', native({'alternate': True})),
                            ('trace.csv', self.files['normal/trace.csv']+b'private data\n'),
                            ('simulation-exit.json', native(dict(command=[], status=0, elapsed_s=10)))]:
            with self.subTest(field=field), patch.dict(self.files, {'normal/'+field: data}):
                pin = self.issue('normal')
                with self.assertRaises(ValueError):
                    ar.arm_bytes(self.get, self.jobs[0], a.V2, self.jac, pin)

    def test_wrong_plan_receipt_or_jacobian(self):
        with self.assertRaises(ValueError):
            ar.arm_bytes(self.get, self.jobs[0], a.V2, '2'*64, self.receipts[0][1])
        with self.assertRaises(ValueError):
            ar.arm_bytes(self.get, self.jobs[0], a.V2, self.jac, self.receipts[1][1])
        self.files['normal/trace.csv'] += b'1,2,3\n'
        with self.assertRaises(ValueError):
            ar.arm_bytes(self.get, self.jobs[0], a.V2, self.jac, self.receipts[0][1])

    def test_pins_and_order(self):
        for invalid in (self.receipts[:-1], self.receipts[::-1], self.receipts+self.receipts[:1],
                        [(name, 'f'*64) for name in ar.ORDER]):
            with self.assertRaises(ValueError):
                ar.pins(a.V2, invalid)
        with self.assertRaises(ValueError):
            ar.pins(a.ORIGINAL, self.receipts)
        with self.assertRaises(ValueError):
            ar.pinned(b'{"x":1,"x":2}', ar.digest(b'{"x":1,"x":2}'), 'dup')

    def test_unexpected_members_and_duplicate_trace(self):
        self.completed_fixture()
        data, _ = ar.pack(self.get, a.V2, self.receipts)
        stream = io.BytesIO(data)
        with zipfile.ZipFile(stream, 'a') as archive:
            archive.writestr('private.txt', b'extra')
        altered = stream.getvalue()
        with self.assertRaises(ValueError):
            ar.unpack(altered, ar.digest(altered), a.V2, self.receipts)
        self.files['full/trace.csv'] = self.files['normal/trace.csv']
        self.receipts[2] = ('full', self.issue('full'))
        with self.assertRaisesRegex(ValueError, 'Repeated trace'):
            ar.pack(self.get, a.V2, self.receipts)

    def test_deflate_fallback_and_failing_refinement(self):
        self.completed_fixture()
        with patch.object(ar, 'lzma', None), patch.object(a, 'refinement', return_value={'passed': False}):
            data, _ = ar.pack(self.get, a.V2, self.receipts)
            result = ar.unpack(data, ar.digest(data), a.V2, self.receipts)
            self.assertFalse(result['bench_pass'])
            self.assertIn('refinement', result['failures'])
            self.assertFalse(result['production_credit'])


if __name__ == '__main__':
    unittest.main()
