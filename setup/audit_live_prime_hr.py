"""Offline high-resolution RPC and live physical readback, without clock fitting."""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit_live_prime as v

check,read,digest,encode = v.check,v.read,v.digest,v.encode
BASE = v.BASE_DIR
FIRST = BASE/'live01'
ORIGINAL_REPORT = BASE/'live_review/review02.json'
V1 = 'ab84d5b9a0a0cd365960ddd92c3443b6e5aa527e6698cd68c53fa513f12426e5'
REPORT = 'c192ebed0ad235b722266213f9ef575f7719c6a13048ef70c82518aa0e1f23fa'
PROTOCOL = 'af98c882315625743eb035ed22dc386bdb63e3379cc469825d5a45ecb6295d8a'


def timing(rpc,limit_s,intervals):
    check(len(rpc)==242 and len(intervals)==240,'RPC count')
    previous = 0
    for i,(row,op) in enumerate(zip(rpc,['initialize']+['step']*240+['close'],strict=True),1):
        check(set(row)=={'sequence','operation','begin_ns','end_ns'}
              and row['operation']==op and type(row['sequence']) is int and row['sequence']==i
              and type(row['begin_ns']) is type(row['end_ns']) is int
              and 0<previous+1<=row['begin_ns']<row['end_ns'],'RPC order, type or duration')
        previous = row['end_ns']
    total = (rpc[-1]['end_ns']-rpc[0]['begin_ns'])/1e9
    check(total<=limit_s,'Total wall time')
    calls = [dict(frame=i*12,begin_ns=r['begin_ns'],end_ns=r['end_ns']) for i,r in enumerate(rpc[1:-1])]
    observed = v.order_windows(calls,intervals)
    durations = [(r['end_ns']-r['begin_ns'])/1e9 for r in calls]
    return dict(total_calls=242,init_s=(rpc[0]['end_ns']-rpc[0]['begin_ns'])/1e9,
                close_s=(rpc[-1]['end_ns']-rpc[-1]['begin_ns'])/1e9,
                elapsed_s=total,minimum_step_s=min(durations),maximum_step_s=max(durations),
                step_sum_s=math.fsum(durations),strict_wall_passed=observed['strict_wall_passed'],
                common_offset_range_s=observed['offset_range_s'],incompatible_width_s=observed['incompatible_width_s'],
                shorter_than_owner=observed['shorter_than_owner_scan_indices'],
                positive_steps=observed['strictly_positive_intervals'])


def protocol(folder):
    check(digest(Path(v.__file__))==V1 and digest(ORIGINAL_REPORT)==REPORT,'Original reader or report changed')
    cfg,wcfg,basis = v.frozen(FIRST)
    historical = read(FIRST/'protocol.json')
    revision = read(folder/'protocol.json')
    check(digest(folder/'protocol.json')==PROTOCOL,'Unknown precision protocol')
    details = revision.pop('instrument')
    check(details['previous']==v.PROTOCOL_SHA and details['nested']=='perf_counter_ns'
          and details['clock']['monotonic'] and not details['clock']['adjustable']
          and details['clock']['resolution']<=1e-6 and details['calls']==242,'Clock contract')
    extra = set(revision['sources'])-set(historical['sources'])
    check(extra=={'setup/run_s1_live_prime_hr.py','setup/launch_s1_live_prime_hr.ps1'},'Unexpected driver')
    for path in extra:
        check(digest(v.ROOT/path)==revision['sources'].pop(path),'Clock source changed')
    check(encode(revision)==encode(historical),'Physical protocol drift')
    check(read(folder/'instrument.json')==dict(rpc_timing_sha256=digest(folder/'rpc_timing.jsonl'),
                                             protocol_sha256=PROTOCOL),'Unbound clock evidence')
    return cfg,wcfg,basis,details


def audit(folder):
    folder = folder.resolve()
    cfg,wcfg,basis,metadata = protocol(folder)
    files = {k:digest(folder/k) for k in (*v.INPUTS,'rpc_timing.jsonl','instrument.json')}
    plan = read(v.wet.PLANT)['native_line']
    result,line,join = v.headers(folder,plan,files)
    rows,edges,balances = v.wet.read_native(folder,wcfg,line,join)
    raw = list(v.lines(folder/'frames.jsonl'))
    check(len(raw)==2881,'Incomplete rigid recording')
    packets,coupling = v.receipt_chain(folder,raw,rows,wcfg,plan)
    motion = v.rigid(folder,raw,packets,cfg,files)
    v.result_fields(folder,result,files,motion['physical'])
    solver = v.wet.owner_readback(folder,line)
    owner = v.owner_history(folder,plan,line,edges)
    check(solver['native_returns']==owner['returns'],'Native receipt count')
    coarse = owner.pop('windows')
    spans = [(x['owner_begin_s'],x['owner_end_s']) for x in coarse['raw_intervals']]
    fine = timing(list(v.lines(folder/'rpc_timing.jsonl')),result['wall_s'],spans)
    check(fine['init_s']<=result['join_wall_s'] and fine['elapsed_s']<=result['wall_s'],'RPC bounds')
    files['native_line/owner/native_frames.jsonl'] = solver['owner_sha256']
    check(all(digest(folder/k)==h for k,h in files.items()),'Source changed during audit')
    files['launch_log']=digest(folder.with_suffix('.log'))
    first = read(ORIGINAL_REPORT)
    check(first['verified'] and first['passed'] is False and first['strict_wall_passed'] is False
          and first['physics_and_simulation_clock_passed'] is True,'Earlier failure dropped')
    equal = {}
    for name in ('native_line/line_res.csv','receipts.jsonl','scene.usda','frames.jsonl','clock.json'):
        check(digest(FIRST/name)==first['files'][name],'Original evidence changed')
        equal[name] = files[name]==first['files'][name]
    reference = motion['prior_comparison']
    stable = all(equal.values()) and reference['identical_frames'] and reference['identical_scene']
    coarse_brief = {k:coarse[k] for k in ('strict_wall_passed','unresolved_scan_indices','strictly_positive_intervals',
                                          'offset_range_s','incompatible_width_s')}
    return dict(version='s1.live_prime.hr_review.v1',verified=True,
                passed=bool(stable and fine['strict_wall_passed']),physical_repeat=stable,
                prior_outcome=dict(passed=False,strict_wall_passed=False,report_sha256=REPORT),
                equality=equal,reader_sha256=digest(Path(__file__)),protocol_sha256=PROTOCOL,files=files,
                metadata=metadata,high_resolution=fine,coarse_resolution=coarse_brief,
                clock_interpretation='One free offset only. No scaling or quantization correction is applied.',
                setup_wall_s=result['join_wall_s'],total_wall_s=result['wall_s'],
                native_inputs=basis,solver=solver,owner=owner,coupling=coupling,balances=balances,motion=motion,
                live_wet=True,whole_testbed_qualified=False,assay=False,customer_release=False,formal_rank=None)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    check(args.output.resolve().parent==v.OUT.resolve(),'Review directory required')
    with args.output.open('x',encoding='utf8',newline='\n') as out:
        try:
            report=audit(args.folder)
        except Exception as e:
            json.dump(dict(verified=False,passed=False,error=repr(e)),out)
            raise
        json.dump(report,out,indent=2,allow_nan=False)
        out.write('\n')
    print(report['passed'],report['equality'],report['high_resolution'])
    raise SystemExit(0 if report['passed'] else 1)
