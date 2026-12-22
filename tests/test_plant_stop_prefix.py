"""Independent data-only controls for the S1 V3 fixed stop reader."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import review_plant_stop_prefix as r


class Masks(unittest.TestCase):
    @staticmethod
    def quiet():
        q=[0]*372
        q[4],q[31]=1,2
        q[157:159]=[1,15]
        q[169:171]=[1,8]
        return q

    def test_independent_bits(self):
        self.assertEqual(r.reasons(self.quiet()),[])
        for i,(index,value) in enumerate(((267,1),(142,2),(157,2),(158,4),(169,6),(170,7),
                                          (177,1001),(178,2001),(31,3))):
            q=self.quiet()
            q[index]=value
            q[369]=1<<i
            with self.subTest(bit=i):
                self.assertEqual(r.reasons(q),[r.REASONS[i]])
                q[369]=0
                with self.assertRaises(ValueError):
                    r.reasons(q)

    def test_wet_only_wait(self):
        q=self.quiet()
        q[169]=4
        q[177],q[181]=1004,1
        self.assertEqual(r.reasons(q),[])
        q[61]=1
        self.assertRaises(ValueError,r.reasons,q)

    def test_idle_until_depleted(self):
        q=[0]*122
        q[121]=1
        q[91]=3
        q[120]=1
        self.assertEqual(r.wet_status(q,1,1.99774)['not_ready'],[])
        self.assertRaises(ValueError,r.wet_status,q,1,1.99775)
        q[120]=0
        self.assertEqual(r.wet_status(q,1,1.99775)['not_ready'],['waiting'])
        q[91]=4
        self.assertEqual(r.wet_status(q,1,.5)['not_ready'],['tail'])

    def test_held_boundary_and_cip_status(self):
        for phase,code in [(0,1),(7,8),(9,10)]:
            q=[0]*122
            q[121],q[66],q[48],q[119]=1,1,phase,code
            self.assertEqual(r.wet_status(q,0,.77)['not_ready'],[])
        for phase in (10,11,12,13,14):
            q=[0]*122
            q[121],q[66],q[48],q[52]=1,1,phase,3
            self.assertEqual(r.wet_status(q,0,.77)['not_ready'],[r.PHASE[phase]])
            q[119]=1
            self.assertRaises(ValueError,r.wet_status,q,0,.77)

    def test_mismatched_window_rejected(self):
        for n in (3999,5900.,None,True,9001):
            with self.subTest(intervals=n),self.assertRaises(ValueError):
                r.audit(n)


class Disposition(unittest.TestCase):
    def setUp(self):
        self.w = object.__new__(r.Evidence)
        self.w.owner = {u:dict(rest=None,requested=None,reserved=None,confirmed=None) for u in r.UID}
        self.w.verdict = {'A000':dict(tick=100,verdict='REJECT'),'B000':dict(tick=120,verdict='PASS')}
        self.w.expected=[]
        self.q=[0]*372

    def test_ordinary_reject_and_absence(self):
        self.q[307]=1001
        self.w.qa_scan(600,self.q)
        self.q[305]=1001
        self.w.qa_scan(36600,self.q)
        self.assertIsNone(self.w.owner['A000']['confirmed'])
        self.q[305]=self.q[307]=0
        self.q[308]=self.q[316]=1
        self.w.qa_scan(36630,self.q)
        self.assertEqual(self.w.owner['A000']['confirmed'],36630)
        self.assertEqual([e['event'] for e in self.w.expected],['reserved','received'])

    def test_hold_request_cannot_clear_early(self):
        self.q[306]=2001
        self.w.qa_scan(600,self.q)
        self.q[304]=2001
        self.w.qa_scan(36600,self.q)
        self.assertIsNone(self.w.owner['B000']['reserved'])
        self.q[304]=0
        self.assertRaises(ValueError,self.w.qa_scan,36630,self.q)

    def test_second_slot_has_no_credit(self):
        self.q[306]=2001
        self.w.qa_scan(600,self.q)
        self.q[304]=2001
        for t in range(36600,42601,30):
            self.w.qa_scan(t,self.q)
        self.assertEqual(self.w.expected[-1]['slot'],1)
        self.assertIsNone(self.w.owner['B000']['confirmed'])
        self.q[306]=self.q[304]=0
        self.q[308]=2
        self.assertRaises(ValueError,self.w.qa_scan,42630,self.q)

    def test_dock_identity(self):
        self.q[306]=1001
        self.assertRaises(ValueError,self.w.qa_scan,600,self.q)


@unittest.skipUnless((r.OUT/'protocol.json').is_file(),'Local acquisition protocol required')
class Recorded(unittest.TestCase):
    def test_registration(self):
        self.assertEqual(r.protocol(),r.read(r.OUT/'protocol.json'))

    @unittest.skipUnless((r.OUT/'cut_5300_v2.json').is_file(),'Previous measured cut needed')
    def test_coupled_snapshot(self):
        document = r.read(r.OUT/'cut_5300_v2.json')
        self.assertEqual(r.sha(r.OUT/'cut_5300_v2.json'),
                         'a40a8bb0cfef7ef80259621f525016e9591f1434f76766268dad97ab19f74569')
        self.assertEqual(document['intervals'],5300)
        self.assertFalse(document['complete_campaign'])
        self.assertFalse(document['comparison']['all_parked_checks_pass'])
        for k,pin in r.PINS.items():
            record = document['attempts'][k]
            self.assertEqual(record['manifest'],pin)
            self.assertEqual(record['state'],'STOPPING')
            self.assertEqual(record['restart_status'],'not_observed')
            self.assertEqual(record['attributed_scans']['wet_only'],249)
            self.assertEqual(record['terminal']['by_item']['A000']['positions'],7200)
            self.assertIsNone(record['terminal']['by_item']['B000']['observed_absence'])
            self.assertEqual(record['additional_grants'],['B005','A006'])

    @unittest.skipUnless((r.BASE/'plant01/short/run01/attempt_1/result.json').exists(),
                         'Closed joint arm required')
    def test_prior_replay_and_held_custody(self):
        # Exercise the complete baseline up to the archived endpoint, without
        # opening any live trial or inferring progress in a different arm.
        observed = r.arm('plant01',6792)
        prior = r.read(r.BASE/'plant01/closed01/report.json')['chain']
        self.assertEqual(observed['state'],'RUN')
        self.assertEqual(observed['transitions'],[[240000,1],[400830,2],[406830,3],[406890,0]])
        self.assertEqual(observed['held_order_changes'],[[240000,[1002,2002]],[406830,[]]])
        self.assertEqual(observed['stopped_observations'],200)
        self.assertEqual(observed['first_wet_consent_consumed_tick'],400830)
        self.assertEqual(observed['first_held_per_line_ticks'],{'A':299760,'B':400800})
        self.assertEqual(observed['first_dry_clear_tick'],284370)
        self.assertEqual(observed['terminal']['by_item']['B000']['positions'],8400)
        self.assertEqual(observed['restart']['images'],prior['controller_restart']['image_digest'])
        self.assertEqual(observed['first_charge_after_resume_ticks'],{'A':406860,'B':406860})
        self.assertFalse(observed['parked']['passed'])


if __name__=='__main__':
    unittest.main()
