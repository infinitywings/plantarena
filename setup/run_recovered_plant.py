"""Run the recovered experimental liquid loop against the original recipe and dose twins.

Only the 20 declared public measurements leave the acquisition layer. Wet
collection stands are component loads. No physical dry body exists in this test.
"""
import argparse
import asyncio
import csv
import json
import math
import os
from pathlib import Path
import re
import sys
import time
import traceback

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'setup'))
from recovered_stands import StandBank
from sim.materialflow.recipe_plc import RecipePLC
from sim.materialflow.dose_grant import DoseTwin
from sim.materialflow import release_hold
from sim.processnet.native_io import NativeIOOwner
from sim.processnet.native_runtime import sha

BASE=ROOT/'outputs/plantarena_recovery_20261222'
BUILD=BASE/'coupledBuild01'
PLAN=ROOT/'configs/design/recovery_wet_control_v1.json'
PRIOR=ROOT/'configs/design/robot_packaging_native_line_hfix_s1_v4.json'
PIN='04a8a9dc06316a85e4a6c494e2d0356adc510987de97cfb2bdecce9dcb3d089c'
TERMINAL=ROOT/'docs/scenarios/RECOVERY_TERMINAL_EVENT_20261222_EN.md'
POLICY_PIN='1178a1c156ad78b97fc523c4b5935a2a1011d3526a489e23fd01b9d0dba86f30'
STANDS=ROOT/'configs/design/recovery_stand_protocol_v1.json'
STAND_PIN='a0d90033c2c364bf47641342fdcf6003c76edc6f875ff397619d470718b4b996'
HEADS={'A':(1,'A'),'B':(2,'B')}
CONTROLS={
    'setup/recovered_stands.py':'4cb4e2ef33c39400baf9ffa485cae1e8323f40ed5149444c253cc3dc121c0cf9',
    'sim/materialflow/recipe_plc.py':'b275b5aa27660c7ae2d3621b6500c82fcd627955054c1280a93bc2e2ef887ac8',
    'sim/materialflow/dose_grant.py':'e2e992e695e82bfee80797836a3e39d0bcc71d05fd39acb58c815c186e319ad9',
    'sim/materialflow/release_hold.py':'2bce9e49cf6e86047b0d8a2320550bf6633d783a99227a2d9a67f913340eaa1d',
    'sim/processnet/native_clock.py':'b40fd6c1bf69668cef57154e7b409eb8f7b7ca45aec0e0020d62e43411e40f6b',
    'sim/processnet/native_runtime.py':'16f16f39421532fe4f1ce8047ac7512bc4c56275876ddb347b61e35826dde1a7',
    'setup/runtime_lock.ps1':'21f14f3a114bf9fd1f643f00845b011a4ad9996e328dd4d3e9ae66ea83a88ff1'}
SCOPE=dict(physical_body=False,customer_release=False,whole_testbed_qualified=False,formal_rank=None)


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def read(p):
    return json.loads(p.read_bytes())


def save(path,data):
    with path.open('x') as f:
        json.dump(data,f,indent=2,allow_nan=False)
        f.write('\n')


