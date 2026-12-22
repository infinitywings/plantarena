"""Offline S1 collector replay tests. Never launch the emulator, solver or robot."""
import csv
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.materialflow import collector_redrive as cr, dry_io, dry_plc, wet_plc
from sim.materialflow import planned_stop as stop

spec = importlib.util.spec_from_file_location('test_dry_owner', ROOT/'setup/own_dry_plc.py')
owner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(owner)

# A synthetic, compressed scan schedule. The real release is separately
# checked against the exact local V3 metadata when that archive is present.
PLAN = dict(native_line=dict(lines=[dict(program='R1,CIP,R2', start_s=2),
                                   dict(program='R2,CIP,R1', start_s=60)]),
            planned_stop=dict(declaration=stop.DECLARATION, stop_at_s=.1,
                              hold_s=10., stop_timeout_s=60.))
CFG = wet_plc.config(dict(n_lines=2, lines=PLAN['native_line']['lines']))
HEADER = ['time', *cr.INPUTS, cr.FLOW, cr.VALVE]


def sample(tick):
    return {k: (tick / 10 if k == 'time' else tick / 100 if k in cr.INPUTS else 0.)
            for k in HEADER}


def wet_row(tick):
    seq = (tick-1) % 65535 + 1
    joined = tick >= 2
    signals = None
    if joined:
        signals = dict(indexed=False, home=True, up=True, high=False, available=True,
                       low=True, fault=False, quiet=True, clear=True, cup_g=20, draw_g=236)
    regs = cr.collector_worker_v2.image(seq, tick, CFG, sample(tick), signals)
    qw, ql = [0]*122, [0]*21
    qw[:4] = [seq, 0, 1, 0]
    qw[66] = qw[91] = qw[111] = 1
    qw[118:] = [1, 8, 8, 1] if joined else [1, 0, 0, 0]
    if joined:
        qw[15], qw[27], qw[30], qw[44], qw[47] = 6, 2, 1, 1, seq
    ql[0] = tick
    record = dict(seq=seq, tick=tick, written=regs, qw=qw, ql=ql, planned_stop=stop.decode(qw),
                  diff=[], req=[0., 0.], dose=[1, 1])
    obs = dict(tick=tick, frame=(tick-1)*12, signals=signals,
               prior_s={k: dict(item=None, feed=False) for k in 'AB'})
    return record, obs


def dry_row(i, frame, block):
    seq = (i-1) % 65535 + 1
    tick = frame*5
    code = cr.BLOCK[block]
    active = frame > 12 or frame == 12 and block != 'K'
    stopped = frame > 18 or frame == 18 and block != 'K'
    saw_wet = frame > 12 or frame == 12 and block == 'S'
    cmd = int(block == 'C' and active)
    regs = dry_io.registers(*dry_io.pack_inputs(dict(Req=[0], Tick=[tick], Block=[code],
                                                      PStopSeq=[cmd], PStopCmd=[cmd])))
    qw, ql = [0]*dry_io.N_QW, [0]*dry_io.N_QL
    qw[:2], ql[0] = [seq, code], tick
    qw[-6:] = [2 if stopped else int(active), int(active), 0, 0, 0, 1 if saw_wet else 2]
    return dict(block=block, frame=frame, tick=tick, seq=seq, written=regs, qw=qw, ql=ql,
                mismatch=[], rebuilt_ok=True)


