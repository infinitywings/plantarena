"""Checks for the Git-only water recording and six-wheel replay path."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

ENTRY = Path(__file__).resolve().parents[1] / 'distribution/plantarena-local/exam/replay_water.py'
spec = importlib.util.spec_from_file_location('checkout_replay', ENTRY)
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)


class ReplayChecks(unittest.TestCase):
    def test_full_inventory_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            plan, files = replay.restore(folder)
            self.assertEqual(len(plan['sources']), 43)
            self.assertEqual(len([f for f in (folder/'data').rglob('*') if f.is_file()]), 110)
            self.assertEqual(len([f for f in (folder/'app').rglob('*') if f.is_file()]), 46)
            self.assertEqual(replay.score_files(files, files), 38)
            with self.assertRaises(FileExistsError):
                replay.restore(folder)

    def test_original_digest_after_lf_recovery(self):
        with tempfile.TemporaryDirectory() as work:
            file = Path(work) / 'sample'
            raw = b'first\nsecond\n'
            pin = replay.sha(raw)
            file.write_bytes(raw.replace(b'\n', b'\r\n'))
            self.assertEqual(replay.pinned(file, pin), raw)
            file.write_bytes(b'first\r\nchanged\r\n')
            with self.assertRaisesRegex(ValueError, 'Changed input'):
                replay.pinned(file, pin)

    def test_costs_can_change_but_fixed_results_cannot(self):
        ref = replay.read(replay.FIXTURE/'original-receipt.json')
        actual = dict(ref)
        actual['fixed/rolling/cost.json'] = '0'*64
        self.assertEqual(replay.score_files(actual, ref), 38)
        actual['report.json'] = '0'*64
        with self.assertRaisesRegex(ValueError, 'Changed replay'):
            replay.score_files(actual, ref)
        with self.assertRaisesRegex(ValueError, 'inventory'):
            replay.score_files({**ref, 'extra.json': '0'*64}, ref)
        del actual['fixed/rolling/cost.json']
        with self.assertRaisesRegex(ValueError, 'inventory'):
            replay.score_files(actual, ref)

    def test_guarded_archive_and_plan(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            bad = root / 'changed'
            bad.mkdir()
            (bad/'water-pairs.zip').write_bytes(b'wrong archive')
            (bad/'original-receipt.json').write_bytes((replay.FIXTURE/'original-receipt.json').read_bytes())
            with patch.object(replay, 'FIXTURE', bad), self.assertRaisesRegex(ValueError, 'archive digest'):
                replay.restore(root/'study')
            self.assertFalse((root/'study/data').exists())
            with patch.object(replay, 'PLAN', 'f'*64), self.assertRaisesRegex(ValueError, 'Changed input'):
                replay.restore(root/'other')


if __name__ == '__main__':
    unittest.main()
