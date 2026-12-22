"""Independent fixed-window check of a physical package handoff on plant01.

Joins clock publications to six-joint observations and physical grip forces.
A partial stream cannot establish a completed inspection or shipment.
"""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT/'docs/evidence/plantarena-controller-20261221/plant01/review07.json'
MANIFEST = '76fea51b6e27a55b4ef2fa03499a9f8bf33c5498b98fee135747e0a52f2087b6'
POINT = '10823eb5f8a8bc2c5db2234abdd6440f642722cbf782a56d75b633edac1359ef'
RATE = 120


def check(ok, text):
    if not ok:
        raise ValueError(text)


def difference(a,b):
    check(len(a)==len(b)==6 and all(math.isfinite(x) for x in a+b),'Bad joint vector')
    return max(abs(x-y) for x,y in zip(a,b))


def joint(sample, cmd, guard, body, state, previous):
    robot = body['robot']
    check(sample['before']==previous and sample['after']==cmd['target']==robot['joint_targets']
          and sample['q']==robot['joints'] and sample['reference']==cmd['reference']==robot['ros2_reference_targets']
          and sample['token']==cmd['token'], 'Inconsistent controller output')
    err = [difference(sample['post'],state['output']),difference(sample['after'],sample['post']),
           difference(sample['after'],sample['reference']),difference(sample['post'],sample['reference'])]
    check(err==[guard['error_rad'][key] for key in ('interface','render','target','physics')]
          and max(err)<=1e-6, 'Applied target disagreement')
    return max(err)


def observer(path, start, frames, offset):
    origin = start['origin_step']
    state, clock = {}, {}
    extra = Counter()
    with path.open('rb') as stream:
        while stream.tell() < offset:
            msg = json.loads(stream.readline())
            if 'state_ns' in msg:
                stamp = msg['state_ns']
                k = round(stamp*RATE/1e9)
                if k < origin:
                    continue
                check('clock_ns' not in msg and msg['joints']==start['joints'] and k==origin+len(state)
                      and abs(stamp-k*1e9/RATE)<2, 'Missed or stale controller message')
                state[k+1-origin] = (stream.tell(),msg)
            elif 'clock_ns' in msg:
                stamp = msg['clock_ns']
                k = round(stamp*RATE/1e9)
                if k<=origin:
                    continue
                j = k-origin
                check(abs(stamp-k*1e9/RATE)<2,'Clock off grid')
                if j in clock:
                    check(j==len(clock) and (j-12)%240==0 and stamp==clock[j][1],
                          'Repeated clock away from expected camera step')
                    extra[j] += 1
                else:
                    check(j==len(clock)+1,'Clock step missing')
                    clock[j] = (stream.tell(),stamp)
            else:
                check(msg.get('ready') is True and not state and not clock,'Unknown observer message')
        check(stream.tell()==offset and len(state)==len(clock)==frames,'Observer extent')
    return state, clock, extra


class Pick:
    def __init__(self, name, tare, liquid):
        self.name = name
        self.mass = tare+liquid
        self.source = 'PICK_'+name[0]
        self.start = self.transfer = self.grip = self.contact = self.open = self.end = None
        self.held = self.supported = 0
        self.lift = None
        self.low = math.inf
        self.jaw_low = math.inf
        self.high_z = 0.
        self.max_change = 0.
        self.max_mass = 0.
        self.position = self.previous = None
        self.phases = []

    def update(self, frame, data):
        if self.end:
            return
        v = data['bodies'].get(self.name)
        if not v:
            check(self.transfer is None, 'Lost body during handoff')
            return
        owner = data['physical_owners'][self.name]
        check(owner['body_path']==v['body_path']=='/World/Bodies/'+self.name, 'Changed prim')
        mass = data['body_masses_kg'][self.name]
        self.max_mass = max(self.max_mass,abs(mass-self.mass))
        check(self.max_mass < 1e-6,'Unexpected liquid or shell mass')
        p = v['position_world_m']
        h = v['handling_contact_forces_N']
        support = h.get('Q502',[0,0,0])[2]
        force = [h.get('ROBOT_JAW_'+side,[0,0,0])[2] for side in ('MINUS','PLUS')]
        stage = owner['owner']
        if not self.phases or stage != self.phases[-1][1]:
            self.phases.append((frame,stage))
        if stage==self.source:
            check(self.transfer is None,'Redelivered to source')
            if v['support_forces_N'].get(self.source,[0.,0.,0.])[2] > .25*self.mass*9.81:
                check(not self.lift, 'Item recontacted the source after lift')
                self.start=frame
                self.position=p
                self.previous=p
                return
            check(self.start and not support, 'Premature loss of physical support')
        check(self.position is not None, 'No supported source prior to transfer')
        if self.previous is not None:
            self.max_change=max(self.max_change,math.dist(p,self.previous))
        self.previous=p
        if stage==self.source:
            check(self.position is not None, 'Unobserved source transition')
        elif stage=='transit:physical_robot_pick_'+self.name:
            check(self.grip is None,'Returned to transfer')
            self.transfer = self.transfer or frame
        elif stage=='ROBOT':
            check(self.transfer is not None,'Missing physical transit')
            self.grip = self.grip or frame
        elif stage=='Q502':
            check(self.grip and self.contact and self.open and support>.25*self.mass*9.81,
                  'Destination without supported release')
            self.end=frame
            self.final=p
        else:
            raise ValueError('Unexpected physical owner '+str(stage))
        self.high_z = max(self.high_z,p[2])
        if support>0:
            self.contact = self.contact or frame
            self.supported += 1
            self.low = min(self.low,support)
            if not any(k.startswith('ROBOT_JAW_') for k in h):
                self.open = self.open or frame
        else:
            check(not self.contact and data['robot']['jaws_closed'] and min(force)>0.,
                  'Unwitnessed grip or destination support')
            self.lift=self.lift or frame
            self.held += 1
            self.jaw_low = min(self.jaw_low,*force)

    def result(self):
        check(self.end and self.start+1==self.lift<=self.transfer<self.grip<self.contact<self.open<self.end
              and self.held+self.supported==self.end-self.start,'Incomplete handoff')
        return dict(item=self.name, owner_changes=self.phases, last_supported_source=self.start,
                    first_lift=self.lift, first_table_force=self.contact, first_no_jaw_contact=self.open,
                    table_owner=self.end, both_jaws_supporting=self.held, table_supporting=self.supported,
                    source_m=self.position, destination_m=self.final, peak_height_m=self.high_z,
                    shell_and_liquid_kg=self.mass, peak_mass_error_kg=self.max_mass,
                    min_vertical_support_per_jaw_N=self.jaw_low, min_table_support_N=self.low,
                    peak_step_distance_m=self.max_change)


