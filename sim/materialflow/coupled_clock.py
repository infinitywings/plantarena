"""S1 mixed rehearsal integration. Observe raw clock publications at frozen camera steps."""
import gzip
import json
from pathlib import Path
from .controller_clock import ClockBarrier, check_stamp, require


class CameraBarrier(ClockBarrier):
    """Ignore only additional clock-only publications at a declared completed capture.

    State messages are never filtered. A repeat at any other step is a failure.
    """

    def __init__(self,*args,**kwargs):
        self.captured=None
        self.repeated=[]
        super().__init__(*args,**kwargs)

    def _receive(self,frame,bootstrap=False):
        # The parent reads its file via read(). Decorate only while a completed
        # capture has permission to emit more identical clock values. Each
        # consumed byte must still appear in the observer offset ledger.
        if bootstrap or self.captured is None:
            return super()._receive(frame,bootstrap)
        require(self.captured==self.origin+frame-1,'unbound camera step')
        underlying=self.stream
        original=self.buffer
        self.buffer=b''
        step=self.captured
        barrier=self
        class CaptureReader:
            pending=original
            def read(self, size):
                self.pending+=underlying.read(size)
                accepted=[]
                while b'\n' in self.pending:
                    line,self.pending=self.pending.split(b'\n',1)
                    message=json.loads(line)
                    if set(message)=={'clock_ns','received_ns'} and round(message['clock_ns']*120/1e9)==step:
                        check_stamp(message['clock_ns'],step,'camera clock')
                        barrier.offset+=len(line)+1
                        barrier.repeated.append(step)
                    else:
                        accepted.append(line+b'\n')
                return b''.join(accepted)
        proxy=CaptureReader()
        self.stream=proxy
        try:
            return super()._receive(frame)
        finally:
            self.stream=underlying
            self.buffer+=proxy.pending
            self.captured=None


class CoupledClock:
    def __init__(self,folder,robot,sm):
        self.sm=sm
        self.robot=robot
        self.folder=Path(folder)
        self.origin,seconds=self.current()
        joints=robot.spec['joints']
        target=self.target()
        require(abs(seconds-self.origin/120)<1e-7,'origin mismatch')
        with (self.folder/'origin.json').open('x') as f:
            json.dump(dict(origin_step=self.origin,origin_s=seconds,joints=joints,initial_target=target),f)
        self.barrier=CameraBarrier(self.folder,self.origin,joints,target)
        self.rows=gzip.open(self.folder/'clock_samples.jsonl.gz','xt',encoding='utf8',compresslevel=1)
        self.capture_count=0

    def current(self):
        return self.sm.get_num_physics_steps(),self.sm.get_simulation_time()

    def target(self):
        return self.robot.robot.get_dof_position_targets().numpy()[0,self.robot.idx].astype(float).tolist()

    def sample(self,frame,before,post,raw):
        step,seconds=self.current()
        row=dict(frame=frame,step=step,sim_s=seconds,token=self.robot.ros2_sent,
                 before=before,post=post,after=raw['joint_targets'],q=raw['joints'],
                 reference=raw['ros2_reference_targets'])
        self.rows.write(json.dumps(row,allow_nan=False)+'\n')
        self.barrier.credit(row,self.current)

    def recorder_step(self,recorder):
        if len(recorder.frames)==self.capture_count:
            return
        step,now=self.current()
        require(len(recorder.frames)==self.capture_count+1 and step==self.origin+self.barrier.credited and
                recorder.frames[-1]['physics_step']==step and recorder.frames[-1]['render_extra_physics_steps']==0
                and abs(now-step/120)<1e-7,'camera changed physics')
        self.capture_count+=1
        self.barrier.captured=step

    def close(self):
        self.rows.close()
        self.barrier.close()
        with (self.folder/'clock_close.json').open('x') as f:
            json.dump(dict(credited=self.barrier.credited,failed=self.barrier.failed,
                           captures=self.capture_count,render_clock_steps=self.barrier.repeated,
                           last_offset=self.barrier.offset),f)