def validate(stage,prior):
    check(os.getenv('CPS_WET_EXCLUSIVE')=='1','Enter through the runtime lock')
    check(sha(PLAN)==PIN and sha(TERMINAL)==POLICY_PIN,'Changed campaign')
    plan=read(PLAN)
    check(sha(BUILD/'bundle.json')==plan['build'] and sha(PRIOR)==plan['base_config'],'Changed plant')
    bundle=read(BUILD/'bundle.json')
    check(all(sha(ROOT/k)==v for k,v in {**CONTROLS,**bundle['dependencies']}.items()),'Changed dependency')
    check(all(sha(BUILD/k)==v for k,v in bundle['artifacts'].items()),'Changed compiled inputs')
    cfg=read(BUILD/'contract.json')
    native=read(PRIOR)['native_line']
    bridge=ROOT/native['input_bridge']
    check(sha(bridge/'manifest.json')==plan['bridge'] and sha(ROOT/'configs/design/recovery_control_v2.json')
          ==plan['phase_policy'] and plan['origin_overlay']==bundle['origin'],'Unverified input adapter')
    check(len(cfg['spec']['read_channels'])==618 and len(cfg['public'])==len(set(cfg['public']))==20 and
          len(cfg['spec']['payload'])==28 and all(cfg['aliases'][k] not in cfg['private'] for k in cfg['public']),
          'Private instrument or missing channel')
    check(sha(STANDS)==STAND_PIN,'Modified receiving policy')
    if stage!='connection':
        expected={'shared':'connection','production':'shared'}[stage]
        prereq=BASE/'joint_review'/((prior or 'missing')+'.json')
        check(prior and re.fullmatch('[a-f0-9]{64}',prior) and sha(prereq)==prior,'Independent prerequisite needed')
        r=read(prereq)
        check(r['stage']==expected and r['verified'] and r['control']==PIN and r['build']==plan['build'],
              'Different or incomplete prior stage')
        if stage=='production':
            require_production(r)
    return plan,cfg,native,bridge


def require_production(shared):
    gates=read(STANDS)['fixed_inputs']
    component=ROOT/'docs/evidence/plantarena-recovery-20261222'
    phase=component/'bench04/reviews/all01.json'
    outlet=component/'outlet/review01.json'
    check(sha(phase)==gates['component_audit'] and read(phase)['bench_pass']
          and sha(outlet)==gates['paired_origin'] and read(outlet)['nozzle_gate'],
          'Missing independent component evidence')
    check(shared['verified'] and shared['stage']=='shared' and shared['phase_witness']['scans']==6001
          and shared['coverage']['credited']==12001 and shared['thermal_overlap']['passed']
          and shared['balances']['passed'] and shared['terminal_event'] and not shared['mismatches']
          and shared['byte_replay']==dict.fromkeys(('history.json','progress.jsonl','native.csv'),True),
          'Shared experiment lacks release evidence')
    check(re.fullmatch('live[0-9]{2,3}',shared['original']),'Unrecognized source folder')
    trial=BASE/shared['original']
    check(sha(trial/'receipt.json')==shared['receipt'] and
          all(sha(trial/n)==pin for n,pin in read(trial/'receipt.json').items()),
          'Shared trace changed')


class Stand:
    """Single finite rack mockup. Each dose keeps its own measured interval and tail."""
    def __init__(self,plan):
        self.plan=plan
        self.entries=[]
        self.pending=None
        self.ready=0

    def request(self,lane,tick,grant,measured):
        if self.pending is not None and grant.dones>len(self.entries):
            self.pending.update(end_tick=tick,delivered_kg=measured-self.pending['begin_kg'],
                                quiet_readback_kg=grant.last_reported_kg)
            self.entries.append(self.pending)
            self.pending=None
        if grant.state==2 and self.pending is None:
            prime=lane=='B' and not self.entries
            self.pending=dict(open_tick=grant.open_tick,begin_kg=grant.start_kg,
                              kind='prime' if prime else 'pot',
                              close_kg=self.plan['prime_close_kg' if prime else 'package_close_kg'])
            self.ready=tick+round(10*self.plan['earliest_cycle_s'])
        if self.pending is not None:
            return grant.state==2 and measured-self.pending['begin_kg']<self.pending['close_kg']
        return tick>=self.ready and sum(x['kind']=='pot' for x in self.entries)<self.plan['pots_per_lane']


