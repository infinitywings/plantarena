"""Plant PLC restart and journal recovery (phase C3).

RetainPlantRuntime owns the official OpenPLC v4 runtime for the plant build. restart() stops it (graceful SIGTERM or a
SIGKILL crash) and starts it again in the same run directory. With retain=True the runtime's own file store is enabled;
that path is kept only as the record of the first C3 design: the pinned runtime restores every retained leaf through its
128-entry debug-write queue and drops the rest (dev_plc_restart_v2..v4), so it cannot restore the plant program. The C3
design (revised 17 November) therefore restarts the runtime from its initial values (retain=False, the C2 build
unchanged) and recovers by re-executing the journal.

PLCJournal is the driver's half. Every completed transaction of both Modbus channels is journaled in global order
(channel, sequence, written registers, output words). After a restart the PLC's acknowledgements say which prefix of
the journal its state reflects (none, for a runtime started from its initial values). recover() re-drives the rest of
the journal in order, with the original sequence numbers and registers, and requires every re-driven output image to
equal the journaled one bit for bit; an in-flight transaction (written, not yet read when the runtime died) is driven
last and its outputs returned. Each transaction therefore takes effect exactly once in the PLC state the run continues
from: none is lost (re-driven) and none is applied twice.

redrive_run() rebuilds the same global order from a closed-loop run's own records (its dry journal, its native line
rows and wet PLC trace) up to a macro frame and re-drives a fresh runtime to that frame: the PLC half of the coordinated
restart (C3-P2).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import struct
import subprocess
import time

from sim.materialflow import cell_plc, dry_io, dry_plc, wet_plc
from sim.materialflow.dry_plc import PlantPLCRuntime

RETAIN_CONF = 'enabled = true\npath = ./retain.bin\nflush_seconds = 1\n'
DRY_ACK, WET_ACK = 2048, wet_plc.QW_BASE
WET_PORT = 15206  # the plant build's wet channel (build_plant_plc.py)


class RetainPlantRuntime(PlantPLCRuntime):
    def __init__(self, build, run_dir, port=dry_plc.PORT, retain=False):
        super().__init__(build, run_dir, port)
        self.retain = retain

    def start(self, seed=None):
        """seed: a retained-state file (a coordinated checkpoint's copy) to start from instead of the initial values."""
        receipt = self.start_files()
        if seed:
            (self.dir / 'retain.bin').write_bytes(Path(seed).read_bytes())
            self.seed = {'path': str(seed), 'sha256': hashlib.sha256(Path(seed).read_bytes()).hexdigest()}
        self.starts = 0
        self.events = []
        self._launch('start')
        return receipt

    def start_files(self):
        receipt = json.loads((self.build / 'build_receipt.json').read_text())
        for record in receipt['files']:
            if hashlib.sha256((cell_plc.ROOT / record['path']).read_bytes()).hexdigest() != record['sha256']:
                raise RuntimeError('PLC build receipt mismatch: ' + record['path'])
        self.dir.mkdir(parents=True, exist_ok=False)
        (self.dir / 'build').mkdir()
        for lib in self.LIBS:
            (self.dir / 'build' / lib).write_bytes((self.build / 'build' / lib).read_bytes())
        for f in ('plugins.conf', 'build_receipt.json'):
            (self.dir / f).write_bytes((self.build / f).read_bytes())
        if self.retain:
            (self.dir / 'retain.conf').write_text(RETAIN_CONF)
        self.receipt = receipt
        return receipt

    def _retain_record(self):
        f = self.dir / 'retain.bin'
        if not f.exists():
            return None
        data = f.read_bytes()
        return {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(), 'mtime_ns': f.stat().st_mtime_ns}

    def _launch(self, why, attempts=3):
        """Start plc_main in the run directory. Ready means: the control socket reports RUNNING, the log says
        'PLC State: RUNNING', both Modbus ports accept a connection, and the process is still alive 0.5 s later.
        A start that dies before that is a startup failure (dev_plc_restart_v2: one runtime aborted while its
        plugins were loading); it is recorded and the runtime is started again, at most `attempts` times. A start
        that never ran cannot have written the retained-state file (the store saves only while running)."""
        failures = []
        for _ in range(attempts):
            event = self._launch_once(why)
            if event.get('ready'):
                event['startup_failures'] = failures
                self.events.append(event)
                (self.dir / f'ready_{self.starts}.json').write_text(json.dumps(event))
                return event
            failures.append(event)
            (self.dir / f'startup_failure_{self.starts}.json').write_text(json.dumps(event))
        raise RuntimeError(f'Official PLC did not start: {failures}')

    def _ports_open(self):
        for port in (self.port, WET_PORT):
            try:
                socket.create_connection(('127.0.0.1', port), timeout=1).close()
            except OSError:
                return False
        return True

    def _launch_once(self, why):
        if cell_plc.CONTROL_SOCKET.exists():
            probe = socket.socket(socket.AF_UNIX)
            try:
                probe.connect(str(cell_plc.CONTROL_SOCKET))
            except (ConnectionRefusedError, FileNotFoundError):
                pass
            else:
                raise RuntimeError('Another OpenPLC runtime owns this distro')
            finally:
                probe.close()
        cell_plc.CONTROL_SOCKET.parent.mkdir(parents=True, exist_ok=True)
        self.starts += 1
        logpath = self.dir / f'runtime_{self.starts}.log'
        self.log = logpath.open('w')
        retained = self._retain_record()
        t0 = time.monotonic()
        self.process = subprocess.Popen(
            [cell_plc.ROOT / 'external/openplc-runtime/build/plc_main', '--print-logs'], cwd=self.dir, stdout=self.log,
            stderr=subprocess.STDOUT, start_new_session=True,
            env=os.environ | {'LD_LIBRARY_PATH': '/opt/cps-modelica/python/cpython-3.13.13-linux-x86_64-gnu/lib',
                              'CPS_PLC_PORT': str(self.port)})
        event = {'start': self.starts, 'why': why, 'pid': self.process.pid, 'retained_file_at_start': retained, 'ready': False}
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and self.process.poll() is None:
            running = False
            status = socket.socket(socket.AF_UNIX)
            try:
                status.settimeout(1)
                status.connect(str(cell_plc.CONTROL_SOCKET))
                status.sendall(b'STATUS\n')
                running = b'STATUS:RUNNING' in status.recv(1024)
            except OSError:
                pass
            finally:
                status.close()
            if running and 'PLC State: RUNNING' in logpath.read_text(errors='replace') and self._ports_open():
                time.sleep(.5)
                if self.process.poll() is None:
                    event.update(ready=True, ready_wall_s=time.monotonic() - t0)
                    return event
            time.sleep(.05)
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGKILL)
        event['exit_code'] = self.process.wait(timeout=30)
        self.log.close()
        event['log_tail'] = logpath.read_text(errors='replace')[-400:]
        return event

    def checkpoint(self, path):
        """Copy the retained-state file as it is now (the caller has kept the PLC idle for >= 2 flush periods)."""
        data = (self.dir / 'retain.bin').read_bytes()
        Path(path).write_bytes(data)
        return {'path': str(path), 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}

    def restart(self, mode):
        """mode 'stop': SIGTERM and wait (the runtime flushes its store); 'kill': SIGKILL of the runtime's process group."""
        if mode not in ('stop', 'kill'):
            raise ValueError('restart mode must be stop or kill')
        t0 = time.monotonic()
        if mode == 'stop':
            self.process.terminate()
        else:
            os.killpg(self.process.pid, signal.SIGKILL)
        code = self.process.wait(timeout=30)
        self.log.close()
        down = {'mode': mode, 'exit_code': code, 'down_wall_s': time.monotonic() - t0, 'retained_file_after_exit': self._retain_record()}
        event = self._launch('restart_' + mode)
        event.update(down)
        return event

    def stop(self):
        code_ = None
        if self.process:
            if self.process.poll() is None:
                self.process.terminate()
                self.process.wait(timeout=20)
            code_ = self.process.returncode
            self.log.close()
        (self.dir / 'exit.json').write_text(json.dumps({'runtime_exit': code_, 'starts': getattr(self, 'starts', 0),
                                                        'events': getattr(self, 'events', [])}))
        return code_


