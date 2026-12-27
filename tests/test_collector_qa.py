"""Offline V3 QA controls. No controller, wet solver or physical runtime."""
import copy
import csv
import hashlib
import itertools
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from setup import audit_collector_qa as r

FOLDER = ROOT/'outputs/plantarena_plc_20261221/plant01/short/run01/attempt_1'
OLD = ROOT/'outputs/s1_release_20261221/trial01/short/run01/attempt_1'


class Policy(unittest.TestCase):
    def test_historical_rejection_retained(self):
        prior = r.reference()
        self.assertFalse(prior['B000']['inside_candidate_limits'])
        self.assertAlmostEqual(prior['B000']['share'],.5687464562087451)
        self.assertEqual(prior['customer_released'],[])

    def test_measurements_are_descriptive(self):
        for recipe, target in [('R1',.30), ('R2',.60)]:
            for kg,delta,ok in [(1.,0.,True), (1.,-.02999,True), (1.,-.03001,False),
                                (1.,.03001,False), (.979,0.,False), (1.021,0.,False)]:
                with self.subTest(recipe=recipe,kg=kg,delta=delta):
                    g = r.grade(kg,kg*(target+delta)*2e-6,recipe)
                    self.assertIs(g['inside_candidate_limits'],ok)
                    self.assertNotIn('released',g)
        with self.assertRaises(ValueError):
            r.grade(0.,0.,'R2')

    def test_cup_completion_not_a_second_package(self):
        state = r.new_state()
        state.update(cup=[21,22], priming=r.JOIN+20,
                     lots={'A000':dict(lane='A'),'B000':dict(lane='B')},done={'A':1,'B':2})
        q = [0]*122
        q[44] = q[66] = q[91] = 1
        self.assertTrue(r.q_close(dict(qw=q),state))
        state['done']['B'] -= 1
        self.assertFalse(r.q_close(dict(qw=q),state))
        state['done']['B'] += 1
        for i in [44,66,91]:
            q[i] = 0
            self.assertFalse(r.q_close(dict(qw=q),state))
            q[i] = 1


