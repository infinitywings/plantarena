"""Own the dry-line OpenPLC runtime for one closed-loop run (sub-phase R4c); runs inside the CPS WSL distro.

Starts the official runtime from the build in a fresh run directory, prints `READY <json>` and holds it until its
standard input closes (the cycle process ended, normally or not), then stops it and prints its exit code.
Phase C3 (--retain): the C3 plant build with the runtime's retain file store (sim/materialflow/plc_restart.py), optionally
seeded from a coordinated checkpoint (--retain-from); a stdin line `CHECKPOINT <path>` copies the retained-state file
and answers `CHECKPOINTED <json>`. (First C3 design; the pinned runtime cannot restore this program's retained state.)
Phase C3, revised (--redrive-from RUN --redrive-frame F): before READY, the fresh runtime is re-driven with RUN's own
PLC transactions up to macro frame F in the cycle's order (sim.materialflow.plc_restart.redrive_run); every output must
equal RUN's record. READY then carries the re-drive report.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.materialflow.dry_plc import DryPLCRuntime, PlantPLCRuntime  # noqa: E402


def redrive(a):
    from sim.materialflow import dry_plc, wet_plc
    from sim.materialflow.plc_restart import redrive_run
    manifest = json.loads((a.redrive_from / 'manifest.json').read_text())
    plan = manifest['plan']
    options = {}
    if 's1_collector' in manifest:
        if not a.plant or a.retain or manifest['s1_collector']['version'] != 3:
            raise ValueError('Expected S1 V3 simulator plant without retention')
        from sim.materialflow.collector_redrive import redrive_run
        options['build'] = a.build
    with closing(dry_plc.DryPLCClient()) as dry, closing(wet_plc.WetPLCClient(
            port=15206, release_hold=bool(plan['native_line'].get('release_hold')),
            planned_stop=bool(plan.get('planned_stop')))) as wet:
        return redrive_run(a.redrive_from, a.redrive_frame, dry, wet, **options)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--build', type=Path, required=True)
    p.add_argument('--run-dir', type=Path, required=True)
    p.add_argument('--plant', action='store_true', help='phase C1: the plant program (dry + wet channels)')
    p.add_argument('--retain', action='store_true', help='phase C3: retained state, file store, CHECKPOINT command')
    p.add_argument('--retain-from', type=Path, help='phase C3: start from this retained-state file')
    p.add_argument('--redrive-from', type=Path, help='phase C3: re-drive this run attempt folder ...')
    p.add_argument('--redrive-frame', type=int, help='... up to this macro frame, before READY')
    a = p.parse_args()
    if a.retain:
        from sim.materialflow.plc_restart import RetainPlantRuntime
        runtime = RetainPlantRuntime(a.build, a.run_dir)
        receipt = runtime.start(seed=a.retain_from)
    else:
        runtime = (PlantPLCRuntime if a.plant else DryPLCRuntime)(a.build, a.run_dir)
        receipt = runtime.start()
    try:
        ready = {'pid': runtime.process.pid, 'runtime_revision': receipt['runtime_revision'], 'run_dir': str(a.run_dir)}
        if a.redrive_from:
            ready['redrive'] = redrive(a)
        print('READY ' + json.dumps(ready), flush=True)
        for line in sys.stdin:
            if a.retain and line.startswith('CHECKPOINT '):
                print('CHECKPOINTED ' + json.dumps(runtime.checkpoint(Path(line.split(' ', 1)[1].strip()))), flush=True)
    finally:
        code = runtime.stop()
        print(json.dumps({'runtime_exit': code}), flush=True)


if __name__ == '__main__':
    main()
