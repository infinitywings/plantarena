"""A trusted local rule interpreter with a narrow, auditable JSON-lines interface.

The two streams use identical framing: header LF, rule LF, then one JSON
number LF per reading. The repeated header and rule start a new monitor.
Only numeric scores travel back. Pipe buffering can queue future bytes,
but step() receives one scalar and the previous readings only. This is a
data boundary, not OS isolation, a live latency test or a timing attestation.
"""
from __future__ import annotations

from hashlib import sha256
import importlib.util
import json
import os
import sys
from time import perf_counter_ns

VERSION = 'plantarena.boundary.worker.v1'
MAX_SAMPLES = 86400
ROLES = ('reference', 'case')  # local labels never enter the wire
ZERO, ONE = b'0.0\n', b'1.0\n'
HERE = os.path.dirname(os.path.realpath(__file__))


def _check(ok, why):
    if not ok:
        raise ValueError(why)


def _trusted(name, pin):
    # Fixed sibling files only. No submission can select an import or supply a path.
    path = os.path.join(HERE, name+'.py')
    _check(not os.path.islink(path), 'Indirect rule module')
    with open(path, 'rb') as f:
        _check(sha256(f.read().replace(b'\r\n', b'\n')).hexdigest() == pin, 'Changed rule module')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_rules = _trusted('passive_rules', '2c6959c2dc3489d69f28809681064f725c09fb76459965d5cc18dd4f864e93d5')


def _line(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'),
                      allow_nan=False).encode('utf-8')+b'\n'


def _serve(source, dest):
    """Child. Do not read a subsequent line until the current scalar is scored."""
    header_line = source.readline(513)
    _check(0 < len(header_line) <= 512, 'Invalid header length')
    header = json.loads(header_line)
    _check(_line(header) == header_line, 'Noncanonical header')
    semantic, _ = _rules._header(header)
    rule_line = source.readline(_rules.MAX_BYTES+2)
    _check(rule_line.endswith(b'\n'), 'Incomplete rule')
    rule = _rules.parse(rule_line[:-1])
    _check(_line(rule) == rule_line, 'Noncanonical rule')
    monitor = _rules.Monitor(rule, header)
    water = semantic == _rules.WATER
    first_count = count = 0
    while True:
        raw = source.readline(513)
        if not raw:
            break
        if raw == header_line:
            _check(not first_count and count and source.readline(_rules.MAX_BYTES+2) == rule_line,
                   'Missing, repeated or changed reset')
            first_count, count = count, 0
            monitor = _rules.Monitor(rule, header)
            continue
        _check(count < (first_count or MAX_SAMPLES) and len(raw) <= 32, 'Too many or oversized readings')
        if water:
            value = float(raw)
            _check(repr(value).encode('ascii')+b'\n' == raw, 'Noncanonical storage value')
        else:
            _check(raw in (b'0\n', b'1\n'), 'Invalid occupancy')
            value = int(raw == b'1\n')
        score = monitor.step(value)
        _check(type(score) is float and score in (0., 1.), 'Invalid score')
        dest.write(ONE if score else ZERO)
        dest.flush()
        count += 1
    _check(first_count == count > 0, 'Incomplete paired streams')


def _pair(obj):
    _check(type(obj) is dict and all(type(k) is str for k in obj) and set(obj) == set(ROLES)
           and all(type(v) is list for v in obj.values()), 'Expected exactly two arm lists')
    n = len(obj['reference'])
    _check(1 <= n <= MAX_SAMPLES and len(obj['case']) == n, 'Unequal or invalid arm lengths')
    return n


def _request(rule, header, values):
    n = _pair(values)
    semantic, scale = _rules._header(header)
    _rules._validate(rule)
    rule_line = _line(rule)
    _rules.parse(rule_line[:-1])
    grant = _line(header)+rule_line
    pieces = []
    for role in ROLES:
        samples = values[role]
        if semantic == _rules.WATER:
            _check(all(type(x) is float and -1e-5 <= x <= scale+1e-5 for x in samples),
                   'Invalid storage values')
            payload = ''.join(repr(x)+'\n' for x in samples).encode('ascii')
        else:
            _check(all(type(x) is int and x in (0, 1) for x in samples), 'Invalid fixture values')
            payload = b''.join(b'1\n' if x else b'0\n' for x in samples)
        pieces.append(grant+payload)
    return n, pieces