def dry_drive(client, regs, seq, timeout=5.):
    """Write a dry image with an explicit sequence (data first, Req last) and return its output words."""
    for start in range(1, dry_io.N_IW, 123):
        client.write(start, regs[start:min(start + 123, dry_io.N_IW)])
    for start in range(dry_io.N_IW, len(regs), 120):
        client.write(start, regs[start:min(start + 120, len(regs))])
    client.write(0, [seq])
    return dry_collect(client, seq, timeout)


def dry_collect(client, seq, timeout=5.):
    deadline = time.monotonic() + timeout
    while client.read(DRY_ACK, 1)[0] != seq:
        if time.monotonic() >= deadline:
            raise TimeoutError('dry channel did not acknowledge')
        time.sleep(.0005)
    qw = []
    for start in range(0, dry_io.N_QW, 125):
        qw += client.read(2048 + start, min(125, dry_io.N_QW - start))
    raw = []
    for start in range(0, 4 * dry_io.N_QL, 124):
        raw += client.read(4096 + start, min(124, 4 * dry_io.N_QL - start))
    ql = [struct.unpack('>q', struct.pack('>4H', *raw[4 * i:4 * i + 4]))[0] for i in range(dry_io.N_QL)]
    return qw, ql


def wet_drive(client, regs, seq, timeout=5.):
    if regs[0] != seq:
        raise ValueError('wet image carries a different sequence')
    client.write_image(regs)
    return wet_collect(client, seq, timeout)