class Replay(unittest.TestCase):
    def setUp(self):
        n = 6686
        dry, wet = 5*n, r.JOIN+n-1
        before = dict(connected=False,seq=wet,tick=wet+1)
        self.digest = 'a'*64
        self.stops = [(240000,1),(400830,2),(406830,3),(406890,0)]
        self.redrive = dict(frame=n*12,mismatches=0,first_mismatch=None,physical_events_issued=0,
                            build_sha256=r.BUILD,collector_observations=n,verified_images_sha256=self.digest,
                            last_sequence=dict(dry=dry,wet=wet),re_driven=dict(dry=dry,wet=wet))
        self.restart = dict(tick=n*60,frame=n*12,state_before=2,before=before,after=dict(before,connected=True),
                            restored=dict(redrive=self.redrive))

    def test_scope_and_receipt(self):
        receipt = r.checked_stop(self.restart,self.stops,self.digest)
        self.assertEqual(receipt['re_driven'],dict(dry=33430,wet=36003))
        self.assertEqual(receipt['physical_events_issued'],0)
        for block,key,bad in [(self.restart,'state_before',1), (self.restart,'frame',80244),
                              (self.redrive,'mismatches',1), (self.redrive,'first_mismatch',{}),
                              (self.redrive,'physical_events_issued',1),
                              (self.redrive,'collector_observations',6685),
                              (self.redrive,'build_sha256','legacy'),
                              (self.redrive,'verified_images_sha256','0'*64),
                              (self.redrive['last_sequence'],'dry',1), (self.redrive['re_driven'],'wet',36002),
                              (self.restart['after'],'connected',False), (self.restart['before'],'seq',0)]:
            old = block[key]
            block[key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                r.checked_stop(self.restart,self.stops,self.digest)
            block[key] = old

    def test_first_eligible_macro(self):
        for shift in [-60,60]:
            stops = self.stops.copy()
            stops[1] = (400830+shift,2)
            with self.assertRaises(ValueError):
                r.checked_stop(self.restart,stops,self.digest)

    def test_serialization_reconstructs_cold_owner_order(self):
        expected = hashlib.sha256()
        seen = hashlib.sha256()
        for tag,seq,ni,nw,nl in [('wet',1,108,122,21), ('dry',1,1104,372,162), ('dry',2,1104,372,162)]:
            w = [seq if tag=='wet' else 0]+[7]*(ni-1)
            q = [seq]+[11]*(nw-1)
            l = [-219]*nl
            r.raw_image(seen,tag,dict(written=w,seq=seq,qw=q,ql=l))
            expected.update(tag.encode()+b''.join(struct.pack('>H',x) for x in [seq,*w[1:],*q])
                            +b''.join(struct.pack('>q',x) for x in l))
        self.assertEqual(seen.digest(), expected.digest())
        w[0] = seq
        with self.assertRaises(ValueError):
            r.raw_image(seen,'dry',dict(written=w,seq=seq,qw=q,ql=l))

    def test_bridge_requires_right_edge(self):
        snap = dict(time=12.4,native_time_s=(r.JOIN+124)/10)
        record = dict(request=dict(sequence=125,operation='step',payload={}),
                      response=dict(sequence=125,ok=True,result={},snapshot=snap))
        self.assertEqual(r.bridge(iter([record]),125,'step',124)[2],snap)
        for k in [(124,'step',124),(125,'plc_reconnect',124),(125,'step',123)]:
            with self.assertRaises(ValueError):
                r.bridge(iter([record]),*k)


class Ledger(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        native = self.folder/'native_line'
        native.mkdir()
        columns = ['time']+[f'line[{i}].fill{k}.transferred{name}' for i,k in enumerate('AB',1)
                            for name in ('Mass','Tracer','Enthalpy')]
        self.events = []
        self.routes = []
        self.lots = dict(A000=dict(tick=120,recipe='R1',lane='A'),B000=dict(tick=180,recipe='R2',lane='B'))
        zero = [0.,0.,0.]
        items = dict(A000=[1.,.6e-6,101.], B000=[1.,1.1e-6,90.])
        self.result = dict(samples=3, fillers={'A':dict(completed=['A000']), 'B':dict(completed=['B000'])},
                           contents=dict(items=items))
        meter = {k:zero for k in 'AB'}
        with (native/'line_res.csv').open('w', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(columns)
            for i in range(3):
                writer.writerow([i/10,*zero,*zero])
            for n in (1,2,3):
                row = dict(measured={},packets={},command=dict(destination=int(n==1)),
                           routed=dict(receipts={'B':dict(owner='CUP_B' if n==1 else None)}))
                for lane in 'AB':
                    cup = lane=='B' and n==1
                    uid = lane+'000' if (lane,n) in [('A',2),('B',3)] else None
                    amount = [.25,0.,5.] if cup else items[uid] if uid else zero
                    next_value = [x+y for x,y in zip(meter[lane],amount)]
                    packet = [y-x for x,y in zip(meter[lane],next_value)]
                    meter[lane] = next_value
                    row['measured'][lane] = 'CUP_B' if cup else uid
                    row['packets'][lane] = packet
                    if not cup:
                        self.events.append(dict(tick=60*n, packet_id=f'{60*n}:{lane}', actual_receiver=uid,
                                                outlet_packet=packet,body_received=packet,
                                                tray_received=zero,floor_received=zero))
                self.routes.append(row)
                writer.writerow([(n+2)/10,*meter['A'],*meter['B']])

    def readback(self):
        (self.folder/'liquid_transfer_events.json').write_text(json.dumps(self.events))
        (self.folder/'collector_routes.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in self.routes))
        with patch.object(r,'JOIN',2):
            return r.packet_readback(self.folder,self.lots,{1},self.result)

    def test_skip_only_one_sided_collector_records(self):
        obs, ledger = self.readback()
        self.assertEqual(ledger['collected'],[.25,0.,5.])
        self.assertEqual(ledger['package_rows'],5)
        self.assertTrue(obs['A000']['inside_candidate_limits'])
        self.assertFalse(obs['B000']['inside_candidate_limits'])
        self.assertAlmostEqual(obs['B000']['share'],.55)

    def test_negative_packet_controls(self):
        for obj,key,bad in [(self.events[1],'packet_id','60:B'), (self.events[-1],'actual_receiver','A000'),
                            (self.events[1],'floor_received',[.1,0.,0.]),
                            (self.events[1],'body_received',[1.,.1,100.]),
                            (self.routes[0]['measured'],'B','B000'),
                            (self.routes[0]['routed']['receipts']['B'],'owner',None)]:
            previous = obj[key]
            obj[key] = bad
            with self.subTest(key=key),self.assertRaises(ValueError):
                self.readback()
            obj[key] = previous
        self.events.append(copy.deepcopy(self.events[-1]))
        with self.assertRaises(ValueError):
            self.readback()


@unittest.skipUnless((FOLDER/'collector_signals.jsonl').exists(), 'Original acquisition required')
class Archive(unittest.TestCase):
    def test_committed_prefix(self):
        report = r.prefix(FOLDER,1300)
        self.assertFalse(report['passed'])
        self.assertTrue(report['prefix_verified'])
        self.assertFalse(report['whole_testbed_qualified'])
        self.assertEqual(report['first'],{'A':'A000','B':'B000'})
        self.assertEqual(report['collector_rows'],150)
        self.assertEqual([v['tick'] for v in report['package_grants']], [22140,39840,63900])
        self.assertFalse(report['movement']['velocity_consistent'])
        self.assertAlmostEqual(report['movement']['windows']['index']['trapezoid_error_m'],.038157109286362345)
        with self.assertRaises(ValueError):
            r.prefix(FOLDER,4000)

    def test_priming_is_not_package_grant(self):
        def at(name, n):
            return next(itertools.islice(r.records(FOLDER/name),n,None))
        tx = at('native_line/wet_plc_trace.jsonl',r.JOIN+19)
        route = at('collector_routes.jsonl',20)
        signals = at('collector_signals.jsonl',20)
        def check():
            s = r.new_state()
            raw, commands = r.grant_step(tx,signals,route,signals['prior_s'],s,21)
            self.assertTrue(raw['B']['granted'])
            self.assertEqual(s['lots'],{})
            self.assertEqual(commands,dict(A=0.,B=0.))
        check()
        for obj,key,new in [(route['routed']['wet']['B'],'granted',True), (signals['signals'],'cup_g',22),
                            (route['measured'],'B','B000'), (route['command'],'permit',1),
                            (route['routed']['receipts']['B'],'collector_grant',False)]:
            old = obj[key]
            obj[key] = new
            with self.subTest(key=key),self.assertRaises(ValueError):
                check()
            obj[key] = old

    @unittest.skipUnless((OLD/'result.json').exists(), 'Original QA archive required')
    def test_frozen_dock_reader_on_original_trial(self):
        original = r.read(r.REFERENCE)
        manifest, result = r.qa.auditable(OLD)
        dry = r.qa.dry_records(OLD,result['samples']*60)
        lots, join = r.qa.wet_records(OLD,dry,result['samples']*60)
        obs = r.qa.physical_fill(OLD,lots,join,result)
        for name, value in r.holds(OLD,manifest,result,dry,lots,obs).items():
            r.same(value,original[name],name)
        r.same(obs['B000'],original['evaluator_only_packet_grades']['B000'],'Historical quality regression')


if __name__ == '__main__':
    unittest.main()
