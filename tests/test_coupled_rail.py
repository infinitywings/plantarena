"""Data-only fixed-cut and physical gate checks for both production rail variants."""
from __future__ import annotations

import copy
import gzip
from itertools import islice
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import compare_coupled_rail as r


class Timing(unittest.TestCase):
    def test_dwell_distinguishes_constant_pose_and_integrated_velocity(self):
        row=dict(frame=0,p=[3.15,-1.02,.92],v=[0.,-.00013,0.],target=0.)
        check=r.Parked(row)
        for n in range(1,2401):
            check.observe(dict(row,frame=n))
        early=check.summary()
        self.assertFalse(early['diagnostic_passed'])
        self.assertAlmostEqual(early['peak_error_m'],.0026)
        self.assertEqual(early['first_over_2mm_frame'],1847)
        for n in range(2401,4801):
            check.observe(dict(row,frame=n,v=[0.,.00013,0.]))
        self.assertAlmostEqual(check.summary()['right_integral_m'],0.)
        self.assertFalse(check.summary()['diagnostic_passed'])

    def test_dwell_checks_clock_and_target(self):
        row=dict(frame=100,p=[3.15,-1.02,.92],v=[0.,0.,0.],target=0.)
        check=r.Parked(row)
        check.observe(dict(row,frame=101))
        self.assertTrue(check.summary()['diagnostic_passed'])
        for kwargs in [dict(frame=103),dict(frame=102,target=.001),dict(frame=102,v=[0.,float('nan'),0.])]:
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                check.observe({**row,**kwargs})

    def test_changed_order_and_suffix(self):
        x = r.differences([0,1,2,3,4],[0,1,2,7,4,8],dry=True)
        self.assertEqual(x['first'],dict(index=4,frame=12,block='C'))
        self.assertEqual(x['last'],x['first'])
        self.assertEqual((x['point_only'],x['joint_only'],x['different']),(1,0,1))
        self.assertEqual(r.differences([0],[1],frames=True)['first']['frame'],1)
        self.assertEqual(r.differences([0],[1])['first']['frame'],12)
        self.assertEqual(r.differences([1],[1])['first'],None)

    def test_displacement_has_one_interval_of_latency(self):
        self.assertEqual(r.request_target(11,None,None),0.)
        self.assertEqual(r.request_target(12,12,None),0.)
        self.assertGreater(r.request_target(13,12,None),0.)
        self.assertEqual(r.request_target(228,12,None),r.force.f32(.27))
        self.assertEqual(r.request_target(2052,12,2052),r.force.f32(.27))
        self.assertEqual(r.request_target(2364,12,2052),0.)

    def test_stale_observer_or_repeat(self):
        origin = 120
        now = (origin+1)*10**9//120
        before = origin*10**9//120
        state = dict(state_ns=before)
        clock = dict(clock_ns=now)
        def read(messages, step=1, offset=0):
            trace = b''.join(json.dumps(msg).encode()+b'\n' for msg in messages)
            gate = dict(offset=len(trace)+offset,clock_ns=now,state_ns=before)
            return r.observer(io.BytesIO(trace),gate,origin,step)
        self.assertEqual(read([state,clock]),(state,now,0))
        self.assertEqual(read([clock,state]),(state,now,0))
        for invalid in ([state],[clock],[clock,state,clock],[state,state,clock],
                        [state,dict(clock_ns=now+8_333_333)]):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                read(invalid)
        with self.assertRaises(ValueError):
            read([state,clock],offset=-1)

    def test_only_frozen_capture_clock_may_repeat(self):
        def observe(step):
            first = (step-1)*10**9//120
            next_time = step*10**9//120
            rows = [dict(clock_ns=first),dict(state_ns=first),dict(clock_ns=next_time)]
            trace = b''.join(json.dumps(value).encode()+b'\n' for value in rows)
            return r.observer(io.BytesIO(trace),dict(offset=len(trace),clock_ns=next_time,
                                                     state_ns=first),0,step)
        self.assertEqual(observe(13)[2],1)
        self.assertRaises(ValueError,observe,12)
        self.assertRaises(ValueError,observe,14)

    def test_gate_failure_keeps_other_arm(self):
        result = dict(arms={},failures={},verified=False)
        with (patch.object(r,'bind',return_value=dict(joint={},point={})),
              patch.object(r,'review',side_effect=[(dict(preflight=True),{}),ValueError('missing authority')])):
            r.evaluate(310,dict(joint=None,point=None),result)
        self.assertFalse(result['verified'])
        self.assertEqual(result['failures']['point']['error'],'missing authority')
        self.assertIn('joint',result['arms'])

    def test_unflushed_commands_cannot_be_verified(self):
        result = dict(arms={},failures={})
        pending = dict(clock=dict(unconfirmed_command_rows=19))
        clean = dict(clock=dict(unconfirmed_command_rows=0))
        with (patch.object(r,'bind',return_value=dict(joint={},point={})),
              patch.object(r,'review',side_effect=[(clean,{}),(pending,{})]),
              patch.object(r,'outcome',return_value=dict(component_candidate=True,replacement_supported=True))):
            r.evaluate(310,dict(joint=None,point=None),result)
        self.assertEqual(result['pending_command_rows'],{'point':19})
        self.assertFalse(result['controller_commands_complete'])
        self.assertFalse(result['verified'])
        self.assertFalse(result['component_candidate'])
        self.assertFalse(result['replacement_supported'])

    def test_no_replacement_from_prefix_or_changed_outcome(self):
        baseline = dict(dispatch=12,returning=2052,permit=3552,hold_request_frame=48000,
                        held_intervals=100,grants=[],strokes=95,volume_ledgers={},first={},products={},
                        first_b=dict(dispatch_frame=3552,motion_frame=3564),
                        motion=dict(velocity_consistent=False,legs=dict(index=dict(trapezoid_error_m=.038))))
        closure = dict(receipts={},stop_ticks=[],restart_tick=401160,stock_in_process=11,
                       package_count=13,products=[])
        joint = dict(physical=baseline,clock=dict(dispatch_sha256='equal'),samples=310,closure=closure)
        point = copy.deepcopy(joint)
        point.update(force=dict(impulse_passed=True),motion_passed=True)
        point['physical']['motion']['velocity_consistent']=True
        arms = dict(joint=joint,point=point)
        streams = dict(joint=dict(wet_input=[0]*310),point=dict(wet_input=[0]*310))
        self.assertFalse(r.outcome(arms,streams,False)['replacement_supported'])
        point['closure']['package_count'] += 1
        decision = r.outcome(arms,streams,True)
        self.assertTrue(decision['component_candidate'])
        self.assertFalse(decision['replacement_supported'])
        self.assertTrue(decision['requires_explanation'])
        point['force']['impulse_passed'] = False
        self.assertFalse(r.outcome(arms,streams,True)['component_candidate'])
        streams['point']['wet_input'].pop()
        self.assertRaises(ValueError,r.outcome,arms,streams,True)


