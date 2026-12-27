"""Cross-check a closed V3 two-order trial without invoking a simulator.

Each reader writes its own receipt. A failed layer never erases other evidence.
The verdict explicitly keeps physical qualification, rankings and release separate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'setup'),str(ROOT/'tests'),str(ROOT)]
import audit_collector_plant as plant
import audit_collector_qa as custody
import audit_s1_clock_coupled as clocks
import s1_readback_v2 as former
import s1_product_readback as product
import test_collector_dry as dry
from sim.materialflow import collector_redrive,collector_force
import review_plant_handoff as grip_reader
import review_plant_proof as lid_reader

EVIDENCE=ROOT/'docs/evidence/plantarena-controller-20261221/plant01'
ATTEMPT=ROOT/'outputs/plantarena_plc_20261221/plant01/short/run01/attempt_1'
POINT=ROOT/'outputs/plantarena_plc_20261221/plant02/short/run01/attempt_1'
read,check,digest=plant.read,plant.require,plant.digest


def save(path, payload):
    with path.open('x', encoding='utf8',newline='\n') as f:
        json.dump(payload,f,indent=2,allow_nan=False)
        f.write('\n')


def finished(folder,*,pin=custody.PLANT):
    header = read(folder.parent/'series.json')
    trial, = header['attempts']
    check(header['final_attempt']==1 and header['max_attempts']==1 and header['ros2_stack']=='isaac' and
          trial['activated'] and trial['exit_code']==0 and trial['classification']=='final' and
          trial['outputs_written']==['result.json'] and not trial['timed_out'] and
          trial['last_startup_stage']=='closed' and '--s1-collector-v3' in header['cycle_args'],
          'Missing or censored launch attempt')
    check(not any((folder/name).exists() for name in ('failure.json','result_partial.json','identity_refusal.json',
          'dry_plc_close_error.txt','wet_close_error.txt','failure_traceback.txt')),'Incomplete trial')
    check(('--s1-rail-force' in header['cycle_args'])==(pin==custody.FORCE),'Changed actuation')
    manifest=custody.bind(folder,pin=pin)
    outcome=read(folder/'result.json')
    check(digest(folder.parent.parent/'preflight/manifest.json')==pin and
          outcome['component_expectation_met'] and outcome['component_endpoint'] and
          not outcome['whole_testbed_qualified'],'Mismatched acquisition')
    return manifest,outcome


def hold(folder,m,result):
    states,stop=former.dry(folder,m['plan'])
    joint=collector_redrive.JOIN
    n=result['samples']
    check(len(states)==n*2 and stop['issue']==240000 and stop['end']-stop['start']==6000,
          'Different stop case or coverage')
    counts=set()
    held=0
    coupled=0
    # The original dry reader checks the boundary queue, old dispositions and
    # handshake. The V3 input builder now also reconstructs the prior wet and S
    # signals. Do not drop those words or replace them with zero.
    for channel,seq,regs,qw,ql in collector_redrive.run_order(folder,n*12):
        if channel!='wet' or ql[0]<joint:
            continue
        coupled+=1
        tick=60*(ql[0]-joint+1)
        state=states[tick]
        check(qw[121]==int(state in (1,2)),'Hold request lost')
        if state in (1,2):
            counts.add((qw[50],qw[74]))
        if state==2:
            held+=1
            check(qw[15]==6 and qw[28]==qw[29]==0 and qw[30]==1 and qw[43]==0 and
                  regs[5]==5 and regs[11]==1 and regs[13]==1,'Collector left its parked state')
            for line,flag,head in ((48,119,66),(72,120,91)):
                check(qw[flag] in (1,8,10) and qw[flag]==qw[line]+1 and qw[line+5]==0
                      and qw[head] not in (2,4),'Active wet station while held')
    check(coupled==n and counts=={(1,1)} and held==100,'Held phase or count')
    wet=read(folder/'native_line/result.json')
    no_start=[]
    next_charge={}
    for ev in wet['controller_log']:
        t=60*(round(ev['time_s']*10)-joint+1)
        if stop['issue']<=t<stop['end']:
            if ev.get('event')=='charge_plan' or ev.get('to')=='release' or (
                    ev.get('to')=='cip_fill' and ev.get('from')=='wait'):
                no_start.append(t)
        if ev.get('event')=='charge_plan' and t>=stop['end']:
            next_charge.setdefault(str(ev['line']),t)
    check(not no_start and set(next_charge)=={'1','2'},'Unexpected charge or absent restart')
    check(wet['last_tick']==joint+n and wet['native_process_exit_code']==0,'Wet horizon')
    return dict(stop=stop,held_wet=held,held_dry=sum(x==2 for x in states.values()),
                first_new_charge_ticks=next_charge, coupled=coupled, restart_scope='PLC only')


def crosscheck(layers,*,pin=custody.PLANT,receipts=EVIDENCE):
    physical,qa,clock,twin,stop,grades=[layers[k] for k in ('physical','qa','clock','twin','hold','product')]
    n=physical['intervals']
    check(physical['scope']=='closed interval' and clock['controller_updates']==n*12,
          'A prefix or incomplete clock cannot establish closure')
    check(n==qa['samples']==stop['coupled']==twin['through_s_scans'] and
          n*12==clock['credited']==physical['receipts']['physical_steps'] and
          n*5==twin['dry_transactions']==qa['dry_transactions'],'Incompatible horizons')
    check(qa['passed'] and not qa['customer_released'] and qa['mechanical_exits']==2 and
          not qa['grade_certified'] and not qa['assay_performed'],'Overstated disposition')
    check(physical['receipts']['grants']==qa['physical_grants']==grades['filled'] and
          qa['ledger']['collector_rows']+qa['ledger']['package_rows']==2*n,'Counts include the cup')
    check(not twin['prefix_only'] and not twin['customer_release'] and twin['verified'],
          'Missing complete controller review')
    check(stop['held_wet']==100 and stop['held_dry']==200,'10 s hold')
    check(physical['physical_motion_accepted']==qa['movement']['velocity_consistent'],'Velocity readers disagree')
    final={x['uid']:x for x in grades['products']}
    previous=read(ROOT/'docs/evidence/plantarena-qa-20261221/custody.json')['receipts']
    articles={}
    for key,route,end,verdict,hand,proof in [('A000','REJECT','REJECT','REJECT','hand02','proof01'),
                                             ('B000','GOOD','QA','PASS','handB01','proofB01')]:
        first=physical['receipts']['measured_after_station_exit'][key]
        item=final[key]
        receiver=qa['receipts'][key]
        observed=qa['evaluator_only_packet_grades'][key]
        grip=read(receipts/(hand+'.json'))
        lid=read(receipts/(proof+'.json'))
        check(grip['manifest_sha256']==physical['manifest_sha256']==pin and
              (pin==custody.PLANT or lid.get('manifest_sha256')==pin) and
              grip['pickup']['item']==lid['item']==key and grip['pickup']['table_owner']<lid['baseline']['frame']
              and lid['result']==verdict==item['closure'] and receiver['destination']==end
              and item['route']==route==receiver['route'] and item['removal_s']==receiver['removed_tick']/600 and
              receiver['received_tick']==receiver['removed_tick']+30,'Order chain '+key)
        check(abs(first['share']-observed['share'])<1e-10 and abs(item['stock_share']-first['share'])<1e-10
              and abs(item['mass_kg']-first['kg'])<1e-8 and
              first['inside_candidate_limits']==observed['inside_candidate_limits'],'Grade '+key)
        articles[key]=dict(mass_kg=item['mass_kg'], share=item['stock_share'], inspection=verdict,
            first_flow_s=item['first_liquid_s'], removal_s=item['removal_s'],
            removal_shift_s=(receiver['removed_tick']-previous[key]['removed_tick'])/600,
            receipt_s=receiver['received_tick']/600, terminal=end)
    return dict(samples=n, horizon_s=n/10, first_articles=articles, controller_restart=qa['controller_restart'],
                stop=stop['stop'], robot_updates=clock['controller_updates'],
                candidate_motion_ok=physical['physical_motion_accepted'], closed_orders=qa['mechanical_exits'],
                stock_in_process=grades['filled']-qa['mechanical_exits'], customer_released=[],
                package_count=grades['filled'], full_plant_admitted=False, formal_rank=None)


def audit(folder,out,*,pin=custody.PLANT):
    m,result=finished(folder,pin=pin)
    out.mkdir()
    layers={}
    summary=dict(verified=False, evidence={}, failures={}, reader=digest(Path(__file__)),
                 physical_qualification=False, formal_rank=None, customer_release=False,
                 result=digest(folder/'result.json'),manifest=digest(folder/'manifest.json'))
    tasks=[
            ('hold',former,lambda:hold(folder,m,result)),
            ('clock',clocks,lambda:clocks.clock(folder,folder.with_name(folder.name+'_timing'),result)),
            ('physical',plant,lambda:plant.audit(folder,None)),
            ('twin',dry,lambda:dry.replay(folder)),
            ('product',product,lambda:product.audit(folder)),
            ('qa',custody,lambda:custody.audit(folder,pin=pin))]
    if pin==custody.FORCE:
        tasks.append(('force',collector_force,lambda:collector_force.audit(folder)))
        for uid,hand,proof in [('A000','hand02','proof01'),('B000','handB01','proofB01')]:
            tasks.extend([
                (proof,lid_reader,lambda key=uid:lid_reader.assess(folder,key,12*result['samples'],pin=pin)),
                (hand,grip_reader,lambda key=uid,bar=proof:grip_reader.review(
                    folder,layers[bar]['baseline']['frame'],key,pin=pin,archive=out/'physical.json'))])
    for label,reader,fn in tasks:
        start=time.monotonic()
        try:
            layers[label]=fn()
            save(out/(label+'.json'),layers[label])
            summary['evidence'][label]=dict(reader=digest(Path(reader.__file__)),
                                            result=digest(out/(label+'.json')))
        except Exception as exc:
            import traceback
            summary['failures'][label]=repr(exc)
            (out/(label+'.log')).write_text(traceback.format_exc(),encoding='utf8')
        print(label,round(time.monotonic()-start,2),summary['failures'].get(label,'verified'),flush=True)
    if not summary['failures']:
        try:
            summary['chain']=crosscheck(layers,pin=pin,receipts=EVIDENCE if pin==custody.PLANT else out)
            if pin==custody.FORCE:
                impulse=layers['force']
                check(impulse['complete'] and impulse['frames']==result['samples']*12,
                      'Incomplete actuator readback')
                summary['chain']['impulse_passed']=impulse['impulse_passed']
            summary['verified']=True
        except Exception as exc:
            summary['failures']['agreement']=repr(exc)
    save(out/'report.json',summary)
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--force-rail',action='store_true')
    args=parser.parse_args()
    out=args.output.resolve()
    folder=POINT if args.force_rail else ATTEMPT
    check(out.parent==folder.parents[2] and not out.exists(),'New directory beside short required')
    if not audit(folder,out,pin=custody.FORCE if args.force_rail else custody.PLANT)['verified']:
        raise SystemExit(1)
