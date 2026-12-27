"""Fail-closed observer barrier for the S1 120 Hz development rig.

The observer is a separate process. No ROS, physics or controller calls are made here.
Only the next step may use a certified output. No state or target is repaired.
"""
import json
import math
import time
from pathlib import Path

RATE = 120
LIMIT = 1e-6
TIMEOUT_S = 2.0


class RejectedStep(RuntimeError):
    """One invalid observation invalidates the remaining prefix of an episode."""


def require(ok, message):
    if not ok:
        raise RejectedStep(message)


def check_stamp(ns, step, source):
    require(type(ns) is int and ns >= 0 and abs(ns * RATE - step * 10**9) < 2 * RATE,
            source + ' off grid or not fresh')


def distance(a, b):
    for v in (a, b):
        require(len(v) == 6 and all(type(x) in (int, float) and math.isfinite(x) for x in v),
                'invalid joint vector')
    return max(abs(x - y) for x, y in zip(a, b))


def check_observation(row, msg, clock_ns, joints, initial, frame, before):
    step = initial + frame
    require(row['frame'] == frame and row['step'] == step and
            abs(row['sim_s'] - step / RATE) < 1e-7, 'physics step or clock discontinuity')
    check_stamp(msg['state_ns'], step - 1, 'controller stamp')
    check_stamp(clock_ns, step, 'clock')
    require(msg['joints'] == joints and msg['received_ns'] > 0, 'unexpected joint order or observer record')
    require(distance(row['before'], before) == 0, 'changed pre-step target')
    # JTC reference publication has a different phase. Never replace a measured
    # command with the published reference or shift it to improve agreement.
    distance(msg['reference'], msg['reference'])
    distance(row['q'], row['q'])
    errors = dict(interface=distance(row['post'], msg['output']),
                  render=distance(row['after'], row['post']),
                  target=distance(row['after'], row['reference']),
                  physics=distance(row['post'], row['reference']))
    for name, value in errors.items():
        require(value <= LIMIT, name + ' mismatch')
    return errors


class ClockBarrier:
    """Follow newline-committed observer records, enforcing ordered per-topic streams."""

    def __init__(self, folder, origin, joints, target, timeout_s=TIMEOUT_S):
        self.folder = Path(folder)
        self.origin = origin
        self.joints = list(joints)
        self.previous = list(target)
        self.timeout_s = timeout_s
        self.credited = 0
        self.offset = 0
        self.failed = False
        self.buffer = b''
        self.stream = (self.folder/'observer.jsonl').open('rb', buffering=0)
        self.log = (self.folder/'guard.jsonl').open('x', encoding='utf-8', buffering=1)
        self.begin_ns = time.perf_counter_ns()
        try:
            self._receive(0, bootstrap=True)
        except Exception as exc:
            self._reject(None, exc)
            self.close()
            raise

    def _reject(self, row, error):
        self.failed = True
        with (self.folder/'rejected_step.json').open('x', encoding='utf-8') as f:
            json.dump(dict(verified_prefix=self.credited, frame=self.credited+1 if row else 0,
                           sample=row, reason=str(error), observer_offset=self.offset,
                           waited_ns=time.perf_counter_ns()-self.begin_ns, admission=False), f, allow_nan=False)

    def _receive(self, frame, bootstrap=False):
        self.begin_ns = time.perf_counter_ns()
        deadline = self.begin_ns + int(self.timeout_s * 1e9)
        expected = self.origin + frame
        clock = state = None
        while True:
            chunk = self.stream.read(65536)
            if chunk:
                self.buffer += chunk
            while b'\n' in self.buffer:
                line, self.buffer = self.buffer.split(b'\n', 1)
                self.offset += len(line)+1
                entry = json.loads(line)
                if 'clock_ns' in entry:
                    require('state_ns' not in entry, 'ambiguous observer event')
                    if bootstrap and round(entry['clock_ns'] * RATE / 1e9) < expected:
                        continue
                    require(clock is None, 'duplicate clock')
                    check_stamp(entry['clock_ns'], expected, 'clock')
                    clock = entry['clock_ns']
                elif 'state_ns' in entry:
                    if bootstrap and round(entry['state_ns'] * RATE / 1e9) < expected-1:
                        continue
                    require(state is None, 'duplicate controller state')
                    check_stamp(entry['state_ns'], expected-1, 'controller stamp')
                    state = entry
                else:
                    require(bootstrap and entry.get('ready') is True, 'unknown observer event')
            now = time.perf_counter_ns()
            if now > deadline:
                missing = 'clock' if clock is None else 'controller' if state is None else 'deadline'
                raise RejectedStep('evidence timeout: '+missing)
            if state is not None and clock is not None:
                return state, clock, now-self.begin_ns
            if not chunk:
                time.sleep(.0005)

    def credit(self, row, current):
        """Require an unchanged clock after the wait. 'current' returns (step, seconds)."""
        require(not self.failed, 'guard is latched')
        try:
            frame = self.credited + 1
            state, clock, waited = self._receive(frame)
            errors = check_observation(row, state, clock, self.joints, self.origin, frame, self.previous)
            step, now = current()
            require(step == row['step'] and now == row['sim_s'], 'physics advanced during barrier')
            self.log.write(json.dumps(dict(frame=frame, step=step, sim_s=now, clock_ns=clock,
                                           state_ns=state['state_ns'], offset=self.offset, wait_ns=waited,
                                           error_rad=errors), allow_nan=False)+'\n')
            self.previous = row['after'].copy()
            self.credited = frame
        except Exception as exc:
            self._reject(row, exc)
            raise

    def close(self):
        self.stream.close()
        self.log.close()
