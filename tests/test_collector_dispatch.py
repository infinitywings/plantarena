"""Record-only replay of the two IEC startup timer variants."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'setup'))
import check_collector_dispatch as timer


class Dispatch(unittest.TestCase):
    def test_only_timer_changes(self):
        before = timer.generator.BLOCK.read_bytes()
        after = timer.dispatch_source()
        self.assertEqual(after.count(b'IF Phase <> 0 AND Age <'),1)
        self.assertEqual(before,after.replace(b'IF Phase <> 0 AND Age <',b'IF Age <'))

    @unittest.skipUnless((timer.POOL/'dispatch02/report.json').is_file(),'local C++ archive absent')
    def test_exact_observed_and_synthetic_prefixes(self):
        p=timer.POOL/'dispatch02'
        report=timer.read(p/'report.json')
        cases=timer.inputs()
        self.assertEqual(timer.sha(timer.fixtures.wire(cases)),report['inputs'])
        saved=[]
        for name in ['v3','v4']:
            raw=(p/(name+'_run.stdout')).read_bytes()
            self.assertEqual(timer.sha(raw),report['generated'][name]['trace'])
            saved.append(timer.fixtures.prior.decode(cases,raw))
        result=timer.compare(*saved)
        self.assertEqual(result['unchanged_scans'],12862)
        self.assertEqual(result['observed_v3_scans'],310)
        self.assertEqual(result['captured_suffixes'],17)
        self.assertEqual(saved[0]['captured_1'][20]['Dose'],1)
        self.assertEqual(saved[1]['captured_1'][20]['Dose'],0)
        self.assertEqual(saved[1]['captured_1'][21]['Dose'],1)
        saved[1]['held_30001'][-1]['Failure']=8
        with self.assertRaises(ValueError):
            timer.compare(*saved)


if __name__=='__main__':
    unittest.main()
