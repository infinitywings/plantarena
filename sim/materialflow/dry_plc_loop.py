"""Closed-loop dry-line PLC for the native cycle driver (sub-phase R4c).

Three transaction blocks, served where the driver stepped the Python controllers:
- `scan_k` after both cappers' instruments are read (0.05 s): capper commands;
- `scan_c` in the handling scan (0.05 s): outbound zone commands, then the cell's handling and Q502 commands and its
  messages (handled inside the PLC; the twin's endpoint replies are logged);
- `scan_s` in the macro scan (0.1 s): inbound zone commands, filler commands and the feed interlock.
Every command reaching the plant is decoded from the PLC. The twin witness (dry_plc.DryTwin) is fed the same quantized
image; any output mismatch, rebuilt-command mismatch, echo error or safe latch raises DryPLCDivergence and the driver
ends the run with failure.json. The twin's controller objects serve the driver's Python-format logs.
Declared: belt speed targets reach the plant as their 2^-40 decoded value (for example 0.04 m/s within 1e-13).

Phase C3 (coordinated restart; journal=True): every transaction is also written line-buffered to dry_plc_journal.jsonl
(crash-safe). With redrive={'attempt': <checkpoint run>, 'frame': F} the owner re-drives a fresh runtime with that run's
PLC transactions (both channels, the cycle's order) up to frame F before READY (sim.materialflow.plc_restart), and the
PLC's dry acknowledgement must then equal the journal's last sequence up to F. With replay={'journal': <checkpoint run's
journal>, 'until_frame': F} every transaction up to frame F is served from the journal: the image the driver builds must
equal the journaled registers bit for bit, and the journaled outputs are returned. From frame F + 1 on it is live.

S1 W5 (docs/scenarios/S1_W5_PLANNED_STOP_20261204_EN.md): when the manifest's plan declares planned_stop, the driver's
planned_stop.Schedule writes the stop and resume words into block C and reads only the PLC's PStopState back; a stop
or resume not reported within stop_timeout_s raises planned_stop.PlannedStopTimeout. In plant mode the twin's wet flags
(pstop_wet) are the PLC's PStopWet word of the same dry transaction: the status lines write the value the block-C
transition read (the wet statements run after the dry part in a program cycle). The wet held condition itself is checked
in the wet channel.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace

from sim.materialflow import cell_plc, dry_io, dry_plc, planned_stop
from sim.materialflow.cell_plc_loop import _wsl_path
from sim.materialflow.wsl_stdio_relay import DEFAULT_DISTRO, WSL_PYTHON, WslRelaySocket

ROOT = Path(__file__).resolve().parents[2]


class DryPLCDivergence(RuntimeError):
    pass


class DryPLCLoop:
    def __init__(self, build, output, manifest, plant=False, journal=False, redrive=None, replay=None):
        self.journaled, self.redrive, self.replay_cfg = journal, redrive, replay
        self.replay_rows, self.replayed = [], 0
        self.plant = plant  # phase C1: the plant program; its dry part is generated as R4's and its plan hashes must match
        constants = json.loads((ROOT / 'plc/dry_line/plan_constants.json').read_text())
        if plant:
            pc = json.loads((ROOT / 'plc/plant/plan_constants.json').read_text())
            dc = constants
            if pc['plan_sha256'] != dc['plan_sha256'] or pc['order_count'] != dc['order_count']:
                raise ValueError('Plant PLC constants differ from the dry-line constants')
            # Gate C: a plant build generated for its own manifest (plc/plant_gc) carries its own plan constants; the
            # build receipt names them. C1/C2 builds name constants equal to the dry line's, so nothing changes for them.
            own = [r['path'] for r in json.loads((Path(build) / 'build_receipt.json').read_text())['files']
                   if Path(r['path']).parent.name=='plant_gc' and Path(r['path']).name=='plan_constants.json']
            if own:
                constants = json.loads((ROOT / own[0]).read_text())
        strip = lambda plan: {k: v for k, v in plan.items() if k not in ('maximum_simulation_s', 'maximum_wall_s')}
        actual = {k: cell_plc_hash(strip(manifest[k]) if k == 'plan' else manifest[k]) for k in constants['plan_sha256']}
        if actual != constants['plan_sha256'] or manifest['order_count'] != constants['order_count']:
            raise ValueError('Dry-line plans differ from the PLC build constants')
        self.build = Path(build).resolve()
        self.receipt = json.loads((self.build / 'build_receipt.json').read_text())
        for record in self.receipt['files']:
            if hashlib.sha256((ROOT / record['path']).read_bytes()).hexdigest() != record['sha256']:
                raise ValueError('PLC build receipt mismatch: ' + record['path'])
        self.output = Path(output)
        self.m = manifest
        self.layout = dry_plc.Layout(constants)
        self.twin = dry_plc.DryTwin(manifest, self.layout)
        self.lane_view = SimpleNamespace(lane=None)
        self.last_qw = [0] * cell_plc.N_QW
        self.owner = self.client = self.log = None
        self.stats = {'transactions': {'K': 0, 'C': 0, 'S': 0}, 'mismatched': 0, 'echo_errors': 0, 'safe_latches': 0,
                      'exchange_wall_s': 0., 'max_exchange_ms': 0.}
        self.divergence = None
        # S1 W1: boundary collection (outbound plan with boundary_collection). The driver sets collection_paused (the
        # OColPause word of the next block C); the PLC issues the collection requests (OColReq), read back below.
        self.collection_paused = False
        self.collect_codes = [0, 0]
        self.confirmed_exits = 0
        self.fill_requests = {'A': None, 'B': None}
        # S1 W4: identity slots. A body placed at a lane's boundary by the external supplier is bound to a slot by the
        # IdBind word of the next block S; a body exchanged out of the testbed frees its slot by the IdExit word of the
        # next block C. Each is written once.
        self.pending_binds = {}
        self.pending_exit = None
        # S1 W5: the planned-stop schedule (opt-in by the plan key)
        key = planned_stop.from_plan(manifest['plan'])
        self.pstop_schedule = planned_stop.Schedule(key) if key is not None else None
        self.pstop_events = []
        self.stop_restart = None
        self.last_stop_state = planned_stop.RUN
        self.wet_flags = 2

    def bind_entry(self, lane, item):
        """Queue the boundary binding of `item` entering at `lane` (A/B) for the next block S."""
        if lane not in dry_plc.LANES or lane in self.pending_binds:
            raise ValueError(f'One boundary binding per lane and block S: {lane} {item}')
        self.pending_binds[lane] = item

    def exit_body(self, item):
        """Queue the exit of `item` (exchanged out of the testbed) for the next block C."""
        if self.pending_exit is not None:
            raise ValueError('One exit per block C')
        self.pending_exit = item

    def collection_requests(self):
        """The PLC's boundary collection requests (one per route at most), as OutboundControl.collection_requests rows.

        The items come from the PLC's last OColReq words; the timing fields from the twin, which equals the PLC on every
        compared word or the loop has already diverged."""
        rows = {r['route']: r for r in self.twin.outbound.collection_requests()}
        out = []
        for route, code in zip(('GOOD', 'REJECT'), self.collect_codes):
            if code:
                item = cell_plc.item_name(code)
                row = rows.get(route)
                if row is None or row['item_id'] != item:
                    raise DryPLCDivergence(json.dumps({'collection_request_mismatch': True, 'route': route, 'plc_item': item}))
                out.append(dict(row))
        return out

    def start(self):
        self._connect(self.output/'dry_plc_runtime',self.redrive)
        self.log = gzip.open(self.output / 'dry_plc_trace.jsonl.gz', 'wt', encoding='utf-8', compresslevel=1)
        self.journal = (self.output / 'dry_plc_journal.jsonl').open('x', buffering=1) if self.journaled else None
        if self.replay_cfg:
            F = self.replay_cfg['until_frame']
            for raw in Path(self.replay_cfg['journal']).open():
                r = json.loads(raw)
                if r['frame'] > F:break
                self.replay_rows.append(r)
            ack = self.client.read(2048, 1)[0]
            self.ready['restored_dry_ack'] = ack
            self.ready['journal_last_seq'] = self.replay_rows[-1]['seq']
            if ack != self.replay_rows[-1]['seq']:
                raise RuntimeError(f"Restored PLC dry acknowledgement {ack} differs from the journal at frame {F}")
        return self.ready

    def _connect(self,run_dir,redrive):
        native = os.name != 'nt'
        cmd = [WSL_PYTHON] if native else ['wsl.exe', '-d', DEFAULT_DISTRO, '--cd', _wsl_path(ROOT), '--', WSL_PYTHON]
        cmd += ['-u', 'setup/own_dry_plc.py', '--build', _wsl_path(self.build), '--run-dir', _wsl_path(run_dir)] + (['--plant'] if self.plant else [])
        if redrive:
            cmd += ['--redrive-from', _wsl_path(Path(redrive['attempt']).resolve()), '--redrive-frame', str(redrive['frame'])]
        self.owner_err = (self.output / 'dry_plc_owner_stderr.txt').open('ab')
        self.owner = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.owner_err,
                                      creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        line = b''
        while True:
            raw = self.owner.stdout.readline()
            if not raw:
                break
            line = raw.replace(b'\x00', b'').strip()
            if line.startswith(b'READY '):
                break
        if not line.startswith(b'READY '):
            raise RuntimeError(f'Dry PLC owner did not report READY: {line!r}')
        self.ready = json.loads(line[6:])
        relay = None if native else WslRelaySocket(dry_plc.PORT, _wsl_path(ROOT))
        self.client = dry_plc.DryPLCClient(dry_plc.PORT, relay=relay)

    def restart_at_stop(self,wet,frame,tick):
        sched=self.pstop_schedule
        if not sched or self.stop_restart or sched.stopped_at is None or tick<sched.stopped_at+300:
            return
        if self.last_stop_state!=planned_stop.STOPPED or self.twin.pstop['mask'] or not self.journal:
            raise RuntimeError('Restart requires quiescent STOPPED state and a journal')
        before=wet.plc_connection(False)
        self.journal.flush()
        self.log.flush()
        seq=self.client.sequence
        self.client.close()
        self.owner.stdin.close()
        self.owner.wait(timeout=60)
        tail=self.owner.stdout.read().decode(errors='replace').replace(chr(0),'').strip()
        self.owner_err.close()
        if self.owner.returncode or json.loads(tail.splitlines()[-1])['runtime_exit']!=0:
            raise RuntimeError('Previous simulation PLC did not close cleanly: '+tail[-250:])
        prior=self.ready
        self._connect(self.output/'dry_plc_restart',{'attempt':self.output,'frame':frame})
        report=self.ready['redrive']
        if (report['mismatches'] or report['last_sequence']!={'dry':seq,'wet':before['seq']}
                or report['re_driven']!={'dry':sum(self.stats['transactions'].values()),'wet':before['tick']-1}
                or self.client.read(2048,1)[0]!=seq):
            raise RuntimeError('Restart did not reproduce the exact committed prefix')
        self.client.sequence=seq
        after=wet.plc_connection(True)
        if after!={**before,'connected':True}:raise RuntimeError('Native clock changed during restart')
        self.stop_restart={'frame':frame,'tick':tick,'before':before,'after':after,
                           'initial':prior,'restored':self.ready,'state_before':self.last_stop_state}
        (self.output/'planned_stop_restart.json').write_text(json.dumps(self.stop_restart,indent=2))

    def checkpoint(self):
        """C3: the PLC half of a coordinated checkpoint is the journal itself; record where it stands."""
        self.journal.flush()
        return {'mode': 'journal', 'dry_sequence': self.client.sequence, 'dry_transactions': dict(self.stats['transactions'])}

    def _exchange(self, frame, block, values, run_twin, rebuilt_check):
        if self.divergence:
            raise DryPLCDivergence(self.divergence)
        t0 = time.perf_counter()
        replayed = self.replayed < len(self.replay_rows)
        if replayed:
            rec = self.replay_rows[self.replayed]
            self.replayed += 1
            words, lints = dry_io.pack_inputs({**values, 'Req': [0]})
            regs = dry_io.registers(words, lints)
            if (rec['frame'], rec['block']) != (frame, block) or rec['written'] != regs:
                self.divergence = json.dumps({'replay_divergence': True, 'frame': frame, 'block': block,
                                              'journal': [rec['frame'], rec['block']], 'registers_equal': rec['written'] == regs})
                raise DryPLCDivergence(self.divergence)
            qw, ql = rec['qw'], rec['ql']
            o = dry_io.unpack_outputs(qw, ql)
            self.client.sequence = rec['seq']
        else:
            o, qw, ql, regs = self.client.exchange(values)
        ms = (time.perf_counter() - t0) * 1e3
        s = self.stats
        s['transactions'][block] += 1
        s['exchange_wall_s'] += ms / 1e3
        s['max_exchange_ms'] = max(s['max_exchange_ms'], ms)
        fault = self.twin.admit(values)  # S1 W4: the PLC's identity gate, before any controller step
        if fault:
            self.divergence = json.dumps({'frame': frame, 'block': block, 'identity_fault': dry_plc.ID_FAULTS[fault[0]],
                                          'value': fault[1], 'plc_id_fault': [o['IdFault'][0], o['IdFaultCode'][0]],
                                          'safe_latched': o['SafeLatched'][0]})
            # Retain the rejected input separately. It was never a successful journal entry.
            try:
                with (self.output / 'identity_refusal.json').open('x') as report:
                    json.dump(dict(fault=json.loads(self.divergence), seq=self.client.sequence,
                                   tick=values['Tick'][0], written=regs, qw=qw, ql=ql), report, default=str)
            except OSError as exc:
                self.divergence += ' (refusal snapshot failed: ' + repr(exc) + ')'
            raise DryPLCDivergence(self.divergence)
        if self.plant and self.twin.pstop is not None:  # S1 W5: the wet flags this transaction's block C read
            self.twin.pstop_wet = o['PStopWet'][0]
        result = run_twin()
        diff = dry_plc.compare(o, dry_plc.encode(self.twin))
        echo_ok = o['TickEcho'][0] == values['Tick'][0] and o['BlockEcho'][0] == values['Block'][0] and o['Ack'][0] == self.client.sequence
        decoded, rebuilt_ok = rebuilt_check(o, result)
        s['mismatched'] += bool(diff) or not rebuilt_ok
        s['echo_errors'] += not echo_ok
        s['safe_latches'] += bool(o['SafeLatched'][0])
        row = {'frame': frame, 'block': block, 'tick': values['Tick'][0], 'seq': self.client.sequence,
               'written': regs, 'qw': qw, 'ql': ql, 'exchange_ms': round(ms, 3), 'mismatch': sorted(diff),
               'rebuilt_ok': rebuilt_ok, 'decoded': decoded}
        if replayed:
            row['replayed'] = True
        line = json.dumps(row, separators=(',', ':'), default=str) + '\n'
        self.log.write(line)
        if self.journal:
            self.journal.write(line)
        if diff or not rebuilt_ok or not echo_ok or o['SafeLatched'][0]:
            self.divergence = json.dumps({'frame': frame, 'block': block, 'diff': {k: [v[0][:20], v[1][:20]] for k, v in diff.items()},
                                          'rebuilt_ok': rebuilt_ok, 'echo_ok': echo_ok, 'safe_latched': o['SafeLatched'][0],
                                          'clock_fault': o['ClockFault'][0]}, default=str)
            raise DryPLCDivergence(self.divergence)
        return o, decoded

    # ---- block K
    def scan_k(self, frame, tick, raw, exit_blocked):
        values = dry_plc.block_k(tick, raw, exit_blocked)

        def check(o, twin_cmds):
            out = {}
            for i, L in enumerate(dry_plc.LANES):
                b = o['KCmd'][i]
                cmd = {n: bool(b >> j & 1) for j, n in enumerate(dry_plc.CAP_CMD)}
                cmd['pusher_position'] = dry_plc.PUSHER[o['KPusher'][i] - 1]
                out[L] = {k: cmd[k] for k in ('hold', 'guides_close', 'body_stop_down', 'source_stop_down', 'pusher_down',
                                              'pusher_position', 'fingers_out', 'head_down', 'creep', 'source_belt', 'departure')}
            return out, all(out[L] == twin_cmds[L] for L in dry_plc.LANES)
        _, cmds = self._exchange(frame, 'K', values, lambda: dict(self.twin.scan_k(tick, *dry_plc.view_k(values))), check)
        return cmds

    # ---- block C
    def scan_c(self, frame, tick, hi, proof_image, entries, out_images, cands):
        sched = self.pstop_schedule
        values = dry_plc.block_c(tick, hi, proof_image, entries, out_images, cands, self.layout,
                                 collection_paused=self.collection_paused, exit_item=self.pending_exit,
                                 planned_stop=sched.words(tick) if sched else None)
        self.pending_exit = None

        def check(o, result):
            command, proof_command, inbound, outbound = result
            qw = [0, 0, 0] + list(o['CellQ'])
            ql = [tick] + list(o['CellL'])
            cmd, proof, in_rebuilt, out_rebuilt = cell_plc.commands(cell_plc.decode(qw, ql), tick, self.m['q502_proof_plan'])
            quantized = {**proof_command,
                         'gantry_y_target_m': cell_plc.dequantize(cell_plc.out_fixed(proof_command['gantry_y_target_m'])),
                         'pull_target_N': cell_plc.dequantize(cell_plc.out_fixed(proof_command['pull_target_N']))}
            # r4c_v1: the request's gross mass leaves the PLC image as 2^-40 fixed point; the twin's message carries the
            # weigher's exact mean (the PLC's own endpoint used the exact value internally). Compare it quantized.
            outbound_q = [{**msg, 'payload': {**msg['payload'], 'gross_kg': cell_plc.dequantize(cell_plc.out_fixed(msg['payload']['gross_kg']))}}
                          for msg in outbound]
            ok = cmd == command and proof == quantized and in_rebuilt == inbound and out_rebuilt == outbound_q
            belts = {z: cell_plc.dequantize(o['OCmd'][k]) for k, z in enumerate(self.layout.outbound)}
            self.collect_codes = list(o['OColReq'])
            self.confirmed_exits = int(o['OShipped'][0])
            self.last_qw = qw
            self.lane_view.lane = cell_plc.name(cell_plc.LANES, qw[cell_plc.QW_FIELDS.index('load_lane')])
            return {'command': cmd, 'proof': proof, 'inbound': in_rebuilt, 'outbound': out_rebuilt, 'belts': belts}, ok
        o, d = self._exchange(frame, 'C', values, lambda: self.twin.scan_c(tick, *dry_plc.view_c(values, self.layout),
                                                                            pstop=dry_plc.view_pstop(values)), check)
        if sched:
            self.last_stop_state=o['PStopState'][0]
            try:
                sched.observe(tick, o['PStopState'][0])
            finally:  # issued / stopped / resumed / timeout, tagged with the driver frame
                self.pstop_events += [{**e, 'frame': frame} for e in sched.events[len(self.pstop_events):]]
        return d

    # ---- block S
    def scan_s(self, frame, tick, images, fill, weigh, pick_clear):
        values = dry_plc.block_s(tick, images, fill, weigh, pick_clear, self.layout, binds=self.pending_binds)
        self.pending_binds = {}

        def check(o, result):
            _, fill_cmd, feed = result
            out = {'belts': {z: cell_plc.dequantize(o['SCmd'][k]) for k, z in enumerate(self.layout.inbound)}, 'fill': {}, 'feed': {}}
            ok = True
            for i, L in enumerate(dry_plc.LANES):
                b = o['FCmd'][i]
                cmd = {'clamp_close': bool(b & 1), 'nozzle_lower': bool(b & 2), 'valve': float(bool(b & 4)), 'departure': bool(b & 8)}
                out['fill'][L] = cmd
                out['feed'][L] = float(bool(b & 16))
                ok &= cmd == fill_cmd[L] and out['feed'][L] == feed[L]
            return out, ok
        image, d = self._exchange(frame, 'S', values, lambda: self.twin.scan_s(tick, *dry_plc.view_s(values, self.layout)), check)
        self.fill_requests = {lane: cell_plc.item_name(image['FCItem'][i]) if image['FCmd'][i] & 16 else None
                              for i, lane in enumerate(dry_plc.LANES)}
        return d

    def close(self):
        s = self.stats
        n = sum(s['transactions'].values())
        summary = {'build': str(self.build), 'build_receipt': self.receipt, 'ready': getattr(self, 'ready', None), **s,
                   'mean_exchange_ms': round(s['exchange_wall_s'] / max(n, 1) * 1e3, 3), 'divergence': self.divergence}
        summary['replayed_transactions'] = self.replayed
        if self.pstop_schedule:
            summary['planned_stop'] = {**self.pstop_schedule.record(), 'events': self.pstop_events}
        if self.log:
            self.log.close()
        if getattr(self, 'journal', None):
            self.journal.close()
        if self.client:
            try:
                self.client.close()
            except OSError:
                pass
        if self.owner:
            try:
                self.owner.stdin.close()
                rest = self.owner.stdout.read().decode(errors='replace')
                self.owner.wait(timeout=60)
                summary['owner_exit'] = self.owner.returncode
                summary['owner_tail'] = rest.replace('\x00', '')[-2000:]
                self.owner_err.close()
            except Exception as exc:
                summary['owner_close_error'] = repr(exc)
        (self.output / 'dry_plc_summary.json').write_text(json.dumps(summary, indent=2, default=str))
        return summary


def cell_plc_hash(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
