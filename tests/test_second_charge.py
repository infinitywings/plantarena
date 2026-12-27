"""Negative controls for material custody and an optional immutable native fixture."""
import io
import math
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'setup'))
import review_second_charge as r

GATE=1e-6
EMPTY=(0.,0.,0.)
POLICY=dict(gates=dict(origin_kg=1e-7,origin_witness_kg=GATE,reverse_kg=1e-8,mass_kg=1e-6),
            program=[dict(second_charge_not_before_s=1),dict(second_charge_not_before_s=2)])


class Controls(unittest.TestCase):
    def test_native_clock_and_exact_tenth_share_tick(self):
        k=[60414,60414]
        self.assertTrue(r.same_grid(k,[6041.399999996696,6041.399999996696],1e-7))
        self.assertTrue(r.same_grid([None,61807],[None,6180.7],1e-7))
        for values in ([6041.3,6041.4],[6041.4,6041.400001],[6041.4,float('nan')],
                       [None,6041.4],[6041.4],['6041.4',6041.4]):
            self.assertFalse(r.same_grid(k,values,1e-7))
        self.assertFalse(r.same_grid([0],[False],1e-7))
        self.assertFalse(r.same_grid([None],[0.],1e-7))

    def test_only_exact_prefix(self):
        stream=io.BytesIO(b'a\r\nb\r\nfuture\r\n')
        self.assertEqual(list(r.bounded(stream,6)),[b'a\r\n',b'b\r\n'])
        self.assertEqual(stream.tell(),6)
        for size in (0,2,7):
            with self.assertRaises(ValueError):
                list(r.bounded(io.BytesIO(b'a\r\nb\r\n'),size))

    def test_threshold_order_and_delay(self):
        self.assertIsNone(r.first(2,GATE,None,GATE))
        self.assertEqual(r.first(2,math.nextafter(GATE,math.inf),None,GATE),2)
        self.assertIsNone(r.first(2,-1e-20,None,GATE))
        events=r.observation([('admit',100),('stock',100),('feed',130),('reactor',220),('outlet',None)])
        self.assertEqual([e['lag_s'] for e in events],[None,0.,3.,9.,None])
        for path in [[('admit',None),('feed',100)],[('admit',80),('feed',79)]]:
            with self.assertRaises(ValueError):
                r.observation(path)

    def test_no_head_credit_until_closed_and_quiet(self):
        slot=r.Slot()
        now=(1.,.01,.03)
        slot.update(1,True,EMPTY,now,True,GATE)
        for k in range(2,7):
            slot.update(k,False,now,now,True,GATE)
        self.assertEqual(slot.total,list(EMPTY))
        self.assertTrue(slot.report(now,EMPTY)['pending']['after_release'])
        slot.update(7,False,now,now,True,GATE)
        self.assertEqual(slot.total,list(now))
        self.assertEqual(slot.first_confirmed,[6,6])
        tail=(1.000002,.01000001,.03)
        slot.update(8,False,now,tail,True,GATE)
        record=slot.report(tail,EMPTY)
        self.assertEqual(record['total_closed']['origin_kg'],[.01,.03])
        self.assertAlmostEqual(record['idle_and_post_quiet']['mass_kg'],2e-6)
        self.assertIsNone(record['pending'])

    def test_pre_release_and_settling(self):
        slot=r.Slot()
        first=(.25,.01,.01)
        extra=(.251,.011,.01)
        slot.update(1,True,EMPTY,first,False,GATE)
        slot.update(2,False,first,extra,False,GATE)
        for i in range(3,10):
            slot.update(i,False,extra,extra,True,GATE)
        before=slot.report(extra,EMPTY)
        self.assertEqual(before['total_closed']['mass_kg'],0.)
        self.assertEqual(before['closed_before_release']['mass_kg'],.251)
        self.assertEqual(before['first_confirmed_s'],[None,None])
        self.assertEqual(before['partition_residual']['origin_kg'],[0.,0.])
        slot.update(10,True,extra,extra,True,GATE)
        slot.update(11,False,extra,extra,True,GATE)
        with self.assertRaises(ValueError):
            slot.update(12,True,extra,extra,True,GATE)

    def test_premature_or_inactive_flow_rejected(self):
        p=r.LANES[0]
        for field in ('stockFeed','waterFeed','toReactor','toBuffer','toReceiver','fillA','fillB'):
            lane=r.Lane(1,POLICY)
            z=dict.fromkeys(r.NAMES,0.)
            z[p+field+'.transferredMass']=.01
            z[p+field+'.transferredOrigin[1]']=2e-6
            with self.subTest(field=field),self.assertRaises(ValueError):
                lane.update(5,z)
        lane=r.Lane(1,POLICY)
        z=dict.fromkeys(r.NAMES,0.)
        lane.update(10,z)
        with self.assertRaises(ValueError):
            lane.update(11,dict(z,**{p+'fillB.transferredMass':.01}))

    def test_two_sources_enter_reactor_before_outlet(self):
        p=r.LANES[0]
        lane=r.Lane(1,POLICY)
        z=dict.fromkeys(r.NAMES,0.)
        z[p+'measuredReactorMass']=1.
        z[p+'fillB.transferredOrigin[2]']=-1e-45
        lane.update(10,z)
        z['applied[3]']=1.
        lane.update(11,z)
        z['applied[3]']=0.
        z['applied[4]']=1.
        z[p+'stockFeed.transferredMass']=2.
        for i,tag in enumerate(r.TAGS,1):
            z[p+'stockFeed.transferredOrigin'+tag]=i*.003
            z[p+'mix2.originMass'+tag]=i*.003
        lane.update(12,z)
        z['applied[4]']=0.
        z['applied[6]']=1.
        z[p+'toReactor.transferredMass']=2.
        for i,tag in enumerate(r.TAGS,1):
            z[p+'mix2.originMass'+tag]=0.
            z[p+'toReactor.transferredOrigin'+tag]=i*.003
            z[p+'reactor.originMass'+tag]=i*.003
        lane.update(13,z)
        prior=dict(stock_kg=2.,water_kg=0.,stock_source_kg=[.003,.006],phase='transfer',program_index=2)
        out=lane.report([1,3],[1,3],prior)
        self.assertEqual(out['held_in_reactor_kg'],[.003,.006])
        self.assertEqual(out['meters']['stockFeed']['since_schedule']['mass_kg'],2.)
        self.assertEqual(out['origin_paths'][0]['admission_to_reactor_s'],1.2)
        self.assertIsNone(out['origin_paths'][0]['admission_to_head_s'])
        self.assertEqual(out['minimum_kg']['fillB'][1],-1e-45)
        z[p+'reactor.originMass[1]']=0.
        with self.assertRaisesRegex(ValueError,'balance'):
            lane.update(14,z)

    def test_wrong_or_unsigned_checkpoint(self):
        with self.assertRaises(ValueError):
            r.reference('live05-prefix08.json','0'*64)
        with self.assertRaises(ValueError):
            r.reference('../live05-prefix08.json',r.REFERENCE)
        with self.assertRaises(ValueError):
            r.audit(suffix=Path('missing.zip'))

    @unittest.skipUnless(os.getenv('PLANTARENA_WET_OBSERVE')=='1','Archived 5160 s prefix')
    def test_before_charge(self):
        result=r.audit()
        self.assertEqual(result['rows'],51601)
        self.assertFalse(result['both_meters_witnessed'])
        self.assertFalse(result['balance_passed'])
        self.assertEqual(len(result['failed_checks']),3)
        self.assertGreater(result['windows'][1]['lot1_kg'],.06)
        self.assertEqual(result['windows'][0]['lot2_kg'],0.)
        for row in result['lines']:
            self.assertIsNone(row['meters']['stockFeed']['since_schedule'])
            self.assertFalse(row['second_head_grants']['closed_after_release'])
            self.assertIsNone(row['origin_paths'][1]['admission_to_reactor_s'])


if __name__=='__main__':
    unittest.main(verbosity=2)
