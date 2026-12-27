"""Negative controls for the independent coupled V3 readback."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'setup'))
import audit_collector_plant as review


class TestIndependentChecks(unittest.TestCase):
    def test_first_gate_applies_at_boundary(self):
        limits = review.read(review.CFG)['limits']
        for share, good in ((.569,False),(.57,True),(.589,True),(.631,False)):
            with self.subTest(share=share):
                result=review.candidate([1.,share*2e-6,2e5],'B',limits)
                self.assertEqual(result['inside_candidate_limits'],good)

    def test_one_step_cannot_be_reused(self):
        fields = dict(frame=12,steps=12,time_s=.1,pre=[1/120],post=[1/120],
                      q=[1.,0.,0.,0.],p=[3.15,-1.02,.92],v=[0.,0.,0.],
                      nozzle=[3.15,-.75,.98],mass_kg=.12)
        self.assertEqual(review.pose(fields,12,0.),(True,False,True))
        for mutation in (dict(pre=[]),dict(post=[1/60]),dict(mass_kg=.13),dict(steps=11),
                         dict(p=[3.15,-.75,.92],nozzle=[3.15,-.75,.92])):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                review.pose({**fields,**mutation},12,0.)

    def test_no_compensation_for_opposite_velocity_errors(self):
        rows=[dict(p=[3.15,-1.02+max(0,min(x-1,241-x))*.27/120,.92],
                   v=[0.,0.,0.]) for x in range(242)]
        result=review.motion(rows,1,121,241)
        self.assertFalse(result['velocity_consistent'])

    def test_dry_identity(self):
        self.assertEqual(review.id_of(1001,'A'),'A000')
        self.assertIsNone(review.id_of(0,'B'))
        with self.assertRaises(ValueError):
            review.id_of(1001,'B')

    def test_wrong_time_or_applied_value(self):
        q = [0]*122
        q[0],q[2] = 1,1
        values = [1,2<<40,60<<40]+[0]*20
        words = [1,2,0,561,306]+[0]*11+[(x>>k)&65535 for x in values for k in (48,32,16,0)]
        tx=dict(tick=1,seq=1,qw=q,ql=[1]+[0]*20,written=words,diff=[])
        review.check_input(1,tx,[0]*20,None,[0]*28)
        with self.assertRaises(ValueError):
            review.check_input(1,tx,[0]*20,None,[0]*27+[1.])
        with self.assertRaises(ValueError):
            review.check_input(2,tx,[0]*20,None,[0]*28)
        words[14]=1
        with self.assertRaises(ValueError):
            review.check_input(1,tx,[0]*20,None,[0]*28)
