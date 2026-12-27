"""Rebuild the fixed 580 s rail quantization diagnostic from native records.

Standard library only. No solver, controller, detector, recorded script or
acquisition code is loaded. A candidate number of binary32 additions is a
description of the logged values, never an observed internal solver setting.
"""
from __future__ import annotations

import argparse
import hashlib
from itertools import islice
import json
import math
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]
POOL = ROOT/'outputs/plantarena_plc_20261221'
ARM = 'short/run01/attempt_1'
JOINT = POOL/'plant01'/ARM
POINT = POOL/'plant02'/ARM
ISOLATED = POOL/'rail01/point'
FOLDER = ROOT/'outputs/plantarena_bridge_20261222/forecast'
REFERENCE = FOLDER/'held_pose_bounds.json'
HISTORY = FOLDER.parent/'stop/cut_5800.json'
CUT = 69600
CLEAR = 3552
SHORT = 3720
HZ = 120
DT = 1./HZ
TOL = .002
SUBSTEPS = (1,2,4,8,16,24,31,32,33,40,64)
WINDOWS = ((12,252),(2052,2412))
ISOLATED_WINDOWS = ((0,240),(2400,2760))
PINS = {
    REFERENCE:'886643f44091b48c90b4e2949803a66ae9490e45f1407bbcdb78b66fdef66634',
    HISTORY:'66981aa2c2864ceec32640db644053cd77ecf9cf076876b18d9536cf9fe426cc',
    POINT/'manifest.json':'10823eb5f8a8bc2c5db2234abdd6440f642722cbf782a56d75b633edac1359ef',
    JOINT/'manifest.json':'76fea51b6e27a55b4ef2fa03499a9f8bf33c5498b98fee135747e0a52f2087b6',
    JOINT/'result.json':'3cfa8b27406afa566b712b892f78fbe7dd0de8f8b685133633a7872eb02da2a0',
    ISOLATED/'frames.jsonl':'6100fb774c900dd010c3a247183935048948e9619501efe345f2f5ac1975d376',
    POOL/'dwell01/protocol.json':'e4b97d2f321f4644e4b260bb93a87672a3ce8a89c3f37a0ea7639e3d00aa8dfc',
    POOL/'dwell01/inputs.json':'a0b82e93f0c380114e004f08317818d6ed2354ca12b5ac988c6cbf046e894983',
    ROOT/'setup/run_rail_dwell.py':'7cff3e2d9c5e1a837a21c3718b3b89de7608cd18117d7d59cfec65150e1bd6b7',
    ROOT/'sim/materialflow/collector_force.py':'1aaa28573f925e3200b8cc57ea2858e16db43d1149e40688f76d957ee56074bd',
}
JOINT_PREFIX = 'e8c9986e8df29eea2baba4d9c2181cfb892f9ba3186a3392265214f9b200378e'
POINT_CHAIN = 'c54c601718d690add7c8071925f43ebc3362ebb9a26fc0855863e97c29dbab36'
F32 = struct.Struct('<f')


def check(ok, message):
    if not ok:
        raise ValueError(message)


def f32(x):
    return F32.unpack(F32.pack(x))[0]


ANCHOR = f32(-1.02)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def consume(f, digest):
    raw = f.readline()
    check(raw.endswith(b'\n'), 'Incomplete trajectory')
    digest.update(raw)
    return json.loads(raw)


def check_frame(row,n):
    check(row['frame']==row['steps']==n and abs(row['time_s']-n/HZ)<1e-6
          and row['pre']==row['post']==([f32(DT)] if n else []), 'Clock mismatch')
    check(all(type(v) in (int,float) and math.isfinite(v) for v in (*row['p'],*row['v'],row['mass_kg'])),
          'Non-finite measurement')


