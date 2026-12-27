"""Windows proxy to the native production-and-filling plant owner (plan F2); same calls as WetBridge.

Phase C3 (coordinated restart):
- checkpoint(folder): the worker captures the native owner and its own state (native_line_worker 'checkpoint');
- resume={'journal': <checkpoint run>/wet_transactions.jsonl, 'until_step': n, 'checkpoint': <worker checkpoint record>}:
  the bridge starts a worker restored from the checkpoint, serves `initial` and the first n step calls from the journal
  (every request's commands must equal the journaled ones; the journaled line is copied to this run's audit, marked
  replayed) and sends every later step to the restored worker, continuing the journal's sequence numbers.
"""
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
from sim.processnet.bridge import ProcessBridge,linux_command,linux_path


class WetReplayDivergence(RuntimeError):
    pass


class NativeLineBridge(ProcessBridge):
    worker_module='sim.materialflow.native_line_worker'
    def __init__(self,plan,output,wet_plc_port=None,dose_grant=False,resume=None,*,report_grants=False):
        root=Path(__file__).resolve().parents[2];output=Path(output);cfg=plan['native_line']
        self.step_timeout=cfg.get('step_wall_timeout_s',120)+30;self.sequence=0;self.snapshot={};self.responses=queue.Queue();self.closed=False
        self.log=(output/'wet_worker.stderr.log').open('w',encoding='utf-8')
        self.audit=(output/'wet_transactions.jsonl').open('w',encoding='utf-8',buffering=1)
        self.process=subprocess.Popen(linux_command(root,['/opt/cps-modelica/opcua-client-2.1.0/bin/python','-m',self.worker_module]),cwd=root,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.log,text=True,encoding='utf-8',bufsize=1,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        def reader():
            try:
                for line in self.process.stdout:self.responses.put(json.loads(line))
            except BaseException as exc:self.responses.put(exc)
            finally:self.responses.put(EOFError('Native line owner closed'))
        self.reader=threading.Thread(target=reader,daemon=True);self.reader.start()
        payload={'build':linux_path(root/cfg['build']),'input_bridge':linux_path(root/cfg['input_bridge']),'output':linux_path(output/'native_line'),
            'join_receiver_kg':cfg['join_receiver_kg'],'maximum_join_s':cfg['maximum_join_s'],
            'steady_local':cfg.get('steady_local',False),'step_wall_timeout_s':cfg.get('step_wall_timeout_s',120)}
        if cfg.get('lines'):payload.update(lines=cfg['lines'],lane_heads=cfg['lane_heads'])  # gate C: two lines, one mapped head per lane
        else:payload.update(program=cfg['program'],start_s=cfg['start_s'])
        if wet_plc_port:payload['wet_plc_port']=wet_plc_port  # phase C1: wet commands from the plant PLC
        if dose_grant:payload['dose_grant']=True  # phase C2: the plant PLC grants the dry fillers' requests
        self.last_grant=None
        if report_grants:
            if resume or not (wet_plc_port and dose_grant):raise ValueError('Grant receipts need live PLC dosing')
            payload['report_grants']=True
        # W3b: the per-batch join and release hold, passed only when the plan declares them (earlier payloads unchanged).
        for key in ('join_rule','release_hold'):
            if key in cfg:payload[key]=cfg[key]
        if plan.get('planned_stop') is not None:
            payload['planned_stop']=plan['planned_stop']
        self.replay=[];self.replayed=0;self.resume=resume
        try:
            if resume:
                lines=[json.loads(x) for x in Path(resume['journal']).open()]
                ck=resume['checkpoint'];self.initial=lines[0]['response']['result']
                steps=[x for x in lines if x['request']['operation']=='step']
                self.replay=steps[:resume['until_step']]
                if len(self.replay)!=resume['until_step']:raise WetReplayDivergence('Journal shorter than the replay window')
                cp=[x for x in lines if x['request']['operation']=='checkpoint']
                if len(cp)!=1 or cp[0]['response']['result']['tick']!=ck['tick']:raise WetReplayDivergence('Checkpoint call not in the journal')
                payload['restore']={'folder':linux_path(Path(ck['folder_windows'])),'label':ck['label'],
                    'source_output':linux_path(Path(ck['source_output_windows'])),'bridge_sequence':cp[0]['request']['sequence']}
                self.restored=self.call('initialize',payload,timeout=cfg['join_wall_timeout_s'],sequence=1)
                self.sequence=cp[0]['request']['sequence']
            else:self.initial=self.call('initialize',payload,timeout=cfg['join_wall_timeout_s'])
        except BaseException:self.abort();raise

    def call(self,operation,payload=None,timeout=30,sequence=None):
        if sequence is None:return super().call(operation,payload,timeout)
        # C3 restore: the worker's initialize always carries sequence 1; the bridge then continues the journal's numbering.
        self.sequence=sequence-1;return super().call(operation,payload,timeout)

    def checkpoint(self,folder):
        """C3: the worker checkpoints the native owner and its own state into folder (a path under this run's output)."""
        result=self.call('checkpoint',{'folder':linux_path(Path(folder))},timeout=600)
        result['folder_windows']=str(Path(folder));result['source_output_windows']=str(Path(self.audit.name).parent/'native_line')
        return result

    def plc_connection(self, connect):
        """Suspend only the worker's PLC link at a committed macro boundary."""
        return self.call('plc_reconnect' if connect else 'plc_disconnect',timeout=30)

    def step(self,commands,incoming=None):
        if incoming:raise ValueError('The native plant has no external inlet port')
        if self.replayed<len(self.replay):
            entry=self.replay[self.replayed];self.replayed+=1
            if entry['request']['payload']['commands']!=commands:
                raise WetReplayDivergence(f"Replayed wet step {self.replayed} commands {commands} differ from the journal {entry['request']['payload']['commands']}")
            self.audit.write(json.dumps({**entry,'replayed':True})+'\n')
            self.snapshot=entry['response']['snapshot'];return self.snapshot
        self.last_grant=self.call('step',{'commands':commands},timeout=self.step_timeout)
        return self.snapshot

    def close(self):
        if self.closed:return
        try:self.call('close',timeout=300);self.process.stdin.close();self.process.wait(timeout=60)
        finally:self.abort()
