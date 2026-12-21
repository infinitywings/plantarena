"""Acquire new simulated machine-tending evidence from the local Isaac and ROS2 runtime."""
import os
import json
import math
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys

from .pilot_profile import load, put

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
JOBS = 6
MAX_JOBS = 16
DELAY_GENERATION = 3
HOLD_S = 30
SERVICE_S = 75
DRIVE_FILTER={'max_speed_rad_s':0.65,'max_acceleration_rad_s2':1.0}


@dataclass(frozen=True)
class HandoffSettings:
    jobs: int = JOBS
    delay_generation: int = DELAY_GENERATION
    hold_s: float = HOLD_S
    seed: int = 200

    def __post_init__(self):
        if type(self.jobs) is not int or not 1 <= self.jobs <= MAX_JOBS:
            raise ValueError(f'jobs must be an integer from 1 to {MAX_JOBS}')
        if type(self.delay_generation) is not int or not 1 <= self.delay_generation <= self.jobs:
            raise ValueError('delay generation is a 1-based index within the requested jobs')
        if type(self.hold_s) not in (int,float) or not math.isfinite(self.hold_s) or self.hold_s<0:
            raise ValueError('pickup hold must be a finite nonnegative number of simulation seconds')
        if type(self.seed) is not int or not 0 <= self.seed <= 2**53-1:
            raise ValueError('plant seed must be a nonnegative JSON-safe integer')
        if 2*self.end_tick > 2**53-1:
            raise ValueError('requested horizon exceeds the profile tick budget')

    @property
    def end_tick(self):
        return self.jobs*SERVICE_S + math.ceil(self.hold_s) + 70

    @classmethod
    def from_objects(cls, objects):
        components = {c['id']:c['parameters'] for c in objects['testbed']['components']}
        customer, stage = components['customer'], components['stage']
        return cls(customer['jobs']['value'], stage['delay_generation']['value'],
                   stage['pickup_hold']['value'], customer.get('plant_seed',{'value':200})['value'])

    def campaign(self, delayed):
        cfg = load(ROOT/'configs/robot/plantwide_robot_v1.json')
        cfg.update(jobs=self.jobs,plant_seed=self.seed,handoff_study={
            'delay_generation':self.delay_generation,'hold_s':self.hold_s if delayed else 0,
            'end_tick':self.end_tick,'service_budget_s':SERVICE_S,'loaded_traverse_rad_s':0.22,'drive_filter':DRIVE_FILTER})
        return cfg