def observe():
    """Read no later than frame 69600. Retain all motion samples, compress only identical parked values."""
    digest = hashlib.sha256()
    rows, commands = [],[]
    held = None
    first = None
    previous = None
    right = trap = peak = 0.
    force = None
    with (POINT/'collector_frames.jsonl').open('rb') as frames, (POINT/'collector_forces.jsonl').open('rb') as actions:
        for n in range(CUT+1):
            row = consume(frames,digest)
            check_frame(row,n)
            if n:
                cmd = consume(actions,digest)
                check(cmd['frame']==n and cmd['mass_kg']==row['mass_kg'] and cmd['target']==row['target']
                      and cmd['v']==previous['v'] and math.dist(cmd['p'],previous['p'])<=1e-6,
                      'Force or mass edge changed')
                if n<=SHORT:
                    commands.append(cmd)
            if n<=SHORT:
                rows.append(row)
            if n==CLEAR:
                held = row
            if n>=CLEAR:
                check(row['target']==0. and all(row[k]==held[k] for k in ('p','v','mass_kg','omega')),
                      'Parked evidence no longer constant')
            if n>CLEAR:
                force = cmd['force_N'] if force is None else force
                check(cmd['force_N']==force,'Variable residual force')
                right += row['v'][1]/HZ
                trap += (row['v'][1]+previous['v'][1])/(2*HZ)
                displacement = row['p'][1]-held['p'][1]
                peak = max(peak,abs(right-displacement),abs(trap-displacement))
                if peak>TOL and first is None:
                    first = n
            previous = row
    check(digest.hexdigest()==POINT_CHAIN,'Changed combined 580 s prefix')
    parked = read(HISTORY)['attempts']['plant02']['parked']
    check(parked['first_breach_frame']==first and parked['worst_m']==peak and not parked['passed'],
          'Signed prefix failure changed')
    ulp = 2**(math.frexp(held['p'][1])[1]-24)
    offset = held['p'][1]-ANCHOR
    info = dict(through_s=580,held_steps=CUT-CLEAR,constant_endpoints=CUT-CLEAR+1,
                first_frame=CLEAR,last_frame=CUT,first_exceedance=first,
                pose=held['p'],velocity=held['v'],mass_kg=held['mass_kg'],
                force_N=force,anchor_m=ANCHOR,offset_m=offset,ulp_m=ulp,offset_ulps=offset/ulp,
                signed_right_m=right,signed_trapezoid_m=trap,net_y_m=displacement,
                worst_error_m=peak,passed=first is None,chain=digest.hexdigest(),
                cancellation_speed_m_s=-5000.*offset/(100.+5000.*DT),
                thirty_two_roundings_half_ulp_m_s=ulp*32*HZ/2)
    return rows, commands, info


def additions(y, v, count):
    """Pure numerical prediction. Never update an observation in place."""
    check(type(count) is int and count>0 and math.isfinite(y) and math.isfinite(v),'Bad predictor')
    increment = v/(count*HZ)
    for _ in range(count):
        y = f32(y+increment)
    return y


def compare(rows,count,windows):
    motion = match = moving_match = 0
    gap = 0.
    for n,(start,end) in enumerate(zip(rows,rows[1:]),1):
        observed = end['p'][1]
        predicted = additions(start['p'][1],end['v'][1],count)
        match += int(observed==predicted)
        if any(left<n<=right for left,right in windows):
            motion += 1
            moving_match += int(observed==predicted)
        gap = max(gap,abs(observed-predicted))
    check(motion==600, 'Missing moving windows')
    return dict(matched=match,steps=len(rows)-1,
                matched_travel=moving_match,travel=motion,max_error_m=gap)


def controls():
    with (JOINT/'collector_frames.jsonl').open('rb') as file:
        lines = list(islice(file,SHORT+1))
    check(len(lines)==SHORT+1 and hashlib.sha256(b''.join(lines)).hexdigest()==JOINT_PREFIX,
          'Different joint control')
    joint = [json.loads(line) for line in lines]
    for n,row in enumerate(joint):
        check_frame(row,n)
    isolated = [json.loads(line) for line in (ISOLATED/'frames.jsonl').read_bytes().splitlines()]
    check(len(isolated)==2881 and all(item['frame']==item['steps']==i
          and item['pre_s']==item['post_s']==([f32(DT)] if i else []) for i,item in enumerate(isolated)),
          'Unregistered isolated controls')
    return dict(plant01_joint={n:compare(joint,n,WINDOWS) for n in SUBSTEPS},
                rail01_point={n:compare(isolated,n,ISOLATED_WINDOWS) for n in SUBSTEPS})


def predict(rows, commands, band):
    """Open 1-D recurrence given frame 0 and each measured mass and target.

    Later positions and velocities are only used in comparisons. No simulation
    object receives any computed position, velocity or acceleration.
    """
    y,v = rows[0]['p'][1],rows[0]['v'][1]
    target = rows[0]['target']
    selected = False
    events = []
    first = None
    changed = 0
    peak_v = peak_y = peak_gap = 0.
    samples = {}
    for i,(measurement,cmd) in enumerate(zip(rows[1:],commands,strict=True),1):
        m = cmd['mass_kg']
        prior,target = target,cmd['target']
        error = target-(y-ANCHOR)
        inside = bool(band and target==prior and target in (0.,f32(.27)) and abs(error)<=1e-5)
        if inside!=selected:
            events.append([i,inside])
            selected = inside
        stiffness = 0. if inside else 5000.
        damping = 100.+stiffness*DT
        demand = (stiffness*error-damping*v)/(1.+DT*damping/m)
        force = f32(min(15.,max(-15.,demand)))
        v = f32(v+f32(f32(force*f32(1./m))*f32(DT)))
        prev = y
        y = additions(y,v,32)
        dy = abs(y-measurement['p'][1])
        peak_y = max(peak_y,dy)
        peak_v = max(peak_v,abs(v-measurement['v'][1]))
        peak_gap = max(peak_gap,abs(HZ*(y-prev)-v))
        if dy>0:
            first = first or i
            changed += 1
        if i in (231,232,252,2052,2364,2365,2376,2412,3540,3552,3720):
            samples[str(i)] = dict(v_m_s=v,position_error_m=y-ANCHOR-target,request_N=force)
    return dict(first_different_y_frame=first,count_different_positions=changed,peak_position_delta_m=peak_y,
                peak_velocity_delta_m_s=peak_v,peak_step_gap_m_s=peak_gap,band_transitions=events,samples=samples)


