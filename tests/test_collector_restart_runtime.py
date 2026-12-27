"""Data-only checks of restoration and acknowledged-but-unread results."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'setup'))
import audit_collector_restart as r


class RestartControl(unittest.TestCase):
    def setUp(self):
        self.base=dict(seq=29612,tick=29612,qw=[0]*122,ql=[0]*21)
        self.base['qw'][0]=self.base['ql'][0]=29612
        self.row=copy.deepcopy(self.base)
        self.row.update(begin_ns=100,end_ns=150)

    def test_check_image(self):
        self.assertEqual(r.compare(self.row,self.base,99,False),150)
        for update in (dict(begin_ns=95),dict(begin_ns=151),dict(tick=29611),dict(seq=29613),
                       dict(seq=True),dict(received_after_reconnect=True)):
            with self.assertRaises(ValueError):
                r.compare(dict(self.row,**update),self.base,99,False)

    def test_metered_words_exact(self):
        for k,i in [('qw',0),('qw',15),('qw',27),('qw',29),('qw',30),('qw',43),('ql',0),('ql',18)]:
            row=copy.deepcopy(self.row)
            row[k][i]+=1
            with self.assertRaises(ValueError):
                r.compare(row,self.base,0,False)

    def test_acknowledged_only_at_split(self):
        with self.assertRaises(ValueError):
            r.compare(dict(self.base,received_after_reconnect=True),self.base,0,True)
        self.base['seq']=self.base['tick']=self.base['qw'][0]=self.base['ql'][0]=29613
        self.assertEqual(r.compare(dict(self.base,received_after_reconnect=True),self.base,300,True),300)
        with self.assertRaises(ValueError):
            r.compare(dict(self.base,received_after_reconnect=False),self.base,300,True)

    def test_full_restart_if_present(self):
        archive=r.BASE/'restart01'
        if not (archive/'result.json').exists():
            self.skipTest('Requires the controller-only recovery evidence')
        report=r.audit(archive)
        self.assertEqual(report['prefix'],report['redrive'])
        self.assertTrue(report['acknowledgement_reused'])
        self.assertEqual(report['application_writes'],59349)
        self.assertEqual(report['physical_events_issued'],0)
        self.assertFalse(report['whole_testbed_qualified'])


if __name__=='__main__':
    unittest.main()
