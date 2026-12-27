"""Independent closure checks for the registered two-order S1 damping trial.

The reviewed point acquisition is the control. Neither a successful archive
read nor a two-order result qualifies a production line or a customer release.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'setup'), str(ROOT/'tests'), str(ROOT)]
import compare_coupled_rail as paired
import review_collector_campaign as prior
import review_plant_stop_prefix as stop
import review_band_force as force

BASE = ROOT/'outputs/plantarena_plc_20261221'
TRIAL = BASE/'plant03'
FOLDER = TRIAL/'short/run01/attempt_1'
BAND = 'c5f20e8539bd237e91e58875a99c798ffed6bdfef52d13c35833e6422f1d2318'
POINT = paired.PINS['point']
OLD = BASE/'plant02'
STOP = ROOT/'docs/evidence/plantarena-bridge-20261222/stop/cut_6792_v2.json'
PLAN = ROOT/'docs/scenarios/S1_BAND_PLAN_20261222_EN.md'
check, read, sha, save = prior.check, prior.read, prior.digest, prior.save
FROZEN = {**paired.READERS,
          'setup/review_band_custody.py':'846d229c5a889cfd4a3d9cbd7dbe3725c87c19a5474ae57fe538427ab8832714',
          'setup/compare_coupled_rail.py':'8214a2c1858d09f70c1cdd82793daeb12e2edbb2b27028c2dce9859897b07789',
          'setup/review_collector_campaign.py':'3fb2bf7dd91f1fa168139f9c7e346404ffa9dd500b6347afe041bf30d616d93e',
          'setup/review_plant_stop_prefix.py':'cf0fa8bc2b21b27fe183315be28df02dd2d4f8bce6bcc386307051e0cea6ee9e',
          'setup/review_band_force.py':'5bb7e3018a2101f11780659499f2d60694826f8dd4e89abb948c4c652197e1d3'}


def snapshot(folder, pin):
    check(pin in (POINT, BAND) and sha(folder/'manifest.json') == pin, 'Unapproved native manifest')
    m = read(folder/'manifest.json')
    check(all(sha(folder/'source'/name)==h for name,h in m['source_sha256'].items()), 'Source archive mismatch')
    return m


def preflight():
    for name,h in FROZEN.items():
        check(sha(ROOT/name)==h, 'Changed evidence reader '+name)
    check(sha(PLAN)=='44a1141be040b6e8096f7cc357126bab2539fe1f41cd9970c7d53c47a09cfe44' and
          sha(STOP)=='89cf4b50aa5f2fa89007376fff1fe0410f74c7486af158d7f2fc574fbd4b4ab6', 'Protocol or prior stop')
    control = snapshot(OLD/'short/preflight',POINT)
    band = snapshot(TRIAL/'short/preflight',BAND)
    force.scope(band)
    check({k for k in control.keys()|band.keys() if control.get(k)!=band.get(k)} == {'source_sha256','s1_collector'},
          'Study conditions changed')
    check({k:v for k,v in control['s1_collector'].items() if k!='rail'} ==
          {k:v for k,v in band['s1_collector'].items() if k!='rail'}, 'Unmatched collector scope')
    check(sha(OLD/'closed01/report.json')=='9d8acb8b0b98d8b69460bdaf7bc09427d273d89c09eb5f57b5002eed9310dc8f',
          'Point control evidence changed')
    check(sha(OLD/'paired_closed01.json')=='1548b91f7b266b98dc8f23962e8599830504de5e3e359aac9fac50253321ef8f',
          'Changed full point comparison')
    check(read(STOP)['attempts']['plant02']['parked']['passed'] is False, 'Archived dwell failure missing')
    return band


def launch_record():
    m = preflight()
    check(snapshot(FOLDER,BAND)==m, 'Run differs from preflight')
    header = read(FOLDER.parent/'series.json')
    trial, = header['attempts']
    control = read(OLD/'short/run01/series.json')['cycle_args']
    args = header['cycle_args']
    check([x.replace('/plant03/', '/plant02/') for x in args]==control+['--s1-rail-band'],
          'Non-actuator launch changes')
    check(header['final_attempt']==header['max_attempts']==1 and header['ros2_stack']=='isaac'
          and trial['activated'] is True and trial['exit_code']==0 and trial['classification']=='final'
          and trial['outputs_written']==['result.json'] and trial['timed_out'] is False
          and trial['last_startup_stage']=='closed', 'Incomplete or censored launch')
    check(not any((FOLDER/k).exists() for k in paired.FAILURES) and not
          (FOLDER.with_name(FOLDER.name+'_timing')/'rejected_step.json').exists(), 'Failed timing or closure')
    result = read(FOLDER/'result.json')
    check(result['component_expectation_met'] and result['component_endpoint'] and
          not result['whole_testbed_qualified'] and 0<result['samples']<=9000 and
          abs(result['final_sim_s']-result['samples']/10)<1e-7,'Invalid endpoint')
    return m,result


def stop_readback(m,n):
    witness = stop.Evidence(FOLDER,m,n)
    balance = stop.physical.native(FOLDER,stop.JOIN+n,False,witness)
    report = witness.report()
    report.update(manifest=BAND,balance=balance,parked=stop.parked(FOLDER,n))
    report['terminal'] = stop.dock(FOLDER,m,report,n)
    check(report['state']=='RUN' and report['restart_status']=='verified' and
          report['stopped_observations']==200 and report['restart']['physical_transfers_replayed']==0,
          'Incomplete stop and restart')
    return report


def physical_cut(folder,m,n,closed):
    clock = paired.guard(folder,n*12,closed=closed)
    consumer = paired.Cut(folder,m,closed,clock.pop('macro_targets'))
    measured = paired.plant.native(folder,paired.JOIN+n,closed,consumer)
    actual = consumer.finished(closed)
    check(actual['steps']==n*12 and len(consumer.registers)==9, 'Signal coverage')
    return dict(clock=clock,physical=actual,hydraulic=measured),consumer.registers


def compare_streams(x,y,n):
    check(set(x)==set(y) and len(x)==9,'Different traced streams')
    output={}
    for k in x:
        report=paired.differences(x[k],y[k],dry=k.startswith('dry_'),frames=k=='rail_target')
        report['point_excess']=report.pop('joint_only')
        report['band_excess']=report.pop('point_only')
        check(report['shared']==n*(5 if k.startswith('dry_') else 12 if k=='rail_target' else 1),
              'Short shared signal '+k)
        output[k]=report
    return output


def compare(n, closed, result):
    ref = paired.PATHS['point']
    old, new = snapshot(ref,POINT),snapshot(FOLDER,BAND)
    check(paired.hardware(ref)==paired.hardware(FOLDER), 'Different scene assets')
    for name in ('mechanisms.json','native_line/join.json','wet_initial.json','q502_hardware.json'):
        check(sha(ref/name)==sha(FOLDER/name),'Hardware or initial condition differs '+name)
    ref_n = read(ref/'result.json')['samples'] if closed else n
    check(type(n) is int and 0<n<=9000 and (closed or n<=6792),'Invalid cut')
    a, first = physical_cut(ref,old,ref_n,closed)
    b, second = physical_cut(FOLDER,new,n,closed)
    shared = compare_streams(first,second,min(n,ref_n))
    x,y = a['physical'],b['physical']
    fields = ['dispatch','returning','permit','hold_request_frame','held_intervals','grants','strokes',
              'volume_ledgers','first','products']
    changed = [k for k in fields if x[k]!=y[k]]
    match = n==ref_n and not changed and all(
        not (r['different'] or r['point_excess'] or r['band_excess']) for r in shared.values())
    confirmed = not any(q['clock']['unconfirmed_command_rows'] for q in (a,b))
    robot = a['clock']['dispatch_sha256']==b['clock']['dispatch_sha256']
    result.update(point=a,band=b,streams=shared,process_changes=changed,same_horizon=n==ref_n,
                  same_robot_targets=robot,process_signals_match=match and robot and confirmed,
                  commands_complete=confirmed)
    return b


def decision(complete, movement, baseline_failure, identical, agreement):
    return bool(complete and movement and baseline_failure and identical and agreement)


def evaluate(out, intervals=None):
    from review_band_custody import audit, review, assess, bind
    closed = intervals is None
    out.mkdir(parents=True,exist_ok=False)
    summary = dict(verified=False,full_scope=closed,whole_testbed_qualified=False,formal_rank=None,
                   manifest=BAND,point=POINT,production_substitution=False,component_candidate=False,
                   customer_release=False,reader=sha(Path(__file__)),dependencies=FROZEN,evidence={},failures={})
    try:
        preflight()
        m = bind(FOLDER)
        if closed:
            m,result = launch_record()
            intervals = result['samples']
            summary.update(result=sha(FOLDER/'result.json'))
        summary['intervals'] = intervals
        layers={}
        tasks=[('force',force,lambda:force.audit(FOLDER,None if closed else intervals*12))]
        if closed:
            import review_band_custody as qa
            tasks += [
                ('hold',prior.former,lambda:prior.hold(FOLDER,m,result)),
                ('clock',prior.clocks,lambda:prior.clocks.clock(FOLDER,FOLDER.with_name(FOLDER.name+'_timing'),result)),
                ('physical',prior.plant,lambda:prior.plant.audit(FOLDER,None)),
                ('twin',prior.dry,lambda:prior.dry.replay(FOLDER)),
                ('product',prior.product,lambda:prior.product.audit(FOLDER)),
                ('qa',qa,lambda:audit(FOLDER)),
                ('stop',stop,lambda:stop_readback(m,intervals))]
            for uid,hand,proof in [('A000','hand02','proof01'),('B000','handB01','proofB01')]:
                tasks.extend([(proof,qa,lambda key=uid:assess(FOLDER,key,12*intervals)),
                              (hand,qa,lambda key=uid,bar=proof:review(
                                  FOLDER,layers[bar]['baseline']['frame'],key,archive=out/'physical.json'))])
        for label,reader,task in tasks:
            t = time.monotonic()
            try:
                layers[label] = task()
                save(out/(label+'.json'),layers[label])
                summary['evidence'][label] = dict(reader=sha(Path(reader.__file__)),result=sha(out/(label+'.json')))
            except Exception as exc:
                summary['failures'][label]=repr(exc)
                (out/(label+'.log')).write_text(traceback.format_exc(),encoding='utf-8')
            print(label,round(time.monotonic()-t,2),summary['failures'].get(label,'verified'),flush=True)
        b = compare(intervals,closed,summary)
        if not summary['failures']:
            motion = layers['force']
            observed = b['physical']
            check(motion['departure']==observed['dispatch'] and motion['returning']==observed['returning']
                  and motion['clearance']==observed['permit'] and motion['frames']==observed['steps'],
                  'Independent force and PLC timing disagree')
            if closed:
                summary['chain'] = prior.crosscheck(layers,pin=BAND,receipts=out)
                prior_stop = read(STOP)['attempts']['plant02']
                equality = stop.compare(prior_stop,layers['stop'])
                summary['stop_comparison'] = equality
                check(layers['stop']['restart']['images']==layers['qa']['controller_restart']['image_digest'],
                      'Different replay histories')
                check(observed['wet_sha256']==layers['physical']['receipts']['coupled_wet_images'] and
                      observed['dry_sha256']==layers['physical']['receipts']['coupled_dry_images'],
                      'Different joined registers')
                baseline = summary['point']['physical']['post_clearance']
                current = observed['post_clearance']
                check(current['diagnostic_passed'] == motion['post_clearance']['diagnostic_passed'] ==
                      layers['stop']['parked']['passed'], 'Inconsistent parked velocity audits')
                agreement = (not equality['differing_fields'] and equality['dock_support_identical'] and
                             equality['outbound_raw_identical'] and summary['chain']['candidate_motion_ok'])
                summary['component_candidate'] = decision(closed,motion['valid'] and current['diagnostic_passed'],
                    not baseline['diagnostic_passed'],summary['process_signals_match'],agreement)
            summary['verified']=summary['commands_complete']
    except Exception as exc:
        summary['failures']['study']=repr(exc)
        (out/'study.log').write_text(traceback.format_exc(),encoding='utf-8')
    save(out/'report.json',summary)
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--intervals',type=int)
    mode.add_argument('--closed',action='store_true')
    mode.add_argument('--preflight',action='store_true')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.preflight:
        preflight()
        print('Preflight snapshots match',BAND)
    else:
        check(args.output and args.output.resolve().parent==TRIAL.resolve(),'New folder beside short required')
        answer=evaluate(args.output,args.intervals)
        print(answer['verified'],answer['component_candidate'],answer['failures'])
        if not answer['verified']:
            raise SystemExit(1)
