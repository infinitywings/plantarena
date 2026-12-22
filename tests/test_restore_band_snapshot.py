"""Negative controls for the archived production input reconstruction."""
from pathlib import Path
import json
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import restore_band_snapshot as s


class Snapshot(unittest.TestCase):
    def test_text_and_binary_boundaries(self):
        self.assertEqual(s.transform(b'one\ntwo\n','crlf'),b'one\r\ntwo\r\n')
        self.assertEqual(s.transform(b'a\0b','exact'),b'a\0b')
        for data,mode in [(b'\0\n','crlf'),(b'a\r\n','crlf'),(b'\n','unexpected')]:
            with self.assertRaises(ValueError):
                s.transform(data,mode)

    def test_untrusted_paths(self):
        for name in ('../discard','/root','a/../b','a//b','C:/file','.git/config','a\nb','a\\b'):
            with self.assertRaises(ValueError):
                s.path_name(name)

    def test_reread_missing_changed_and_extra(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/'new'
            content={'source/a':b'abcdef','manifest.json':b'{}'}
            result=s.restore(dest,content)
            self.assertEqual(s.inspect(dest,content),result)
            with self.assertRaises(FileExistsError):
                s.restore(dest,content)
            with self.assertRaises(ValueError):
                s.inspect(dest,dict(content,missing=b'absent'))
            (dest/'source/a').write_bytes(b'abcdeF')
            with self.assertRaises(ValueError):
                s.inspect(dest,content)
            (dest/'source/a').write_bytes(content['source/a'])
            (dest/'extra').write_bytes(b'')
            with self.assertRaises(ValueError):
                s.inspect(dest,content)

    def test_changed_source_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            (folder/'sources.json').write_text('{}',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'Source map changed'):
                s.inputs(folder)

    @unittest.skipUnless((ROOT/'.git').exists(), 'Requires the registered Git source commit')
    def test_archive(self):
        content,receipt=s.inputs()
        self.assertEqual(receipt['exact_inputs'],128)
        self.assertEqual(receipt['git_modes'],dict(exact=66,crlf=57))
        self.assertEqual(receipt['generated'],5)
        with tempfile.TemporaryDirectory() as tmp:
            key=s.restore(Path(tmp)/'restored',content)
        expected=json.loads((s.EVIDENCE/'rebuild01.json').read_bytes())
        self.assertEqual(key,expected['inventory_sha256'])
        self.assertEqual(receipt['source_bytes'],2259247)
        self.assertFalse(receipt['simulation_started'])


if __name__ == '__main__':
    unittest.main()