@unittest.skipUnless((r.PATHS['joint']/'manifest.json').exists(), 'Requires original V3 baseline')
class Original(unittest.TestCase):
    def test_prior_runtime_and_scope(self):
        path = r.POOL/'plant01/closed01/report.json'
        receipt = r.campaign(r.PATHS['joint'],'joint',path)
        self.assertEqual(receipt['samples'],6792)
        self.assertFalse(receipt['motion'])
        self.assertEqual(receipt['package_count'],13)
        self.assertEqual(receipt['receipts']['B000']['destination'],'QA')
        self.assertRaises(ValueError,r.campaign,r.PATHS['joint'],'point',path)

    def test_receipt_and_log_coverage(self):
        result = r.guard(r.PATHS['joint'],3720)
        self.assertEqual(result['command_rows_checked'],result['credited'])
        self.assertEqual(result['unconfirmed_command_rows'],0)
        self.assertEqual(len(result['macro_targets']),310)
        self.assertGreater(result['repeated_at_camera_steps'],0)
        self.assertLessEqual(result['peak_rad'],1e-6)
        with self.assertRaises(ValueError):
            r.guard(r.PATHS['joint'],3720,closed=True)

    def test_first_supported_grant(self):
        path = r.PATHS['joint']
        m = r.read(path/'manifest.json')
        mech = r.read(path/'mechanisms.json')
        with gzip.open(path/'trace.delta.jsonl.gz','rb') as f:
            row = json.loads(next(islice(f,662,None)))[3]
        density = row['wet']['B']['nozzleDensity']
        witness = {'line[2].productDensity':density}
        def verify():
            return r.grant_contact(row,'B',m['body_tare_kg'],mech,m['plan'],witness)
        uid,support,jaw,rho = verify()
        self.assertEqual(uid,'B000')
        self.assertGreater(support,1.)
        self.assertGreater(jaw,8.)
        self.assertEqual(rho,density)
        for obj,key,bad in [(witness,'line[2].productDensity',density+.1),
                            (row['station_images']['B'],'nozzle_down',False),
                            (row['station_images']['B'],'load_kg',.1),
                            (row['items']['B000']['mechanism_contact_forces_N'],'JawPlus_B',[0.,5.,0.]),
                            (row['instrument_image']['FILL_B'],'present',['B001'])]:
            previous = obj[key]
            obj[key] = bad
            with self.subTest(key=key),self.assertRaises(ValueError):
                verify()
            obj[key] = previous


@unittest.skipUnless((r.PATHS['point']/'collector_forces.jsonl').exists(),'Requires point arm')
class Commissioned(unittest.TestCase):
    def test_sealed_first_310_intervals(self):
        # Fixed command and sample cut. Never probe beyond the requested prefix.
        result = dict(arms={},failures={})
        r.evaluate(310,dict(joint=None,point=None),result)
        self.assertEqual(result['failures'],{})
        self.assertTrue(result['verified'])
        self.assertFalse(result['component_candidate'])
        self.assertTrue(result['historical_discrepancy_reproduced'])
        self.assertTrue(result['force_motion_checks_passed'])
        self.assertFalse(result['replacement_supported'])
        for key,summary in result['matched_registers_and_targets'].items():
            with self.subTest(key=key):
                self.assertEqual(summary['different'],0)
        for key,arm in result['arms'].items():
            self.assertEqual(arm['physical']['permit'],3552)
            self.assertEqual(arm['physical']['strokes'],95)
            self.assertEqual(arm['clock']['command_rows_checked'],3720)


if __name__=='__main__':
    unittest.main()
