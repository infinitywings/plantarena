"""Offline tests of HOME evidence and its retrospective limitations.

The prospective fixture is wholly synthetic. Never treat it as a native run.
"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import audit_handoff_barrier as a

T=a.TARGET
NAMES=['test_joint_'+str(i) for i in range(6)]
JOB='fixture-only'
PHASE=ROOT/'outputs/plantarena_schedule_20261222/phase'
PANEL=PHASE/'panel02.json'
PIN='63ae960bafb5604db92fa97805f1c97b53414c14eac63d56bf0a59d9a41eaa1c'


def command(tick):
    return dict(received_sim_s=tick/60,message_stamp_s=1_700_000_000.,names=NAMES,positions=[0]*6)


def controller(tick,age):
    return dict(received_sim_s=tick/60,stamp_s=((tick-age)/60)-1e-10,names=NAMES,
                reference=dict(positions=[0.]*6),feedback=dict(positions=[0.]*6))


def receipts():
    c=dict(version=a.VERSION,tick=T,job_id=JOB)
    return (dict(c,accepted=True,before_s=T/60,after_s=T/60,command_tick=T-1,controller_tick=T-3,
                 controller_count=1,command_count=1,wall_wait_s=.125),dict(c,sent=True))


def fixture(root):
    def store(name,obj):
        p=root/name
        p.parent.mkdir(exist_ok=True,parents=True)
        p.write_text(json.dumps(obj),encoding='utf8')
    def rows(name,objects):
        p=root/name
        p.parent.mkdir(exist_ok=True,parents=True)
        p.write_text(''.join(json.dumps(o)+'\n' for o in objects),encoding='utf8')
    gate,sent=receipts()
    store('server/start_sync.json',gate)
    store('client/start_sync.json',sent)
    store('control/ready.json',dict(hardware_plugin='topic_based_ros2_control/TopicBasedSystem',
                                    controller_process_id=123))
    store('manifest.json',dict(controller='external_topics',task='plantwide',smoke_only=False,fault='none'))
    client=dict(task_success=True,completed_jobs=[JOB],events=[
        dict(event='motion_started',name='home',job_id=JOB,time_s=T/60,carrying=False),
        dict(event='motion_done',name='home',time_s=13.)])
    store('client/result.json',client)
    store('result.json',dict(client,passed=True,failure_kind=None,simulator_exit=0,
                             control_supervisor_exit=0,client_exit=0))
    store('server/ready.json',dict(joints=NAMES,physics_dt_s=1/60,controller='external_topics'))
    store('server/integrated_result.json',dict(passed=True,custody_valid=True,physical_deliveries=1))
    store('server/coupling_config.json',dict(version='plantwide-robot-coupling-v1',jobs=1,
        handoff_start=dict(version=a.VERSION,tick=T),handoff_study=dict(end_tick=17,drive_filter={'enabled':True})))
    store('server/resolved_cell_config.json',dict(stations=dict(input=[1,2,3],output=[4,5,6]),
        inspection=dict(position_tolerance_m=.03),oracle=dict(output_position_tolerance_m=.04,
        output_speed_tolerance_m_s=.03,stable_output_s=.5)))
    rows('server/actor_events.jsonl',[dict(event='actor_spawn',generation=1,job_id=JOB,global_time_s=10.),
                                      dict(event='actor_retired',generation=1,job_id=JOB,global_time_s=27.)])
    rows('server/cell_events.jsonl',[dict(event='infeed_arrived',time_s=7.)])
    rows('server/controller_states.jsonl',[controller(719,1),controller(721,0)])
    rows('server/joint_commands.jsonl',[command(720),command(721)])
    stamps=sorted(set(range(0,1021,4))|{721})
    rows('server/clock_contract.jsonl',[dict(physics_s=t/60,global_s=10+t/60,plant_s=10+t/60,lag_s=0)
                                         for t in stamps])
    rows('server/part_trace.jsonl',[dict(time_s=t/60,global_time_s=10+t/60,plant_integrated_time_s=10+t/60,
        part_position=[1,2,3] if t<900 else [4,5,6],part_velocity=[0.,0.,0.],input_ready=t>=420,
        process_complete=t>=900,held_objects=['/World/Workpiece'] if 810<t<900 else [],
        job_id=JOB,generation=1) for t in stamps])


class Prefix(unittest.TestCase):
    def test_future_and_stale(self):
        before=a.last_consumed([controller(719,1),controller(721,0)],1,NAMES,True)
        self.assertEqual(before,dict(tick=718,received_tick=719,count=1,age_ticks=3))
        after=a.last_consumed([command(719),command(721),command(721)],None,NAMES,False)
        self.assertEqual(after,dict(tick=721,received_tick=721,count=3,age_ticks=0))
        for rows,count,control in [([command(721)],2,False),([command(722)],1,False),
                                   ([controller(720,-1)],1,True),([command(717),command(718)],1,False),
                                   ([command(721),command(720)],2,False),([],None,True),
                                   ([command(721)],False,False),([command(721)],0,False)]:
            with self.subTest(count=count),self.assertRaises(ValueError):
                a.last_consumed(rows,count,NAMES,control)

    def test_ns_quantization(self):
        self.assertEqual(a.tick(int(1e9*T/60)*1e-9),721)
        for t in (True,None,-1,float('inf'),T/60+.00001):
            with self.assertRaises(ValueError):
                a.tick(t)

    def test_both_receipts(self):
        raw=a.last_consumed([controller(719,1)],1,NAMES,True)
        cmd=a.last_consumed([command(720)],1,NAMES,False)
        gate,client=receipts()
        self.assertTrue(a.receipt(gate,client,JOB,T,raw,cmd)['verified'])
        for key,value in [('tick',722),('tick',721.),('accepted',1),('job_id','other'),
                          ('before_s',720/60),('after_s',T/60+1e-11),('controller_count',2),
                          ('command_count',2),('command_tick',721),('controller_tick',719),
                          ('wall_wait_s',120.01),('wall_wait_s',-1),('wall_wait_s',float('nan'))]:
            with self.subTest(field=key),self.assertRaises(ValueError):
                a.receipt({**gate,key:value},client,JOB,T,raw,cmd)
        with self.assertRaises(ValueError):
            a.receipt(gate,{**client,'sent':1},JOB,T,raw,cmd)
        with self.assertRaises(ValueError):
            a.receipt(gate,client,JOB,T+1,raw,cmd)
        stale=a.last_consumed([controller(721,4)],1,NAMES,True)
        with self.assertRaises(ValueError):
            a.receipt(dict(gate,controller_tick=717),client,JOB,T,stale,cmd)

    def test_raw_start_pose(self):
        pose=dict(time_s=T/60,global_time_s=T/60,plant_integrated_time_s=T/60,job_id=JOB,
                  input_ready=True,held_objects=[],process_complete=False,generation=1,
                  part_position=[1,2,3],part_velocity=[0,0,0])
        clock=dict(physics_s=T/60,global_s=T/60,plant_s=T/60,lag_s=0.)
        cfg=dict(stations=dict(input=[1,2,3]),inspection=dict(position_tolerance_m=.03))
        actor=dict(job_id=JOB)
        for field,bad in [('time_s',720/60),('job_id','other'),('held_objects',['body']),
                          ('input_ready',False),('process_complete',True),('generation',True),
                          ('part_position',[0,0,0]),('plant_integrated_time_s',720/60)]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                a.pose_at_release([{**pose,field:bad}],[clock],actor,cfg)
        for rows in [[],[pose,pose]]:
            with self.assertRaises(ValueError):
                a.pose_at_release(rows,[clock],actor,cfg)


class Synthetic(unittest.TestCase):
    def test_full_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            fixture(root)
            valid=a.audit_native(root)
            self.assertTrue(valid['verified'])
            self.assertEqual(valid['observed']['home'],T)
            self.assertFalse(valid['observed']['barrier']['sim_clock_advanced'])
            self.assertEqual(valid['files'],{f.relative_to(root).as_posix():a.sha(f)
                                             for f in root.rglob('*') if f.is_file()})
            for name,field,bad in [('manifest.json','smoke_only',True),('result.json','passed',False),
                    ('server/coupling_config.json','handoff_start',None),
                    ('control/ready.json','hardware_plugin','in_process'),
                    ('client/start_sync.json','sent',False),('server/start_sync.json','accepted',False),
                    ('server/start_sync.json','controller_tick',721),('server/start_sync.json','command_count',2),
                    ('server/integrated_result.json','custody_valid',False)]:
                p=root/name
                raw=p.read_bytes()
                p.write_text(json.dumps({**json.loads(raw),field:bad}))
                with self.subTest(file=name,field=field),self.assertRaises(ValueError):
                    a.audit_native(root)
                p.write_bytes(raw)
            (root/'control/ready.json').rename(root/'control/missing.json')
            with self.assertRaises(ValueError):
                a.audit_native(root)


@unittest.skipUnless(PANEL.is_file(),'Requires local historical data')
class Retrospective(unittest.TestCase):
    def test_reproduction(self):
        self.assertEqual(a.sha(PANEL),PIN)
        before=a.read(PANEL)
        actual=json.loads(json.dumps(a.historical()))
        self.assertEqual(before,actual)
        s=before['summary']
        self.assertEqual((s['exact_endpoint_ready_and_unheld'],s['historical_age_screen']),(66,66))
        self.assertEqual((s['home_before'],s['home_at'],s['home_after']),(56,3,7))
        self.assertEqual(s['first_delivery_before_target_only']['first_export']['count'],26)
        self.assertEqual(before['accepted_barriers'],0)
        for row in before['pairs']:
            self.assertEqual(row['first_export'],row['startup']+row['home_duration']+row['post_home_first'])

    def test_prior_runs_cannot_be_credited(self):
        rows=a.read(a.PANEL)['rows']
        root=ROOT/rows[12]['source']/'case/native'
        self.assertEqual(a.physical(root,False)['home'],721)
        with self.assertRaises(ValueError):
            a.audit_native(root)


if __name__=='__main__':
    unittest.main(verbosity=2)
