"""Opt-in B rail point actuator and data-only force audit for the coupled S1 model.

The existing station owns the rail target, the physical step and all mass
mirrors. This actuator only reads those inputs and requests one bounded
global Y force on the measured center of mass before each step.
"""
import json
import math
from pathlib import Path
import struct

DT = 1./120
STIFFNESS, DAMPING, CAP = 5000., 100., 15.
LOG = 'collector_forces.jsonl'


def require(value, error):
    if not value:
        raise ValueError(error)


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


BASE_Y = f32(-1.02)


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def vector(a):
    return a.numpy()[0].astype(float).tolist()


def spring(y, velocity, mass, target):
    require(all(map(finite, (y, velocity, mass, target))) and mass > 0 and
            0 <= target <= f32(.27), 'Invalid force input')
    gain = DAMPING + STIFFNESS * DT
    free = (STIFFNESS * (target - (y - BASE_Y)) - gain * velocity) / (1 + DT * gain / mass)
    return free, f32(min(CAP, max(-CAP, free)))


def point(p, q, local):
    require(len(p)==len(local)==3 and len(q)==4 and all(map(finite, (*p,*q,*local)))
            and abs(math.hypot(*q)-1.)<1e-6, 'Invalid COM transform')
    w,x,y,z = q
    a,b,c = local
    u,v,t = 2*(y*c-z*b), 2*(z*a-x*c), 2*(x*b-y*a)
    return [f32(p[0]+a+w*u+y*t-z*v), f32(p[1]+b+w*v+z*u-x*t), f32(p[2]+c+w*t+x*v-y*u)]


class ForceDrive:
    def __init__(self, stage, out, body):
        from pxr import UsdPhysics
        drive = UsdPhysics.DriveAPI.Get(stage.GetPrimAtPath('/World/Rail_B'), 'linear')
        self.position = drive.GetTargetPositionAttr()
        self.velocity = drive.CreateTargetVelocityAttr(0.)
        self.k = drive.GetStiffnessAttr()
        self.d = drive.GetDampingAttr()
        self.cap = drive.GetMaxForceAttr()
        require([self.k.Get(),self.d.Get(),self.cap.Get(),self.position.Get(),self.velocity.Get()]
                == [STIFFNESS,DAMPING,CAP,0.,0.], 'Unexpected rail gains or initialization')
        self.k.Set(0.)
        self.d.Set(0.)
        require(self.k.Get()==self.d.Get()==0., 'Original rail actuator is still active')
        self.body = body
        self.log = (Path(out)/LOG).open('x',encoding='utf8',newline='\n',buffering=1)
        self.frame = 0
        self.failed = False

    def before(self, frame, target):
        require(not self.failed and not self.log.closed, 'Inactive force drive')
        self.failed = True
        require(type(frame) is int and frame==self.frame+1 and finite(target),
                'Skipped force frame or invalid target')
        actual = self.position.Get()
        require(actual == f32(target) and self.velocity.Get()==self.k.Get()==self.d.Get()==0.
                and self.cap.Get()==CAP, 'Target drift or second actuator')
        p,q = map(vector, self.body.get_world_poses())
        v = vector(self.body.get_velocities()[0])
        local = vector(self.body.get_coms()[0])
        mass = float(self.body.get_masses().numpy().reshape(-1)[0])
        require(.12-2e-6 <= mass <= .47+2e-6, 'Unexpected carriage mass')
        location = point(p,q,local)
        free,force = spring(p[1],v[1],mass,actual)
        record = dict(frame=frame, p=p, q=q, v=v, com_local=local, world=location,
                      free_N=free, force_N=force, target=actual, mass_kg=mass)
        self.log.write(json.dumps(record,allow_nan=False,separators=(',',':'))+'\n')
        self.body.apply_forces_and_torques_at_pos(forces=[[0.,force,0.]],positions=[location],
                                                  indices=[0],local_frame=False)
        self.frame = frame
        self.failed = False

    def close(self):
        self.log.close()


def records(path):
    with path.open('rb') as stream:
        for line in stream:
            require(line.endswith(b'\n'), 'Incomplete '+path.name)
            yield json.loads(line)


