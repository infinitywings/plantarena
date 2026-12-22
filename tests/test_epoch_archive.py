"""In-memory tamper controls and optional replay of the pinned six-arm subset."""
from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve().parents[1]/'setup/read_epoch_archive.py'
SPEC = importlib.util.spec_from_file_location('reader', SCRIPT)
reader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reader)
PREVIEW = os.getenv('PLANTARENA_EPOCH_PREVIEW')
FINAL = os.getenv('PLANTARENA_EPOCH_ARCHIVE')
PIN = os.getenv('PLANTARENA_EPOCH_RECEIPT')


class Controls(unittest.TestCase):
    def test_safe_selection(self):
        for size, amount in [(4,46), (6,66), (8,91)]:
            members = reader.roster(size)
            self.assertEqual(len(members), amount)
            self.assertTrue(all(Path(k).suffix in ('.json','.jsonl') for k in members))
            self.assertFalse(any(token in p for p in members for token in
                                 ('controller_states','joint_commands','manifest.json','log/','..',':')))
            self.assertEqual(size==8, 'results.json' in members)
            for i, arm in enumerate(reader.d.ORDER):
                self.assertEqual(i < size, arm+'/server/part_trace.jsonl' in members)
                self.assertEqual(i < size and '_sync_' in arm, arm+'/client/start_sync.json' in members)
                self.assertEqual(i < size and '_sync_' in arm, arm+'/server/start_sync.json' in members)
        for n in (True, 0, 2, 7, 9):
            with self.assertRaises(ValueError):
                reader.roster(n)

    def test_external_receipt_required_before_native_files(self):
        for receipt in (None, False, '1', '0'*64+'\n', 'missing'):
            with self.assertRaises(ValueError):
                reader.verify(SCRIPT.parent,receipt)
        with self.assertRaises(ValueError):
            reader.verify(SCRIPT.parent,'0'*64, count=6)
        with self.assertRaisesRegex(ValueError,'receipt misses'):
            reader.authenticate(lambda n: self.fail('Read before checking inventory'),8,{})

    def test_path_and_secret_controls(self):
        for bad in (b'{"path":"C:/demo/temp"}', b'"/home/demo"', b'"private key"', b'"api_key"', b'bin\x00'):
            self.assertTrue(reader.UNSAFE.search(bad))
        self.assertFalse(reader.UNSAFE.search(b'{"held_objects":["/World/Workpiece"]}'))

    def test_mixed_gate_refused(self):
        with self.assertRaisesRegex(ValueError,'Mixed startup'):
            reader.compare(dict(barrier_flags=None),dict(barrier_flags={}))


@unittest.skipUnless(PREVIEW, 'Set PLANTARENA_EPOCH_PREVIEW to the six-arm preview directory')
class Preview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive = Path(PREVIEW)/'timing.zip'
        with ZipFile(cls.archive) as z:
            cls.raw = {k:z.read(k) for k in z.namelist()}

    def test_original_only(self):
        with patch.object(reader.d, 'inventory', side_effect=AssertionError('Tried to read entire native arm')):
            review = reader.verify(PREVIEW,count=6)
        self.assertEqual(review['members'],66)
        self.assertEqual(review['status'],'preview')
        self.assertFalse(review['raw_controller_streams_verified'])
        self.assertFalse(review['full_inventory_verified'])
        self.assertIsNone(review['preliminary_improvement'])
        self.assertEqual(review['comparisons']['b_ordinary']['prehold_occupancy_differences'], [116])
        self.assertEqual(review['comparisons']['a_sync']['export_shift'], [4,349,345])
        self.assertEqual(review['comparisons']['zero_hold_ordinary']['export_shift'], [-60,-64,-71])
        self.assertNotIn('b_sync',review['comparisons'])
        self.assertEqual(review['arms']['a_sync_ref']['exports'],[4336,8686,13025])
        self.assertEqual(review['arms']['a_sync_hold']['jobs'][1]['departed'],8188)
        self.assertEqual(review['archive_sha256'],'d5ff79fce2cf4e98e64cef068f8ecb6b2797e2530ef64217c425c4817835cadd')

    def test_wrong_roster(self):
        with self.assertRaisesRegex(ValueError,'ZIP inventory'):
            reader.read_archive(self.archive, 4, None)

    def test_altered_member_or_anchor(self):
        for target in ('a_sync_ref-audit.json','a_sync_hold/server/part_trace.jsonl',
                       'a_ordinary_ref/server/job_protocol.jsonl','a_sync_ref/client/start_sync.json'):
            def get(name):
                return self.raw[name]+(b' ' if name == target else b'')
            with self.subTest(target=target), self.assertRaisesRegex(ValueError,'digest mismatch'):
                reader.authenticate(get,6,None)

    def test_reject_altered_barrier_record_independent_of_hash(self):
        native = self.raw.copy()
        member = 'a_sync_ref/server/start_sync.json'
        receipt = json.loads(native[member])
        receipt['accepted'] = False
        native[member] = json.dumps(receipt).encode()
        with self.assertRaisesRegex(ValueError,'barrier|gate'):
            reader.physical(native,'a_sync_ref',json.loads(native['protocol.json']))

    def test_committed_job_identity(self):
        native = self.raw.copy()
        member = 'a_ordinary_hold/server/integrated_result.json'
        record = deepcopy(json.loads(native[member]))
        record['physical_jobs'][1]['completion']['id'] = 'another'
        native[member] = json.dumps(record).encode()
        with self.assertRaisesRegex(ValueError,'commitment'):
            reader.physical(native,'a_ordinary_hold',json.loads(native['protocol.json']))


@unittest.skipUnless(FINAL and PIN, 'Provide final archive path and external receipt digest')
class Closed(unittest.TestCase):
    def test_registered_result(self):
        result = reader.verify(FINAL, PIN)
        self.assertEqual(result['status'],'verified_subset')
        self.assertEqual(len(result['arms']),8)
        self.assertEqual(len(result['comparisons']),6)
        self.assertEqual(len(result['conditions']),5)
        self.assertEqual(result['members'],91)
        self.assertFalse(result['admitted'])
        self.assertFalse(result['full_inventory_verified'])
        self.assertEqual(result['preliminary_improvement'], all(result['conditions'].values()))

    def test_external_pin(self):
        with self.assertRaisesRegex(ValueError,'Changed receipt'):
            reader.verify(FINAL,'0'*64)


if __name__ == '__main__':
    unittest.main(verbosity=2)
