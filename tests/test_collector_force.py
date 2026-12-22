"""Data-only force drive tests. Neither Isaac nor a solver is imported."""
from __future__ import annotations

import csv
import hashlib
from itertools import islice
import io
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.materialflow import collector_force as force
from sim.materialflow.filling import body_properties

POOL = ROOT/'outputs/plantarena_plc_20261221'
RAIL = POOL/'rail01'
JOINT = POOL/'plant01/short/run01/attempt_1'


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


class Attribute:
    def __init__(self,value):
        self.value = value

    def Get(self):
        return self.value

    def Set(self,value):
        self.value = value


class Vector:
    """Tiny stand-in for the tensor reads made by the producer."""
    def __init__(self,data):
        self.data = data

    def numpy(self):
        return self

    def __getitem__(self,i):
        return Vector(self.data[i])

    def astype(self,dtype):
        return self

    def tolist(self):
        return self.data

    def __float__(self):
        return float(self.data)

    def reshape(self,size):
        return self


def fixture():
    target = Attribute(0.)
    api = Mock()
    api.GetTargetPositionAttr.return_value = target
    api.CreateTargetVelocityAttr.return_value = Attribute(0.)
    api.GetStiffnessAttr.return_value = Attribute(5000.)
    api.GetDampingAttr.return_value = Attribute(100.)
    api.GetMaxForceAttr.return_value = Attribute(15.)
    pxr = Mock()
    pxr.UsdPhysics.DriveAPI.Get.return_value = api
    body = Mock()
    body.get_world_poses.return_value = (Vector([[3.15,-1.02,.92]]),Vector([[1.,0.,0.,0.]]))
    body.get_velocities.return_value = (Vector([[0.,0.,0.]]),None)
    body.get_coms.return_value = (Vector([[0.,0.,-.007731]]),None)
    body.get_masses.return_value = Vector([.12])
    log = io.StringIO()
    with patch.dict(sys.modules,{'pxr':pxr}),patch.object(Path,'open',return_value=log):
        drive = force.ForceDrive(Mock(),Path('unused'),body)
    return drive,api,body,log


class ForceControls(unittest.TestCase):
    def test_force_call_uses_measured_global_com(self):
        drive, api, body, log = fixture()
        self.assertEqual(drive.k.Get(),0.)
        self.assertEqual(drive.d.Get(),0.)
        self.assertEqual(drive.cap.Get(),15.)
        drive.position.Set(force.f32(.27))
        drive.before(1,.27)
        record = json.loads(log.getvalue())
        self.assertEqual(record['force_N'],15.)
        self.assertEqual(record['mass_kg'],.12)
        self.assertAlmostEqual(record['world'][2],.912269,places=6)
        body.apply_forces_and_torques_at_pos.assert_called_once_with(
            forces=[[0.,15.,0.]],positions=[record['world']],indices=[0],local_frame=False)
        self.assertFalse(any(name.startswith('set_') for name,_,_ in body.method_calls))
        drive.close()
        drive.close()
        with self.assertRaises(ValueError):
            drive.before(2,.27)

    def test_duplicate_skipped_and_changed_targets(self):
        for frame,target in [(True,0.),(0,0.),(2,0.),(1,.1),(1,float('nan'))]:
            with self.subTest(frame=frame,target=target):
                drive,_,body,_ = fixture()
                with self.assertRaises(ValueError):
                    drive.before(frame,target)
                with self.assertRaises(ValueError):
                    drive.before(1,0.)
                body.apply_forces_and_torques_at_pos.assert_not_called()
        drive,_,body,_ = fixture()
        drive.before(1,0.)
        with self.assertRaises(ValueError):
            drive.before(1,0.)
        self.assertEqual(body.apply_forces_and_torques_at_pos.call_count,1)

    def test_double_actuation_and_uncertain_application(self):
        for name in ('k','d','cap','velocity'):
            drive,_,body,_ = fixture()
            getattr(drive,name).Set(1.)
            with self.subTest(name=name),self.assertRaises(ValueError):
                drive.before(1,0.)
            body.apply_forces_and_torques_at_pos.assert_not_called()
        drive,_,body,log = fixture()
        body.apply_forces_and_torques_at_pos.side_effect = RuntimeError('late error')
        with self.assertRaises(RuntimeError):
            drive.before(1,0.)
        self.assertEqual(len(log.getvalue().splitlines()),1)
        with self.assertRaises(ValueError):
            drive.before(1,0.)

    def test_measured_mass_bounds(self):
        for m in (float('nan'),0.,.10,.49):
            drive,_,body,_ = fixture()
            body.get_masses.return_value = Vector([m])
            with self.subTest(m=m),self.assertRaises(ValueError):
                drive.before(1,0.)
        self.assertEqual(force.spring(force.BASE_Y+.27,0.,.12,0.)[1],-15.)
        q = [math.sqrt(.5),0.,0.,math.sqrt(.5)]
        self.assertLess(math.dist(force.point([.1,.2,.3],q,[.04,0.,-.01]),[.1,.24,.29]),1e-7)