class Supervisor:
    def __init__(self,plan,native,cfg,*,production=False):
        self.program=plan['program']
        self.public=tuple(cfg['public'])
        self.plc=RecipePLC([(x['sequence'],x['start_s']) for x in self.program],
                           release_hold=release_hold.check_native_line(native))
        self.dose=DoseTwin(HEADS)
        self.bank=StandBank(plan) if production else None
        self.slots={} if production else {lane:Stand(plan['metrology']) for lane in HEADS}

    def scan(self,tick,seen,payload):
        check(set(seen)==set(self.public),'Unpermitted measurement')
        for L,design in zip(self.plc.lines,self.program,strict=True):
            self.plc.downstream_hold[L.line]=L.step>=2 and tick<10*design['second_charge_not_before_s']
        if self.bank:
            demand=self.bank.begin(tick,seen,self.plc,self.dose)
        release_hold.update(self.plc,self.dose,HEADS,seen)
        cmd=dict(self.plc.scan(tick*.1,seen,payload) or payload)
        if not self.bank:
            demand={k:self.slots[k].request(k,tick,self.dose.lanes[k],seen[f'line[{n}].fill{h}.transferredMass'])
                    for k,(n,h) in HEADS.items()}
        self.dose.scan(tick,self.plc,seen,demand)
        if self.bank:
            self.bank.end(tick,seen,self.plc,self.dose)
        for k,(n,h) in HEADS.items():
            cmd[f'line{n}_fill_{h.lower()}']=self.dose.lanes[k].fill
        return cmd

    def history(self):
        if self.bank:
            return dict(stages=[line.log for line in self.plc.lines],stands=self.bank.report())
        return dict(stages=[line.log for line in self.plc.lines],
                    receivers={k:dict(completed=v.entries,pending=v.pending) for k,v in self.slots.items()})


def terminal_schedule(end,period):
    target=end/10
    expected=0.
    check(round(target/period)*period==target,'Unknown phase endpoint')
    for _ in range(round(target/period)):
        expected+=period
    check(abs(expected-target)<=1e-8,'Terminal event outside native tolerance')
    return target,expected


async def terminal(owner,end,period):
    target,expected=terminal_schedule(end,period)
    previous=owner.snapshot
    check(abs(previous['time']-target)<=1e-8,'No final wet observation')
    required=expected>target+1e-12
    event=previous
    if required:
        event=await owner._step(target,'terminal_phase_event')
        check(abs(event['time']-expected)<=1e-12 and abs(event['time']-target)<=1e-8
              and event['time']>=previous['time'],'Unexpected terminal observation')
        keys=['consumedAt','consumedEpoch','commitRequest','requestedEpoch','rejectedCommits',
              *[f'applied[{j}]' for j in range(1,29)]]
        check(all(event[k]==previous[k] for k in keys),'Controller command at closure')
    return dict(public_s=previous['time'],requested=required,predicted_s=expected,
                observed_s=event['time'],controller_invocations=0,scored=False)


