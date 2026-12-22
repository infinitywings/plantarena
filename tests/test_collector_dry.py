"""Collector V3 dry witness tests using recorded images and synthetic switches.

No controller, plant process or network connection is opened. Two tracked V2
wet histories share V3 semantics when no stop is requested. A synthetic dry
stream tests initial transport and interlocks. The optional archive check
uses the separate S1 rehearsal with its historical ungated dry controller.

python -I -S -B tests/test_collector_dry.py --plant <V3-attempt> [--through N]
The --plant reader reconstructs the same dry controller from register traces.
It does not call the runtime, assess body geometry or grant shipment.
"""
from copy import deepcopy
from dataclasses import asdict
import gzip
import hashlib
import json
from pathlib import Path
import struct
import sys
import unittest

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sim.materialflow import dry_chain, dry_io, dry_plc, planned_stop, wet_plc
from sim.materialflow.collector_dry import CollectorDryTwin
from sim.materialflow.filling import FillerReading
from sim.materialflow.weighing import WeighReading

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / 'docs/evidence/plantarena-controller-20261221'
CONSTANTS = json.loads((EVIDENCE / 'build03/plant_gc/plan_constants.json').read_bytes())
QA = ROOT / 'outputs/s1_release_20261221/trial01/short'
# All input and output words of the common pre-join V2 matched commissioning
# prefix. Hash the binary layout used by setup/check_collector_stop.py.
PREJOIN = '9e66816baa3f676f352608e1648abfd3a13b713167f34abadf258fc8923d645a'


def manifest():
    # Reconstruct the controller's two-order inputs without loading Isaac Sim.
    def design(name):
        return json.loads((ROOT / 'configs/design' / (name + '.json')).read_bytes())

    plan = design('robot_packaging_native_line_hfix_s1_v4')
    plan.update(id='s1_v4_stop_rehearsal',
                lineage='S1 v4 two-order rehearsal only. Early stop at 400 s and 10 s hold. Campaign gate stays open.',
                scope='Fresh original empty-body -> conservative fill/finite closure/checkweigh -> actual UR10/Q502 proof '
                      '-> actual same-body re-pick/yaw90/supported receiving/conveyor/export; finite commissioning '
                      'orders only; fullwet/CIP/actualPLC/ROS2/recovery/capacity NOTqualified.',
                maximum_wall_s=14400., maximum_simulation_s=900.)
    plan['planned_stop'].update(stop_at_s=400, hold_s=10)
    zones, _, paths = dry_chain.topology(design('material_chain_v2'))
    robot = design('robot_transfer_v2')
    unload = design('robot_unloading_v3')
    robot.update(robot_control='ros2_control', robot_safe_tcp_m=[.2, -.2, 1.15],
                 robot_reset_joints='home_before_first_physics')
    robot['motion_durations_s'].update(unload['motion_durations_s'], Q_SAFE=6.)
    return dict(plan=plan, zones=[dict(asdict(z), speed_limit=.04) for z in zones],
                lane_paths=paths, robot_transfer_plan=robot, unload_plan=unload,
                capper_plan=design('capping_commissioning_v3'), package=design('reference_package_v3'),
                q502_proof_plan=design('q502_retention_v9'), outbound_plan=design('outbound_receiving_v4'),
                order_count=2)


def history(arm):
    with gzip.open(EVIDENCE / 'capture' / arm / 'controller.jsonl.gz', 'rb') as stream:
        next(stream)  # final pre-join image
        return list(map(json.loads, stream))


def empty(twin):
    return ({z: dry_chain.ZoneReading() for z in twin.layout.inbound},
            {x: FillerReading() for x in 'AB'}, {x: WeighReading() for x in 'AB'},
            {'A': True, 'B': True})


def at_source(lane):
    labels = (lane + '000',)
    return dry_chain.ZoneReading(present=labels, fully_inside=labels, seated=labels, stopped=labels)


def observe(twin, n, row):
    return twin.observe_wet((n + 1) * 60, row['written'], row['qw'], row['ql'])


def step(twin, n, row, inputs=None):
    observe(twin, n, row)
    return twin.scan_s((n + 1) * 60, *(inputs or empty(twin)))


