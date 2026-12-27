"""Optional simulation-clock rendezvous for a local Isaac/ROS2 handoff study.

Only the first home dispatch waits. Do not reset the robot, shift any
timestamp, suppress a physics sample, or retime subsequent service.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import time

VERSION = 'plantarena.home_barrier.v1'
HZ = 60
TICK = 721
TIMEOUT = 120.
OPTION = dict(version=VERSION,tick=TICK)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def tick(stamp):
    require(type(stamp) in (float,int) and math.isfinite(stamp) and stamp>=0,'Invalid simulation clock')
    raw=stamp*HZ
    require(abs(raw-round(raw))<=1e-6,'Clock is not on the 60 Hz lattice')
    return round(raw)


def enabled(campaign):
    if 'handoff_start' not in campaign:
        return False
    spec=campaign['handoff_start']
    require(spec==OPTION and type(spec['tick']) is int and
            campaign.get('version')=='plantwide-robot-coupling-v1' and
            campaign.get('process_backend')!='openmodelica' and
            campaign.get('handoff_study',{}).get('end_tick',0)>TICK/HZ and
            bool(campaign['handoff_study'].get('drive_filter')), 'Invalid handoff rendezvous')
    return True


def publish(path, data):
    """Expose the complete local receipt in one operation, preserving failures."""
    path=Path(path)
    staging=path.with_suffix('.partial')
    require(not path.exists() and not path.is_symlink(),'Refusing to replace a startup receipt')
    with staging.open('x',encoding='utf8',newline='\n') as stream:
        json.dump(data,stream,allow_nan=False)
        stream.write('\n')
    staging.rename(path)


def first_job(state):
    job=state.get('job')
    require(type(job) is dict and type(job.get('id')) is str and job['id'] and
            type(state.get('job_generation')) is int and state['job_generation']==1 and state['input_ready'] is True and
            state['holding'] is False and state['process_complete'] is False and
            tick(state['time_s'])==TICK,'Initial workpiece is not ready at the delivery clock boundary')
    return job['id']


def dispatch(path, state):
    """The client calls this immediately after issuing the action, before awaiting acceptance."""
    publish(path,dict(OPTION,job_id=first_job(state),sent=True))


def gate(output, state, now, spin, resend, controllers, commands, *, monotonic=time.monotonic):
    """Spin existing callbacks until home has been sent on this exact physical step.

    Acknowledgement here accepts the timing rendezvous, not the trajectory.
    The ROS2 action server independently validates and executes the goal.
    """
    folder=Path(output)
    before=now()
    require(tick(before)==TICK,'Skipped gate or changed time base')
    job_id=first_job(state)
    ready=folder.parent/'control'/'ready.json'
    reply=folder.parent/'client'/'start_sync.json'
    start=monotonic()
    last=start
    while True:
        wall=monotonic()
        if wall-start>=TIMEOUT:
            raise TimeoutError('Home dispatch not acquired within the startup wall budget')
        require(tick(now())==TICK,'Physics clock advanced during startup synchronization')
        if ready.is_file() and reply.is_file() and controllers and commands:
            message=json.loads(reply.read_bytes())
            require(message==dict(OPTION,job_id=job_id,sent=True) and message['sent'] is True
                    and type(message['tick']) is int, 'Different or stale home dispatch')
            command_tick=tick(commands[-1]['received_sim_s'])
            stamp=tick(controllers[-1]['stamp_s'])
            received=tick(controllers[-1]['received_sim_s'])
            require(stamp<=received and max(command_tick,received)<=TICK,'Future input at startup')
            if min(command_tick,stamp,received)>=TICK-3:
                break
        if wall-last>=.10:
            resend()
            last=wall
        spin()
    after=now()
    require(before==after,'Simulation time changed during fixed dispatch')
    result=dict(OPTION,job_id=job_id,accepted=True,before_s=before,after_s=after,
                controller_tick=stamp,command_tick=command_tick,controller_count=len(controllers),
                command_count=len(commands),wall_wait_s=wall-start)
    publish(folder/'start_sync.json',result)
    return result
