"""Regression checks against the original English guest wording and refusals."""
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest

ROOT=Path(__file__).resolve().parents[1]
g=runpy.run_path(str(ROOT/'setup/guided_water.py'))
TEXT=('I want to spot abnormal water delivery to two equally served customers. '
      'We have a pump, a tank and parallel filters. I do not know where the backup line joins.')


class Guide(unittest.TestCase):
    def test_unknown_is_an_explicit_comparison(self):
        mapping,panel=g['interpret'](dict(brief=TEXT))
        self.assertEqual(mapping['original']['brief'],TEXT)
        self.assertEqual(len(mapping['uncertain']),2)
        self.assertEqual([(c['spec']['filters'],c['spec']['outlets'],c['spec']['join']) for c in panel['cells']],
                         [(2,2,'downstream'),(2,2,'upstream')])
        for edit in mapping['edits']:
            self.assertEqual(TEXT[edit['start']:edit['end']],edit['original'])

    def test_numeric_disambiguation_is_preserved(self):
        for tail in [' Demand is 4 L/s.',' Each needs 4 L/s.']:
            self.assertNotEqual(g['interpret'](dict(brief=TEXT+tail))[1]['status'],'ready')
        self.assertEqual(g['interpret'](dict(brief=TEXT+' Total demand is 4 L/s.'))[1]['status'],'ready')

    def test_do_not_replace_known_count(self):
        for before in ('three','no','one','perhaps'):
            mapping,panel=g['interpret'](dict(brief=TEXT.replace('parallel',before+' parallel')))
            self.assertNotEqual(panel['status'],'ready')
            self.assertNotIn('filters',[e['field'] for e in mapping['edits']])

    def test_conflicts(self):
        for request in [dict(brief=TEXT,reserve_join='upstream'),dict(brief=TEXT,filters=1),
                        dict(brief=TEXT+' The backup joins downstream of the filter.')]:
            with self.assertRaises(ValueError):
                g['interpret'](request)

    def test_mapping_pin(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)/'plan'
            mapping,pin=g['create'](dict(brief=TEXT),None,folder)
            self.assertEqual(len(g['check_mapping'](folder,pin)['order']),2)
            path=folder/'interpretation.json'
            path.write_bytes(path.read_bytes().replace(b'two equally',b'three equally'))
            with self.assertRaisesRegex(ValueError,'digest'):
                g['check_mapping'](folder,pin)
            with self.assertRaises(ValueError):
                g['check_mapping'](folder,g['s'].digest(path))


if __name__=='__main__':
    unittest.main()