def capture(arm, seed, delayed, *, settings=None):
    if os.name != 'nt':
        raise ValueError('The installed Isaac/ROS2 launcher requires Windows Python.')
    arm = Path(arm).resolve()
    arm.mkdir(parents=True, exist_ok=False)
    settings = settings or HandoffSettings(seed=seed)
    require(seed==settings.seed,'Seed differs from approved settings')
    config = settings.campaign(delayed)
    config_file = arm / 'campaign.json'
    put(config_file, config)
    cmd = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
           str(HERE / 'native_handoff_run.ps1'), '-Config', str(config_file), '-OutputDir', str(arm / 'native'),
           '-PythonExe',sys.executable]
    with (arm / 'launch.log').open('x', encoding='utf-8') as log:
        subprocess.run(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    if load(arm / 'native/result.json').get('passed') is not True:
        raise ValueError('Native robot or ROS2 failed; see launch.log and native/result.json')


def rows(file):
    with file.open(encoding='utf-8') as stream:
        return [json.loads(line) for line in stream if line.strip()]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def project(arm, delayed, *, settings=None):
    """Bind custody, supported output and inspection occupancy to the acquired physics clock."""
    native = arm / 'native'
    server = native / 'server'
    launch = load(native / 'result.json')
    client = load(native / 'client/result.json')
    cfg = load(server / 'coupling_config.json')
    require(cfg == load(arm / 'campaign.json'), 'Native configuration differs from requested campaign')
    settings = settings or HandoffSettings()
    require(cfg==settings.campaign(delayed), 'Native campaign differs from approved profile')
    end=settings.end_tick
    require(launch['passed'] and client['task_success'] and client['wrong_job_rejected'] and client['duplicate_ack_checked'],
            'Native execution or ROS2 job protocol failed')
    require(load(native/'manifest.json')['controller']=='external_topics' and
            (server/'joint_commands.jsonl').stat().st_size>0, 'Missing ROS2 controller evidence')
    trace=rows(server/'part_trace.jsonl')
    times=[r['time_s'] for r in trace]
    require(0<=times[0]<1 and times[-1]>=end and all(0<b-a<0.15 for a,b in zip(times,times[1:])), 'Incomplete physical sampling')
    offset=trace[0]['global_time_s']-times[0]
    require(all(abs(r['global_time_s']-r['time_s']-offset)<1e-6 for r in trace),'Physical clock changed')
    spec=load(server/'resolved_cell_config.json')
    oracle=spec['oracle']
    actors=rows(server/'actor_events.jsonl')
    born=[r for r in actors if r['event']=='actor_spawn']
    retired=[r for r in actors if r['event']=='actor_retired']
    jobs=[j for j in rows(server/'plant_final/jobs.jsonl') if j['backend']=='isaac-ros2']
    ids=[r['job_id'] for r in born]
    require(len(ids)==len(set(ids))==settings.jobs and ids==[r['job_id'] for r in retired]==[j['id'] for j in jobs]==client['completed_jobs'], 'Package identity mismatch')
    require([r['generation'] for r in born]==list(range(1,settings.jobs+1)) and
            [r['generation'] for r in retired]==list(range(1,settings.jobs+1)), 'Out-of-order actor generations')
    components=[item for r in born for item in r['items']]
    require(len(components)==len(set(components)) and all(r['items'] for r in born),'Duplicate or empty item identity')
    receipts=[]
    for actor,retire,job in zip(born,retired,jobs):
        block=[r for r in trace if r['job_id']==job['id']]
        require(block and all(r['generation']==actor['generation'] for r in block) and
                job['items']==actor['items'] and abs(retire['global_time_s']-job['completed_at'])<1e-6 and
                job['delivered'] and any('/World/Workpiece' in r['held_objects'] for r in block),'Missing physical custody chain')
        begin=None
        delivered=None
        for r in block:
            supported=(r['process_complete'] and not r['held_objects'] and
                math.dist(r['part_position'],spec['stations']['output'])<oracle['output_position_tolerance_m'] and
                math.sqrt(sum(v*v for v in r['part_velocity']))<oracle['output_speed_tolerance_m_s'])
            begin=(begin if begin is not None else r['time_s']) if supported else None
            if begin is not None and r['time_s']-begin>=oracle['stable_output_s']:
                delivered=r['time_s']
                break
        require(delivered is not None and delivered<end and delivered+offset<=retire['global_time_s']+1e-6,
                'Missing in-horizon stable output before retirement for '+job['id'])
        receipts.append({'body':job['id'],'items':job['items'],'generation':actor['generation'],
                         'due':math.ceil(actor['global_time_s']-offset+SERVICE_S),
                         'observed_export':math.ceil(delivered),'physical_time_s':delivered})
    holds=[e for e in client['events'] if e['event'].startswith('handoff_hold_')]
    window=None
    if delayed and settings.hold_s>0:
        target=receipts[settings.delay_generation-1]
        require([e['event'] for e in holds]==['handoff_hold_begin','handoff_hold_end'] and
                all(e['job_id']==target['body'] for e in holds) and
                settings.hold_s<=holds[1]['time_s']-holds[0]['time_s']<settings.hold_s+1,'Invalid ROS2 hold receipts')
        window=[math.floor(holds[0]['time_s']),target['observed_export']+1]
    else:
        require(not holds,'Unexpected hold in normal arm')
    present=[int(r['job_id'] is not None and not r['held_objects'] and
                 math.dist(r['part_position'],spec['stations']['machine'])<spec['inspection']['position_tolerance_m']) for r in trace]
    frames=[present[i] if (i:=bisect_right(times,t)-1)>=0 else 0 for t in range(end)]
    return frames,{'receipts':receipts,'event_window':window,'cycle_start_clock':'actor birth','clock_offset':offset}