def bounds(mass,speed,horizons):
    alpha = mass/(mass+DT*100.)
    transient = abs(speed)*DT*(.5+alpha/(1-alpha))
    cases = {}
    for name,total in horizons.items():
        seconds = total-CLEAR/HZ
        check(seconds>0 and math.isfinite(seconds),'Invalid post-clearance interval')
        cases[name] = dict(parked_s=seconds,post_clearance_steps=round(seconds*HZ),
                  constant_pose_mean_bias_limit_m_s=TOL/seconds,
                  continued_recorded_bias_absolute_drift_m=abs(speed)*seconds,
                  bound_persistent_external_force_N=(TOL-transient)/seconds*alpha*100,
                  example_40uN_bias_asymptotic_drift_m=seconds*.000040/(alpha*100))
    return dict(alpha=alpha,trapezoid_zero_disturbance_bound_m=transient,
                right_zero_disturbance_bound_m=abs(speed)*DT*alpha/(1-alpha),
                conditional_absolute_external_impulse_budget_N_s=(TOL-transient)*100*alpha,durations=cases)


def audit():
    for path,h in PINS.items():
        check(sha(path)==h,'Changed evidence '+path.name)
    previous=read(REFERENCE)
    manifest=read(POINT/'manifest.json')
    inputs=read(POOL/'dwell01/inputs.json')
    rows, commands, actual = observe()
    check([r['target'] for r in rows]==inputs['targets'][:SHORT+1] and len(inputs['mirrors'])==245,
          'Inputs differ from dwell registration')
    measured={n:compare(rows,n,WINDOWS) for n in SUBSTEPS}
    for n,model in measured.items():
        old = previous['observations']['substeps'][str(n)]
        check((model['matched'],model['matched_travel'],model['max_error_m'])==
              (old['matched_3720'],old['matched_600_in_travel_windows'],old['max_error_m']),
              'Changed direct recurrence')
    predictions = dict(control=predict(rows,commands,False),band=predict(rows,commands,True))
    for key,out in predictions.items():
        check(out==previous['prediction'][key],'Open recurrence mismatch '+key)
    horizons = dict(registered_component=CLEAR/HZ+120.,
                    closed_joint_horizon_reference=read(JOINT/'result.json')['final_sim_s'],
                    two_order_cap=manifest['plan']['maximum_simulation_s'],
                    extended_cap=manifest['s1_campaign']['maximum_simulation_s_cap'])
    theory=bounds(actual['mass_kg'],actual['velocity'][1],horizons)
    for name,values in theory['durations'].items():
        for field,value in values.items():
            check(math.isclose(value,previous['prediction']['durations'][name][field],
                               abs_tol=1e-15,rel_tol=1e-14),'Horizon mismatch')
    transfer=controls()
    return dict(verified=True,reader_sha256=sha(Path(__file__)),evidence={p.relative_to(ROOT).as_posix():v
                for p,v in PINS.items()},joint_prefix=JOINT_PREFIX,measured=actual,
                observed_endpoint_conditioned=measured,controls=transfer,model_only=predictions,
                conditional_limits=theory,scope='Retrospective arithmetic compatibility. No inferred solver settings, '
                'physical assignment, score, acceptance or replacement.',accepted=False,formal_rank=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    path = parser.parse_args().output.resolve()
    check(path.parent==FOLDER.resolve() and path.suffix=='.json','Supply a fresh diagnostic path')
    with path.open('x',encoding='utf8',newline='\n') as f:
        try:
            result=audit()
        except Exception as exc:
            json.dump(dict(verified=False,reason=repr(exc),accepted=False,reader_sha256=sha(Path(__file__))),f)
            raise
        json.dump(result,f,indent=2,allow_nan=False)
        f.write('\n')
    print(sha(path),result['measured']['first_exceedance'],result['model_only']['control']['count_different_positions'])


if __name__=='__main__':
    main()
