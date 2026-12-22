"""Independent native robot evidence checks. Uses no participant scores or solver runtime."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from sim.profile_demo import guided_review as review

ROOT=Path(__file__).resolve().parents[1]
FRESH=ROOT/'outputs/plantarena_bridge_20261222/fresh01/study/handoff/robot/study/base/pair'
OLDER=ROOT/'outputs/profile_demo/handoff_profile_sweep_20261211/s203_short/pair'
SETTINGS=dict(jobs=1,delay=1,budget=75,hold=15.,speed=.65,accel=1.,loaded=.22,end=145,seed=207)


class Synthetic(unittest.TestCase):
    def test_native_lattice(self):
        self.assertEqual(review._tick(158.15),9489)
        for v in (-1.,True,1.001,float('nan'),float('inf')):
            with self.assertRaises(ValueError):
                review._tick(v)

    def test_wrong_hold_and_early_dispatch(self):
        events=[dict(event='handoff_hold_begin',job_id='A',time_s=10.),
                dict(event='handoff_hold_end',job_id='A',time_s=25.),
                dict(event='motion_started',name='machine_pick',job_id='A',time_s=25.)]
        actors=[dict(body='A',born=7,physical_time_s=82.,observed_export=82)]
        self.assertEqual(review._window(events,actors,SETTINGS,True),[10,83])
        self.assertIsNone(review._window([],actors,SETTINGS,False))
        for index,changes in [(0,dict(job_id='B')),(0,dict(time_s=11.)),(1,dict(time_s=26.)),
                              (2,dict(time_s=24.))]:
            x=deepcopy(events)
            x[index].update(changes)
            with self.subTest(index=index),self.assertRaises(ValueError):
                review._window(x,actors,SETTINGS,True)
        with self.assertRaises(ValueError):
            review._window(events,actors,SETTINGS,False)

    def test_drive_does_not_consume_future_command(self):
        def command(t,p):
            return dict(received_sim_s=t/60,message_stamp_s=t,names=list(review.JOINTS),
                        positions=[p]*6,velocities=[])
        def data(t,p,v):
            return dict(time_s=t/60,positions=[p]*6,velocity=[v]*6)
        msg=[command(0,0.),command(2,1.),command(60,0.)]
        dv=1/60
        targets=[data(1,0.,0.),data(2,0.,0.)]
        x=v=0.
        for i in range(3,61):
            v=min(.65,v+dv)
            x+=v*dv
            targets.append(data(i,x,v))
        events=[dict(event='motion_started',time_s=2/60)]
        def feed(path):
            return iter(msg if path.name=='joint_commands.jsonl' else targets)
        with patch.object(review,'_rows',side_effect=feed):
            review._control(Path('.'),dict(SETTINGS,end=1),events)
            targets[1]=data(2,dv*dv,dv)
            with self.assertRaisesRegex(ValueError,'filtered drive'):
                review._control(Path('.'),dict(SETTINGS,end=1),events)
            targets.pop(1)
            with self.assertRaisesRegex(ValueError,'drive tick'):
                review._control(Path('.'),dict(SETTINGS,end=1),events)

    def test_duplicate_key(self):
        with self.assertRaises(ValueError):
            review._decode(b'{"time_s":1.0,"time_s":2.0}')


@unittest.skipUnless((FRESH/'case/native/result.json').exists(),'Requires the retained native recording')
class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile=json.loads((FRESH/'approved-profile.json').read_bytes())
        cls.settings=review._settings(cls.profile)
        cls.server=FRESH/'case/native/server'
        cls.cfg=review._read(cls.server/'resolved_cell_config.json')
        cls.sim=review._read(cls.server/'integrated_result.json')
        cls.client=review._read(cls.server.parent/'client/result.json')
        cls.parts=list(review._rows(cls.server/'part_trace.jsonl'))
        cls.offset=cls.parts[0]['global_time_s']-cls.parts[0]['time_s']
        cls.actors=review._chain(cls.server,cls.settings,cls.client,cls.sim,cls.offset,cls.cfg)

    def test_exact_subset_rebuild(self):
        read=review._read
        rows=review._rows
        def raw(path):
            self.assertNotIn(path.name,('observations.json','robot-witness.json','evaluation.json','scores.json',
                                        'backend.json','judge-input.json','approved-profile.json'))
            if path.name=='manifest.json':
                return dict(controller='external_topics',smoke_only=False,task='plantwide',fault='none')
            return read(path)
        def streams(path):
            self.assertIn(path.name,('part_trace.jsonl','actor_events.jsonl','applied_joint_targets.jsonl',
                                     'joint_commands.jsonl','items.jsonl','jobs.jsonl'))
            return rows(path)
        with patch.object(review,'_read',side_effect=raw),patch.object(review,'_rows',side_effect=streams), \
                patch('subprocess.Popen',side_effect=AssertionError('No process launch')):
            result=review.inspect(FRESH,self.profile)
        self.assertEqual(set(result),{'values','witnesses','physical','events','excluded'})
        self.assertEqual(result['physical'],dict(status='COMPLETE',reference=0,candidate=1,
                                                excess=1,first_incremental=156))
        self.assertEqual(result['events'],[[123,160,156]])
        self.assertEqual(result['excluded'],[])
        for arm in ('reference','case'):
            self.assertEqual(result['values'][arm],read(FRESH/arm/'observations.json'))
            self.assertEqual(result['witnesses'][arm],read(FRESH/arm/'robot-witness.json'))

    def test_profile_and_geometry_drift(self):
        altered=deepcopy(self.profile)
        altered['objects']['scenario']['end_tick']+=1
        with self.assertRaises(ValueError):
            review._settings(altered)
        with self.assertRaises(ValueError):
            review._campaign(FRESH/'case',self.server,dict(self.settings,seed=204),True)
        original=review._read
        def damaged(path):
            value=original(path)
            if path.name=='resolved_cell_config.json':
                value['oracle']['stable_output_s']=.01
            return value
        with patch.object(review,'_read',side_effect=damaged),self.assertRaises(ValueError):
            review._campaign(FRESH/'case',self.server,self.settings,True)

    def test_custody_mutations(self):
        raw=review._rows
        for change in ('mass','items','generation','retirement','shipped'):
            def damaged(path):
                for i,x in enumerate(raw(path)):
                    if path.name=='actor_events.jsonl':
                        if change=='mass' and i==0:
                            x['measured_mass_kg']+=.001
                        elif change=='items' and i==2:
                            x['items'][0]='item-000131'
                        elif change=='generation' and i==2:
                            x['generation']=1
                        elif change=='retirement' and i==1:
                            x['global_time_s']+=1/60
                    if change=='shipped' and path.name=='items.jsonl' and x['id']=='item-000131':
                        x['custody']='pending'
                    yield x
            with self.subTest(change=change),patch.object(review,'_rows',side_effect=damaged),self.assertRaises(ValueError):
                review._chain(self.server,self.settings,self.client,self.sim,self.offset,self.cfg)

    def test_reject_removed_lift_unstable_support_clock_and_actor(self):
        for change in ('lift','clock','shift','transfer','velocity'):
            parts=deepcopy(self.parts)
            if change=='clock':
                parts.pop(15)
            elif change=='shift':
                parts[20]['global_time_s']+=1/60
            elif change=='transfer':
                parts[50]['job_id']='job-000067'
            elif change=='velocity':
                for x in parts:
                    if x['generation']==2:
                        x['part_velocity']=[0.,0.,.5]
            else:
                for x in parts:
                    if x['generation']==1 and x['held_objects']:
                        x['part_position'][2]=.16
            with self.subTest(change=change),self.assertRaises(ValueError):
                review._poses(parts,deepcopy(self.actors),self.cfg,310,self.offset)

    @unittest.skipUnless((OLDER/'approved-profile.json').exists(),'Requires seed-203 ordinary legacy handoff')
    def test_shorter_ordinary_hold_does_not_invent_a_miss(self):
        z=review.inspect(OLDER,review._read(OLDER/'approved-profile.json'))
        self.assertEqual(z['physical']['excess'],0)
        self.assertIsNone(z['physical']['first_incremental'])
        self.assertEqual(z['events'],[[123,151,None]])


if __name__=='__main__':
    unittest.main()
