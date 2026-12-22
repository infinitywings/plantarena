"""Offline checks for the timing experiment input reconstruction."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import restore_epoch_snapshot as archive


class EpochSnapshot(unittest.TestCase):
    def test_byte_modes(self):
        raw=b'name\nvalue\n'
        crlf=b'name\r\nvalue\r\n'
        self.assertEqual(archive.original(raw,archive.sha(raw)),(raw,'exact'))
        self.assertEqual(archive.original(raw,archive.sha(crlf)),(crlf,'crlf'))
        with self.assertRaises(ValueError):
            archive.original(raw,archive.sha(b'other\n'))
        with self.assertRaises(ValueError):
            archive.original(crlf,archive.sha(raw))

    def test_original_only(self):
        with self.assertRaises(ValueError):
            next(archive.retrieve(['../data']))

    @unittest.skipUnless((ROOT/'.git').exists(),'Requires the frozen revision')
    def test_table(self):
        files,summary=archive.build()
        self.assertEqual(len(summary['converted']),8)
        self.assertEqual((summary['inputs'],summary['arms'],len(files)),(64,8,78))
        self.assertEqual(archive.sha(files['outputs/plantarena_epoch_20261222/trial01/protocol.json']),archive.PIN)
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/'epoch'
            expected=archive.restore(dest,files)
            self.assertEqual(expected,'a4b095a7e12e2a0e11b1d6ee8f50ed6a109121415f061fabae2c4abb50b78ae7')
            self.assertEqual(archive.inspect(dest,files),expected)
            with self.assertRaises(FileExistsError):
                archive.restore(dest,files)
            (dest/'setup/run_handoff_epochs.py').write_bytes(b'')
            with self.assertRaises(ValueError):
                archive.inspect(dest,files)


if __name__=='__main__':
    unittest.main()
