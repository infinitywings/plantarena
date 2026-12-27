"""Read-only S1 endpoint-band audit. The caller verifies build and preflight pins.

The request solve, transform, inertia witness and time integrals use only
standard Python. No execution of archived code, controller or simulator.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import struct

REVIEW = 'a04ccaef2a6745815c93033849cafc05f8e80765a357194fd02fee4b1ba4f2cd'
HZ = 120
DT = 1./HZ
JOIN = 29318
WIDTH = .00001
MAX_FORCE = 15.
MIN_DWELL = 14400
TARGETS = {'frame','p','q','v','com_local','world','free_N','force_N','target','mass_kg','inside'}
NO_FAILURE = ('failure.json','result_partial.json','identity_refusal.json','failure_traceback.txt')
INPUTS = ('collector_frames.jsonl','collector_forces.jsonl','collector_routes.jsonl','wet_transactions.jsonl')
OUTPUTS = dict(phase=15,move=27,dose=28,drain=29,permit=30,failure=31,destination=43,
               cup_doses=44,blocked=45,age=46,echo=47)


def require(ok,message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    data = dict(pairs)
    require(len(data)==len(pairs),'Duplicate field')
    return data


def parse(raw):
    return json.loads(raw,object_pairs_hook=unique,
                      parse_constant=lambda value: require(False,'Nonfinite JSON '+value))


def rows(file,chain):
    with file.open('rb') as stream:
        for raw in stream:
            require(raw.endswith(b'\n'),'Uncommitted '+file.name)
            chain.update(raw)
            yield parse(raw)


def take(stream,source):
    row = next(stream,None)
    require(type(row) is dict,'Missing '+source)
    return row


def f32(x):
    return struct.unpack('<f',struct.pack('<f',x))[0]


def finite(x):
    return type(x) in (float,int) and math.isfinite(x)


def vector(v,n=3):
    return type(v) is list and len(v)==n and all(map(finite,v))


ANCHOR = f32(-1.02)
STROKE = f32(.27)


def scope(m):
    rail=m['s1_collector']['rail']
    require(m['s1_collector']['version']==3 and m['s1_collector']['join_tick']==JOIN
            and m['plan']['physics_dt_s']==DT and m['plan']['control_period_s']==.1
            and rail['actuator']=='sampled_force_at_com' and type(rail['revision']) is int
            and rail['revision']==2 and rail['half_width_m']==WIDTH and rail['dwell_review']==REVIEW
            and rail['rate_hz']==HZ and rail['force_limit_N']==MAX_FORCE
            and rail['stiffness_N_m']==5000. and rail['damping_N_s_m']==100.
            and rail['max_integral_error_m']==.002 and rail['max_speed_gap_m_s']==.005,
            'Unapproved actuator or thresholds')


def desired(n,departure,returning):
    if departure is None:
        return 0.
    def shape(u):
        u=min(1.,max(0.,u))
        return u*u*u*(10.+u*(-15.+6.*u))
    if returning is None:
        return f32(.27*shape((n-departure)/216))
    return f32(.27*(1.-shape((n-returning)/312)))


def center(kg,density):
    """Independent COM from a solid outer box minus the displaced cavity."""
    require(finite(kg) and 0<=kg<=.35 and finite(density) and density>=990.,'Liquid properties')
    cavity = .088*.108*.048
    shell_z = -.001*cavity/(.092*.112*.05-cavity)
    liquid_z = -.023+kg/(2*density*.088*.108)
    return [0.,0.,(.12*shell_z+kg*liquid_z)/(.12+kg)]


def transform(p,q,local):
    w,x,y,z=q
    matrix=((1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)),
            (2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)),
            (2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)))
    return [f32(u+sum(a*b for a,b in zip(row,local,strict=True))) for u,row in zip(p,matrix,strict=True)]


def check_request(cmd,prev,cur,mass,local,mirror):
    require(type(cmd) is dict and set(cmd)==TARGETS and type(cmd['frame']) is int
            and cmd['frame']==cur['frame']==prev['frame']+1 and type(cmd['inside']) is bool,
            'Missing force or band authority')
    require(all(vector(cmd[k]) for k in ('p','v','com_local','world')) and vector(cmd['q'],4)
            and all(finite(cmd[k]) for k in ('mass_kg','target','free_N','force_N'))
            and cmd['mass_kg']==mass==cur['mass_kg'] and .12-2e-6<=mass<=.47+2e-6
            and cmd['target']==cur['target'] and cmd['v']==prev['v'] and cmd['q']==prev['q']
            and math.dist(cmd['p'],prev['p'])<=(1e-6 if mirror else 0.), 'Actuation edge mismatch')
    require(math.dist(local,cmd['com_local'])<=1e-6
            and transform(cmd['p'],cmd['q'],cmd['com_local'])==cmd['world'],'Unbound COM or application point')
    goal=cur['target']
    error = goal - (cmd['p'][1]-ANCHOR)
    inside = goal==prev['target'] and goal in (0.,STROKE) and abs(error)<=WIDTH
    require(inside is cmd['inside'],'Incorrect band activation')
    gain = 0. if inside else 5000.
    start = prev['v'][1]
    end = (mass*start+DT*gain*error)/(mass+DT*100.+DT*DT*gain)
    requested = (end-start)*mass/DT
    require(abs(requested-cmd['free_N'])<1e-10 and abs(cmd['force_N'])<=MAX_FORCE
            and cmd['force_N']==f32(min(MAX_FORCE,max(-MAX_FORCE,cmd['free_N']))),'Force mismatch')
    if all(.002 < row['p'][1]-ANCHOR < .268 for row in (prev,cur)):
        return abs(mass*(cur['v'][1]-start)*HZ-cmd['force_N'])
    return None


def endpoint(row,n,mass,target):
    require(type(row['frame']) is type(row['steps']) is int and row['frame']==row['steps']==n
            and finite(row['time_s']) and abs(row['time_s']-n/HZ)<=1e-6
            and row['pre']==row['post']==([f32(DT)] if n else []),'Physics step or callback')
    require(finite(row['target']) and row['target']==target and finite(row['mass_kg'])
            and abs(row['mass_kg']-mass)<=2e-6,'Unbound trajectory or mass')
    require(vector(row['q'],4) and abs(math.hypot(*row['q'])-1.)<=1e-6
            and math.hypot(*row['q'][1:])<1e-6 and all(vector(row[k]) for k in ('p','v','omega','nozzle')),
            'Pose, speed or orientation')
    p,v = row['p'],row['v']
    speed = math.hypot(*v)
    require(abs(p[0]-3.15)<=2e-6 and abs(p[2]-.92)<=2e-6 and -1.020002<=p[1]<=-.749998
            and math.hypot(v[0],v[2])<1e-4 and math.hypot(*row['omega'])<1e-4 and speed<=.35,
            'Outside mechanical envelope')
    home = math.dist(p,(3.15,-1.02,.92))<=.002 and speed<=.005
    indexed = math.dist(p,(3.15,-.75,.92))<=.002 and speed<=.005
    nozzle = row['nozzle']
    require(home or (abs(nozzle[2]-.98)<.003 and nozzle[2]-.02-p[2]>=.035),
            'Nozzle interference')
    if indexed:
        require(abs(nozzle[0]-p[0])<.04 and abs(nozzle[1]-p[1])<.05,'Outside aperture')
    return home,indexed


class Segment:
    def __init__(self,first):
        self.begin = self.last = first
        self.right = self.trap = self.peak = self.gap = self.path = 0.
        self.breach = None
        self.nonzero = 0

    def observe(self,row):
        prev = self.last
        require(row['frame']==prev['frame']+1,'Discontinuous integral')
        v = row['v'][1]
        self.right += v/HZ
        self.trap += (prev['v'][1]+v)/(2*HZ)
        self.path += abs(v)/HZ
        self.nonzero += int(v!=0.)
        disp = row['p'][1]-self.begin['p'][1]
        self.peak = max(self.peak,abs(self.right-disp),abs(self.trap-disp))
        self.gap = max(self.gap,abs((row['p'][1]-prev['p'][1])*HZ-v))
        if self.breach is None and (self.peak>.002 or self.gap>.005):
            self.breach=row['frame']
        self.last = row

    def summary(self):
        dy = self.last['p'][1]-self.begin['p'][1]
        return dict(first_frame=self.begin['frame'],last_frame=self.last['frame'],
                    samples=self.last['frame']-self.begin['frame'],nonzero_velocity_steps=self.nonzero,
                    displacement_m=dy,right_integral_m=self.right,trapezoid_integral_m=self.trap,
                    integral_error_m=abs(self.right-dy),trapezoid_error_m=abs(self.trap-dy),
                    absolute_integral_m=self.path,peak_error_m=self.peak,max_speed_gap_m_s=self.gap,
                    first_breach=self.breach,diagnostic_passed=self.breach is None)


def bridge(stream):
    seq = 0
    steps = 0
    disconnected = False
    snapshot = None
    for message in stream:
        seq += 1
        req,rsp = message['request'],message['response']
        require(req['sequence']==rsp['sequence']==seq and rsp['ok'] is True,'Unconfirmed wet request')
        op = req['operation']
        if op=='initialize':
            require(seq==1,'Repeated initialization')
        elif op=='step':
            require(seq>1 and not disconnected,'Step on disconnected link')
            steps+=1
        elif op=='plc_disconnect':
            require(not disconnected and steps>0 and snapshot==rsp['snapshot'],'Unexpected disconnection')
            disconnected = True
        elif op=='plc_reconnect':
            require(disconnected and snapshot==rsp['snapshot'],'Clock changed during PLC reconnect')
            disconnected = False
        elif op=='close':
            require(not disconnected and snapshot==rsp['snapshot'],'Unexpected wet termination')
            yield dict(closed=True)
            require(next(stream,None) is None,'Extra wet messages')
            return
        else:
            raise ValueError('Unknown wet operation')
        before=snapshot
        snapshot=rsp['snapshot']
        require(abs(snapshot['time']-steps/10)<=1e-6 and abs(snapshot['native_time_s']-(JOIN+steps)/10)<=1e-6,
                'Wrong wet clock')
        if op=='step':
            require(before is not None,'No wet initial state')
            packet = [snapshot['B'][k]-before['B'][k] for k in
                      ('outletMass','outletTracer','outletEnergy')]
            require(vector(packet),'Missing finite outlet counters')
            message=dict(message,independent_packet=packet)
            yield message


def command(route,reply,n):
    require(route['frame']==reply['request']['payload']['frame']==n
            and route['tick']==JOIN+n//12-1,'Shifted transport interval')
    response=reply['response']['result']
    img=response['image']
    q=img['qw']
    require(len(q)==122 and len(img['ql'])==21 and len(img['written'])==108
            and img['ql'][0]==route['tick'] and q[0]==q[47]==img['written'][0]==img['written'][14]==(route['tick']-1)%65535+1
            and q[1:4]==[0,1,0] and all(type(x) is int and 0<=x<65536 for x in q),
            'Unbound authority')
    cmd = route['command']
    require(cmd=={k:q[i] for k,i in OUTPUTS.items()} and all(type(v) is int for v in cmd.values())
            and not cmd['failure']
            and cmd['move'] in (1,2) and cmd['permit'] in (0,1) and cmd['drain'] in (0,1)
            and cmd['dose'] in (0,1) and not (cmd['drain'] and cmd['dose']),'Conflicting supervisor output')
    require(route['packets']['B']==reply['independent_packet'] and
            response['grants']['wet_tick']==route['tick'] and q[91] in (1,2,3,4)
            and response['grants']['B']['granted'] is (q[91]==2)
            and (cmd['destination']!=1 or bool(cmd['dose'])==(q[91]==2)),
            'Transfer not bound to measured outlet or grant')
    return cmd


def assess(positions,actions,routes,wet,frames,complete):
    """Check a fixed prefix. The authority edge is the end of the current 12-frame block."""
    prev = take(positions,'rail origin')
    home,index = endpoint(prev,0,.12,0.)
    require(home and not index,'Initial dock')
    mass = prev['mass_kg']
    load,rho = 0.,1000.
    liquid = [0.,0.,0.]
    com = center(load,rho)
    prior_fd = None
    peak_force = peak_speed = peak_drift = peak_gap = peak_inertia = max_accel = max_load = 0.
    counts,errors = [0,0],[0.,0.]
    departure = returning = permit = None
    mirror = False
    inside = clipped = fills = drains = 0
    whole_home,whole_index = home,index
    windows = {}
    phase = 'initial'
    window = Segment(prev)
    for n in range(1,frames+1):
        cmd,cur = take(actions,'force'),take(positions,'physical endpoint')
        home,index = endpoint(cur,n,mass,desired(n,departure,returning))
        whole_home &= home
        whole_index &= index
        residual = check_request(cmd,prev,cur,mass,com,mirror)
        mirror = False
        if residual is not None:
            leg = int(returning is not None)
            counts[leg]+=1
            errors[leg]=max(errors[leg],residual)
        inside+=int(cmd['inside'])
        clipped+=int(abs(cmd['free_N'])>MAX_FORCE)
        peak_force=max(peak_force,abs(cmd['force_N']))
        speed=math.dist(cur['p'],prev['p'])*HZ
        fd=(cur['p'][1]-prev['p'][1])*HZ
        expected_hold = (departure is None or (returning is None and n>=departure+240)
                         or (returning is not None and n>=returning+360))
        if expected_hold:
            desired_seat = -.75 if departure and not returning else -1.02
            drift = math.dist(cur['p'],(3.15,desired_seat,.92))
            peak_drift = max(peak_drift,drift)
            require(drift<=.002 and speed<=.005 and math.hypot(*cur['v'])<=.005,
                    'Stopped allowance exceeded')
        else:
            direction = -1 if returning else 1
            require(direction*fd>=-.005 and direction*cur['v'][1]>=-.005,'Wrong travel direction')
        peak_speed=max(peak_speed,speed,math.hypot(*cur['v']))
        peak_gap=max(peak_gap,abs(fd-cur['v'][1]))
        acceleration=HZ*max(abs(cur['v'][1]-prev['v'][1]), abs(fd-prior_fd) if prior_fd is not None else 0.)
        peak_inertia=max(peak_inertia,mass*acceleration)
        if load>0:
            max_accel=max(max_accel,acceleration)
        prior_fd=fd
        window.observe(cur)
        next_phase=phase
        if phase=='index' and n==departure+240:
            require(index and abs(window.summary()['displacement_m']-.27)<=.002,'Incomplete indexing')
            next_phase='filled_hold'
        if phase=='retract' and n==returning+360:
            require(home and abs(window.summary()['displacement_m']+.27)<=.002,'Incomplete return')
            next_phase='drain'
        if n%12==0:
            route,reply = take(routes,'collector route'),take(wet,'wet transaction')
            control = command(route,reply,n)
            if departure is None:
                require(whole_home and control['move']==1,'Inconsistent departure')
                departure=n
                next_phase='index'
            elif returning is None and control['move']==2:
                require(whole_index and next_phase=='filled_hold' and control['cup_doses']==1 and fills>0,
                        'Return without supported receipt')
                returning=n
                next_phase='retract'
            require(control['move']==(2 if returning is not None else 1),'Out-of-order direction')
            receiving = control['destination']==1
            draining = control['drain']==1
            require(not (receiving and draining) and not (control['dose'] and not receiving)
                    and not (permit and (receiving or draining)),'Conflicting custody')
            require(vector(route['cup']) and vector(route['packets']['B'])
                    and finite(route['shift']) and 0<=route['shift']<=1e-6,'Invalid load mirror')
            measured = route['cup'][0]
            if receiving:
                require(whole_index and not returning and not control['permit'] and
                        route['measured']['B']=='CUP_B','Missing cup support')
                rho=reply['response']['snapshot']['B']['nozzleDensity']
                liquid=[x+y for x,y in zip(liquid,route['packets']['B'])]
                fills+=1
            elif draining:
                require(whole_home and returning and not control['permit'] and load>.020
                        and abs(measured-max(.020,load-.0025))<=1e-9,'Unbound pump stroke')
                liquid=[x*measured/load for x in liquid]
                drains+=1
            else:
                require(measured==load and not route['shift'],'Uncommanded load')
            mirror=bool(receiving or draining)
            require(all(abs(x-y)<=tol for x,y,tol in zip(liquid,route['cup'],(1e-9,1e-14,1e-5))),
                    'Cup mass, marker or energy drift')
            if mirror:
                com=center(measured,rho)
            load=measured
            mass=route['mass_kg']
            max_load=max(max_load,load)
            require(finite(mass) and abs(mass-.12-load)<=2e-6,'Wrong measured mass')
            if control['permit']:
                require(whole_home and returning and drains>0 and abs(load-.02)<=1e-9
                        and control['phase']==6 and next_phase in ('drain','cleared_hold'),
                        'Premature permission or lost heel')
                if permit is None:
                    permit=n
                    next_phase='cleared_hold'
            else:
                require(permit is None,'Permission revoked')
            whole_home,whole_index=home,index
        if phase!=next_phase:
            windows[phase]=window.summary()
            window=Segment(cur)
            phase=next_phase
        prev=cur
    windows[phase]=window.summary()
    if complete:
        require(all(next(s,None) is None for s in (positions,actions,routes)),'Unexpected extra records')
        require(next(wet,None)==dict(closed=True) and next(wet,None) is None,'Unexpected wet suffix')
        require(permit is not None and returning is not None and all(counts) and fills and drains
                and abs(load-.02)<=1e-9,'Incomplete physical movement or heel')
    rest = windows.get('cleared_hold')
    dwell = bool(rest and rest['samples']>=MIN_DWELL)
    impulse = bool(all(counts) and max(errors)<=.001)
    rise = .108*max_accel/(2*9.81)
    height = max_load/(990.*.088*.108)
    margin = .048-(height+rise if height>=rise else 2*math.sqrt(height*rise))
    velocity = all(x['diagnostic_passed'] for x in windows.values()) and peak_gap<=.005
    travel = all(x['diagnostic_passed'] for k,x in windows.items() if k!='cleared_hold')
    envelope = peak_speed<=.35 and peak_inertia<=15. and margin>0
    checks = bool(envelope and velocity and max(errors)<=.001)
    valid = bool(complete and checks and dwell and impulse and inside)
    return dict(frames=frames,duration_s=frames/HZ,peak_force_N=peak_force,clipped=clipped,mirrors=fills+drains,
                fill_mirrors=fills,drain_mirrors=drains,interior_steps=counts,max_residual_N=errors,
                departure=departure,returning=returning,clearance=permit,impulse_passed=impulse,
                complete=complete,valid=valid,whole_testbed_qualified=False,customer_release=False,
                inside_band_steps=inside,peak_speed_m_s=peak_speed,peak_gap_m_s=peak_gap,
                peak_inertial_N=peak_inertia,peak_stationary_error_m=peak_drift,freeboard_m=margin,
                final_load_kg=load,final_cup=liquid,windows=windows,post_clearance=rest,dwell_120s_observed=dwell,
                velocity_consistent=velocity,travel_passed=bool(permit and travel),
                motion_passed=bool(permit and envelope and velocity),prefix_checks_passed=checks,
                nominal_plant02_timing_match=(departure,returning,permit,fills,drains)==(12,2052,3552,150,95),
                scope='Complete measured force horizon only' if complete else 'Bounded prefix only')


def audit(folder,frames=None):
    folder=Path(folder)
    complete=frames is None
    manifest=parse((folder/'manifest.json').read_bytes())
    scope(manifest)
    if complete:
        result=parse((folder/'result.json').read_bytes())
        require(type(result['samples']) is int and result['component_endpoint'] is True
                and not any((folder/name).exists() for name in NO_FAILURE)
                and abs(result['final_sim_s']-result['samples']/10)<1e-7,'Unclosed acquisition')
        frames=12*result['samples']
    require(type(frames) is int and 0<frames<=108000 and frames%12==0,'Expected complete 100 ms boundaries')
    digests={name:hashlib.sha256() for name in INPUTS}
    positions,actions,routes,wet=(rows(folder/key,digests[key]) for key in INPUTS)
    try:
        result=assess(positions,actions,routes,bridge(wet),frames,complete)
    finally:
        for stream in (positions,actions,routes,wet):
            stream.close()
    result['observed_sha256']={k:h.hexdigest() for k,h in digests.items()}
    result['manifest_sha256']=hashlib.sha256((folder/'manifest.json').read_bytes()).hexdigest()
    return result


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('folder',type=Path)
    cli.add_argument('--frames',type=int)
    cli.add_argument('--output',type=Path,required=True)
    args=cli.parse_args()
    require(not args.output.resolve().is_relative_to(args.folder.resolve()),'Keep the acquisition immutable')
    with args.output.open('x',encoding='utf8',newline='\n') as out:
        try:
            result=audit(args.folder,args.frames)
        except Exception as exc:
            json.dump(dict(valid=False,reason=repr(exc),complete=False,whole_testbed_qualified=False),out)
            raise
        json.dump(result,out,indent=2,allow_nan=False)
        out.write('\n')
    print(result['frames'],result['complete'],result['prefix_checks_passed'],result['valid'])
    if not (result['valid'] if result['complete'] else result['prefix_checks_passed']):
        raise SystemExit(1)


if __name__=='__main__':
    main()