def check_request(cmd, prev, cur, mass, local, mirror):
    """Check the request using an end-velocity solve and a rotation matrix."""
    require(set(cmd)=={'frame','p','q','v','com_local','world','free_N','force_N','target','mass_kg'}
            and type(cmd['frame']) is int and cmd['frame']==cur['frame']==prev['frame']+1
            and cmd['target']==cur['target'] and mass==cmd['mass_kg']==cur['mass_kg']
            and cmd['q']==prev['q'] and cmd['v']==prev['v']
            and math.dist(cmd['p'],prev['p'])<=(1e-6 if mirror else 0.),
            'Force edge and recorded physical state disagree')
    require(abs(math.hypot(*cmd['q'])-1.)<1e-6 and math.dist(cmd['com_local'],local)<=1e-6,
            'Invalid pose or COM')
    w,x,y,z = cmd['q']
    matrix = [[1-2*(y*y+z*z),2*(x*y-w*z),2*(x*z+w*y)],
              [2*(x*y+w*z),1-2*(x*x+z*z),2*(y*z-w*x)],
              [2*(x*z-w*y),2*(y*z+w*x),1-2*(x*x+y*y)]]
    expected = [f32(u+sum(a*b for a,b in zip(row,cmd['com_local']))) for u,row in zip(cmd['p'],matrix)]
    require(cmd['world']==expected,'Wrong force location')
    speed = cmd['v'][1]
    predicted = (mass*speed + DT*STIFFNESS*(cur['target']+BASE_Y-cmd['p'][1])) / (
                 mass+DT*DAMPING+DT*DT*STIFFNESS)
    free = mass*(predicted-speed)/DT
    require(abs(cmd['free_N']-free)<1e-10 and abs(cmd['force_N'])<=CAP and
            cmd['force_N']==f32(max(-CAP,min(CAP,cmd['free_N']))), 'Incorrect point force')
    if all(.002 < r['p'][1]-BASE_Y < .268 for r in (prev,cur)):
        return abs(mass*(cur['v'][1]-speed)/DT-cmd['force_N'])
    return None


def audit(folder, frames=None):
    """Read continuous force evidence. A prefix never confers final clearance."""
    from sim.materialflow.filling import body_properties
    folder = Path(folder)
    full = frames is None
    if full:
        result = json.loads((folder/'result.json').read_bytes())
        frames = 12*result['samples']
        require(not (folder/'failure.json').exists() and result['component_endpoint'] is True,
                'Unclosed physical acquisition')
    require(type(frames) is int and frames>0 and frames%12==0, 'Use full physical macro intervals')
    positions = records(folder/'collector_frames.jsonl')
    actions = records(folder/LOG)
    routes = records(folder/'collector_routes.jsonl')
    wet = (r for r in records(folder/'wet_transactions.jsonl') if r['request']['operation']=='step')
    prev = next(positions)
    mass = prev['mass_kg']
    require(prev['frame']==prev['steps']==0 and prev['target']==0 and abs(mass-.12)<2e-6,
            'Wrong carriage initial state')
    load,rho,mirror = 0.,1000.,False
    com = body_properties([.092,.112,.05],.002,.12,load,rho)[1]
    counts = [0,0]
    maxima = [0.,0.]
    peak = clipped = updates = 0
    departure = returning = None
    for n in range(1,frames+1):
        cmd,cur = next(actions),next(positions)
        require(cur['frame']==cur['steps']==n and abs(cur['time_s']-n/120)<1e-6 and
                cur['pre']==cur['post']==[f32(DT)], 'Physical clock mismatch')
        error = check_request(cmd,prev,cur,mass,com,mirror)
        peak = max(peak,abs(cmd['force_N']))
        clipped += int(abs(cmd['free_N'])>CAP)
        if error is not None:
            leg = int(returning is not None)
            counts[leg] += 1
            maxima[leg] = max(maxima[leg],error)
        mirror = False
        if n%12==0:
            route,reply = next(routes),next(wet)
            require(route['frame']==reply['request']['payload']['frame']==n and
                    route['tick']==29317+n//12 and reply['response']['ok'] is True,
                    'Missing mass boundary')
            command = route['command']
            if command['move']==1 and departure is None:
                departure = n
            if command['move']==2 and returning is None:
                returning = n
            mirror = command['destination']==1 or bool(command['drain'])
            if command['destination']==1:
                rho = reply['response']['snapshot']['B']['nozzleDensity']
            new_load = route['cup'][0]
            require(0<=new_load<=.35 and (mirror or load==new_load) and
                    abs(route['mass_kg']-.12-new_load)<2e-6 and rho>=990, 'Cup mirror mismatch')
            if mirror:
                updates += 1
                com = body_properties([.092,.112,.05],.002,.12,new_load,rho)[1]
            load,mass = new_load,route['mass_kg']
        prev = cur
    if full:
        require(all(next(stream,None) is None for stream in (positions,actions,routes,wet)),
                'Unexpected extra frames')
        require(all(counts) and departure is not None and returning is not None,'Missing physical travel')
    return dict(frames=frames,peak_force_N=peak,clipped=clipped,mirrors=updates,
                interior_steps=counts,max_residual_N=maxima,departure=departure,returning=returning,
                impulse_passed=bool(all(counts) and max(maxima)<=.001),complete=full,
                whole_testbed_qualified=False)