def retime(row, tick):
    sample = deepcopy(row)
    seq = (tick - 1) % 65535 + 1
    regs, qw, ql = sample['written'], sample['qw'], sample['ql']
    regs[0] = regs[14] = qw[0] = qw[47] = seq
    regs[16:20] = [tick >> b & 65535 for b in (48, 32, 16, 0)]
    ql[0] = tick
    return sample


def dry_values(regs):
    values = {}
    lints = wet_plc._words(regs[dry_io.N_IW:])
    for key, (kind, count, base) in dry_io.IN.items():
        if kind == 'l':
            values[key] = lints[base:base + count]
        elif kind == 'd':
            values[key] = [regs[i] | regs[i + 1] << 16 for i in range(base, base + 2 * count, 2)]
        else:
            values[key] = regs[base:base + count]
    return values


def advance_dry(twin, row, schedule, wet_flags):
    values = dry_values(row['written'])
    tick = row['tick']
    block = row['block']
    image = dry_io.unpack_outputs(row['qw'], row['ql'])
    if (dry_io.registers(*dry_io.pack_inputs(values)) != row['written'] or
            values['Block'] != [{'C': 1, 'K': 2, 'S': 3}[block]] or values['Tick'] != [tick] or
            image['TickEcho'] != [tick] or image['BlockEcho'] != values['Block'] or
            image['Ack'] != [row['seq']] or image['SafeLatched'][0] or image['ClockFault'][0] or
            twin.admit(values)):
        raise ValueError(f'Dry envelope or identity fault at {tick} {block}')
    twin.pstop_wet = wet_flags
    command = schedule.words(tick) if block == 'C' else (0, 0)
    check(dry_plc.view_pstop(values) == command, f'Dry command schedule at {tick}')
    if block == 'S':
        twin.scan_s(tick, *dry_plc.view_s(values, twin.layout))
    elif block == 'K':
        twin.scan_k(tick, *dry_plc.view_k(values))
    else:
        twin.scan_c(tick, *dry_plc.view_c(values, twin.layout), pstop=dry_plc.view_pstop(values))
        schedule.observe(tick, twin.pstop['state'])
    computed = dry_plc.encode(twin)
    check(set(image) == set(computed) | dry_plc.SKIP, 'Incomplete dry state projection')
    different = dry_plc.compare(image, computed)
    check(not different, f'Dry disagreement at {tick} {block} {str(different)[:512]}')


