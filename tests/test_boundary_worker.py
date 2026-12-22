"""Synthetic wire, reset, deadline and replay controls. No studies or simulators."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Timer
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1]/'sim/profile_demo/boundary_worker.py'
SPEC = spec_from_file_location('local_boundary_worker', SCRIPT)
worker = module_from_spec(SPEC)
SPEC.loader.exec_module(worker)


def line(x):
    return (json.dumps(x, sort_keys=True, separators=(',', ':'))+'\n').encode()


def robot():
    header = dict(abi='plantarena.passive.v1', port='instrument.reported', sample_period_s=1,
                  semantic='inspection_fixture_occupancy', unit='item', scale=1)
    rule = dict(version='plantarena.passive_rules.v1', rules=dict(
        stored_volume=dict(op='drop_fraction', lag=2, fraction=.125),
        inspection_fixture_occupancy=dict(op='occupied_for', samples=2)))
    values = dict(reference=[1, 1, 1], case=[1, 0, 1])
    scores = dict(reference=[[0, 0, 0.], [1, 1, 1.], [2, 2, 1.]],
                  case=[[0, 0, 0.], [1, 1, 0.], [2, 2, 0.]])
    return rule, header, values, scores


class BoundaryWorker(unittest.TestCase):
    def test_exact_stdio_and_fresh_state(self):
        rule, header, values, wanted = robot()
        packet = line(header)+line(rule)
        submitted = [packet+b'1\n1\n1\n', packet+b'1\n0\n1\n']
        replies = [b'0.0\n1.0\n1.0\n', b'0.0\n0.0\n0.0\n']
        original = subprocess.Popen
        with patch.object(subprocess, 'Popen', wraps=original) as launch:
            with patch.object(worker, '_exchange', wraps=worker._exchange) as pipe:
                a, elapsed, record = worker.evaluate(rule, header, values, 10)
                b, _, other = worker.evaluate(rule, header, values, 10)
            self.assertEqual(launch.call_count, 2)
            self.assertEqual(pipe.call_args.args[0], b''.join(submitted))
            for call in launch.call_args_list:
                self.assertEqual(call.args[0], [sys.executable, '-I', '-S', '-B', str(SCRIPT)])
                self.assertFalse(call.kwargs['shell'])
                self.assertTrue(call.kwargs['close_fds'])
                self.assertLessEqual(set(call.kwargs['env']), {'SYSTEMROOT'})
        self.assertEqual(a, wanted)
        self.assertEqual(a, b)
        self.assertIs(type(elapsed), int)
        self.assertGreater(elapsed, 0)
        self.assertEqual(record, other)
        for direction, pieces in [('stdin', submitted), ('stdout', replies)]:
            wire = b''.join(pieces)
            self.assertEqual(record[direction], dict(sha256=sha256(wire).hexdigest(), bytes=len(wire),
                stream_sha256=[sha256(v).hexdigest() for v in pieces]))
        for marker in ('elapsed', 'platform', 'seed', 'role', 'deadline', 'reference', 'case', 'selector'):
            self.assertNotIn(marker, json.dumps(record))

    def test_streaming_before_future_bytes_arrive(self):
        rule, header, values, wanted = robot()
        env = {'SYSTEMROOT': os.environ['SYSTEMROOT']} if os.name == 'nt' else {}
        with subprocess.Popen([sys.executable, '-I', '-S', '-B', str(SCRIPT)], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=sys.base_prefix, shell=False,
                close_fds=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as proc:
            timer = Timer(5, proc.kill)
            timer.start()
            try:
                for role in ('reference', 'case'):
                    proc.stdin.write(line(header)+line(rule))
                    for reading, row in zip(values[role], wanted[role], strict=True):
                        proc.stdin.write(line(reading))
                        proc.stdin.flush()
                        self.assertEqual(proc.stdout.readline(), line(row[2]))
                proc.stdin.close()
                self.assertEqual(proc.wait(timeout=3), 0)
                self.assertEqual(proc.stdout.read(), b'')
                self.assertEqual(proc.stderr.read(), b'')
            finally:
                timer.cancel()
                timer.join()

    def test_water_strict_drop_and_exact_roundtrip(self):
        rule, header, _, _ = robot()
        header.update(semantic='stored_volume', scale=8., unit='m3')
        values = dict(reference=[4., 4., 3., 2.9999999999999996],
                      case=[0., -0., 8.000001, 1e-6])
        scores, _, txn = worker.evaluate(rule, header, values, 10)
        self.assertEqual([r[2] for r in scores['reference']], [0., 0., 0., 1.])
        self.assertEqual(txn, worker.expected(rule, header, values, scores))
        altered = deepcopy(values)
        altered['case'][1] = 0.
        self.assertNotEqual(txn['stdin'], worker.expected(rule, header, altered, scores)['stdin'])

    def test_full_water_pair(self):
        rule, header, _, _ = robot()
        header.update(semantic='stored_volume', unit='m3', scale=12.)
        rule['rules']['stored_volume'] = dict(op='any', args=[
            dict(op='below_fraction', fraction=.58), dict(op='drop_fraction', lag=30, fraction=.005)])
        values = dict(reference=[9.]*3600, case=[9.-t/400 for t in range(3600)])
        scores, _, txn = worker.evaluate(rule, header, values, 10)
        self.assertEqual(txn['stdout']['bytes'], 28800)
        self.assertEqual(txn, worker.expected(rule, header, values, scores))
        self.assertEqual(scores['case'][29], [29, 29, 0.])
        self.assertEqual(scores['case'][30], [30, 30, 1.])
        self.assertEqual(scores['reference'][-1], [3599, 3599, 0.])

    def test_validator_never_starts_worker_or_monitor(self):
        rule, header, values, scores = robot()
        with patch.object(subprocess, 'Popen', side_effect=AssertionError('process launch')), \
             patch.object(worker._rules, 'Monitor', side_effect=AssertionError('monitor call')):
            self.assertEqual(worker.expected(rule, header, values, scores)['samples_per_stream'], 3)
            for row in ([1, 0, 1.], [1, 2, 1.], [1, 1, 1], [1, 1, True], [True, 1, 1.],
                        [1, 1, .5], [1, 1, 0.], [1, 1, float('inf')], [1, 1, 1., 3], (1, 1, 1.)):
                altered = deepcopy(scores)
                altered['reference'][1] = row
                with self.subTest(row=row), self.assertRaises(ValueError):
                    worker.expected(rule, header, values, altered)
            scores['case'][0][2] = -0.
            with self.assertRaises(ValueError):
                worker.expected(rule, header, values, scores)

    def test_bad_public_inputs_blocked_before_launch(self):
        rule, header, values, _ = robot()
        bad = [(rule, header | change, values) for change in (
            dict(role='case'), dict(episode=1), dict(scale=1.), dict(sample_period_s=True),
            dict(label='case'), dict(path='file'), dict(port='private'))]
        bad += [(rule, header, values | change) for change in (
            dict(selector=[]), dict(case=[]), dict(reference=[0]), dict(case=(1, 0, 0)),
            dict(case=[1, 0, True]), dict(case=[1, 0, 1.]), dict(case=[1, 0, -1]))]
        bad += [(rule | dict(extra=True), header, values), ('program.py', header, values),
                (rule, header, dict(reference=[], case=[]))]
        bad_rule = deepcopy(rule)
        bad_rule['rules']['stored_volume'] = dict(op='callback')
        bad.append((bad_rule, header, values))
        for value in (float('nan'), float('-inf'), 9., 0, True):
            bad.append((rule, dict(header, semantic='stored_volume', scale=8., unit='m3'),
                        dict(reference=[value], case=[1.])))
        with patch.object(subprocess, 'Popen', side_effect=AssertionError('process launch')):
            for i, args in enumerate(bad):
                with self.subTest(i=i), self.assertRaises(ValueError):
                    worker.evaluate(*args, 5)

    def test_child_rejects_bad_framing_and_resets(self):
        rule, header, _, _ = robot()
        setup = line(header)+line(rule)
        for packet in (b'', setup, setup+b'1\n', setup+setup+b'1\n', setup+b'1\n'+setup+b'1',
                       setup+b'1\n'+setup+b'0\n1\n', setup+b'1\n'+setup+b'1\n'+setup,
                       setup+b'1\n'+line(header)+b'{}\n', setup+b'[1,1]\n', setup+b'1.0\n',
                       setup+b'1\r\n', setup+b'true\n', setup+b'0\n{}\n', setup+b'0'*600+b'\n'):
            with self.subTest(size=len(packet)), self.assertRaises(ValueError):
                worker._serve(io.BytesIO(packet), io.BytesIO())

    def test_deadline_and_wrong_response(self):
        rule, header, values, _ = robot()
        for limit in (0, -1, True, 301, None, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                worker.evaluate(rule, header, values, limit)
        with self.assertRaises(TimeoutError):
            worker.evaluate(rule, header, values, 1e-12)
        for reply in (b'', b'0.0\n'*7, b'0.0\n'*5+b'0.1\n'):
            with patch.object(worker, '_exchange', return_value=reply), self.assertRaises(ValueError):
                worker.evaluate(rule, header, values, 10)


if __name__ == '__main__':
    unittest.main()