def _wire(parts):
    raw = b''.join(parts)
    return dict(sha256=sha256(raw).hexdigest(), bytes=len(raw),
                stream_sha256=[sha256(v).hexdigest() for v in parts])


def _transaction(n, requests, replies):
    return dict(public_protocol=VERSION, encoding='canonical UTF-8 JSON lines with LF',
                input_order=['header', 'rule', 'scalar per sample'], output='one binary float per sample',
                reset='new monitor per stream', streams=2, samples_per_stream=n,
                stdin=_wire(requests), stdout=_wire(replies))


def expected(rule, header, values, scores):
    """Reconstruct the exact wire without starting a process or calling Monitor.step."""
    n, requests = _request(rule, header, values)
    _check(_pair(scores) == n, 'Missing score')
    reader = _trusted('passive_readback', '368c03ebc417eb1e6c5b3e1a039f871cd3e404695b780941490cfe4fc697149b')
    reader._rules(rule)
    expression = rule['rules'][header['semantic']]
    replies = []
    for role in ROLES:
        active = reader._positive(expression, values[role], header['scale'])
        wire = bytearray()
        for t, row in enumerate(scores[role]):
            _check(type(row) is list and len(row) == 3 and type(row[0]) is type(row[1]) is int
                   and row[0] == row[1] == t and type(row[2]) is float and row[2] == float(t in active),
                   'Missing, late or incorrect decision')
            _check(row[2] or repr(row[2]) == '0.0', 'Noncanonical zero reply')
            wire.extend(ONE if t in active else ZERO)
        replies.append(bytes(wire))
    return _transaction(n, requests, replies)


def _exchange(packet, deadline):
    import subprocess
    from threading import Timer

    env = {'SYSTEMROOT': os.environ['SYSTEMROOT']} if os.name == 'nt' else {}
    command = [sys.executable, '-I', '-S', '-B', os.path.realpath(__file__)]
    if perf_counter_ns() >= deadline:
        raise TimeoutError('No worker time remaining')
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, cwd=sys.base_prefix, env=env, shell=False,
                          close_fds=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as proc:
        seconds = max(0., (deadline-perf_counter_ns())/1e9)
        # On Windows a synchronous stdin write can block before communicate's
        # timeout takes effect. Arm a separate watchdog before sending bytes.
        watch = Timer(seconds, proc.kill)
        watch.daemon = True
        watch.start()
        try:
            reply, err = proc.communicate(packet, timeout=seconds)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise TimeoutError('Passive worker timed out') from None
        finally:
            watch.cancel()
            watch.join()
        if perf_counter_ns() >= deadline:
            raise TimeoutError('Passive worker timed out')
        _check(proc.returncode == 0 and not err, 'Passive worker failed')
        return reply


def evaluate(rule, header, values, wall_s):
    """Start one isolated-mode interpreter, returning scores, elapsed ns and wire evidence."""
    _check(type(wall_s) in (int, float) and 0 < wall_s <= 300, 'Use a positive wall budget up to 300 s')
    start = perf_counter_ns()
    limit = int(wall_s*1_000_000_000)
    n, requests = _request(rule, header, values)
    reply = _exchange(b''.join(requests), start+limit)
    _check(len(reply) == 8*n, 'Missing or surplus score bytes')
    replies = [reply[:4*n], reply[4*n:]]
    scores = {}
    for role, stream in zip(ROLES, replies):
        rows = []
        for t in range(n):
            value = stream[4*t:4*t+4]
            _check(value in (ZERO, ONE), 'Unexpected score framing')
            rows.append([t, t, float(value == ONE)])
        scores[role] = rows
    transaction = _transaction(n, requests, replies)
    elapsed = perf_counter_ns()-start
    if not 0 < elapsed <= limit:
        raise TimeoutError('Passive worker exceeded pair budget')
    return scores, elapsed, transaction


if __name__ == '__main__':
    try:
        _check(len(sys.argv) == 1 and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
               'Use an isolated interpreter')
        _serve(sys.stdin.buffer, sys.stdout.buffer)
    except (ValueError, TypeError, OSError, OverflowError, RecursionError):
        raise SystemExit(2) from None
