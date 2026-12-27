"""No simulator. The gate must wait at one unchanged timestamp and never forge an action."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.robotcell import handoff_start as gate

T = gate.TICK/gate.HZ


class Startup(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.server=self.root/'server'
        self.sent=self.root/'client/start_sync.json'
        self.ready=self.root/'control/ready.json'
        for p in (self.server,self.sent.parent,self.ready.parent):
            p.mkdir()
        self.state=dict(job={'id':'job-000066'},job_generation=1,input_ready=True,holding=False,
                        process_complete=False,time_s=T)
        self.msg=[dict(received_sim_s=T)]
        self.observer=[dict(stamp_s=12.,received_sim_s=T)]
        self.wall=0.
        self.wakeups=0

    def clock(self):
        self.wall+=.05
        return self.wall

    def announce(self):
        self.wakeups+=1

    def release(self, spin=lambda:None, now=lambda:T):
        return gate.gate(self.server,self.state,now,spin,self.announce,self.observer,self.msg,monotonic=self.clock)

    def test_success(self):
        self.ready.write_text('{}')
        gate.dispatch(self.sent,self.state)
        result=self.release()
        self.assertEqual(result['before_s'],result['after_s'])
        self.assertEqual((result['command_count'],result['controller_count']),(1,1))
        self.assertEqual((result['command_tick'],result['controller_tick']),(721,720))
        self.assertTrue(result['accepted'])
        self.assertEqual(json.loads((self.server/'start_sync.json').read_bytes()),result)
        with self.assertRaises(ValueError):
            self.release()

    def test_does_not_accept_stale_sample(self):
        self.observer[0].update(stamp_s=11.9)
        self.msg[0].update(received_sim_s=11.9)
        gate.dispatch(self.sent,self.state)
        def pump():
            if self.wall>.25 and not self.ready.exists():
                self.ready.write_text('{}')
                self.observer.append(dict(stamp_s=T,received_sim_s=T))
                self.msg.append(dict(received_sim_s=T))
        result=self.release(pump)
        self.assertGreater(self.wakeups,0)
        self.assertEqual(result['command_count'],2)
        self.assertEqual(result['controller_count'],2)

    def test_skipped_or_advanced_clock(self):
        for v in (T-1/60,T+1/60,T+.0001):
            with self.assertRaises(ValueError):
                self.release(now=lambda:v)
        sample=iter([T,T,T+1/60])
        with self.assertRaises(ValueError):
            self.release(now=lambda:next(sample))

    def test_timeout_keeps_no_receipt(self):
        self.ready.write_text('{}')
        with self.assertRaises(TimeoutError):
            self.release()
        self.assertFalse((self.server/'start_sync.json').exists())

    def test_wrong_job_or_command(self):
        self.ready.write_text('{}')
        gate.dispatch(self.sent,dict(self.state,job={'id':'another'}))
        with self.assertRaises(ValueError):
            self.release()
        with self.assertRaises(ValueError):
            gate.dispatch(self.sent,self.state)
        self.state.update(job={'id':'another'})
        for stamp in (T+1/60,float('nan')):
            self.observer[0]['stamp_s']=stamp
            with self.assertRaises(ValueError):
                self.release()

    def test_only_unheld_first_part(self):
        for keyword in (dict(input_ready=False),dict(holding=True),dict(process_complete=True),
                        dict(job_generation=True),dict(job_generation=2),dict(job=None),dict(time_s=T+.1)):
            with self.subTest(keyword=keyword), self.assertRaises(ValueError):
                gate.first_job(dict(self.state,**keyword))

    def test_registered_controller_only(self):
        cfg=dict(version='plantwide-robot-coupling-v1', handoff_study=dict(end_tick=301,drive_filter={'ok':1}))
        self.assertFalse(gate.enabled(cfg))
        self.assertTrue(gate.enabled(dict(cfg,handoff_start=gate.OPTION)))
        for invalid in (dict(gate.OPTION,tick=720),dict(gate.OPTION,tick=721.),dict(gate.OPTION,other=1),None):
            with self.assertRaises(ValueError):
                gate.enabled(dict(cfg,handoff_start=invalid))
        with self.assertRaises(ValueError):
            gate.enabled(dict(cfg,handoff_start=gate.OPTION,process_backend='openmodelica'))


if __name__=='__main__':
    unittest.main()