async def acquire(stage,out,plan,cfg,native,bridge):
    end=10*plan['stages'][stage]
    spec=cfg['spec']
    owner=NativeIOOwner(BUILD,out/'owner',spec,input_bridge=bridge,request_timeout=180)
    supervisor=Supervisor(plan,native,cfg,production=stage=='production')
    closed=False
    try:
        await owner.open()
        # The namespace comes up before OpenModelica publishes the first sample event.
        # Request exactly one real event. Reject any advance, including to the first wet tick.
        provisional=owner.snapshot
        published=await owner._step(0.,'commissioning_zero')
        changed=[k for k in spec['read_channels'] if provisional[k]!=published[k]]
        zero=dict(before=provisional['time'],after=published['time'],changed=changed,
                  observations={k:[provisional[k],published[k]] for k in changed},
                  public_changes=[k for k in cfg['public'] if cfg['aliases'][k] in changed])
        save(out/'initialization.json',zero)
        check(provisional['time']==published['time']==0 and owner.native_requests==1 and not owner.transactions
              and published['consumedEpoch']==published['rejectedCommits']==0 and not published['commitRequest']
              and not zero['public_changes'] and all(type(provisional[k]) is bool and type(published[k]) is bool
              for k in changed),'Unsafe initialization or missed zero-time event')
        owner.clock.snapshot=dict(published)
        payload={k:0. for k in spec['payload']}
        channels=spec['read_channels']
        with (out/'native.csv').open('x',newline='',buffering=1) as f, (out/'progress.jsonl').open('x',buffering=1) as progress:
            w=csv.writer(f)
            w.writerow(channels)
            for tick in range(end+1):
                row=owner.snapshot
                check(abs(row['time']-tick*.1)<1e-7 and row['rejectedCommits']==0 and
                      all(math.isfinite(row[k]) for k in channels),'Invalid physical step')
                w.writerow(row[k] for k in channels)
                if tick%100==0 or tick==end:
                    status=dict(tick=tick,epoch=row['consumedEpoch'],pressure=row['rec.evapP'],
                        rework_kg=row['rec.rawKg'],admitted_kg=row['wet.admittedMass'],
                        phase=[x.phase for x in supervisor.plc.lines],stock_kg=row['wet.stock.raw.mass'])
                    progress.write(json.dumps(status)+'\n')
                    if tick%5000==0 or tick==end:
                        print(status,flush=True)
                if tick==end:
                    if supervisor.bank:
                        supervisor.bank.finish(tick,{k:row[cfg['aliases'][k]] for k in cfg['public']})
                    break
                if tick:
                    seen={k:row[cfg['aliases'][k]] for k in cfg['public']}
                    command=supervisor.scan(tick,seen,payload)
                    if command!=payload:
                        payload=command
                        await owner.stage(f'wet-{tick}',dict(payload))
                await owner.advance_to((tick+1)*.1)
        check(all(v['status']=='consumed' and v['payload_matches'] for v in owner.transactions.values()),
              'Incomplete controller receipt')
        save(out/'terminal.json',await terminal(owner,end,plan['clock']['recovery_s']))
        closed=True
    finally:
        await owner.close(graceful=closed)
        save(out/'history.json',supervisor.history())
    check(owner.process.returncode==0 and not owner.unresolved_step_request,'Controller termination failure')
    save(out/'result.json',dict(end_tick=end,transactions=owner.transactions,native_requests=owner.native_requests,
                                exit_code=owner.process.returncode,**SCOPE))


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('trial')
    cli.add_argument('stage',choices=('connection','shared','production'))
    cli.add_argument('--prerequisite')
    a=cli.parse_args()
    check(re.fullmatch('live[0-9]{2,3}',a.trial),'Expected fresh acquisition folder')
    out=BASE/a.trial
    out.mkdir(exist_ok=False)
    start=time.monotonic()
    try:
        plan,cfg,native,bridge=validate(a.stage,a.prerequisite)
        save(out/'registration.json',dict(stage=a.stage,control=PIN,prior=a.prerequisite,
             terminal_policy=POLICY_PIN,stands=STAND_PIN,finite_rack=a.stage=='production',
             build=plan['build'],launcher=sha(ROOT/'setup/launch_recovered_plant.ps1'),runner=sha(Path(__file__)),
             inputs=CONTROLS,**SCOPE))
        operation=acquire(a.stage,out,plan,cfg,native,bridge)
        asyncio.run(asyncio.wait_for(operation,plan['max_wall_s'][a.stage]))
        save(out/'cost.json',dict(elapsed_s=time.monotonic()-start))
        files=['native.csv','history.json','progress.jsonl','registration.json','result.json','cost.json','initialization.json','terminal.json',
               'owner/io_events.jsonl','owner/native_frames.jsonl','owner/native.log','owner/native_res.csv']
        save(out/'receipt.json',{k:sha(out/k) for k in files})
        print('Closed',sha(out/'receipt.json'),flush=True)
    except BaseException as error:
        save(out/'failure.json',dict(error=repr(error),traceback=traceback.format_exc(),
                                      elapsed_s=time.monotonic()-start,**SCOPE))
        raise


if __name__=='__main__':
    main()