class DryInterlock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = manifest()
        cls.arm = history('matched')
        cls.ready = CollectorDryTwin(cls.m, dry_plc.Layout(CONSTANTS))
        for n, row in enumerate(cls.arm[:325]):
            step(cls.ready, n, row)

    def new(self, **kwargs):
        return CollectorDryTwin(self.m, dry_plc.Layout(CONSTANTS), **kwargs)

    def test_build03_plan(self):
        self.assertEqual(CONSTANTS['collector']['version'], 3)
        self.assertEqual(CONSTANTS['order_count'], self.m['order_count'])
        for name, pin in CONSTANTS['plan_sha256'].items():
            value = self.m[name]
            if name == 'plan':
                value = {k: v for k, v in value.items() if k not in ('maximum_wall_s', 'maximum_simulation_s')}
            self.assertEqual(hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest(), pin, name)
        if (QA / 'preflight/manifest.json').exists():
            orig = json.loads((QA / 'preflight/manifest.json').read_bytes())
            self.assertEqual(self.m, {k: orig[k] for k in self.m})
        invalid = deepcopy(self.m)
        invalid['plan']['native_line']['lane_heads']['B'] = [1, 'A']
        with self.assertRaises(ValueError):
            CollectorDryTwin(invalid, dry_plc.Layout(CONSTANTS))

    def test_both_wet_histories_and_b_departure(self):
        for arm, at in [('matched', 325), ('recovery', 388)]:
            with self.subTest(arm=arm):
                twin = self.new()
                history_rows = history(arm)
                self.assertEqual(len(history_rows), 420)
                cells = empty(twin)
                cells[0]['EXT_B'] = at_source('B')
                for n, row in enumerate(history_rows):
                    belts, _, feed = step(twin, n, row, cells)
                    self.assertEqual(twin.collector_clear, n >= at)
                    self.assertEqual(twin.fills['B'].last_tick, (n + 1) * 60 if n >= at else -1)
                    self.assertEqual(feed['B'], 0.)
                    if n < at:
                        self.assertFalse(twin.inbound.active)
                        self.assertEqual(belts['EXT_B'], 0.)
                    if n == at:
                        self.assertEqual(belts['EXT_B'], .04)
                        self.assertEqual(next(iter(twin.inbound.active.values()))['created_tick'], (n + 1) * 60)
                self.assertEqual((twin.collector.draws, twin.collector.doses), (95, 1))
                self.assertAlmostEqual(twin.collector.held_kg, .2557421359, places=9)

    def test_a_can_move_before_b_clearance(self):
        twin = self.new()
        data = empty(twin)
        for lane in 'AB':
            data[0]['EXT_' + lane] = at_source(lane)
        data[1]['B'] = FillerReading('B000', True, True)
        belts, _, _ = step(twin, 0, self.arm[0], data)
        self.assertEqual([belts[z] for z in ('EXT_A', 'IN_A', 'EXT_B', 'IN_B')], [.04, .04, 0., 0.])
        self.assertEqual([r['item_id'] for r in twin.inbound.active.values()], ['A000'])
        self.assertEqual(twin.fills['B'].state, 'IDLE')
        self.assertEqual(twin.fills['A'].last_tick, 60)
        self.assertEqual(twin.weighs['B'].last_tick, 60)
        self.assertEqual(dry_plc.encode(twin)['FCmd'], [0, 0])

    def test_missing_late_duplicate_unbound(self):
        for invalid in ('missing', 'late', 'duplicate', 'shift', 'reused', 'identity'):
            with self.subTest(invalid=invalid):
                twin = self.new()
                with self.assertRaises(ValueError):
                    if invalid == 'late':
                        observe(twin, 1, self.arm[1])
                    elif invalid == 'reused':
                        step(twin, 0, self.arm[0])
                        observe(twin, 1, self.arm[0])
                    else:
                        if invalid != 'missing':
                            observe(twin, 0, self.arm[0])
                        if invalid == 'duplicate':
                            observe(twin, 0, self.arm[0])
                        if invalid == 'identity':
                            twin.ids.fault = (1, 2099)
                        twin.scan_s(120 if invalid == 'shift' else 60, *empty(twin))
                self.assertFalse(twin.collector_clear)
                self.assertEqual(twin.feed['B'], 0.)
                with self.assertRaisesRegex(ValueError, 'Latched'):
                    observe(twin, 0, self.arm[0])

    def test_image_binding_and_one_scan_early_clearance(self):
        changes = [('written', 0, 0), ('written', 8, 2), ('written', 14, 0), ('written', 19, 0),
                   ('written', 1, 1), ('written', 6, 22), ('written', 7, 236), ('written', 11, 1),
                   ('qw', 0, 0), ('qw', 15, 6), ('qw', 30, 1), ('qw', 29, False), ('qw', 47, 0),
                   ('qw', 46, 1), ('qw', 121, 1), ('qw', 3, 1), ('ql', 0, 1), ('ql', 18, 0)]
        twin = self.new()
        for n, row in enumerate(self.arm[:324]):
            step(twin, n, row)
        for bank, index, bad in changes:
            with self.subTest(bank=bank, index=index):
                subject = deepcopy(twin)
                row = deepcopy(self.arm[324])
                row[bank][index] = bad
                with self.assertRaises(ValueError):
                    observe(subject, 324, row)
                self.assertFalse(subject.collector_clear)
        for bank in ('qw', 'ql', 'written'):
            row = deepcopy(self.arm[324])
            row[bank].pop()
            with self.assertRaises(ValueError):
                observe(deepcopy(twin), 324, row)
        forged = retime(self.arm[325], 29318 + 324)
        forged['qw'][46] = 325
        with self.assertRaises(ValueError):
            observe(twin, 324, forged)

    def test_sequence_wrap_binds_absolute_clock(self):
        twin = self.new(join_tick=65535)
        for n in (0, 1):
            step(twin, n, retime(self.arm[n], 65535 + n))
        stale = retime(self.arm[2], 2)
        with self.assertRaisesRegex(ValueError, 'Clock'):
            observe(twin, 2, stale)

    def test_held_before_dispatch_and_during_pump(self):
        twin = self.new()
        twin.pstop['state'] = planned_stop.STOPPING
        for n in range(2):
            row = retime(self.arm[0], 29318 + n)
            row['qw'][46] = n + 1
            row['qw'][121] = 1
            row['qw'][15] = row['qw'][27] = 0
            row['qw'][45] = 4
            step(twin, n, row)
            self.assertFalse(twin.collector_clear)
        twin.pstop['state'] = planned_stop.RUN
        row = retime(self.arm[0], 29318 + 2)
        row['qw'][46] = 3
        step(twin, 2, row)
        self.assertEqual(twin.collector.phase, 1)
        for n in range(3, 230):
            step(twin, n, self.arm[n])
        twin.pstop['state'] = planned_stop.STOPPING
        row = deepcopy(self.arm[230])
        row['qw'][121], row['qw'][15], row['qw'][29], row['qw'][45] = 1, 7, 0, 4
        step(twin, 230, row)
        self.assertEqual(twin.collector.draws, 0)
        self.assertFalse(twin.collector_clear)
        twin.pstop['state'] = planned_stop.RUN
        row = retime(self.arm[230], 29318 + 231)
        row['qw'][46] += 1
        step(twin, 231, row)
        self.assertEqual(twin.collector.draws, 1)

    def test_long_initial_hold_exposes_legacy_age_limit(self):
        # A V3 limitation. No time passes on the carriage, but the PLC's
        # independent age counter reaches the indexing limit before release.
        twin = self.new()
        twin.pstop['state'] = planned_stop.STOPPED
        for n in range(100):
            row = retime(self.arm[0], 29318 + n)
            row['qw'][121], row['qw'][15], row['qw'][27] = 1, 0, 0
            row['qw'][45], row['qw'][46] = 4, n + 1
            step(twin, n, row)
        twin.pstop['state'] = planned_stop.RUN
        row = retime(self.arm[0], 29318 + 100)
        row['qw'][15], row['qw'][27], row['qw'][31] = 9, 0, 5
        row['qw'][45], row['qw'][46] = 0, 101
        step(twin, 100, row)
        self.assertEqual(twin.collector.failure, 5)
        self.assertFalse(twin.collector_clear)

    def test_clearance_retains_w5_admission_rules(self):
        for state in (planned_stop.STOPPING, planned_stop.STOPPED, planned_stop.RUN):
            with self.subTest(state=state):
                twin = deepcopy(self.ready)
                step(twin, 325, self.arm[325])
                twin.pstop['state'] = state
                row = deepcopy(self.arm[326])
                row['qw'][121] = int(state != planned_stop.RUN)
                x = empty(twin)
                for lane in 'AB':
                    x[0]['EXT_' + lane] = at_source(lane)
                belts, _, _ = step(twin, 326, row, x)
                self.assertTrue(twin.collector_clear)
                self.assertEqual([belts['EXT_' + k] for k in 'AB'], [(.04 if state == 0 else 0.)] * 2)

    def test_in_flight_during_stop_then_lost_home(self):
        twin = deepcopy(self.ready)
        x = empty(twin)
        x[1]['B'] = FillerReading('B000', True, True, True, False, True, False)
        for n in range(325, 329):
            step(twin, n, self.arm[n], x)
        self.assertEqual(dry_plc.encode(twin)['FCmd'][1], 23)
        twin.pstop['state'] = planned_stop.STOPPING
        row = deepcopy(self.arm[329])
        row['qw'][121], row['qw'][91], row['qw'][42], row['qw'][43] = 1, 2, 1000, 2
        step(twin, 329, row, x)
        self.assertEqual(dry_plc.encode(twin)['FCmd'][1], 23)
        self.assertTrue(twin.collector_clear)
        lost = deepcopy(self.arm[330])
        lost['written'][5] = 1
        lost['qw'][121], lost['qw'][15], lost['qw'][27] = 1, 9, 0
        lost['qw'][30], lost['qw'][31], lost['qw'][91] = 0, 15, 4
        step(twin, 330, lost, x)
        self.assertFalse(twin.collector_clear)
        self.assertEqual(dry_plc.encode(twin)['FCmd'][1], 0)
        self.assertEqual(twin.fills['B'].state, 'FILL')
        self.assertEqual(twin.fills['B'].last_tick, 330 * 60)
        self.assertEqual(twin.fills['B'].item, 'B000')
        self.assertEqual(twin.feed['B'], 0.)


