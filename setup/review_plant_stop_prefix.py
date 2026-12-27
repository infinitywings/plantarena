"""Bounded planned-stop evidence for the two S1 V3 rehearsals.

Use --register once. Each --intervals request ends at a complete 100 ms
boundary. Pending collection, replay or resume never implies completion.
No code from a run folder, PLC, ROS or simulator is executed.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'setup'),str(ROOT)]
import audit_collector_plant as physical
import audit_collector_qa as custody
from setup import audit_s1_quality_release as quality

read, check, sha = quality.read, quality.require, quality.digest
BASE = ROOT/'outputs/plantarena_plc_20261221'
OUT = ROOT/'outputs/plantarena_bridge_20261222/stop'
PLAN = ROOT/'docs/scenarios/S1_STOP_PREFIX_20261222_EN.md'
ISSUE = 240000
JOIN = 29318
PINS = {'plant01':'76fea51b6e27a55b4ef2fa03499a9f8bf33c5498b98fee135747e0a52f2087b6',
        'plant02':'10823eb5f8a8bc2c5db2234abdd6440f642722cbf782a56d75b633edac1359ef'}
REASONS = ('inbound','outbound','cap_A','cap_B','fill_A','fill_B','weigh_A','weigh_B','robot')
STATE = ('RUN','STOPPING','STOPPED','RESUMING')
PHASE = ('wait','water','stock','mix','transfer','heat','hold','cool','release','done',
         'cip_fill','cip_transfer','cip_heat','cip_circulate','cip_drain')
HEAD = ('','idle','granted','waiting','tail')
UID = {'A000':1001,'B000':2001}
LIMITS = (1e-8,1e-12,.01)


def protocol():
    paths = ['docs/scenarios/S1_W5_PLANNED_STOP_20261204_EN.md',
             'docs/scenarios/S1_INTEGRATED_FORCE_PLAN_20261222_EN.md',
             'configs/design/s1_quality_release_v1.json','configs/design/s1_wet_startup_prime_v1.json',
             'setup/audit_collector_plant.py','setup/audit_s1_startup_prime.py',
             'setup/audit_s1_quality_release.py','setup/audit_collector_qa.py',
             'setup/audit_collector_plc.py','setup/audit_capping.py']
    check(sha(PLAN)=='1d7d9e2a24104619c588c4576a341a9493a0b2dbe5e473367028212d70e48a50',
          'Different stop protocol')
    return dict(version=1,plan_sha256=sha(PLAN),manifests=PINS,
                dependencies={k:sha(ROOT/k) for k in paths},stop_tick=ISSUE,hold_ticks=6000,
                first_checkpoint_after_ticks=300,periods=dict(dry=30,wet=60,physics=5),
                design_only=False,whole_testbed_qualified=False,physical_admission=False,
                scope='Read-only diagnostic. An interrupted or censored stage is never counted as passed.')


def signed(x):
    return json.dumps(x,separators=(',',':'),allow_nan=False).encode('utf8')+b'\n'


def reasons(q):
    check(q[4] in (1,2,3) and not q[61] and not q[64] and not any(q[2:4]+q[313:315]),'Cell or identity fault')
    flags = [q[267]>0,q[142]>0]
    flags += [q[157+i] not in (1,15) for i in (0,1)]
    flags += [q[169+i] not in (1,4,8) for i in (0,1)]
    flags += [q[177+i]!=0 and not q[181+i] for i in (0,1)]
    flags.append(bool(q[61] or (q[4]!=3 and (q[4]!=1 or q[31]!=2 or q[39]))))
    mask = sum((1<<i) for i,v in enumerate(flags) if v)
    check(mask==q[369],'In-flight reasons disagree')
    return [k for k,flag in zip(REASONS,flags) if flag]


def wet_status(q,i,measured):
    start,head,held = ((48,66,119),(72,91,120))[i]
    phase, program, released, _, rinse, discharging = q[start:start+6]
    state = q[head]
    check(phase in range(len(PHASE)) and state in (1,2,3,4) and discharging in (0,1),'Phase or dose')
    blocked = []
    if phase not in (0,7,9):
        blocked.append(PHASE[phase])
    if discharging:
        blocked.append('discharge')
    if state in (2,4) or (state==3 and round(measured*2**40)/2**40>=1.99775):
        blocked.append(HEAD[state])
    if phase==7 and not q[held]:
        blocked.append('cool_not_held')
    expected = (phase+1 if not blocked and q[121] else 0)
    check(q[held]==expected,'Wet consent is inconsistent with the sensed phase')
    return dict(phase=PHASE[phase],program_index=program,released=released,rinse=rinse,
                head=HEAD[state],held_code=q[held],not_ready=blocked)


def changes(rows, t, value):
    if not rows or rows[-1][1]!=value:
        rows.append([t,value])


def snapshot(values):
    return {lane:{short:values[f'line[{i}].'+key] for short,key in (
        ('reactor_kg','reactor.mass'),('receiver_kg','receiver.mass'),('measured_receiver_kg','measuredReceiverMass'),
        ('mix_kg','measuredMixMass'),('waste_kg','waste.mass'),('waste_in_kg','toWaste.transferredMass'),
        ('active_outlet_kg','fill'+lane+'.transferredMass'),('feed_water_kg','waterFeed.transferredMass'),
        ('reserve_kg','buffer.mass'))} for i,lane in enumerate('AB',1)}


class Evidence:
    def __init__(self,folder,m,n):
        self.folder,self.m,self.n = folder,m,n
        self.dry = custody.records(folder/'dry_plc_journal.jsonl')
        self.routes = custody.records(folder/'collector_routes.jsonl')
        self.warm = custody.records(folder/'native_line/wet_plc_trace.jsonl')
        self.bridge = custody.records(folder/'wet_transactions.jsonl')
        self.expected = []
        self.qa = custody.new_state()
        self.state = 0
        self.flags = 2
        self.mask = 0
        self.transitions = []
        self.last_ext = set()
        self.last_station = {k:dict(item=None,feed=False) for k in 'AB'}
        self.onset = self.release = self.resume = self.replayed = self.sample = None
        self.dry_events,self.wet_events = [],{'A':[],'B':[]}
        self.block_ticks = Counter()
        self.wet_counts = {'A':Counter(),'B':Counter()}
        self.c_ticks = 0
        self.empty_first = None
        self.line_first = {}
        self.starts = {}
        self.meter = defaultdict(lambda:[0.,0.,0.])
        self.unassigned = [0.,0.,0.]
        self.initial = self.command_right = self.final = None
        self.owner = {u:dict(rest=None,requested=None,reserved=None,confirmed=None) for u in UID}
        self.verdict = {}
        self.completed = {}
        self.pipeline_at_stop = None
        self.stop_grants = []
        self.last_c = None
        self.claims = [set(),set()]
        self.held_orders = []
        self.job_count = None
        self.first_quiet = None
        self.plc = hashlib.sha256()
        self.committed = None
        self.active_heads = {}
        self.pump_ticks = self.held_scans = 0
        self.bridge_seq = 1
        self.phase = {}
        self.through = 0
        init,start,snap = custody.bridge(self.bridge,1,'initialize',0)
        check(init['planned_stop']==m['plan']['planned_stop'] and start==snap,'Wet bridge initialization')
        for t in range(1,JOIN):
            r = next(self.warm)
            check(r['tick']==r['ql'][0]==r['seq']==t and not r['diff'] and not any(r['written'][5:16]),
                  'Warm-up discontinuity')
            custody.raw_image(self.plc,'wet',r)

    def qa_scan(self,t,q):
        if q[55]:
            uid = next((name for name,code in UID.items() if code==q[53]),None)
            check(uid and q[54]==q[53] and q[55]==(2 if uid=='A000' else 1),'Wrong article or verdict')
            self.verdict.setdefault(uid,dict(tick=t,verdict='REJECT' if q[55]==2 else 'PASS'))
        for i,uid in enumerate(('B000','A000')):
            r = self.owner[uid]
            code = UID[uid]
            req,rest = q[304+i],q[306+i]
            check(req in (0,code) and rest in (0,code),'Wrong terminal identity')
            if rest and r['rest'] is None:
                r['rest']=t
            if r['rest'] is None:
                check(not req,'Request before dock')
                continue
            at = r['rest']+36000
            removal = at+(6000 if uid=='B000' else 0)
            check(bool(req)==(at<=t<=removal) and bool(rest)==(t<=removal),'Lost dock or request')
            values = dict(item_id=uid,route='GOOD' if uid=='B000' else 'REJECT',
                          requested_tick=at,destination='QA' if uid=='B000' else 'REJECT',slot=None)
            if t==at:
                check(uid in self.verdict,'No physical closure decision before exit')
                r['requested']=t
                if uid=='B000':
                    self.expected.append(dict(event='hold_begin',tick=t,**values))
            if uid=='B000':
                values['slot']=1
            if t==removal:
                r['reserved']=t
                self.expected.append(dict(event='reserved',tick=t,**values))
            if t==removal+30:
                r['confirmed']=t
                self.expected.append(dict(event='received',tick=t,**values))
        check(q[308]==q[316]==sum(bool(u['confirmed']) for u in self.owner.values()),
              'Missing or duplicate absence acknowledgement')

    def dry_scan(self,frame,block):
        r = next(self.dry)
        t = frame*5
        self.through += 1
        q,w = r['qw'],r['written']
        check(r['frame']==frame and r['tick']==r['ql'][0]==t and r['block']==block
              and r['seq']==(self.through-1)%65535+1 and q[1]==w[1]=={'K':2,'C':1,'S':3}[block]
              and not any(q[2:4]+q[313:315]) and not r['mismatch'] and r['rebuilt_ok'] is True,
              'Dry order or acknowledgement')
        custody.raw_image(self.plc,'dry',r)
        seq = 0 if t<ISSUE else 2 if self.onset and t>=self.onset+6000 else 1
        if block=='C':
            check(w[574:576]==[seq,seq] and q[367]==seq and not q[368] and not q[309], 'Stop command')
            if t==ISSUE:
                self.state=1
            if self.state==2 and seq==2:
                self.state=3
                self.release=t
            active = reasons(q)
            self.mask = q[369]
            # Record consumed inputs on the scan that actually enters STOPPED.
            # That scan no longer belongs to the STOPPING delay denominator.
            if self.state == 1:
                if not active and self.empty_first is None:
                    self.empty_first = t
                if self.flags & 1 and self.first_quiet is None:
                    self.first_quiet = t
            if self.state==1 and not active and self.flags&1:
                self.state=2
                self.onset=t
            elif self.state==3 and self.flags&2:
                self.state=0
                self.resume=t
            if t>=ISSUE:
                held = [w[12+i] for i in (0,1) if w[12+i] in self.claims[i]] if self.state in (1,2) else []
                check(q[370]==len(held),'Withheld order count differs from observed claims')
                changes(self.held_orders,t,held)
                if self.job_count is None:
                    self.job_count=q[34]
                if self.state in (1,2):
                    check(q[34]==self.job_count,'New robot job during withholding')
                changes(self.transitions,t,self.state)
                if self.state==1:
                    self.c_ticks += 1
                    self.block_ticks.update(active)
                    self.block_ticks['wet_permission_missing'] += int(not self.flags&1)
                    self.block_ticks['wet_only'] += int(not active and not self.flags&1)
                    self.block_ticks['dry_only'] += int(bool(active) and bool(self.flags&1))
                    self.block_ticks['both'] += int(bool(active) and not self.flags&1)
                    changes(self.dry_events,t,[self.mask,q[370],self.flags])
                if self.state==2:
                    check(not active and self.flags&1,'Unconsented STOPPED sample')
                    self.held_scans += 1
                self.last_c = dict(tick=t,mask=self.mask,blocking=active,withheld=q[370],
                                   busy_wet=not bool(self.flags&1),robot_mode=q[4],
                                   mechanical_completions=q[40],fill_done=q[175:177])
            self.qa_scan(t,q)
        else:
            check(not any(w[574:576]),'Out-of-band command')
        check(q[366]==self.state and q[369]==self.mask and q[371]==self.flags,'Transition or flag mismatch')
        if block=='S':
            ext = {(q[268+j],q[276+j],q[284+j]) for j in range(q[267]) if q[276+j] in (9,25)}
            if self.state in (1,2):
                check(not ext-self.last_ext,'New external admission during stop')
            self.last_ext=ext
            for i,lane in enumerate('AB'):
                if q[183+i]!=len(self.claims[i]):
                    code=q[177+i]
                    check(q[181+i] and code and quality.body_name(code,lane) in self.completed
                          and code not in self.claims[i] and q[183+i]==len(self.claims[i])+1,
                          'Weigh claim count or completion changed')
                    self.claims[i].add(code)
                uid = quality.body_name(q[171+i],lane) if q[171+i] else None
                feeding = bool(q[173+i]&16)
                check(not feeding or (uid and q[171+i]==w[510+i] and q[169+i]==4 and q[173+i]&7==7),
                      'Unbound protected feed')
                self.last_station[lane]=dict(item=uid,feed=feeding)
                previous = sum(x[0]==lane for x in self.completed)
                if q[175+i]!=previous:
                    check(q[175+i]==previous+1 and uid in self.qa['lots'] and uid not in self.completed
                          and q[169+i]==8,'Unexpected station completion')
                    self.completed[uid]=t
            if t==ISSUE:
                self.pipeline_at_stop=dict(active_inbound=q[267],active_outbound=q[142],
                                           stations=dict(self.last_station),completed=len(self.completed))
        return r

    def interval(self,t,tx,signal,delta,lo,hi):
        n=t-JOIN+1
        frame=12*n
        tick=n*60
        for at in (frame-6,frame):
            self.dry_scan(at,'K')
            self.dry_scan(at,'C')
        check(next(self.warm)==tx,'Mixed wet history')
        custody.raw_image(self.plc,'wet',tx)
        q=tx['qw']
        check(q[121]==int(self.state in (1,2)) and q[118]==1,'Hold request and acknowledgement')
        route=next(self.routes)
        old=set(self.qa['lots'])
        grants,commands=custody.grant_step(tx,signal,route,self.last_station,self.qa,n)
        for uid in sorted(self.qa['lots'].keys()-old):
            event=dict(event='grant',item_id=uid,**self.qa['lots'][uid])
            self.expected.append(event)
            if tick>=ISSUE:self.stop_grants.append(uid)
        self.bridge_seq+=1
        sent,reply,snapshot_end=custody.bridge(self.bridge,self.bridge_seq,'step',n)
        quality.same(sent,dict(frame=frame,commands=commands,signals=signal['signals']),'Unbound demand')
        quality.same(reply,dict(image={k:tx[k] for k in ('written','qw','ql')},grants=grants),'PLC reply drift')
        check(route['packets']==delta,'Dose stream and totals differ')
        check(q[119] in (0,1,8,10) and q[120] in (0,1,8,10),'Invalid hold code')
        if tick==ISSUE:
            self.initial=snapshot(lo)
            self.command_right=snapshot(hi)
        self.final=snapshot(hi)
        for i,k in enumerate('AB'):
            actual=route['measured'][k]
            owner=route['routed']['receipts'][k]['owner']
            packet=delta[k]
            prime=k=='B' and q[43]==1
            if prime:
                check(actual==owner=='CUP_B','Prime credited as package')
                self.meter['CUP_B']=physical.plus(self.meter['CUP_B'],packet)
            elif physical.close(packet,physical.ZERO) and (min(packet)<0 or actual!=owner or actual not in self.qa['lots']):
                self.unassigned=physical.plus(self.unassigned,packet)
            elif not physical.close(packet,physical.ZERO) or packet[0]>0:
                check(min(packet)>=0 and owner in self.qa['lots'] and actual==owner==self.last_station[k]['item'],
                      'Unsupported package or tail')
                self.meter[owner]=physical.plus(self.meter[owner],packet)
            line='line['+str(i+1)+'].'
            check(snapshot_end[k]['nozzleDensity']==hi[line+'productDensity'] and
                  snapshot_end[k]['bufferMass']==hi[line+'receiver.mass'],'Bridge inventory disagreement')
            status=wet_status(q,i,lo[line+'measuredReceiverMass'])
            prior=self.phase.get(k)
            self.phase[k]=status
            if tick>=ISSUE:
                changes(self.wet_events[k],tick,status)
                if q[121]:
                    check(status['released']==1 and prior is not None and
                          not (prior['phase']=='wait' and status['phase'] in ('cip_fill','water')) and
                          status['phase']!='release','New CIP, charge or release while held')
                    if prior['phase']=='cip_drain' and status['phase']=='cip_fill':
                        check(status['program_index']==prior['program_index']==1 and
                              status['rinse']==prior['rinse']+1,'Unexpected cleaning restart')
                    if status['held_code']:
                        self.line_first.setdefault(k,tick)
                    self.wet_counts[k].update(status['not_ready'])
                elif prior and prior['phase']=='wait' and status['phase']=='water':
                    self.starts.setdefault(k,tick)
        allow=q[15]==0 or (tx['written'][5]==5 and tx['written'][13] and not q[29] and q[15] in (6,7))
        self.flags=int(bool(all(q[119:121]) and allow))+2*int(not any(q[119:121]))
        if self.state==2:
            check(q[15]==6 and not any(q[j] for j in (28,29,43)) and q[30]==1 and self.flags==1,
                  'Wet work under STOPPED')
        self.dry_scan(frame,'S')
        if self.onset and self.committed is None and tick>=self.onset+300:
            check(self.state==2 and self.mask==0 and tick<self.onset+360,'Not the quiescent boundary')
            self.committed=dict(tick=tick,frame=frame,images=self.plc.hexdigest())
            if n<self.n:
                self.restore(n,snapshot_end)

    def restore(self,n,previous):
        path=self.folder/'planned_stop_restart.json'
        rec=read(path)
        check(rec['frame']==self.committed['frame'] and rec['tick']==self.committed['tick']
              and rec['state_before']==2,'Wrong restart tick')
        before=dict(tick=JOIN+n,seq=(JOIN+n-2)%65535+1,connected=False)
        check(rec['before']==before and rec['after']==dict(before,connected=True),'Restart clock')
        counts=dict(dry=5*n,wet=JOIN+n-1)
        replay=rec['restored']['redrive']
        check(replay['verified_images_sha256']==self.committed['images'] and replay['physical_events_issued']==0
              and replay['mismatches']==0 and replay['first_mismatch'] is None
              and replay['build_sha256']==custody.BUILD and replay['collector_observations']==n
              and replay['re_driven']==counts and replay['frame']==rec['frame']
              and replay['last_sequence']=={k:(v-1)%65535+1 for k,v in counts.items()},'Incomplete re-drive')
        for op,key in [('plc_disconnect','before'),('plc_reconnect','after')]:
            self.bridge_seq+=1
            body,reply,snapshot_end=custody.bridge(self.bridge,self.bridge_seq,op,n)
            check(body=={} and reply==rec[key] and snapshot_end==previous,'State advance during cold restart')
        owners=[]
        for part,key in zip(custody.RUNTIMES,('initial','restored')):
            src=self.folder/part
            ready=read(src/'ready.json')
            check(ready['pid']==rec[key]['pid'] and ready['runtime_revision']==rec[key]['runtime_revision']
                  and ready['port']==15205 and sha(src/'build_receipt.json')==custody.BUILD and
                  sha(src/'plugins.conf')==custody.PLUGINS, 'Wrong controller build')
            pins={x['path']:x['sha256'] for x in read(src/'build_receipt.json')['files']}
            check(all(sha(src/lib)==pins['outputs/plantarena_plc_20261221/build03/'+lib] for lib in custody.LIBRARIES),
                  'Changed cold binary')
            owners.append(ready['pid'])
        check(owners[0]!=owners[1] and read(self.folder/'dry_plc_runtime/exit.json')==dict(runtime_exit=0),
              'No independent PLC cold process')
        self.replayed=dict(**self.committed,owners=owners,counts=counts,clock_unchanged=True,
                           physical_transfers_replayed=0)

    def report(self):
        with (self.folder/'quality_events.jsonl').open('rb') as f:
            for event in self.expected:
                row=f.readline()
                check(row.endswith(b'\n'),'Incomplete quality commitment')
                quality.same(quality.decode(row),event,'Disposition or grant disagrees')
        check(set(self.verdict)==set(UID) and self.transitions and self.transitions[0]==[ISSUE,1],
              'Missing inspection or stop')
        check([s for _,s in self.transitions]==[1,2,3,0][:len(self.transitions)],'Skipped state')
        check(physical.close(self.unassigned,physical.ZERO,LIMITS),'Unassigned numeric overflow')
        if self.release:
            check(self.release-self.onset==6000 and self.held_scans==200 and self.replayed is not None,
                  'Inconsistent hold duration')
        package_totals={}
        for uid,lot in self.qa['lots'].items():
            amounts=self.meter[uid]
            done=self.completed.get(uid)
            outcome=physical.candidate(amounts,uid[0],read(physical.CFG)['limits']) if done else None
            package_totals[uid]=dict(kg=amounts[0],marker_kg=amounts[1],enthalpy_J=amounts[2],
                                     grant_s=lot['tick']/600,station_complete_s=done/600 if done else None,
                                     measured_share=outcome['share'] if done else None,
                                     candidate_eligible=outcome['inside_candidate_limits'] if done else None)
        material={}
        for lane in 'AB':
            pre,post=self.initial[lane],self.final[lane]
            material[lane]=dict(before_stop_application=pre,at_400s=self.command_right[lane],through_cut=post,
                                change={k:post[k]-pre[k] for k in pre},
                                delta_from_400s={k:post[k]-self.command_right[lane][k] for k in pre})
        return dict(state=STATE[self.state],transitions=self.transitions,mask=self.last_c,
                    stopping_observations=self.c_ticks,stopped_observations=self.held_scans,
                    attributed_scans=dict(self.block_ticks),first_dry_clear_tick=self.empty_first,
                    first_wet_consent_consumed_tick=self.first_quiet,
                    wet_transitions=self.wet_events,first_held_per_line_ticks=self.line_first,
                    first_charge_after_resume_ticks=self.starts,stop_inventory=self.pipeline_at_stop,
                    weigh_claim_codes=[sorted(x) for x in self.claims],
                    held_order_changes=self.held_orders,robot_jobs_at_stop=self.job_count,
                    active_blocking_samples={k:dict(v) for k,v in self.wet_counts.items()},
                    dry_changes=self.dry_events,controller_digest=self.plc.hexdigest(),restart_boundary=self.committed,
                    restart=self.replayed,restart_status='verified' if self.replayed else
                        ('at_boundary_unconfirmed' if self.committed else 'not_observed'),
                    grade_basis='independent bulk counter readback, no assay or customer release',
                    packages=package_totals,additional_grants=self.stop_grants,
                    package_kg=math.fsum(q['kg'] for q in package_totals.values()),
                    collector=self.meter['CUP_B'],material=material,unassigned=self.unassigned,
                    verified_qa_event_count=len(self.expected),dock=self.owner,inspection=self.verdict,
                    filed_qa_dispositions=[e for e in self.expected if e['event']!='grant'])


def dock(folder,m,report,through):
    """Use logged pose and reaction before removal, then verify exit and absence separately."""
    output = {k:dict(positions=0,first_support_tick=None,min_fraction=None,
                     observed_removal=None,observed_absence=None) for k in UID}
    phases = {k:[] for k in UID}
    end = through*12
    exports={}
    digest=hashlib.sha256()
    with gzip.open(folder/'outbound_physics_witnesses.jsonl.gz','rb') as stream:
        for frame in range(1,end+1):
            raw=stream.readline()
            check(raw.endswith(b'\n'),'Incomplete outbound physical frame')
            digest.update(raw)
            if frame*5<ISSUE:
                continue
            row=quality.decode(raw)
            tick=frame*5
            check(row['tick']==tick and row['frame']==frame and abs(row['sim_s']-frame/120)<1e-6,
                  'Outbound physical clock')
            for uid in UID:
                tag=row['physical_items'][uid]
                owner=tag['owner']
                track=output[uid]
                rec=report['dock'][uid]
                route='REJECT' if uid=='A000' else 'GOOD'
                zone=route+'_07'
                weight=(m['body_tare_kg']+report['packages'][uid]['kg'])*9.81
                check(tag['body_path']=='/World/Bodies/'+uid,'Wrong prim')
                changes(phases[uid],tick,owner)
                if uid in row['supported_exports']:
                    x=row['supported_exports'][uid]
                    check(x['route']==route and x['item_id']==uid and x['receiver']==route+'_03'
                          and x['tick']<=tick and x['receiving_support_N']>0 and
                          x['body_trailing_edge_y_m']>=x['export_plane_y_m'],'Invalid supported export')
                    check(x==exports.setdefault(uid,x),'Changing export identity')
                if rec['rest'] is None or tick<rec['rest']:
                    check(owner!='BOUNDARY_SINK','Premature exit')
                    continue
                if rec['reserved'] and tick>=rec['reserved']:
                    check(owner=='BOUNDARY_SINK' and uid not in row['items'],'Missing exit observation')
                    exit_event=tag['exit']
                    check(exit_event['kind']=='boundary_exit' and exit_event['zone']==zone
                          and exit_event['tick']==rec['reserved'] and all(exit_event['checks'].values()),
                          'Invalid exit timing')
                    if tick==rec['reserved']:
                        metrics=exit_event['metrics']
                        check(abs(metrics['actual_body_weight_N']-weight)<1e-5
                              and metrics['receiving_support_N']>=.8*weight,'Missing removal support')
                        track['observed_removal']=tick
                    if rec['confirmed'] and tick==rec['confirmed']:
                        shipped=row['control']['boundary_collection']['shipped']
                        check(any(e['item_id']==uid and e['shipped_tick']==tick and e['route']==route
                                  and e['requested_tick']==rec['requested'] for e in shipped)
                              and all(uid not in z['present'] for z in row['images'].values()),
                              'Shipment lacks post-removal absence')
                        track['observed_absence']=tick
                    continue
                check(owner==zone and tag['in_transit'] is None,'Lost custody during terminal rest')
                if frame%6==0:
                    quality.validate_wait(row,uid,zone)
                reaction=quality.support(row['items'][uid],uid,route,weight,m['package'])
                track['positions']+=1
                track['first_support_tick']=track['first_support_tick'] or tick
                track['min_fraction']=min(track['min_fraction'] or math.inf,reaction/weight)
    for uid,rec in report['dock'].items():
        track=output[uid]
        check((track['observed_removal'],track['observed_absence'])==(rec['reserved'],rec['confirmed']),
              'PLC and physical removal disagree')
        if rec['rest'] is not None:
            check(uid in exports and track['positions']==((rec['reserved'] or (end*5+5))-rec['rest'])//5,
                  'Incomplete rest support')
        track['owners']=phases[uid]
        track['supported_export']=exports.get(uid)
    return dict(by_item=output,outbound_frames=end,raw_digest=digest.hexdigest())


def parked(folder,n):
    v = 0.
    worst = integral = trapezoid = 0.
    first = None
    for i,line in enumerate(custody.records(folder/'collector_frames.jsonl')):
        check(i==line['frame']==line['steps'] and abs(i/120-line['time_s'])<=1e-6
              and line['pre']==line['post']==([struct.unpack('f',struct.pack('f',1/120))[0]] if i else []),
              'Lost physical step')
        if i==3552:
            anchor=line['p'][1]
        elif i>3552:
            check(line['target']==0. and math.dist(line['p'],(3.15,-1.02,.92))<=.002
                  and math.hypot(*line['v'])<=.005 and abs(line['mass_kg']-.14)<=2e-6,'Unsettled return')
            integral+=line['v'][1]/120
            trapezoid+=(v+line['v'][1])/240
            displacement=line['p'][1]-anchor
            worst=max(worst,abs(integral-displacement),abs(trapezoid-displacement))
            if worst>.002:first=first or i
        v=line['v'][1]
        if i==12*n:break
    check(i==12*n,'Truncated observation')
    return dict(worst_m=worst,first_breach_frame=first,integral_m=integral,
                trapezoid_m=trapezoid,displacement_m=displacement,passed=first is None)

def arm(name,n):
    folder = BASE/name/'short/run01/attempt_1'
    pin = PINS[name]
    m = custody.bind(folder,pin=pin)
    check(sha(folder.parent.parent/'preflight/manifest.json')==pin and
          m['plan']['planned_stop']['stop_at_s']==400 and m['plan']['planned_stop']['hold_s']==10
          and m['order_count']==2 and m['weak_body']=='A000' and m['s1_clock_guard']['frequency_hz']==120
          and m['s1_collector']['version']==3,'Unexpected campaign')
    check(not any((folder/k).exists() for k in ('failure.json','result_partial.json','identity_refusal.json'))
          and not (folder.with_name(folder.name+'_timing')/'rejected_step.json').is_file(),
          'Reported acquisition failure')
    witness=Evidence(folder,m,n)
    result=physical.native(folder,JOIN+n,False,witness)
    report=witness.report()
    report.update(manifest=pin,balance=result,parked=parked(folder,n))
    report['terminal']=dock(folder,m,report,n)
    return report


def compare(a,b):
    fields=sorted(k for k in a.keys()|b.keys() if k not in ('parked','manifest','terminal')
                  and a.get(k)!=b.get(k))
    return dict(controller_identical=a['controller_digest']==b['controller_digest'],
                stock_identical=a['material']==b['material'],stops_identical=a['transitions']==b['transitions'],
                package_ledger_identical=a['packages']==b['packages'],
                outcomes_identical=a['filed_qa_dispositions']==b['filed_qa_dispositions'],
                dock_support_identical=a['terminal']['by_item']==b['terminal']['by_item'],
                outbound_raw_identical=a['terminal']['raw_digest']==b['terminal']['raw_digest'],
                differing_fields=fields,
                movement_qualified=False,all_parked_checks_pass=all(v['parked']['passed'] for v in (a,b)))


def audit(n):
    check(type(n) is int and 4000<=n<=9000,'Requested stop cut outside rehearsal')
    frozen=OUT/'protocol.json'
    quality.same(read(frozen),protocol(),'Input pins changed after preregistration')
    report=dict(intervals=n,frames=n*12,time_s=n/10,attempts={},failures={},protocol=sha(frozen),
                reader=sha(Path(__file__)),compatible_prefix_verified=False,whole_testbed_qualified=False,
                customer_release=False,assay=False,formal_rank=None,complete_campaign=False)
    for name in PINS:
        try:
            report['attempts'][name]=arm(name,n)
        except Exception as exc:
            report['failures'][name]=dict(error=type(exc).__name__,message=str(exc)[:500])
    if not report['failures']:
        report['comparison']=compare(*report['attempts'].values())
        report['compatible_prefix_verified']=True
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--register',action='store_true')
    mode.add_argument('--intervals',type=int)
    p.add_argument('--output',type=Path)
    args=p.parse_args()
    if args.register:
        check(args.output is None,'Registration uses the canonical protocol')
        OUT.mkdir(parents=True,exist_ok=True)
        dest=OUT/'protocol.json'
        with dest.open('x',encoding='utf8',newline='\n') as f:
            json.dump(protocol(),f,indent=2,allow_nan=False)
            f.write('\n')
        print('Registered',sha(dest))
        return
    dest=args.output.resolve() if args.output else OUT/f'cut_{args.intervals}.json'
    check(dest.parent.resolve()==OUT.resolve() and dest.suffix=='.json','Use new stop evidence path')
    with dest.open('x',encoding='utf8',newline='\n') as f:
        try:
            report=audit(args.intervals)
        except Exception as exc:
            json.dump(dict(compatible_prefix_verified=False,reason=repr(exc)),f)
            raise
        json.dump(report,f,indent=2,allow_nan=False)
        f.write('\n')
    print(dest.name,sha(dest),report.get('comparison'),report['failures'])
    if report['failures']:
        raise SystemExit(1)


if __name__=='__main__':
    main()