def review(folder, n, uid, *, pin=MANIFEST, archive=ARCHIVE):
    manifest = (folder/'manifest.json').read_bytes()
    check(pin in (MANIFEST,POINT) and sha256(manifest).hexdigest()==pin and type(n) is int and n>0,
          'Wrong run or horizon')
    plan = json.loads(manifest)
    base = json.loads(archive.read_bytes())
    check(base['manifest_sha256']==pin and (pin==POINT or not base['physical_motion_accepted']),
          'Unexpected prior')
    item = base['receipts']['measured_after_station_exit'][uid]
    witness = Pick(uid,plan['body_tare_kg'],item['kg'])
    t = folder.with_name(folder.name+'_timing')
    start = json.loads((t/'origin.json').read_bytes())
    with (t/'guard.jsonl').open('rb') as f:
        for _ in range(n):
            offset = json.loads(f.readline())['offset']
    states, clocks, repeats = observer(t/'observer.jsonl',start,n,offset)
    for frame in repeats:
        check((folder/'native_frames'/f'{(frame-12)//240:06d}.png').is_file(),
              'Repeated clock without captured file')
    previous = start['initial_target']
    digest = sha256()
    peak = delay = 0
    with gzip.open(t/'clock_samples.jsonl.gz','rb') as samples, \
         gzip.open(folder/'ros2_control_trace.jsonl.gz','rb') as commands, \
         (t/'guard.jsonl').open('rb') as gates, \
         gzip.open(folder/'handling_physics_witnesses.delta.jsonl.gz','rb') as physical:
        for frame in range(1,n+1):
            raws = [f.readline() for f in (samples,commands,gates,physical)]
            check(all(x.endswith(b'\n') for x in raws),'Incomplete prefix')
            for raw in raws:
                digest.update(raw)
            v,cmd,gate,body = map(json.loads,raws)
            check(body[0]==frame-1,'Delta order')
            body = body[3]
            step = frame+start['origin_step']
            check(frame==cmd['frame']==body['frame']==gate['frame']==v['frame'] and
                  step==gate['step']==v['step'] and abs(body['sim_s']-frame/RATE)<1e-7 and
                  v['sim_s']==cmd['sim_s']==gate['sim_s'] and abs(v['sim_s']-step/RATE)<1e-7,'Step alignment')
            sa,state = states[frame]
            ca,clock = clocks[frame]
            check(max(sa,ca)==gate['offset'] and state['state_ns']==gate['state_ns'] and
                  clock==gate['clock_ns'] and 0<=gate['wait_ns']<=2e9,'Observer receipt')
            peak = max(peak,joint(v,cmd,gate,body,state,previous))
            previous = v['after']
            delay = max(delay,gate['wait_ns'])
            if frame>item['station_exit_frame']:
                witness.update(frame,body)
    return dict(verified=True,scope='Fixed prefix through first support at Q502 plus recorded margin.',
                reader_sha256=sha256(Path(__file__).read_bytes()).hexdigest(), manifest_sha256=pin,
                first_fills_sha256=sha256(archive.read_bytes()).hexdigest(), stream_sha256=digest.hexdigest(),
                frames=n, observer_states=len(states), clock_steps=len(clocks), camera_steps_with_repeats=len(repeats),
                repeated_clock_only=sum(repeats.values()), peak_wait_ms=delay/1e6, peak_target_error_rad=peak,
                pickup=witness.result(), whole_testbed_qualified=False, customer_release=False, formal_rank=None)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--frames',type=int,required=True)
    parser.add_argument('--item',choices=('A000','B000'),required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    with args.output.open('x',encoding='utf8',newline='\n') as out:
        try:
            data=review(args.folder,args.frames,args.item)
        except Exception as exc:
            json.dump(dict(verified=False,error=repr(exc)),out)
            raise
        json.dump(data,out,indent=2,allow_nan=False)
        out.write('\n')
    print(data['frames'],data['pickup']['owner_changes'])
