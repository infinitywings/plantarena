"""Read-only endpoint-band controls. No native application is launched."""
from __future__ import annotations

import copy
import hashlib
from itertools import islice
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import review_band_force as r

POOL=ROOT/'outputs/plantarena_plc_20261221'
ORIGINAL=POOL/'plant02/short/run01/attempt_1'
DWELL=POOL/'dwell01'
N=17952


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lines(path,n):
    with path.open('rb') as stream:
        return [json.loads(raw) for raw in islice(stream,n)]


class GateTests(unittest.TestCase):
    def test_zero_and_edge_timing(self):
        self.assertEqual(r.desired(12,12,None),0.)
        self.assertGreater(r.desired(13,12,None),0.)
        self.assertEqual(r.desired(228,12,None),r.STROKE)
        self.assertEqual(r.desired(2052,12,2052),r.STROKE)
        self.assertLess(r.desired(2053,12,2052),r.STROKE)
        self.assertEqual(r.desired(2364,12,2052),0.)

    def test_com_witness(self):
        self.assertAlmostEqual(r.center(0.,1000.)[2],-.0077310195227765595)
        self.assertLess(abs(r.center(.02,994.6247898580841)[2]+.00976117793),1e-8)
        for load,density in [(-1.,1000.),(.36,1000.),(.02,989.),(True,998.)]:
            with self.subTest(load=load),self.assertRaises(ValueError):
                r.center(load,density)

    def test_no_cancellation_of_prefix_error(self):
        def make(n,v):
            return dict(frame=n,v=[0.,v,0.],p=[3.15,-1.02,.92])
        period=r.Segment(make(0,.0001))
        for i in range(1,14401):
            period.observe(make(i,.0001 if i<=7200 else -.0001))
        end=period.summary()
        self.assertLess(abs(end['right_integral_m']),1e-10)
        self.assertGreater(end['peak_error_m'],.005)
        self.assertFalse(end['diagnostic_passed'])

    def test_reject_raw_force_false_claim(self):
        prev = dict(frame=0,p=[3.15,-1.02,.92],v=[0.,0.,0.],q=[1.,0.,0.,0.],target=0.)
        cur = dict(prev,frame=1,mass_kg=.12)
        com = r.center(.0,1000.)
        entry=dict(cur,inside=True,com_local=com,world=r.transform(prev['p'],prev['q'],com),
                   free_N=0.,force_N=0.)
        self.assertIsNone(r.check_request(entry,prev,cur,.12,com,False))
        for patching in [dict(inside=1),dict(inside=False),dict(extra=True),dict(mass_kg=.1),
                         dict(world=[0.,0.,0.]),dict(free_N=.02),dict(force_N=16.)]:
            with self.subTest(keys=list(patching)),self.assertRaises(ValueError):
                r.check_request(dict(entry,**patching),prev,cur,.12,com,False)


@unittest.skipUnless((DWELL/'review.json').is_file() and (ORIGINAL/'collector_routes.jsonl').is_file(),
                     'Requires the original point and isolated dwell archives')
