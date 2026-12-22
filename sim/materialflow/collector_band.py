"""Opt-in S1 sampled carriage with a passive endpoint band.

The station still owns the pose, load, goals and clock. Issue one bounded
center-of-mass force. Record the unsmoothed input velocity on every call.
"""
import json
from . import collector_force as point

HALF_WIDTH = .00001
DWELL = 'a04ccaef2a6745815c93033849cafc05f8e80765a357194fd02fee4b1ba4f2cd'
PROTOCOL = 'e4b97d2f321f4644e4b260bb93a87672a3ce8a89c3f37a0ea7639e3d00aa8dfc'


def bounded_request(y, speed, mass, target, previous):
    point.require(all(map(point.finite, (y, speed, mass, target, previous))) and
                  .12-2e-6 <= mass <= .47+2e-6 and 0 <= target <= point.f32(.27)
                  and 0 <= previous <= point.f32(.27), 'Invalid band inputs')
    seated = (target == previous and target in (0., point.f32(.27)) and
              abs(target-(y-point.BASE_Y)) <= HALF_WIDTH)
    if not seated:
        return (*point.spring(y, speed, mass, target), False)
    demand = -point.DAMPING*speed/(1.+point.DT*point.DAMPING/mass)
    return demand, point.f32(max(-point.CAP, min(point.CAP, demand))), True


class BandDrive(point.ForceDrive):
    def __init__(self, stage, out, body):
        super().__init__(stage, out, body)
        self.previous = self.position.Get()

    def before(self, frame, target):
        point.require(not self.failed and not self.log.closed, 'Inactive band drive')
        self.failed = True
        point.require(type(frame) is int and frame == self.frame+1 and point.finite(target),
                      'Skipped drive frame or target')
        actual = self.position.Get()
        point.require(actual == point.f32(target) and self.velocity.Get() == self.k.Get() == self.d.Get() == 0.
                      and self.cap.Get() == point.CAP, 'Target drift or second actuator')
        p, q = map(point.vector, self.body.get_world_poses())
        v = point.vector(self.body.get_velocities()[0])
        local = point.vector(self.body.get_coms()[0])
        mass = float(self.body.get_masses().numpy().reshape(-1)[0])
        location = point.point(p, q, local)
        free, force, inside = bounded_request(p[1], v[1], mass, actual, self.previous)
        record = dict(frame=frame, p=p, q=q, v=v, com_local=local, world=location,
                      free_N=free, force_N=force, target=actual, mass_kg=mass, inside=inside)
        self.log.write(json.dumps(record, allow_nan=False, separators=(',', ':'))+'\n')
        self.body.apply_forces_and_torques_at_pos(forces=[[0., force, 0.]], positions=[location],
                                                  indices=[0], local_frame=False)
        self.frame = frame
        self.previous = actual
        self.failed = False
