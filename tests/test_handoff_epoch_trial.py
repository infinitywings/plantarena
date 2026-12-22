"""Controls on the prospective timing comparison. No simulation runs."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from setup import run_handoff_epochs as trial


class NativeTrial(unittest.TestCase):
    def test_sequence(self):
        self.assertEqual(trial.CASES[:4],tuple('a_'+v for v in trial.SEQUENCE))
        self.assertEqual([v[2:] for v in trial.CASES[4:]],list(reversed(trial.SEQUENCE)))
        for tag in trial.CASES:
            cfg=trial.config(tag)
            self.assertEqual('handoff_start' in cfg,'_sync_' in tag)
            self.assertEqual(cfg.pop('handoff_start',trial.OPTION),trial.OPTION)
            self.assertEqual(cfg,trial.WORK.campaign(tag.endswith('_hold')))

    def test_nonzero_difference_before_hold(self):
        a=self.fixture()['a_ordinary_ref']
        b=deepcopy(a)
        b['inspection_tick']+=45
        b['measured_hold_ticks']=360
        b['exports'][1]+=410
        b['public'][120]=1
        b['public'][122]=1
        comparison=trial.pairing(a,b,[[4500,9000,13500]])
        self.assertEqual(comparison['remaining'],5)
        self.assertEqual(comparison['prehold_occupancy_differences'],[120])
        self.assertEqual(comparison['fixed_calendars'][0]['new_misses'],[2])

    @staticmethod
    def fixture():
        results={}
        for tag in trial.CASES:
            sync='_sync_' in tag
            hold=tag.endswith('hold')
            offset=0 if sync or not hold else 30
            delay=int(hold)*360
            results[tag]=dict(home=721+offset,first_pick=1620+offset,inspection_tick=7320+offset,
                measured_hold_ticks=delay,exports=[4320+offset,8700+offset+delay,13040+offset+delay],
                ids=['a','b','c'],geometry='fixed',runtime='sample',public=[0]*301,
                barrier={'verified':True} if sync else None)
        return results

    def test_ties_and_mixed_groups(self):
        results=self.fixture()
        before=deepcopy(results)
        base=trial.contrasts(results,[[4500,9000,13500]])
        self.assertTrue(base['preliminary_improvement'])
        self.assertEqual(results,before)
        for mode in ['tie','zero_hold','public']:
            with self.subTest(mode=mode):
                z=deepcopy(results)
                if mode=='tie':
                    z['a_sync_hold']['inspection_tick']+=30
                elif mode=='zero_hold':
                    z['b_sync_ref']['exports'][0]+=1
                else:
                    z['a_sync_hold']['public'][1]=1
                self.assertFalse(trial.contrasts(z,[[4500,9000,13500]])['preliminary_improvement'])
        for key,new in [('ids',['bad']),('runtime','wrong'),('barrier',None),('home',722),
                        ('geometry','other'),('measured_hold_ticks',0)]:
            z=deepcopy(results)
            z['a_sync_hold'][key]=new
            with self.assertRaises(ValueError):
                trial.contrasts(z,[[4500,9000,13500]])
        results.pop('b_sync_ref')
        with self.assertRaises(ValueError):
            trial.contrasts(results,[[4500,9000,13500]])

    @unittest.skipUnless((trial.ROOT/'outputs/profile_demo/handoff_profile_sweep_20261211/s203_short/pair').exists(),
                         'Requires original paired evidence')
    def test_registered_sources_and_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'pilot'
            pin=trial.register(path)
            approved=trial.approved(path,pin)
            self.assertEqual(approved['registered_arms'],8)
            self.assertEqual(approved['detector_invocations'],0)
            with self.assertRaises(ValueError):
                trial.approved(path,'0'*64)
            with self.assertRaises(FileExistsError):
                trial.register(path)
            (path/'b_sync_ref.json').write_text('{}')
            with self.assertRaises(ValueError):
                trial.approved(path,pin)

    @unittest.skipUnless((trial.ROOT/'outputs/profile_demo/handoff_profile_sweep_20261211/s203_short/pair').exists(),
                         'Requires original paired evidence')
    def test_previously_observed_control(self):
        folder=trial.ROOT/'outputs/profile_demo/handoff_profile_sweep_20261211/s203_short/pair'
        arms=[]
        for role in ['reference','case']:
            root=folder/role/'native'
            arms.append(trial.observed_times(root,trial.audit.physical(root,False)))
        pair=trial.pairing(*arms,trial.design()['calendars'])
        self.assertEqual(pair['inspection'],-30)
        self.assertEqual(pair['hold'],361)
        self.assertEqual(pair['remaining'],-1)
        self.assertEqual(pair['fixed_calendars'][1]['new_misses'],[])
        self.assertEqual(pair['fixed_calendars'][0]['new_misses'],[2,3])


if __name__=='__main__':
    unittest.main()