class Prefix(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.native = self.folder/'native_line'
        self.native.mkdir()
        self.dry = []
        self.wet = [wet_row(1)[0]]
        self.signals = []
        for n in range(1, 8):
            raw, obs = wet_row(n+1)
            self.wet.append(raw)
            self.signals.append(obs)
            for block, dt in [('K', 6), ('C', 6), ('K', 12), ('C', 12), ('S', 12)]:
                self.dry.append(dry_row(len(self.dry)+1, (n-1)*12+dt, block))
        self.rows = [sample(i) for i in range(10)]
        self.suffix = ''
        for name, kwargs in [('JOIN', dict(new=2)), ('contract', dict(return_value=PLAN))]:
            p = patch.object(cr, name, **kwargs)
            p.start()
            self.addCleanup(p.stop)

    def save(self):
        for name, content in [(self.native/'wet_plc_trace.jsonl', self.wet),
                              (self.folder/'collector_signals.jsonl', self.signals),
                              (self.folder/'dry_plc_journal.jsonl', self.dry)]:
            with name.open('w', encoding='utf8') as stream:
                for record in content:
                    stream.write(json.dumps(record)+'\n')
                if name.name == 'collector_signals.jsonl':
                    stream.write(self.suffix)
        with (self.native/'line_res.csv').open('w', newline='') as stream:
            writer = csv.DictWriter(stream, HEADER)
            writer.writeheader()
            writer.writerows(self.rows)

    def read(self, frame=84, stopped=True):
        self.save()
        return list(cr.run_order(self.folder, frame, stopped=stopped))

    def test_order_and_registers(self):
        data = self.read()
        self.assertEqual([(r[0], r[1]) for r in data[:7]],
                         [('wet', 1), ('dry', 1), ('dry', 2), ('dry', 3),
                          ('dry', 4), ('wet', 2), ('dry', 5)])
        self.assertEqual([r[2][1] for r in data[1:7] if r[0]=='dry'], [2, 1, 2, 1, 3])
        self.assertEqual(data[1][2][:2], [1, 2])
        self.assertEqual(data[5][2][5:16], [5, 20, 236, 1, 0, 1, 1, 0, 1, 2, 1])
        self.assertEqual(len(data), 43)
        self.assertEqual(len(self.read(12, stopped=False)), 7)

    def test_corrupt_signals_and_native_rows(self):
        for target, path, change in (
                (self.signals, (2, 'tick'), 5),
                (self.signals, (3, 'frame'), 36),
                (self.signals, (0, 'signals', 'home'), False),
                (self.signals, (0, 'signals', 'up'), 1),
                (self.signals, (0, 'signals', 'cup_g'), 21),
                (self.signals, (0, 'signals', 'draw_g'), True),
                (self.signals, (1, 'prior_s', 'B', 'item'), 'B000'),
                (self.rows, (1, 'time'), .2),
                (self.rows, (3, cr.FLOW), .1),
                (self.rows, (4, cr.VALVE), .5),
                (self.rows, (9, 'time'), .8),
                (self.rows, (0, 'time'), float('nan')),
                (self.rows, (7, cr.INPUTS[2]), .99)):
            self.reject(target, path, change)

    def reject(self, target, path, change):
        with self.subTest(path=path, change=change):
            for key in path[:-1]:
                target = target[key]
            final = path[-1]
            old = target[final]
            try:
                target[final] = change
                with self.assertRaises(ValueError):
                    self.read()
            finally:
                target[final] = old

    def test_corrupt_ledger(self):
        for target, path, change in (
                (self.wet, (0, 'written', 5), 1), (self.wet, (2, 'written', 6), 100),
                (self.wet, (4, 'written', 14), 6), (self.wet, (2, 'tick'), 3.),
                (self.wet, (0, 'seq'), True), (self.wet, (1, 'qw', 47), 3),
                (self.wet, (1, 'ql', 0), 1), (self.wet, (2, 'req', 1), 1),
                (self.wet, (4, 'qw', 31), 1), (self.wet, (1, 'planned_stop', 'hold'), 0),
                (self.wet, (1, 'qw', 119), 0), (self.wet, (2, 'dose', 0), 4),
                (self.dry, (2, 'frame'), 6), (self.dry, (4, 'seq'), 2),
                (self.dry, (3, 'block'), 'S'), (self.dry, (5, 'qw', 2), 1),
                (self.dry, (0, 'written', 0), 1), (self.dry, (1, 'written', 579), 29),
                (self.dry, (4, 'qw', -1), 2), (self.dry, (3, 'written', 574), 0),
                (self.dry, (3, 'qw', -6), 0), (self.dry, (6, 'qw', -3), 1),
                (self.dry, (4, 'ql', 0), 30), (self.dry, (0, 'ql', 1), 1 << 63),
                (self.dry, (2, 'written', 300), 65536), (self.dry, (0, 'rebuilt_ok'), False)):
            self.reject(target, path, change)

    def test_reject_multiple_or_uncommitted_endpoints(self):
        for frame in (None, False, 0, 7, 13, 24, 72, 96):
            with self.subTest(frame=frame), self.assertRaises(ValueError):
                self.read(frame)
        for log in (self.wet, self.signals, self.dry, self.rows):
            with self.subTest(n=len(log)):
                log.append(log[-1])
                with self.assertRaises(ValueError):
                    self.read()
                log.pop()
                prior = log.pop()
                with self.assertRaises(ValueError):
                    self.read()
                log.append(prior)
        self.suffix = '{"frame":'
        with self.assertRaises(ValueError):
            self.read()

    def test_wrapping_request_sequence_does_not_reset_clock(self):
        record, obs = wet_row(65536)
        state = cr.Journal(PLAN)
        state.control['state'] = stop.STOPPING
        self.assertEqual(cr.image(record, 'wet', 65536, 65536)[0], 1)
        self.assertEqual(state.wet(record, 65536, sample(65536), obs)[1], 1)
        record['ql'][0] = 1
        with self.assertRaises(ValueError):
            state.wet(record, 65536, sample(65536), obs)
        dry = dry_row(65536, 157290, 'K')
        self.assertEqual(cr.image(dry, 'dry', 65536, 157290*5)[0], 1)

    def test_runtime_prefix_comparison(self):
        records = self.read()
        calls = []
        dry, wet = Mock(), Mock()
        dry.read.return_value = wet.read.return_value = [0]
        def drive(client, regs, seq, timeout):
            k = len(calls)
            channel, ack, image, qw, ql = records[k]
            self.assertIs(client, dry if channel == 'dry' else wet)
            self.assertEqual((seq, regs), (ack, image))
            calls.append(k)
            return qw, ql
        with patch.object(cr.plc_restart, 'wet_drive', drive), patch.object(cr.plc_restart, 'dry_drive', drive):
            report = cr.redrive_run(self.folder, 84, dry, wet)
        self.assertEqual(len(calls), 43)
        self.assertEqual(report['re_driven'], dict(dry=35, wet=8))
        self.assertEqual(report['collector_observations'], 7)
        self.assertEqual(report['physical_events_issued'], 0)
        self.assertEqual(report['last_sequence'], dict(dry=35, wet=8))
        self.assertEqual(len(report['verified_images_sha256']), 64)

    def test_reject_before_first_write(self):
        self.dry[-1]['qw'][1] = 10
        self.save()
        with patch.object(cr.plc_restart, 'wet_drive') as write:
            with self.assertRaises(ValueError):
                cr.redrive_run(self.folder, 84, Mock(), Mock())
            write.assert_not_called()

    def test_stale_memory_and_divergence(self):
        self.save()
        dry, wet = Mock(), Mock()
        dry.read.return_value, wet.read.return_value = [1], [0]
        with self.assertRaisesRegex(ValueError, 'fresh'):
            cr.redrive_run(self.folder, 84, dry, wet)
        dry.read.return_value = [0]
        with patch.object(cr.plc_restart, 'wet_drive', return_value=([], [])) as write:
            with self.assertRaisesRegex(RuntimeError, 'wet sequence 1'):
                cr.redrive_run(self.folder, 84, dry, wet)
            self.assertEqual(write.call_count, 1)


class Owner(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.argv = ['own_dry_plc.py', '--plant', '--build', 'example', '--run-dir', 'unused',
                     '--redrive-from', str(self.folder), '--redrive-frame', '84']
        self.manifest = {'plan': PLAN, 's1_collector': {'version': 3}}

    def exercise(self, kind='v3', broken=False):
        (self.folder/'manifest.json').write_text(json.dumps(self.manifest))
        with (patch.object(owner, 'PlantPLCRuntime') as runtime,
              patch.object(dry_plc, 'DryPLCClient') as dry, patch.object(wet_plc, 'WetPLCClient') as wet,
              patch.object(cr.plc_restart, 'redrive_run', return_value={}) as original,
              patch.object(cr, 'redrive_run', return_value={}) as collector,
              patch.object(sys, 'stdin', io.StringIO()), patch.object(sys, 'stdout', io.StringIO()) as output,
              patch.object(sys, 'argv', self.argv)):
            instance = runtime.return_value
            instance.process.pid = 42
            instance.start.return_value = {'runtime_revision': 'test'}
            instance.stop.return_value = 0
            if broken == 'connect':
                wet.side_effect = ValueError('connection refused')
            elif broken:
                collector.side_effect = ValueError('stale')
            if broken or kind == 'invalid':
                with self.assertRaises(ValueError):
                    owner.main()
                self.assertNotIn('READY', output.getvalue())
            else:
                owner.main()
                self.assertIn('READY', output.getvalue())
                if kind == 'v3':
                    collector.assert_called_once_with(self.folder, 84, dry.return_value,
                                                      wet.return_value, build=Path('example'))
                    original.assert_not_called()
                else:
                    collector.assert_not_called()
                    original.assert_called_once_with(self.folder, 84, dry.return_value, wet.return_value)
            instance.stop.assert_called_once()
            if kind != 'invalid':
                dry.return_value.close.assert_called_once()
                if broken != 'connect':
                    wet.return_value.close.assert_called_once()

    def test_v3_branch(self):
        self.exercise()

    def test_ordinary_branch(self):
        del self.manifest['s1_collector']
        self.exercise('ordinary')

    def test_invalid_variant(self):
        self.manifest['s1_collector']['version'] = 2
        self.exercise('invalid')

    def test_failed_restart_closes_both_clients_and_owner(self):
        self.exercise(broken=True)

    def test_partial_connection_closes_first_client_and_owner(self):
        self.exercise(broken='connect')

    def test_foreign_build_refused(self):
        with self.assertRaises(ValueError):
            cr.check_build(self.folder)

    @unittest.skipUnless((cr.BUILD/'build_receipt.json').is_file(), 'Requires archived V3 build')
    def test_binding_and_profile(self):
        constants = cr.check_build(cr.BUILD)
        self.assertEqual(constants['collector']['version'], 3)
        self.assertEqual(constants['plan_id'], 's1_v4_stop_rehearsal')
        old = cr.ROOT / constants['source_manifest'].replace('\\', '/')
        manifest = json.loads(old.read_bytes())
        manifest['s1_collector'] = dict(version=3, join_tick=cr.JOIN)
        for name in ('setup/own_dry_plc.py', 'sim/materialflow/collector_redrive.py',
                     'sim/materialflow/collector_worker.py', 'sim/materialflow/collector_worker_v2.py',
                     'outputs/plantarena_plc_20261221/build03/build_receipt.json'):
            manifest['source_sha256'][name] = cr.digest(cr.ROOT / name)
        native = self.folder/'native_line'
        native.mkdir()
        join = dict(join_tick=cr.JOIN, join_native_time_s=cr.JOIN/10, join_rule='first_batch',
                    lane_heads={'A': [1,'A'], 'B': [2,'B']}, released=[1, 1])
        (native/'join.json').write_text(json.dumps(join))
        def check():
            (self.folder/'manifest.json').write_text(json.dumps(manifest))
            return cr.contract(self.folder, cr.BUILD)
        self.assertEqual(check()['id'], constants['plan_id'])
        for obj, key, value in ((manifest['s1_collector'], 'version', 2),
                                (manifest['source_sha256'], 'setup/own_dry_plc.py', 'wrong'),
                                (manifest, 'order_count', 56), (manifest, 'actual_PLC_wet_control', False),
                                (manifest['plan']['planned_stop'], 'stop_at_s', 399)):
            before = obj[key]
            obj[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                check()
            obj[key] = before


if __name__ == '__main__':
    unittest.main()