class TraceReader(unittest.TestCase):
    def test_flags_require_parked_collector(self):
        self.assertEqual(wet_flags([0] * 108, [0] * 122), 2)
        sample = history('matched')[-1]
        regs, qw = sample['written'], sample['qw']
        qw[119:122] = [8, 1, 1]
        self.assertEqual(wet_flags(regs, qw), 1)
        regs[13] = 0
        self.assertEqual(wet_flags(regs, qw), 0)
        regs[13] = 1
        qw[29] = 1
        self.assertEqual(wet_flags(regs, qw), 0)
        qw[119] = 2
        with self.assertRaises(ValueError):
            wet_flags(regs, qw)

    def test_signed_measurement_decode(self):
        inputs = {'Block': [3], 'FLoad': [-(1 << 53) + 1, 17], 'SAvail': [1 << 31], 'Tick': [60]}
        regs = dry_io.registers(*dry_io.pack_inputs(inputs))
        self.assertEqual({k: dry_values(regs)[k] for k in inputs}, inputs)

    @unittest.skipUnless((QA / 'run01/attempt_1/dry_plc_trace.jsonl.gz').exists(), 'Local dry archive absent')
    def test_historical_first_scan_lacks_clearance(self):
        raw = QA / 'run01/attempt_1/dry_plc_trace.jsonl.gz'
        with gzip.open(raw, 'rb') as stream:
            scans = [json.loads(next(stream)) for _ in range(5)]
        for cls in (dry_plc.DryTwin, CollectorDryTwin):
            twin = cls(manifest(), dry_plc.Layout(CONSTANTS))
            schedule = planned_stop.Schedule(twin.pstop_key)
            for k in range(4):
                dry_scan(scans[k], twin, schedule, 2, k, 0)
            if cls is CollectorDryTwin:
                observe(twin, 0, history('matched')[0])
                with self.assertRaisesRegex(ValueError, 'Dry disagreement'):
                    dry_scan(scans[4], twin, schedule, 2, 4, 0)
                self.assertEqual(twin.inbound.commands['EXT_B'], 0.)
                self.assertEqual(twin.inbound.commands['EXT_A'], .04)
            else:
                dry_scan(scans[4], twin, schedule, 2, 4, 0)
                self.assertEqual(twin.inbound.commands['EXT_B'], .04)
                self.assertEqual(twin.inbound.commands['EXT_A'], .04)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def verify_plan(folder):
    source = json.loads((folder / 'manifest.json').read_bytes())
    info = source['s1_collector']
    check(info['version'] == 3 and info['join_tick'] == 29318 and
          info['fresh_native'] is True and source['order_count'] == 2 and
          source['actual_PLC_dry_control'] is source['actual_PLC_wet_control'] is True,
          'Requires the coupled S1 V3 plant')
    for k, v in manifest().items():
        check(v == source[k], 'Manifest drift ' + k)
    for name in ('collector_dry', 'dry_plc', 'dry_io', 'dry_chain', 'dose_grant', 'handling',
                 'cell_plc', 'planned_stop', 'filling', 'weighing', 'capping', 'receiving', 'wet_plc'):
        rel = 'sim/materialflow/' + name + '.py'
        check(source['source_sha256'][rel] == digest(ROOT / rel), 'Witness source changed ' + name)
    builds = 'outputs/plantarena_plc_20261221/build03/'
    for fn in ('build_receipt.json', 'plant_gc/plan_constants.json'):
        check(source['source_sha256'][builds + fn] == digest(EVIDENCE / 'build03' / fn), 'Wrong V3 build')
    check(source['source_sha256'][builds + 'plant_gc/PlantControl.st'] == CONSTANTS['program_sha256'],
          'Wrong V3 program')
    return source


