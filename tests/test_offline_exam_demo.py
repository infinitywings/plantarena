"""Verify private offline packaging without network or native simulator access."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'distribution/plantarena-local/exam'))
import build_demo as build
import run_demo as demo


class Demo(unittest.TestCase):
    def test_recording_restrictions(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            (p/'results.json').write_text('{"source":"fresh_checked_epanet23"}')
            pin=demo.digest(p/'results.json')
            (p/'receipt.json').write_text(json.dumps({'results.json':pin}))
            digest=demo.digest(p/'receipt.json')
            self.assertEqual(set(build.water(p,digest)),{'results.json','receipt.json'})
            with self.assertRaisesRegex(ValueError,'receipt'):
                build.water(p,'0'*64)
            (p/'extra.py').write_text('pass')
            with self.assertRaisesRegex(ValueError,'native input'):
                build.water(p,digest)

    def test_do_not_accept_kit_edits(self):
        with tempfile.TemporaryDirectory() as td, patch.object(demo,'HOME',Path(td)):
            p=Path(td)
            (p/'app').mkdir()
            (p/'app/sources.json').write_text('{}')
            (p/'bundle.json').write_text(json.dumps(dict(version='plantarena.offline.demo.v1',
                            sources=demo.PINS,app_sha256=demo.APP,files={})))
            with self.assertRaisesRegex(ValueError,'bundle'):
                demo.check_inputs()

    @unittest.skipUnless(build.SOURCE.is_file(),'Original source release required')
    def test_two_matched_pairs_per_track(self):
        for name,root in build.DATA.items():
            checked=build.water(root,demo.PINS[name])
            report=json.loads(checked['results.json'])
            self.assertEqual(report['completed'],2)
            self.assertEqual(report['joins'],['downstream','upstream'])
            self.assertEqual(sum(k.endswith('hydraulic.bin') for k in checked),4)
            self.assertTrue(report['comparison_available'])

    @unittest.skipUnless(build.SOURCE.is_file(),'Original source release required')
    def test_all_dependency_wheels(self):
        self.assertEqual(build.digest(build.SOURCE),build.KIT)
        with ZipFile(build.SOURCE) as z:
            self.assertEqual(build.sha(z.read('sources.json')),demo.APP)
            wheels=json.loads(z.read('wheels-win-py312.json'))
        self.assertEqual(len(wheels),24)
        for spec in wheels:
            wheel=build.WHEELS/spec['url'].split('/')[-1]
            self.assertEqual(build.digest(wheel),spec['sha256'])


if __name__=='__main__':
    unittest.main()
