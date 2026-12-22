"""Repeat the isolated live coupling with an independent high-resolution RPC clock.

The original coarse Windows dispatch records remain intact. The nested RPC interval
covers send, wait, response and flush at the simulation-owner boundary.
"""
import argparse
import os
from pathlib import Path
import sys
import time
import traceback

import run_s1_live_prime as live

ROOT = live.ROOT
sha, read, write, require = live.sha, live.read, live.write, live.require
FIRST = ROOT/'outputs/plantarena_diag_20261221/live01'
HISTORICAL = '68ed53cb16b371288957aa9b84dadc0149ca67aeafaa4c4dafbb087540484953'


class MeteredOwner(live.Owner):
    def __init__(self,plan,dest,meter):
        self.meter = meter
        super().__init__(plan,dest)

    def call(self,operation,payload=None,timeout=30):
        begin = time.perf_counter_ns()
        try:
            return super().call(operation,payload,timeout)
        finally:
            end = time.perf_counter_ns()
            self.meter.write(live.json.dumps(dict(sequence=self.sequence,operation=operation,
                                                  begin_ns=begin,end_ns=end))+'\n')
            require(0<begin<end,'Insufficient RPC wall resolution')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    dest = parser.parse_args().output.resolve()
    require(dest.is_relative_to(ROOT/'outputs') and not dest.exists(),'Fresh output only')
    require(sha(FIRST/'protocol.json')==HISTORICAL,'Historical protocol changed')
    protocol = read(FIRST/'protocol.json')
    cfg = protocol['config']
    require(all(sha(ROOT/n)==h for n,h in protocol['sources'].items()),'Dependency drift')
    require(sha(live.ORIGINAL/'scene.usda')==live.SCENE and sha(ROOT/cfg['geometry'])==cfg['geometry_sha256'],
            'Station geometry drift')
    plan = live.wet.check_inputs(read(live.wet.CFG))
    info = time.get_clock_info('perf_counter')
    require(info.monotonic and not info.adjustable and info.resolution<=1e-6,'High resolution clock unavailable')
    protocol['sources'].update({f.resolve().relative_to(ROOT).as_posix():sha(f)
                                for f in (Path(__file__),ROOT/'setup/launch_s1_live_prime_hr.ps1')})
    protocol['instrument'] = dict(previous=HISTORICAL,nested='perf_counter_ns',clock=vars(info),
                                  coarse=vars(time.get_clock_info('monotonic')),
                                  calls=242,positive_duration_required=True,nonoverlap_required=True,
                                  unchanged_trajectory_required=True)
    dest.mkdir()
    write(dest/'protocol.json',protocol)
    outcome = dict(status='failed',live_wet=True,closed_loop=True,customer_release=False,
                   whole_testbed_qualified=False,assay=False)
    owner = app = None
    started = time.perf_counter()
    with (dest/'rpc_timing.jsonl').open('x',encoding='utf-8',buffering=1) as meter:
        try:
            owner = MeteredOwner(plan,dest,meter)
            outcome['join_wall_s'] = time.perf_counter()-started
            print('Wet join',owner.snapshot['native_time_s'],flush=True)
            os.environ.update(OMNI_KIT_ACCEPT_EULA='YES',KMP_DUPLICATE_LIB_OK='TRUE')
            from isaacsim import SimulationApp
            app = SimulationApp({'headless':True,'renderer':'RayTracedLighting','width':640,'height':480,
                                 'enable_crashreporter':False,'fast_shutdown':True})
            outcome.update(live.run(dest,cfg,owner,app))
            owner.close()
            require(read(dest/'native_line/result.json')['native_process_exit_code']==0,'Wet process failed')
            require(all(sha(ROOT/k)==v for k,v in protocol['sources'].items()),'Code changed during acquisition')
            require(owner.sequence==242,'RPC count')
            outcome['status']='complete'
        except Exception as exc:
            outcome['failure'] = repr(exc)
            traceback.print_exc()
        finally:
            if owner and not owner.closed:
                try:
                    owner.close()
                except Exception as exc:
                    outcome['close_failure'] = repr(exc)
    outcome['wall_s'] = time.perf_counter()-started
    outcome['files'] = {n:sha(dest/n) for n in ('wet_transactions.jsonl','timing.jsonl','receipts.jsonl',
                            'clock.json','native_line/line_res.csv','native_line/result.json') if (dest/n).is_file()}
    write(dest/'instrument.json',dict(rpc_timing_sha256=sha(dest/'rpc_timing.jsonl'),
                                     protocol_sha256=sha(dest/'protocol.json')))
    write(dest/'result.json',outcome)
    print(live.json.dumps(outcome),flush=True)
    status = int(outcome['status']!='complete')
    if app:
        app.close(exit_code=status)
    return status


if __name__=='__main__':
    raise SystemExit(main())
