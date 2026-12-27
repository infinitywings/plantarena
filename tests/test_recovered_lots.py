"""Test lot provenance and phase sequencing independently of production output."""
from pathlib import Path
import json
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
from recovered_lots import LotWitness

PLAN=json.loads((ROOT/'configs/design/recovery_wet_control_v1.json').read_bytes())
TRANSITIONS=[dict(lot=lot,state=state,time_s=(lot-1)*10+state) for lot in (1,2) for state in range(1,8)]
TRANSITIONS.append(dict(lot=2,state=8,time_s=18))


def points():
    for i in range(201):
        t=i/10
        received=[min(1.,max(0.,t-start)) for start in (6,16)]
        lot1,lot2=received
        total=lot1+lot2
        r={'time':t,'rec.evapP':20000.,'rec.condP':10000.,'rec.evapVol':.002,'rec.condVol':.003,
           'rec.condensateKg':t*.12,'rec.rejectKg':.02,'rec.bKg':.1,'rec.acceptedKg':total,
           'wet.admittedMass':total,'rec.acceptedT':total*2e-6,'rec.accepted':float(6<=t<7 or 16<=t<17),
           'rec.acceptedOrigin[1]':.85*lot1+.05*lot2,'rec.acceptedOrigin[2]':.92*lot2}
        for j in (1,2):
            r[f'wet.admittedOrigin[{j}]']=r[f'rec.acceptedOrigin[{j}]']
            for lane in (1,2):
                r[f'wet.line[{lane}].stockFeed.transferredOrigin[{j}]']=received[j-1]*.01 if t>=18 else 0.
        yield r


class Lots(unittest.TestCase):
    def review(self, transform=None, transitions=TRANSITIONS):
        witness=LotWitness(PLAN)
        for row in points():
            if transform:
                transform(row)
            witness.add(row)
        return witness.report(dict(transitions=transitions))

    def test_mixed_carryover(self):
        result=self.review()
        self.assertTrue(result['passed'])
        self.assertAlmostEqual(result['measured_windows'][1]['origin'][0],.05)

    def test_missing_permit(self):
        self.assertFalse(self.review(transitions=TRANSITIONS[1:])['passed'])

    def test_previous_lot_only(self):
        def retained(z):
            z['rec.acceptedOrigin[2]']=0.
            z['wet.admittedOrigin[2]']=0.
        self.assertFalse(self.review(retained)['passed'])

    def test_absent_draw(self):
        def idle(z):
            z['wet.line[2].stockFeed.transferredOrigin[1]']=0.
        self.assertFalse(self.review(idle)['passed'])

    def test_early_draw(self):
        def early(z):
            z['wet.line[2].stockFeed.transferredOrigin[2]']=.01
        self.assertIn('early_origin',self.review(early)['first_failures_s'])

    def test_chemistry(self):
        def grade(z):
            z['rec.acceptedT']*=.85
        self.assertIn('measured_quality',self.review(grade)['first_failures_s'])

    def test_meter_discontinuity(self):
        def mismatch(z):
            if z['time']==6.5:
                z['wet.admittedMass']+=.1
        self.assertIn('S102_mismatch',self.review(mismatch)['first_failures_s'])


if __name__=='__main__':
    unittest.main()