def wet_collect(client, seq, timeout=5.):
    # S1 W5: the client's own image sizes (a WetPLCClient reads the plan P image unless built with release_hold or
    # planned_stop; any other client object gets the plan P sizes as before)
    n_qw, n_ql = getattr(client, 'n_qw', wet_plc.N_QW), getattr(client, 'n_ql', wet_plc.N_QL)
    deadline = time.monotonic() + timeout
    while True:
        qw = client.read(wet_plc.QW_BASE, n_qw)
        if qw[0] == seq:
            break
        if time.monotonic() >= deadline:
            raise TimeoutError('wet channel did not acknowledge')
        time.sleep(.0005)
    return qw, wet_plc._words(client.read(wet_plc.QL_BASE, 4 * n_ql))


class PLCJournal:
    def __init__(self, path=None):
        self.entries = []
        self.stream = Path(path).open('x', buffering=1) if path else None
        self.recoveries = []

    def record(self, channel, seq, regs, qw, ql):
        self.entries.append((channel, seq, list(regs), list(qw), list(ql)))
        if self.stream:
            self.stream.write(json.dumps({'n': len(self.entries), 'channel': channel, 'seq': seq}, separators=(',', ':')) + '\n')

    def _prefix(self, channel, ack):
        """Journal length after the entry of this channel with sequence ack (0 when the channel has none yet)."""
        if ack == 0:
            return 0
        for i in range(len(self.entries) - 1, -1, -1):
            if self.entries[i][0] == channel and self.entries[i][1] == ack:
                return i + 1
        raise RuntimeError(f'retained {channel} acknowledgement {ack} is not in the journal')

    def recover(self, dry, wet, inflight=None, timeout=5.):
        """dry, wet: freshly connected clients. inflight: (channel, seq, regs) written but unread at the crash."""
        t0 = time.monotonic()
        acks = {'dry': dry.read(DRY_ACK, 1)[0], 'wet': wet.read(WET_ACK, 1)[0]}
        applied = bool(inflight) and acks[inflight[0]] == inflight[1]
        ends = {c: len(self.entries) if applied and c == inflight[0] else self._prefix(c, a) for c, a in acks.items()}
        g = max(ends.values())
        lo = min(ends, key=ends.get)
        if any(e[0] == lo for e in self.entries[ends[lo]:g]):
            raise RuntimeError(f'retained acknowledgements are not one journal prefix: {acks}')
        mismatches = 0
        for channel, seq, regs, qw, ql in self.entries[g:]:
            got = (dry_drive if channel == 'dry' else wet_drive)(dry if channel == 'dry' else wet, regs, seq, timeout)
            mismatches += got != (qw, ql)
        result = None
        inflight_applied = None
        if inflight:
            channel, seq, regs = inflight
            client = dry if channel == 'dry' else wet
            inflight_applied = applied
            if applied:
                result = (dry_collect if channel == 'dry' else wet_collect)(client, seq, timeout)
            else:
                result = (dry_drive if channel == 'dry' else wet_drive)(client, regs, seq, timeout)
        report = {'retained_acks': acks, 'journal_length': len(self.entries), 'retained_prefix': g,
                  're_driven': len(self.entries) - g, 're_driven_mismatches': mismatches,
                  'inflight': None if not inflight else {'channel': inflight[0], 'seq': inflight[1], 'already_applied': inflight_applied},
                  'recover_wall_s': time.monotonic() - t0}
        self.recoveries.append(report)
        if mismatches:
            raise RuntimeError(f'PLC recovery re-drive differs from the journal: {report}')
        return report, result


