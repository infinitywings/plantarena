"""S1 native coupling and restart invariants, independent of any live runtime."""
from pathlib import Path
import csv
import json
import tempfile
import unittest
from unittest.mock import Mock

from sim.materialflow import wet_plc, planned_stop as ps, plc_restart
from sim.materialflow.native_line_worker import NativeLine
from sim.materialflow.line_channels import thermal_line_spec
from sim.materialflow.dry_plc_loop import DryPLCLoop

ROOT=Path(__file__).resolve().parents[1]


class JoinedStop(unittest.TestCase):
    def setUp(self):
        self.plan=json.loads((ROOT/'configs/design/robot_packaging_native_line_hfix_s1_v4.json').read_text())
        self.cfg={**self.plan['native_line'],'planned_stop':self.plan['planned_stop'],
                  'wet_plc_port':15206,'dose_grant':True}

    def test_require_dual_metered_path(self):
        NativeLine().configure(self.cfg)
        with self.assertRaises(ValueError):
            NativeLine().configure({**self.cfg,'dose_grant':False})
        with self.assertRaises(ValueError):
            NativeLine().configure({**self.cfg,'planned_stop':{'stop_at_s':5}})
        with self.assertRaises(ValueError):
            NativeLine().configure({**self.cfg,'wet_plc_port':None,'python_grant':True})

    def test_restart_refuses_unheld_or_inflight(self):
        loop=DryPLCLoop.__new__(DryPLCLoop)
        loop.pstop_schedule=ps.Schedule(self.cfg['planned_stop'])
        loop.pstop_schedule.stopped_at=1000
        loop.stop_restart=None
        loop.last_stop_state=ps.STOPPING
        worker=Mock()
        loop.restart_at_stop(worker,240,1200)
        with self.assertRaises(RuntimeError):loop.restart_at_stop(worker,264,1320)
        loop.last_stop_state=ps.STOPPED
        loop.twin=Mock()
        loop.twin.pstop={'mask':1}
        with self.assertRaises(RuntimeError):loop.restart_at_stop(worker,264,1320)
        worker.plc_connection.assert_not_called()

    def _journal(self,path):
        base=path/'native_line'
        base.mkdir()
        (path/'manifest.json').write_text(json.dumps({'plan':self.plan}))
        (base/'join.json').write_text(json.dumps({'join_tick':2}))
        spec,hw=thermal_line_spec(2,cip=True,filling=True,steady_local=self.cfg['steady_local'])
        names=list(dict.fromkeys(['time',*hw['public_controller_channels'],'hot.reservoirTemperature','cold.reservoirTemperature']))
        config=wet_plc.config({'lines':self.cfg['lines'],'n_lines':2,'purge':False})
        with (base/'line_res.csv').open('w',newline='') as f,(base/'wet_plc_trace.jsonl').open('w') as w:
            writer=csv.DictWriter(f,fieldnames=names)
            writer.writeheader()
            for tick in range(3):
                values=dict.fromkeys(names,1.)
                values.update(time=tick*.1,**{'line[2].measuredReceiverMass':float(tick+8)})
                writer.writerow(values)
                if tick:
                    regs=wet_plc.input_image(tick,tick,config,values)
                    print(json.dumps(dict(tick=tick,seq=tick,written=regs,qw=[tick],ql=[tick])),file=w)
        with (path/'dry_plc_journal.jsonl').open('w') as f:
            for i,b in enumerate('KCKCS',1):
                print(json.dumps(dict(seq=i,block=b,frame=6 if i<3 else 12,written=[0,i],qw=[i],ql=[i])),file=f)

    def test_dual_journal_places_wet_before_station_and_refuses_modified_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self._journal(root)
            seq=list(plc_restart.run_order(root,12))
            self.assertEqual([(c,n) for c,n,*_ in seq],
                [('wet',1),('dry',1),('dry',2),('dry',3),('dry',4),('wet',2),('dry',5)])
            self.assertEqual(seq[0][2][1],2)
            with self.assertRaises(ValueError):list(plc_restart.run_order(root,24))
            path=root/'native_line/wet_plc_trace.jsonl'
            lines=path.read_text().splitlines()
            row=json.loads(lines[1])
            row['written'][-1]+=1
            path.write_text(lines[0]+'\n'+json.dumps(row)+'\n')
            with self.assertRaisesRegex(ValueError,'Wet input'):list(plc_restart.run_order(root,12))

    def test_controller_sequence_wrap(self):
        seq=[(n-1)%65535+1 for n in (1,65534,65535,65536,65537)]
        self.assertEqual(seq,[1,65534,65535,1,2])
        self.assertFalse(ps.head_quiet(4,.5))
        self.assertFalse(ps.head_quiet(3,ps.DRAINED_RECEIVER_KG))
        self.assertTrue(ps.head_quiet(3,ps.DRAINED_RECEIVER_KG-.001))