def wet_flags(regs, qw):
    held = qw[119:121]
    check(all(code in (0, 1, 8, 10) for code in held) and (qw[121] or not any(held)),
          'Invalid held-code image')
    safe = qw[15] == 0 or (regs[5] == 5 and regs[13] and not qw[29] and qw[15] in (6, 7))
    return int(all(held) and safe) + 2 * int(not any(held))


def row_from(stream, h):
    raw = stream.readline()
    check(raw.endswith(b'\n'), 'Truncated or missing PLC observation')
    h.update(raw.rstrip(b'\r\n'))
    return json.loads(raw)


def dry_scan(row, twin, schedule, flags, k, n):
    expected = ('K', 'C', 'K', 'C', 'S')[k]
    frame = n * 12 + (6 if k < 2 else 12)
    check(row['block'] == expected and row['frame'] == frame and row['tick'] == frame * 5
          and row['seq'] == (n * 5 + k) % 65535 + 1 and row['written'][0] == 0
          and row['mismatch'] == [] and row['rebuilt_ok'] is True, f'Dry sequence at {frame} {expected}')
    for key, count, signed in [('written', 1104, False), ('qw', 372, False), ('ql', 162, True)]:
        lo, hi = (-(1 << 63), 1 << 63) if signed else (0, 65536)
        check(len(row[key]) == count and all(type(x) is int and lo <= x < hi for x in row[key]),
              'Malformed dry bank ' + key)
    advance_dry(twin, row, schedule, flags)