def run_order(attempt, frame):
    """The global PLC transaction order of a closed-loop run up to macro frame `frame` (the cycle's order: wet ticks
    1 .. join-1, then the dry journal in file order with the wet transaction of macro step i, tick join+i-1, just before
    the S transaction of frame 12*i). Yields ('wet', seq, regs, qw, ql) / ('dry', seq, regs, qw, ql)."""
    import csv
    from sim.materialflow.line_channels import thermal_line_spec
    attempt = Path(attempt)
    m = json.loads((attempt / 'manifest.json').read_text())
    nl = m['plan']['native_line']
    jt = json.loads((attempt / 'native_line/join.json').read_text())['join_tick']
    lines = nl.get('lines') or [{'program': nl['program'], 'start_s': nl['start_s']}]
    _, hw = thermal_line_spec(len(lines), cip=True, filling=True, steady_local=nl.get('steady_local', False))
    public = list(dict.fromkeys(hw['public_controller_channels'] + ['hot.reservoirTemperature', 'cold.reservoirTemperature']))
    cfg = wet_plc.config({'n_lines': len(lines), 'lines': lines, 'purge': False})
    # Stream the joined prefix. A 3-hour campaign cannot keep hundreds of
    # thousands of full 388-column rows and I/O images resident at once.
    with (attempt / 'native_line/wet_plc_trace.jsonl').open() as wet, \
            (attempt / 'native_line/line_res.csv').open(newline='') as source, \
            (attempt / 'dry_plc_journal.jsonl').open() as dry:
        rows = csv.DictReader(source)
        next(rows)
        def wet_entry(tick):
            raw=wet.readline()
            row=next(rows,None)
            if not raw or row is None:raise ValueError(f'Incomplete wet journal at {tick}')
            t=json.loads(raw)
            if t['tick']!=tick or abs(float(row['time'])-tick*.1)>1e-6 or t['seq']!=(tick-1)%65535+1:
                raise ValueError(f'Out-of-order wet journal at {tick}')
            regs=wet_plc.input_image(t['seq'],tick,cfg,{k:float(row[k]) for k in public})
            if m['plan'].get('planned_stop') and regs!=t.get('written'):
                raise ValueError(f'Wet input evidence differs at tick {tick}')
            return ('wet',t['seq'],regs,t['qw'],t['ql'])
        for tick in range(1, jt):
            yield wet_entry(tick)
        step=0
        for index,raw in enumerate(dry):
            r=json.loads(raw)
            if r['frame']>frame:break
            if r['seq']!=index%65535+1:raise ValueError('Out-of-order dry journal')
            if r['block']=='S':
                step+=1
                if r['frame']!=12*step:raise ValueError('Dry journal macro frame mismatch')
                yield wet_entry(jt+step-1)
            yield ('dry',r['seq'],[r['seq']]+list(r['written'][1:]),r['qw'],r['ql'])
        if frame!=12*step:raise ValueError('Incomplete dry journal prefix')


def redrive_run(attempt, frame, dry, wet, timeout=5.):
    """Re-drive a fresh runtime with a run's transactions up to `frame`; every output must equal the record."""
    t0 = time.monotonic()
    n = {'dry': 0, 'wet': 0}
    mismatches = 0
    last = {'dry': 0, 'wet': 0}
    first = None
    for channel, seq, regs, qw, ql in run_order(attempt, frame):
        got = (dry_drive if channel == 'dry' else wet_drive)(dry if channel == 'dry' else wet, regs, seq, timeout)
        if got != (qw, ql):
            mismatches += 1
            first = first or {'channel': channel, 'seq': seq}
        n[channel] += 1
        last[channel] = seq
    report = {'attempt': str(attempt), 'frame': frame, 're_driven': n, 'last_sequence': last, 'mismatches': mismatches,
              'first_mismatch': first, 'wall_s': time.monotonic() - t0}
    if mismatches:
        raise RuntimeError(f'PLC re-drive differs from the run record: {report}')
    return report