class Recorded(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The tested reader consumes real force records and mirrored loads
        # in the production stream order. This projection is an offline test
        # fixture. It never represents a real closed coupled band acquisition.
        cls.review = json.loads((DWELL/'review.json').read_bytes())
        if digest(DWELL/'review.json')!=r.REVIEW:
            raise ValueError('Changed independent component decision')
        cls.frames = lines(DWELL/'band/frames.jsonl',N+1)
        cls.actions = lines(DWELL/'band/forces.jsonl',N)
        cls.routes = lines(ORIGINAL/'collector_routes.jsonl',N//12)
        cls.wet = lines(ORIGINAL/'wet_transactions.jsonl',1+N//12)
        cls.wet.append(dict(request=dict(operation='close',sequence=1498),
                            response=dict(sequence=1498,ok=True,snapshot=cls.wet[-1]['response']['snapshot'])))
        cls.point = lines(ORIGINAL/'collector_frames.jsonl',N+1)
        for row,witness in zip(cls.frames,cls.point,strict=True):
            row['nozzle']=witness['nozzle']
        for arm in ('point','band'):
            folder=DWELL/arm
            meta=json.loads((folder/'result.json').read_bytes())
            report=cls.review['candidate' if arm=='band' else 'baseline']
            if digest(folder/'result.json')!=report['receipt']:
                raise ValueError('Wrong component arm')
            for key,sha in meta['files'].items():
                if digest(folder/key)!=sha:
                    raise ValueError('Changed '+key)
        cls.manifest=json.loads((ORIGINAL/'manifest.json').read_bytes())
        cls.manifest['s1_collector']['rail'].update(revision=2,dwell_review=r.REVIEW,half_width_m=1e-5)

    def check_record(self,end=N,full=False,frames=None,actions=None,routes=None,wet=None):
        return r.assess(iter(frames or self.frames),iter(actions or self.actions),iter(routes or self.routes),
                        r.bridge(iter(wet or self.wet)),end,full)

    def test_full_reconstruction_of_component_projection(self):
        result=self.check_record(full=True)
        previous=self.review['candidate']
        self.assertTrue(result['valid'])
        self.assertEqual((result['fill_mirrors'],result['drain_mirrors']),(150,95))
        self.assertEqual(result['mirrors'],245)
        self.assertEqual(result['max_residual_N'],previous['max_force_residual_N'])
        self.assertEqual(result['peak_force_N'],previous['max_request_N'])
        self.assertEqual(result['inside_band_steps'],previous['inside_band_steps'])
        self.assertAlmostEqual(result['freeboard_m'],previous['quasi_static_freeboard_m'])
        self.assertEqual(result['post_clearance']['samples'],14400)
        self.assertEqual(result['post_clearance']['peak_error_m'],previous['post_clearance']['peak_error_m'])
        self.assertEqual(result['final_load_kg'],.02)
        self.assertFalse(result['whole_testbed_qualified'])

    def test_prefix_has_no_final_credit(self):
        for n in (12,252,2052,2412,3552,3720,N):
            result=self.check_record(end=n)
            with self.subTest(n=n):
                self.assertTrue(result['prefix_checks_passed'])
                self.assertFalse(result['complete'])
                self.assertFalse(result['valid'])
                self.assertEqual(result['dwell_120s_observed'],n==N)
        pending=self.check_record(end=3720)
        self.assertEqual(pending['post_clearance']['samples'],168)
        self.assertTrue(pending['motion_passed'])
        self.assertTrue(pending['impulse_passed'])

    def test_point_control_does_not_pass(self):
        with self.assertRaises(ValueError):
            r.audit(ORIGINAL,3720)
        origin=lines(ORIGINAL/'collector_forces.jsonl',1)
        with self.assertRaisesRegex(ValueError,'authority'):
            self.check_record(end=12,actions=origin)
        # Even if someone relabels the point controller's first inactive
        # record as a seat, later held requests differ from damping-only.
        active=lines(DWELL/'point/forces.jsonl',N)
        with self.assertRaisesRegex(ValueError,'band activation'):
            self.check_record(end=12,actions=active)
        test=copy.deepcopy(self.actions[:300])
        test[231]['free_N']=active[231]['free_N']
        test[231]['force_N']=active[231]['force_N']
        with self.assertRaisesRegex(ValueError,'Force mismatch'):
            self.check_record(end=300,actions=test)
        drift=r.Segment(self.point[3552])
        for row in self.point[3553:]:
            drift.observe(row)
        self.assertEqual(drift.summary()['first_breach'],5393)
        self.assertFalse(drift.summary()['diagnostic_passed'])

    def test_orphan_activation_and_load_controls(self):
        for i,name,bad in [(0,'inside',False),(230,'inside',True),(231,'inside',False),
                           (2370,'mass_kg',.12),(252,'world',[1.,2.,3.]),
                           (600,'com_local',[0.,0.,0.]),(232,'force_N',None),(217,'target',0.)]:
            cmds=list(self.actions)
            cmds[i]=dict(cmds[i],**{name:bad})
            with self.subTest(i=i,name=name),self.assertRaises(ValueError):
                self.check_record(end=3720,actions=cmds)
        for n,field,bad in [(299,'shift',1e-4),(250,'cup',[.02,0.,0.]),(20,'frame',0),
                            (21,'measured',{'B':'B000'}),(40,'packets',{'B':[0.,0.,0.]})]:
            routes=list(self.routes)
            routes[n]=dict(routes[n],**{field:bad})
            with self.subTest(n=n,field=field),self.assertRaises(ValueError):
                self.check_record(end=3720,routes=routes)

    def test_fail_closed_on_mismatched_bridge(self):
        for i,k in [(1,'sequence'),(4,'ok')]:
            commands=list(self.wet)
            bad=copy.deepcopy(commands[i])
            bad['response'][k]=0
            commands[i]=bad
            with self.subTest(key=k),self.assertRaises(ValueError):
                self.check_record(end=120,wet=commands)
        with self.assertRaises(ValueError):
            self.check_record(end=3720,frames=self.frames[:3600])
        with self.assertRaises(ValueError):
            self.check_record(end=3720,actions=self.actions[:3600])

    def test_motion_and_clock_guards(self):
        for n,key,value in [(4,'steps',3),(3,'post',[]),(200,'target',.27),
                            (21,'p',[3.151,-1.02,.92]),(254,'nozzle',[3.0,-.75,.98]),
                            (232,'v',[0.,-.7,0.]),(2200,'q',[0.,1.,0.,0.])]:
            rows=self.frames.copy()
            rows[n]=dict(rows[n],**{key:value})
            with self.subTest(n=n,key=key),self.assertRaises(ValueError):
                self.check_record(end=3720,frames=rows)

    def test_public_api_and_surplus_rows(self):
        def records(path,chain):
            trace = dict(zip(r.INPUTS,(self.frames,self.actions,self.routes,self.wet)))
            return iter_records(trace[path.name])
        def iter_records(items):
            yield from items
        def read(path):
            if path.name=='result.json':
                return json.dumps(dict(samples=N//12,component_endpoint=True,final_sim_s=N/120)).encode()
            return json.dumps(self.manifest).encode()
        with patch.object(r,'rows',records),patch.object(Path,'read_bytes',read),patch.object(Path,'exists',return_value=False):
            self.assertFalse(r.audit(Path('unused'),frames=3720)['valid'])
            self.assertTrue(r.audit(Path('unused'))['valid'])
            self.assertRaises(ValueError,r.audit,Path('unused'),frames=13)
        with self.assertRaises(ValueError):
            self.check_record(full=True,actions=self.actions+[self.actions[-1]])


if __name__=='__main__':
    unittest.main()