def replay(folder, through=None):
    """Replay the two native traces and check each completed dry transaction.

    A prefix is useful for a failed or incomplete acquisition. It never
    attests to suffix execution, plant acceptance or physical correctness.
    """
    m = verify_plan(folder)
    twin = CollectorDryTwin(m, dry_plc.Layout(CONSTANTS))
    schedule = planned_stop.Schedule(twin.pstop_key)
    native = folder / 'native_line'
    wet_chain, dry_chain_hash = hashlib.sha256(), hashlib.sha256()
    limit = through
    if through is None:
        summary = json.loads((folder / 'dry_plc_summary.json').read_bytes())
        limit = summary['transactions']['S']
        check(summary['transactions'] == dict(K=2 * limit, C=2 * limit, S=limit)
              and summary['owner_exit'] == 0 and summary['divergence'] is None
              and not any(summary[k] for k in ('mismatched', 'echo_errors', 'safe_latches')),
              'Dry controller did not end cleanly')
    check(type(limit) is int and limit > 0, 'Expected positive S scan count')
    phases, clear, grants, status = [], None, [], []
    # The journal is line-buffered. A failed run may never have flushed the
    # compressed suffix, so a requested prefix uses this second trace.
    journal = folder / 'dry_plc_journal.jsonl'
    stream = journal.open('rb') if through is not None else gzip.open(folder / 'dry_plc_trace.jsonl.gz', 'rb')
    prefix = hashlib.sha256()
    with stream as dry, (native / 'wet_plc_trace.jsonl').open('rb') as wet:
        for tick in range(1, twin.join_tick):
            left = row_from(wet, wet_chain)
            check(left['tick'] == left['seq'] == left['qw'][0] == left['ql'][0] == tick
                  and not any(left['written'][5:16]) and not left['diff'], 'Pre-join clock or instrument mismatch')
            prefix.update(struct.pack('<108H122H21q', *left['written'], *left['qw'], *left['ql']))
        check(prefix.hexdigest() == PREJOIN, 'V2 pre-join register images changed')
        flags = wet_flags(left['written'], left['qw'])
        for n in range(limit):
            for k in range(4):
                dry_scan(row_from(dry, dry_chain_hash), twin, schedule, flags, k, n)
                state = twin.pstop['state']
                if not status or state != status[-1]['state']:
                    status.append(dict(tick=n * 60 + (30 if k < 2 else 60), state=state,
                                       filler=twin.fills['B'].state, item=twin.fills['B'].item))
            sample = row_from(wet, wet_chain)
            check(sample['tick'] == twin.join_tick + n and sample['seq'] == sample['qw'][0] and not sample['diff'],
                  'Wet sequence')
            qw = sample['qw']
            check(sample['req'] == [twin.feed['A'], float(qw[28] or (qw[30] and twin.feed['B']))]
                  and sample['dose'] == [qw[66], qw[91]] and sample['planned_stop'] == planned_stop.decode(qw),
                  'Wet request or grant record differs')
            allowed = observe(twin, n, sample)
            flags = wet_flags(sample['written'], sample['qw'])
            phase = twin.collector.phase
            check(not twin.collector.failure, 'Collector interlock at wet scan ' + str(sample['tick']))
            if not phases or phase != phases[-1][1]:
                phases.append([n, phase])
            if allowed and clear is None:
                clear = (n + 1) * 60
            if allowed and twin.collector.head.open_tick == sample['tick']:
                grants.append(dict(item=twin.fills['B'].item, wet_tick=sample['tick'], dry_tick=n * 60))
            dry_scan(row_from(dry, dry_chain_hash), twin, schedule, flags, 4, n)
        if through is None:
            check(not dry.readline() and not wet.readline(), 'Unexpected trailing observations')
            chain = hashlib.sha256()
            with journal.open('rb') as mirror:
                for _ in range(5 * limit):
                    raw = mirror.readline()
                    check(raw.endswith(b'\n'), 'Incomplete dry journal')
                    chain.update(raw.rstrip(b'\r\n'))
                check(not mirror.readline() and chain.digest() == dry_chain_hash.digest(), 'Dry journal differs')
            metrics = json.loads((native / 'result.json').read_bytes())['wet_plc']
            last = twin.join_tick + limit - 1
            check(metrics['trace_sha256_chain'] == wet_chain.hexdigest()
                  and metrics['first_tick'] == 1 and metrics['last_tick'] == metrics['transactions'] == last
                  and not any(metrics[k] for k in ('command_differences', 'protocol_errors', 'phase_disagreements',
                                                   'planned_stop_differences', 'dose_differences',
                                                   'release_hold_differences')), 'Wet receipt disagreement')
            check(schedule.resumed_at is not None and all(summary['planned_stop'][key] == getattr(schedule, key)
                  for key in ('stop_issued', 'stopped_at', 'resume_issued', 'resumed_at')), 'Incomplete W5 schedule')
    moves = [x for x in twin.inbound.declarations.values() if x['sender'] == 'EXT_B']
    first = min((x['created_tick'] for x in moves), default=None)
    check(first is None or clear is not None and first >= clear, 'B transfer before clearance')
    if through is None:
        check(clear and first and grants and grants[0]['item'] == 'B000' and
              twin.collector.phase == 6 and twin.collector.doses == 1, 'Missing B chain')
    return dict(verified=True, scope='Same DryTwin recomputed from archived register inputs, no new simulation.',
                through_s_scans=limit, prefix_only=through is not None,
                dry_transactions=5 * limit, coupled_wet_transactions=limit,
                prejoin_sha256=prefix.hexdigest(), wet_trace_sha256_chain=wet_chain.hexdigest(),
                dry_trace_sha256_chain=dry_chain_hash.hexdigest(), dry_source='journal' if through else 'trace+journal',
                reader_sha256=digest(Path(__file__)), manifest_sha256=digest(folder / 'manifest.json'),
                program_sha256=CONSTANTS['program_sha256'], collector_phase_changes=phases,
                pump_strokes=twin.collector.draws, clearance_dry_tick=clear, first_ext_b_dry_tick=first,
                b_package_grants=grants, stop_transitions=status, stop_events=schedule.events,
                formal_rank=None, customer_release=False, actual_new_physical_pairs=0,
                whole_testbed_qualified=False)


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Read only the committed dry and wet sensor histories.')
    parser.add_argument('--plant', type=Path, required=True, help='V3 attempt directory')
    parser.add_argument('--through', type=int, help='Validate only the first N completed S scans')
    parser.add_argument('--output', type=Path, help='New file outside the acquisition directory')
    args = parser.parse_args()
    if args.output:
        check(not args.output.resolve().is_relative_to(args.plant.resolve()), 'Keep acquisition evidence immutable')
        with args.output.open('x', encoding='utf8', newline='\n') as out:
            try:
                result = replay(args.plant, args.through)
            except Exception as exc:
                json.dump(dict(verified=False, reason=repr(exc)), out)
                raise
            json.dump(result, out, indent=2, allow_nan=False)
            out.write('\n')
    else:
        print(json.dumps(replay(args.plant, args.through), indent=2, allow_nan=False))


if __name__ == '__main__':
    if '--plant' in sys.argv:
        main()
    else:
        unittest.main()