def replay(data,full=True):
    def inputs(path):
        return iter(data[path.name])
    with patch.object(force,'records',side_effect=inputs),patch.object(Path,'read_bytes',
            return_value=b'{"samples":240,"component_endpoint":true}'),patch.object(Path,'exists',return_value=False):
        return force.audit(Path('discard'),None if full else 1800)


@unittest.skipUnless((RAIL/'review02.json').is_file(), 'Isolated native evidence required')
class RecordedRail(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Project the sealed isolated trace onto the integrated logger's order.
        # In the isolated log the endpoint mass was read *after* the mirror.
        # In the plant, frames are measured before the macro mass update.
        proof = RAIL/'point'
        assert digest(proof/'forces.jsonl')=='d1f470cdc3ef65ebe5b1f7182c1f599c305d60942f5d9971840c91b488f02b05'
        assert digest(proof/'frames.jsonl')=='6100fb774c900dd010c3a247183935048948e9619501efe345f2f5ac1975d376'
        assert digest(RAIL/'review02.json')=='d769e06b9d2fbf2d84388b6797cb14de8a6126d9ef43c6a27d5d6ddc5dd54c2c'
        cls.expected = json.loads((RAIL/'review02.json').read_bytes())['arms']['point']['forces']
        input_file = ROOT/'outputs/plantarena_diag_20261221/priming01/prime/native_line/line_res.csv'
        with input_file.open(newline='') as stream:
            rho = [float(row['line[2].productDensity']) for row in csv.DictReader(stream)]
        frames = list(force.records(proof/'frames.jsonl'))
        commands = list(force.records(proof/'forces.jsonl'))
        projected, actions, routes, wet = [],[],[],[]
        for n,r in enumerate(frames):
            previous = frames[max(n-1,0)]
            projected.append(dict(r,target=r['drive_readback'][0],pre=r['pre_s'],post=r['post_s'],
                                  mass_kg=previous['mass_kg']))
            if n:
                actions.append(dict(commands[n-1],target=r['drive_readback'][0],mass_kg=previous['mass_kg']))
            if n and n%12==0:
                tick = 29317+n//12
                routes.append(dict(frame=n,tick=tick,cup=r['contents'],mass_kg=r['mass_kg'],
                                   command=dict(destination=int(r['transfer'] is not None),drain=0,
                                                move=1 if n<=2400 else 2)))
                wet.append(dict(request=dict(operation='step',payload=dict(frame=n)),
                                response=dict(ok=True,snapshot={'B':{'nozzleDensity':rho[tick+1]}})))
        cls.streams = {'collector_frames.jsonl':projected,force.LOG:actions,
                       'collector_routes.jsonl':routes,'wet_transactions.jsonl':wet}

    def test_all_2880_commands(self):
        for r in self.streams[force.LOG]:
            self.assertEqual(force.point(r['p'],r['q'],r['com_local']),r['world'])
            self.assertEqual(force.spring(r['p'][1],r['v'][1],r['mass_kg'],r['target']),
                             (r['free_N'],r['force_N']))
        audit = replay(self.streams)
        self.assertEqual(audit['frames'],2880)
        self.assertEqual(audit['interior_steps'],[175,252])
        self.assertEqual(audit['max_residual_N'],list(self.expected['max_residual_N'].values()))
        self.assertEqual(audit['peak_force_N'],self.expected['max_request_N'])
        self.assertEqual(audit['mirrors'],150)
        self.assertTrue(audit['impulse_passed'])
        self.assertFalse(audit['whole_testbed_qualified'])

    def test_invalid_history(self):
        for name,i,key,value in [(force.LOG,63,'frame',63),(force.LOG,280,'world',[3.15,-.75,.92]),
                                  (force.LOG,800,'force_N',15.01),(force.LOG,900,'free_N',.15),
                                  (force.LOG,1000,'com_local',[0.,0.,0.]),
                                  ('collector_routes.jsonl',50,'mass_kg',.12),
                                  ('collector_routes.jsonl',0,'tick',29319),
                                  ('collector_frames.jsonl',215,'pre',[])]:
            altered = dict(self.streams)
            altered[name] = list(self.streams[name])
            altered[name][i] = dict(altered[name][i],**{key:value})
            with self.subTest(field=key),self.assertRaises(ValueError):
                replay(altered,full=False)

    def test_incomplete_transfer_and_endpoint(self):
        sub = replay(self.streams,full=False)
        self.assertFalse(sub['complete'])
        self.assertFalse(sub['impulse_passed'])
        for name in self.streams:
            trace = dict(self.streams)
            trace[name] = [*trace[name],trace[name][-1]]
            with self.subTest(name=name),self.assertRaises(ValueError):
                replay(trace)

    @unittest.skipUnless((JOINT/'collector_summary.json').is_file(), 'Production joint archive required')
    def test_joint_trajectory_is_not_a_force_success(self):
        # Counterfactual commands on the historical native spring trajectory.
        # These requests were never applied. They must fail the impulse check.
        n = 3600
        frames = list(islice(force.records(JOINT/'collector_frames.jsonl'),n+1))
        routes = list(islice(force.records(JOINT/'collector_routes.jsonl'),n//12))
        wet = list(islice((r for r in force.records(JOINT/'wet_transactions.jsonl')
                           if r['request']['operation']=='step'),n//12))
        actions = []
        liquid,rho = 0.,1000.
        for i,(prev,cur) in enumerate(zip(frames,frames[1:]),1):
            if i>1 and (i-1)%12==0:
                j=(i-1)//12-1
                liquid = routes[j]['cup'][0]
                if routes[j]['command']['destination']==1:
                    rho=wet[j]['response']['snapshot']['B']['nozzleDensity']
            mass = cur['mass_kg']
            com = body_properties([.092,.112,.05],.002,.12,liquid,rho)[1]
            free,applied = force.spring(prev['p'][1],prev['v'][1],mass,cur['target'])
            actions.append(dict(frame=i,p=prev['p'],v=prev['v'],q=prev['q'],target=cur['target'],
                                mass_kg=mass,free_N=free,force_N=applied,com_local=com,
                                world=force.point(prev['p'],prev['q'],com)))
        streams = {'collector_frames.jsonl':frames,force.LOG:actions,
                   'collector_routes.jsonl':routes,'wet_transactions.jsonl':wet}
        with patch.object(force,'records',side_effect=lambda p: iter(streams[p.name])):
            result = force.audit(JOINT,n)
        self.assertFalse(result['impulse_passed'])
        self.assertGreater(max(result['max_residual_N']),.001)
        self.assertEqual(result['mirrors'],245)


if __name__=='__main__':
    unittest.main()
