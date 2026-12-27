"""V3 replay at the planned stop of the local two-order S1 simulation.

Only the isolated PLC is redriven. Reconstruct wet inputs from recorded
left-endpoint Modelica rows and independently latched station observations.
Validate the whole stopped prefix before submitting it to a fresh runtime.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path
import struct
import tempfile
import time

from sim.materialflow import cell_plc, collector_worker_v2, dry_io, plc_restart, wet_plc
from sim.materialflow import planned_stop as stop

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / 'outputs/plantarena_plc_20261221/build03'
BUILD_HASH = 'b172fe9abffc9d5763ab039a8a76fbb5eba47f518765dfe9b4fb9de03d120e55'
PLUGIN_HASH = '15a52e0eeedd01e3211f2b5fb27d6abcc01dc45029c30bd7a7fcaa96ed1b4f24'
JOIN = 29318
BLOCK = {'C': 1, 'K': 2, 'S': 3}
LAYOUT = {
    'wet': (wet_plc.N_IW + 4 * wet_plc.N_IL, stop.N_QW, 21),
    'dry': (dry_io.N_IW + 4 * dry_io.N_IL, dry_io.N_QW, dry_io.N_QL),
}
PACK = {k: struct.Struct(f'>{ni+nq}H{nl}q') for k, (ni, nq, nl) in LAYOUT.items()}
INPUTS = wet_plc.input_names()
FLOW, VALVE = ('line[2].fillB.' + k for k in ('massFlow', 'drive.position'))


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def check_build(build):
    build = Path(build).resolve()
    require(build == BUILD.resolve() and digest(build / 'build_receipt.json') == BUILD_HASH
            and digest(build / 'plugins.conf') == PLUGIN_HASH, 'Expected local S1 V3 PLC build')
    receipt = json.loads((build / 'build_receipt.json').read_bytes())
    for part in receipt['files']:
        require(digest(ROOT / part['path']) == part['sha256'], 'Changed V3 dependency ' + part['path'])
    return json.loads((build / 'plant_gc/plan_constants.json').read_bytes())


def contract(attempt, build):
    meta = check_build(build)
    manifest = json.loads((attempt / 'manifest.json').read_bytes())
    collector = manifest['s1_collector']
    plan = manifest['plan']
    require(type(collector['version']) is int and collector['version'] == meta['collector']['version'] == 3
            and manifest['order_count'] == meta['order_count'] == 2 and plan['id'] == meta['plan_id']
            and manifest['cell_control'] == 'plc_plant' and manifest['development_unadmitted'] is True
            and all(manifest[k] is True for k in ('actual_PLC_wet_control', 'actual_PLC_dry_control',
                                                 'actual_PLC_dose_coupling')), 'Wrong V3 rehearsal')
    for name, expected in meta['plan_sha256'].items():
        obj = manifest[name]
        if name == 'plan':
            obj = {k: v for k, v in obj.items() if k not in ('maximum_simulation_s', 'maximum_wall_s')}
        require(hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest() == expected,
                'V3 build plan differs for ' + name)
    for name in ('setup/own_dry_plc.py', 'sim/materialflow/collector_redrive.py',
                 'sim/materialflow/collector_worker.py', 'sim/materialflow/collector_worker_v2.py',
                 'sim/materialflow/plc_restart.py', 'sim/materialflow/wet_plc.py',
                 'outputs/plantarena_plc_20261221/build03/build_receipt.json'):
        require(manifest['source_sha256'][name] == digest(ROOT / name), 'Changed restart source ' + name)
    join = json.loads((attempt / 'native_line/join.json').read_bytes())
    nl = plan['native_line']
    require(type(join['join_tick']) is type(collector['join_tick']) is int
            and join['join_tick'] == collector['join_tick'] == JOIN
            and abs(join['join_native_time_s'] - JOIN / 10) <= 1e-6
            and join['join_rule'] == nl['join_rule'] == 'first_batch'
            and join['lane_heads'] == nl['lane_heads'] and join['released'] == [1, 1],
            'Collector join differs')
    return plan


def row(stream, what):
    raw = stream.readline()
    require(raw.endswith('\n'), 'Incomplete row in ' + what)
    value = json.loads(raw)
    require(type(value) is dict, 'Expected a record in ' + what)
    return value


def words(values, count, bits=16):
    lower, upper = (0, 65536) if bits == 16 else (-(1 << 63), 1 << 63)
    require(type(values) is list and len(values) == count and
            all(type(v) is int and lower <= v < upper for v in values), 'Malformed PLC register bank')
    return values


def image(record, channel, ordinal, tick):
    seq = (ordinal - 1) % 65535 + 1
    ni, nq, nl = LAYOUT[channel]
    regs = words(record['written'], ni)
    qw = words(record['qw'], nq)
    ql = words(record['ql'], nl, 64)
    require(type(record['seq']) is type(record['tick']) is int and record['seq'] == qw[0] == seq
            and record['tick'] == ql[0] == tick, f'{channel} sequence or clock at {tick}')
    return seq, regs, qw, ql


class Journal:
    def __init__(self, plan):
        self.cfg = wet_plc.config(dict(n_lines=2, lines=plan['native_line']['lines'], purge=False))
        self.schedule = stop.Schedule(stop.from_plan(plan))
        self.control = stop.new_state()
        self.wet_flags = 2  # initial dry PStopWetFree
        self.station = {lane: dict(item=None, feed=False) for lane in 'AB'}
        self.dry_count = 0

    def dry(self, r, block, frame):
        tick = frame * 5
        self.dry_count += 1
        seq, regs, qw, ql = image(r, 'dry', self.dry_count, tick)
        require(type(r['frame']) is int and r['frame'] == frame and r['block'] == block
                and r['mismatch'] == [] and r['rebuilt_ok'] is True
                and regs[0:2] == [0, BLOCK[block]] and qw[1:4] == [BLOCK[block], 0, 0]
                and not qw[dry_io.OUT['IdFault'][2]]
                and wet_plc._words(regs[dry_io.N_IW:dry_io.N_IW+4]) == [tick],
                f'Uncommitted or shifted dry {block} at frame {frame}')
        stop_offset = dry_io.IN['PStopSeq'][2]
        command = self.schedule.words(tick) if block == 'C' else (0, 0)
        require(tuple(regs[stop_offset:stop_offset+2]) == command, 'Changed stop command')
        state = self.control
        if block == 'C':
            stop.apply_command(state, *command)
            state['mask'] = qw[dry_io.OUT['PStopInFlight'][2]]
            stop.transition(state, self.wet_flags)
            self.schedule.observe(tick, state['state'])
        ix = dry_io.OUT['PStopState'][2]
        require(qw[ix:ix+4] == [state['state'], state['ack'], 0, state['mask']]
                and qw[dry_io.OUT['PStopWet'][2]] == self.wet_flags,
                f'Inconsistent W5 dry status at frame {frame}')
        if block == 'S':
            self.station = {
                lane: dict(item=cell_plc.item_name(qw[dry_io.OUT['FCItem'][2]+i]),
                           feed=bool(qw[dry_io.OUT['FCmd'][2]+i] & 16))
                for i, lane in enumerate('AB')}
        # Dry journal snapshots precede the separate commit-word write.
        return 'dry', seq, [seq, *regs[1:]], qw, ql

    def wet(self, r, tick, sample, observation):
        seq, regs, qw, ql = image(r, 'wet', tick, tick)
        signals = None
        if tick >= JOIN:
            frame = 12 * (tick - JOIN + 1)
            require(type(observation['frame']) is type(observation['tick']) is int
                    and observation['frame'] == frame and observation['tick'] == tick,
                    'Shifted station observation')
            if 'prior_s' in observation:
                require(observation['prior_s'] == self.station, 'Wrong preceding S command')
            signals = observation['signals']
            require(type(signals) is dict and signals['quiet'] is
                    (abs(sample[FLOW]) < 1e-6 and abs(sample[VALVE]) < 1e-4),
                    'Contradictory head quiet indication')
        expected = collector_worker_v2.image(seq, tick, self.cfg, sample, signals)
        require(regs == expected, f'Wet input evidence differs at tick {tick}')
        cmd = collector_worker_v2.outputs(qw)
        require(qw[1:4] == [0, 1, 0] and r['diff'] == [] and qw[111] == 1
                and not cmd['failure'] and cmd['echo'] == expected[14]
                and (signals is not None or not any(cmd.values())), 'Wet output or collector echo')
        requests = [int(self.station['A']['feed']), int(cmd['dose'] or
                    (cmd['permit'] and self.station['B']['feed']))]
        require(r['req'] == requests and r['dose'] == [qw[66], qw[91]], 'Wet dose history')
        p = stop.decode(qw)
        require(r['planned_stop'] == p and p['on'] == 1
                and p['hold'] == int(stop.wet_hold(self.control['state'])), 'Wet W5 status')
        # PStopWetHeld additionally needs a quiet, parked collector on V3.
        flags = stop.wet_flags(p['held'])
        safe = cmd['phase'] == 0 or (signals and signals['home'] and signals['quiet']
                                    and not cmd['drain'] and cmd['phase'] in (6, 7))
        self.wet_flags = flags if safe or flags != 1 else 0
        return 'wet', seq, regs, qw, ql


def run_order(attempt, frame, build=BUILD, *, stopped=False):
    """Stream a verified prefix in causal order. Only live recovery demands exact EOF and STOPPED."""
    attempt = Path(attempt)
    require(type(frame) is int and frame >= 12 and frame % 12 == 0, 'Expected an S boundary')
    plan = contract(attempt, build)
    state = Journal(plan)
    native = attempt / 'native_line'
    with ((native / 'wet_plc_trace.jsonl').open() as wet,
          (native / 'line_res.csv').open(newline='') as source,
          (attempt / 'dry_plc_journal.jsonl').open() as dry,
          (attempt / 'collector_signals.jsonl').open() as observations):
        rows = csv.reader(source)
        header = next(rows, [])
        require(len(set(header)) == len(header), 'Duplicate native channel')
        indices = {k: header.index(k) for k in ['time', *INPUTS, FLOW, VALVE]}

        def sample(tick):
            fields = next(rows, [])
            require(len(fields) == len(header), f'Incomplete native row {tick}')
            data = {k: float(fields[i]) for k, i in indices.items()}
            require(abs(data['time'] - tick / 10) <= 1e-6 and all(map(math.isfinite, data.values())),
                    f'Invalid native row {tick}')
            return data

        sample(0)
        for tick in range(1, JOIN):
            yield state.wet(row(wet, 'wet trace'), tick, sample(tick), None)
        for right in range(12, frame+1, 12):
            for edge in (right - 6, right):
                for block in ('K', 'C'):
                    yield state.dry(row(dry, 'dry journal'), block, edge)
            tick = JOIN + right // 12 - 1
            yield state.wet(row(wet, 'wet trace'), tick, sample(tick), row(observations, 'station'))
            yield state.dry(row(dry, 'dry journal'), 'S', right)
        sample(tick + 1)
        if stopped:
            at = state.schedule.stopped_at
            require(at is not None and at + 300 <= frame * 5 < at + 360
                    and state.control['state'] == stop.STOPPED and state.control['mask'] == 0
                    and state.wet_flags == 1, 'Not the scheduled quiescent restart boundary')
            require(not any(f.readline() for f in (wet, observations, dry))
                    and next(rows, None) is None, 'Unexpected journal suffix before restart')


def redrive_run(attempt, frame, dry, wet, timeout=5., *, build=BUILD):
    """Restore the local controller alone, using no plant or actuator calls.

    Spool the validated images once. Bounded memory, no second live read of
    the source journals and no PLC write until all input checks pass.
    """
    start = time.monotonic()
    counts = {'dry': 0, 'wet': 0}
    last = {'dry': 0, 'wet': 0}
    chain = hashlib.sha256()
    with tempfile.TemporaryFile() as cache:
        for channel, seq, regs, qw, ql in run_order(attempt, frame, build, stopped=True):
            record = channel.encode('ascii') + PACK[channel].pack(*regs, *qw, *ql)
            cache.write(record)
            chain.update(record)
            counts[channel] += 1
        require(counts == {'dry': 5 * (frame // 12), 'wet': JOIN - 1 + frame // 12},
                'Unexpected PLC image counts')
        cache.seek(0)
        require(dry.read(plc_restart.DRY_ACK, 1) == wet.read(plc_restart.WET_ACK, 1) == [0],
                'Restart requires a fresh simulator PLC')
        for _ in range(sum(counts.values())):
            channel = cache.read(3).decode('ascii')
            fmt = PACK[channel]
            record = fmt.unpack(cache.read(fmt.size))
            ni, nq, _ = LAYOUT[channel]
            seq = record[0]
            drive, client = ((plc_restart.dry_drive, dry) if channel == 'dry'
                             else (plc_restart.wet_drive, wet))
            got = drive(client, list(record[:ni]), seq, timeout)
            if got != (list(record[ni:ni+nq]), list(record[ni+nq:])):
                raise RuntimeError(f'V3 PLC replay disagrees at {channel} sequence {seq}')
            last[channel] = seq
    return dict(attempt=str(attempt), frame=frame, re_driven=counts, last_sequence=last,
                mismatches=0, first_mismatch=None, wall_s=time.monotonic()-start,
                build_sha256=BUILD_HASH, verified_images_sha256=chain.hexdigest(),
                collector_observations=frame//12, physical_events_issued=0)
