"""Read-only S1 collector IEC commissioning review. No PLC or simulator imports.

Audit the two build receipts, submitted words, returned IEC images and
the actual next-step native latches. All switch and grant expectations
come from measured data and the specified commissioning interventions.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import difflib
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.materialflow import wet_plc as wire

D = ROOT/'outputs/plantarena_plc_20261221'
PREV = ROOT/'outputs/plantarena_diag_20261221'
QA = ROOT/'outputs/s1_release_20261221/trial01/short'
QA_WET = QA/'run01/attempt_1/native_line/wet_plc_trace.jsonl'
BUILD = D/'build01'
OLD = QA/'build'
J = 29318
SCANS = 420
STOP = J+SCANS
SCALE = 2**40
HEAD = 'line[2].fillB.'
META = (15,27,28,29,30,31,43,44,45,46,47)
FIELDS = ('Phase','Move','Dose','Drain','Permit','Failure','Destination','CupDoses','Blocked','Age','Echo')
INS = ('Active','Indexed','Home','Up','High','Available','Low','Fault','Quiet','Echo','Clear')
# Input channel numbers differ from the PLC's output order. These are
# the model's slots, in native applied[1] ... applied[28] order.
OUTPUTS = (8,9,16,17,18,19,22,24,32,33,34,35,38,40,12,10,13,11,20,21,36,37,23,39,25,41,26,42)
FIXED = {
    OLD/'plant_gc/PlantControl.st':'9f6511b6bb9a935f3dec9c1c6a092af9f17e4ec922138ed746ae6b14b43312c3',
    OLD/'plant_gc/plan_constants.json':'ab0e9aafd5992b1c273f80f4c354b0f6e16141a3ca4f048c4309c74dbb0ff0ed',
    OLD/'build_receipt.json':'0786361818ad03ff1788a4cbc8445a67a960f5d727c0e0237ec76fa82b809dab',
    QA/'preflight/manifest.json':'91a3b651a3c5a3f0398b6cc65e78015d9b94603c8a00e87c4b480103feb75dc0',
    QA_WET:'3af046145967508566c66d8f2ea0a660b2804e4f0e9a89cca9ccb1f350391d43',
    PREV/'live_review/hr01.json':'4206f1e1dcee29eb17cd1f575f77bc5f4b4e40243313ba177204102bbb18e29a',
    BUILD/'plant_gc/PlantControl.st':'10999f8713e371a6c8b345a1280d38d52cb82e3127b6494839848cd92781a99f',
    BUILD/'plant_gc/plan_constants.json':'214d09e0de06408bbc10b57089dc5668cbdde14efcd42128eba2bec5cf3bce0a',
    BUILD/'build_receipt.json':'c233d944aa6c52309fcebc11152c73c042406db46240013970a63486ee916220',
    BUILD/'generated/generated.cpp':'0a31a95ab1d86f4922449a2c4d3f9f136f29515cfa839dfaaf49b6af562baa3d',
    ROOT/'plc/collector/StartupCollector.st':'4ab7958cadf526d2ebc96de5b3edbb0b3bb736f371e3d229bdc832e0aaf831a2',
    ROOT/'setup/build_collector_source.py':'7c9d36c1e4094bfc7e6868206214a7c57790dc4493210bc7d9e8623baefb9ece',
    ROOT/'sim/materialflow/wet_plc.py':'e21857fc8becbd336059aba55030445e7428331a3703efa411d2340aec3c7c4a',
    ROOT/'setup/build_plant_plc.py':'29879738a6cbc76c46e24e27724f30f0edfda9f12e3fd70d48f42010d88bb29d',
    ROOT/'setup/compile_plant_plc.mjs':'9407e0d7ef664ad77509cda48fa5cf8919177416299ded06481823f6f9aad6cc',
    D/'probe01/probe.jsonl':'0feef9efbb3038ad157427610d61c6c5ceeb16c6856f4295f7b9856c1abc1634',
    ROOT/'configs/design/s1_collector_join_v1.json':'293e87d1f8759591be997772d31be8bb5e10fa0f45637801e76ed67182ee45a9',
    ROOT/'configs/design/robot_packaging_native_line_hfix_s1_v4.json':'bc3cd88045d9b1c901be61a2fc1373e60063954b556b5a729bbd06c6cbb8bfa6',
    ROOT/'sim/materialflow/native_line_worker.py':'291666add62447e836fb683cd64b92cfce56aeea41922540f84ab059e157bee2',
    ROOT/'sim/materialflow/collector_worker.py':'5c6eb6b4b42ed16f6f26316078bb97a752346ec9b4fae6b0d39bf8e448f9ee5e',
    ROOT/'sim/materialflow/startup_waste.py':'e8abc428ebb8954fd66006a5fb346a8a053efef8c2349effa1e3af354822f618',
}
CHANGES = {
    (2176,2176,2176,2298):'new collector function block',
    (2178,2178,2300,2324):'instance and spare input/output words',
    (4537,4537,4683,4684):'B filler gate',
    (4542,4543,4689,4694):'B inbound reservations',
    (4614,4614,4765,4766):'B dry command gate',
    (4615,4615,4767,4768):'B dry command inhibition',
    (4828,4829,4981,4995):'sample checks and B request selection',
    (4842,4843,5008,5011):'planned stop requires safe collector state',
    (4910,4910,5078,5095):'collector status and fault response',
}


def check(ok,reason):
    if not ok:
        raise ValueError(reason)


def sha(path):
    h = sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(2**20),b''):
            h.update(block)
    return h.hexdigest()


def decode(raw):
    def unique(pairs):
        obj = dict(pairs)
        check(len(obj)==len(pairs),'duplicate field')
        return obj
    return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:check(False,'nonfinite JSON'))


def read(path):
    return decode(path.read_bytes())


def records(path,chain=None):
    with path.open('rb') as f:
        for raw in f:
            check(raw.endswith(b'\n'),'unterminated record')
            if chain is not None:
                chain.update(raw.rstrip(b'\r\n'))
            yield decode(raw)


def finite(x):
    return type(x) in (float,int) and math.isfinite(x)


def close(xs,ys,tol):
    return len(xs)==len(ys) and all(finite(x) and abs(x-y)<=tol for x,y in zip(xs,ys))


def compare_st(old,new,block):
    left,right = old.splitlines(),new.splitlines()
    edits = []
    loc = re.compile(r'\b(\w+) AT %(I[WL]|Q[WL])(\d+)\b')
    for op,a,b,c,d in difflib.SequenceMatcher(None,left,right,autojunk=False).get_opcodes():
        if op!='equal':
            key = (a,b,c,d)
            check(key in CHANGES,'unreviewed IEC edit '+str(key))
            edits.append(dict(change=CHANGES[key],old=[a,b],new=[c,d]))
    check(len(edits)==len(CHANGES) and new.count(block.strip())==1,'missing block or change')
    def addresses(text):
        values = [(bank+slot,name) for name,bank,slot in loc.findall(text)]
        check(len(dict(values))==len(values),'duplicate IEC address')
        return dict(values)
    before,after = addresses(old),addresses(new)
    extra = {f'IW{i}':'C_in'+name for i,name in enumerate(INS,605)}
    extra.update({f'QW{i+400}':'C_out'+name for i,name in zip(META,FIELDS)})
    check(not (before.keys() & extra.keys()) and after==before|extra,'changed or overlapping addresses')
    check('C_Dry := FB.CFeed AND C_Allow;' in new and 'C_Fill := C_Dry OR C_Collector.Dose;' in new and
          'W_GB2(Request := C_Fill,' in new and 'W_R11 := LREAL_TO_UINT(W_GB2.Fill * 1000.0);' in new,
          'lost dose path')
    return dict(line_ranges_zero_based_half_open=edits,original_lines=len(left),result_lines=len(right),
                original_lines_unchanged=len(left)-sum(x['old'][1]-x['old'][0] for x in edits),
                original_locations_unchanged=len(before),new_locations=extra)


def build_check():
    for path,value in FIXED.items():
        check(sha(path)==value,'unrecognized input '+str(path))
    st = compare_st((OLD/'plant_gc/PlantControl.st').read_text(),(BUILD/'plant_gc/PlantControl.st').read_text(),
                    (ROOT/'plc/collector/StartupCollector.st').read_text())
    cpp = (BUILD/'generated/generated.cpp').read_text()
    check(all(s in cpp for s in ('C_FILL = (C_DRY) | (C_COLLECTOR.DOSE);','W_GB2.REQUEST = C_FILL;',
                                 'W_R11 = TO_UINT(W_GB2.FILL * 1000.0);')),'translated B authority')
    constants = read(BUILD/'plant_gc/plan_constants.json')
    original = read(OLD/'plant_gc/plan_constants.json')
    collector = constants.pop('collector')
    check(collector['inputs']==list(INS) and collector['outputs']=={str(i):k for i,k in zip(META,FIELDS)}
          and collector['source']==FIXED[ROOT/'plc/collector/StartupCollector.st'] and
          collector['generator']==FIXED[ROOT/'setup/build_collector_source.py'],'wrong IEC contract')
    check(constants.pop('base_program_sha256')==original['program_sha256'],'base program')
    original.pop('base_program_sha256')
    check(constants.pop('program_sha256')==FIXED[BUILD/'plant_gc/PlantControl.st'],'program')
    original.pop('program_sha256')
    for record in (constants,original):
        record['gate_c_dose_coupling'].pop('request')
    check(constants==original and constants['zone_order']['inbound'][24:27]==['EXT_B','IN_B','FILL_B'],
          'different original plan or dry zone assignments')
    records_by_build = []
    compilers = []
    for root in (OLD,BUILD):
        receipt = read(root/'build_receipt.json')
        tree = {}
        for file in receipt['files']:
            src = ROOT/file['path']
            check(src.stat().st_size==file['bytes'] and sha(src)==file['sha256'],'changed build '+str(src))
            key = (src.relative_to(root) if src.is_relative_to(root) else src.relative_to(ROOT)).as_posix()
            check(key not in tree,'duplicate build input')
            tree[key] = file['sha256']
        compilation = read(root/'generated/compile_receipt.json')
        check(compilation['warnings']==[] and compilation['source_sha256']==tree['plant_gc/PlantControl.st']
              and compilation['compiler_revision']==receipt['compiler_revision'],'compiler source')
        compilers.append(compilation['node'])
        marker = (root/'generated/defines.h').read_text().split('"')[1].encode('ascii')
        check(len(marker)==32 and marker in (root/'build/libplc_plant.so').read_bytes(),'missing build marker')
        records_by_build.append(tree)
    a,b = records_by_build
    changed = sorted(k for k in a if a[k]!=b[k])
    check(a.keys()==b.keys() and changed==['build/libplc_plant.so','generated/compile_receipt.json',
          'plant_gc/PlantControl.st','plant_gc/plan_constants.json'],'extra build change')
    check((BUILD/'plugins.conf').read_bytes()==(OLD/'plugins.conf').read_bytes(),'plugin change')
    return dict(iec=st,changed=changed,unchanged=len(a)-len(changed),node_versions=compilers,
                frozen_sha256={k.relative_to(ROOT).as_posix():v for k,v in FIXED.items()},
                application=b['build/libplc_plant.so'],runtime=receipt['runtime_revision'],
                compiler=receipt['compiler_revision'])


def runtime(folder):
    path = folder/'plc'
    names = ['build_receipt.json','plugins.conf','build/cps_modbus.so','build/cps_wet.so','build/libplc_plant.so']
    check(all(sha(path/k)==sha(BUILD/k) for k in names),'runtime copies')
    ready = read(path/'ready.json')
    check(ready['runtime_revision']==read(BUILD/'build_receipt.json')['runtime_revision'] and
          ready['port']==15205 and ready['pid']>0 and read(path/'exit.json')['runtime_exit']==0,'runtime exit')
    log = (path/'runtime.log').read_text(encoding='utf8')
    check(log.count('PLC State: RUNNING')==1 and log.count('PLC State: STOPPED')==1 and
          log.index('PLC State: RUNNING')<log.index('PLC State: STOPPED') and
          '[CPS_WET_IO] Modbus/TCP loopback:15206' in log and '[CPS_DRY_IO] Modbus/TCP loopback:15205' in log,
          'runtime or plugin evidence')
    return dict(pid=ready['pid'],log_sha256=sha(path/'runtime.log'),
                receipt_sha256=sha(path/'build_receipt.json'),diagnostics={key:log.count(key) for key in ('[WARN]','[ERROR]')})


def submitted(t,public,sensors):
    """The original 108 words, with only the unused IW5..IW15 now populated."""
    check(len(sensors)==11 and all(type(x) is int and (x in (0,1) if i!=9 else x in (0,t))
                                   for i,x in enumerate(sensors)),'sensor word')
    check(len(public)==20 and all(finite(x) and abs(x)<8192 for x in public),'public measurements')
    data = [t,2*SCALE,60*SCALE]+[round(x*SCALE) for x in public]
    registers = [(v>>shift)&65535 for v in data for shift in (48,32,16,0)]
    return [t,2,0,561,306,*sensors,*registers]


def validate_words(words,n,bits,signed=False):
    lo,hi = (-(1<<(bits-1)),1<<(bits-1)) if signed else (0,1<<bits)
    check(type(words) is list and len(words)==n and all(type(w) is int and lo<=w<hi for w in words),
          'invalid register vector')


def applied(qw,values,t):
    check(len(values)==28 and all(finite(x) and x==qw[k]/1000 for k,x in zip(OUTPUTS,values)),
          f'applied payload differs from PLC at {t}')


def position(frame,j):
    p,v = frame['p'],frame['v']
    check(frame['frame']==j*12 and frame['steps']==j*12 and abs(frame['time_s']-j/10)<1e-6 and
          len(p)==len(v)==3 and all(finite(x) for x in p+v) and finite(frame['mass_kg']),'left frame')
    def at(y):
        return math.dist(p,(3.15,y,.92))<=.002 and math.hypot(*v)<=.005
    return at(-.75),at(-1.02),max(0.,frame['mass_kg']-.12)

SIGNALS = ('indexed','home','up','high','available','low','fault','quiet','clear')
KEYS = ('phase','move','dose','drain','permit','failure','destination','cup_doses','blocked','age','echo')
PAYLOAD = ('water_pump','stock_pump','line1_water_inlet','line1_stock_inlet','line1_recirculate',
           'line1_to_reactor','line1_to_buffer','line1_to_receiver','line2_water_inlet','line2_stock_inlet',
           'line2_recirculate','line2_to_reactor','line2_to_buffer','line2_to_receiver','hot_source',
           'hot_pump','cold_source','cold_pump','line1_hot_jacket','line1_cold_jacket','line2_hot_jacket',
           'line2_cold_jacket','line1_to_waste','line2_to_waste','line1_fill_a','line2_fill_a',
           'line1_fill_b','line2_fill_b')
TRANSFERS = tuple(HEAD+n for n in ('transferredMass','transferredTracer','transferredEnthalpy'))


def exact(x,y):
    return json.dumps(x,sort_keys=True,allow_nan=False)==json.dumps(y,sort_keys=True,allow_nan=False)


def command(words):
    return dict(zip(KEYS,(words[k] for k in META)))


def probe():
    """Recorded explicit premature enabling and repeated tick on a separate runtime."""
    path = D/'probe01'
    raw = list(records(path/'probe.jsonl'))
    check(len(raw)==25,'probe horizon')
    for t,(p,q) in enumerate(zip(raw,records(QA_WET)),1):
        target = q['written'].copy()
        if t>=22:
            target[5:16] = [1,0,1,1,0,1,1,0,1,t,1]
        if t==25:
            target[19] = 24
        validate_words(p['image'],108,16)
        validate_words(p['qw'],122,16)
        validate_words(p['ql'],21,64,True)
        check(p['sequence']==t and p['image']==target and exact(p['collector'],command(p['qw'])),
              'probe input or receipt')
        if t<22:
            check((p['qw'],p['ql'])==(q['qw'],q['ql']),'probe baseline')
        else:
            check(p['ql'][0]==min(t,24) and p['qw'][0]==t and
                  p['qw'][1:4]==([1,1,1] if t==25 else [0,1,0]) and
                  [p['qw'][i] for i in META]==[9,0,0,0,0,16 if t==25 else 4,0,0,0,0,t] and
                  not any(p['qw'][i] for i in (25,26,41,42)),'premature grant or missed safe latch')
    return dict(runtime=runtime(path),unchanged=21,early_activation_rejected=[22,23,24],clock_latched=25)


class Collector:
    """Independent event reconstruction, valid only for the two specified arms.

    Derive the command from earlier measured switches, flow, meter and physical
    stock. The expected transition schedule is checked separately at finish.
    """
    def __init__(self,arm):
        check(arm in ('matched','recovery'),'undeclared arm')
        self.recovery = arm=='recovery'
        self.offset = None
        self.cutoff = None
        self.tail_end = None
        self.first_pump = None
        self.permit = None
        self.serviced = None
        self.off_high = 0
        self.last_change = None
        self.mass = self.pull = self.line = 0.
        self.tank = .43 if self.recovery else 0.
        self.last_q = self.recorded_q = self.start = None
        self.phase_counts = Counter()
        self.blocks = Counter()
        self.transitions = []
        self.requests = []
        self.pumping = []
        self.home = []

    def step(self,j,frame,kg_q,quiet):
        indexed,home,gross = position(frame,j)
        if j==0:
            check(home and not indexed and quiet and gross<=.02 and kg_q==0,'missing initial conditions')
            self.offset = kg_q
        check(self.offset is not None and type(kg_q) is int and kg_q>=0 and
              (self.last_q is None or (self.last_q-kg_q)/SCALE<=1e-6),'meter fault')
        self.last_q = kg_q
        if j>=230:
            check(home,'physical docking missing')
            if self.off_high==50:
                check(self.recovery and self.serviced is None and self.tank>=.45-1e-12,'exchange trigger')
                self.serviced = j
                self.tank = 0.
                self.off_high = 0
        suppress = self.recovery and 230<=j<233
        fault = self.recovery and 300<=j<310
        kg = (kg_q-self.offset)/SCALE
        if j<=230:
            self.mass = kg
        check(abs(self.mass-gross)<=2e-6 and 0<=self.mass<.30,'inconsistent measured cup load')
        sig = dict(indexed=indexed,home=home and not suppress,up=True,
                   high=20<=j<50 or gross>=.30,available=self.tank<.45-1e-12,
                   low=(self.mass<=.02+1e-12 if j>=230 else gross<=.02),
                   fault=fault,quiet=quiet,clear=True)
        if suppress:
            self.home.append(j)
        if self.start is None and j>=20 and indexed and not sig['high']:
            check(sig['low'] and quiet,'preloaded or busy')
            self.start = j
        if self.start is not None and self.cutoff is None and kg>=.2495:
            self.cutoff = j
            self.last_change = (kg_q,j)
        if self.cutoff is not None and self.recorded_q is None:
            ref,edge = self.last_change
            if (kg_q-ref)/SCALE>1e-6:
                self.last_change = (kg_q,j)
            elif j-edge>=5:
                self.recorded_q = (j,kg_q-self.offset)
        # The W_GB2 head settles independently before the cup dwell ends.
        if (self.cutoff is not None and self.tail_end is None and j-self.cutoff>=60 and quiet
                and self.recorded_q is not None and j>self.recorded_q[0]):
            self.tail_end = j
        if self.tail_end is not None and j-self.tail_end>=30 and sig['home'] and self.first_pump is None:
            self.first_pump = j
        if self.start is None:
            phase,blocked = 1,(1 if j<20 else 2 if not indexed else 3)
        elif self.cutoff is None:
            phase,blocked = 2,0
        elif self.tail_end is None:
            phase,blocked = 3,0
        elif self.first_pump is None:
            phase,blocked = 4,0
        elif fault or not sig['available']:
            phase,blocked = 7,(5 if fault else 6)
        elif sig['low']:
            phase,blocked = 6,0
            if self.permit is None:
                self.permit = j
        else:
            phase,blocked = 5,0
        if phase in (2,3):
            check(indexed and not sig['high'] and not home,'unavailable cup')
        if phase>=4:
            check(quiet and self.recorded_q is not None,'departed while discharging')
        if phase>=5:
            check(sig['home'] and not indexed,'no parked signal')
        if phase==2:
            self.requests.append(j)
        if phase==5:
            self.pumping.append(j)
            amount = min(.0025,self.mass-.02,.45-self.tank+.01-self.line)
            check(amount>0,'pump without suction')
            self.pull += amount
            self.mass -= amount
            retained = min(.01-self.line,amount)
            self.line += retained
            self.tank += amount-retained
            check(self.tank<=.45+1e-12 and self.mass>=.02-1e-12,'waste capacity')
        self.off_high = self.off_high+1 if home and not sig['available'] and phase!=5 else 0
        state = 2 if phase==2 else 4 if self.cutoff is not None and self.recorded_q is None else 1
        self.phase_counts[phase]+=1
        if blocked:
            self.blocks[blocked]+=1
        if not self.transitions or self.transitions[-1][1:]!=[phase,blocked]:
            self.transitions.append([j,phase,blocked])
        out = [phase,1 if phase<=3 else 2,int(phase==2),int(phase==5),int(phase==6),0,
               int(phase in (2,3)),int(phase>=4),blocked,j+1,J+j]
        return sig,dict(zip(KEYS,out)),state

    def report(self):
        check(self.start==50 and self.cutoff==140 and self.tail_end==200 and
              self.requests==list(range(50,140)) and self.recorded_q[0]==163,
              'unexpected metered dose schedule')
        first,ready = (233,388) if self.recovery else (230,325)
        draws = (list(range(233,245))+list(range(295,300))+list(range(310,388))
                 if self.recovery else list(range(230,325)))
        check(self.first_pump==first and self.permit==ready and self.pumping==draws and
              abs(self.mass-.02)<1e-12 and abs(self.line-.01)<1e-12 and
              self.serviced==(295 if self.recovery else None),'unexpected service or first package permit')
        return dict(phase_counts=dict(self.phase_counts),blocked_counts=dict(self.blocks),
                    transitions_offset_phase_reason=self.transitions,
                    dose_ticks_half_open=[J+self.start,J+self.cutoff],head_record_tick=J+self.recorded_q[0],
                    head_report_kg=self.recorded_q[1]/SCALE,cup_complete_tick=J+self.tail_end,
                    pump_on_scans=len(self.pumping),first_pump_scan=first,sealed_exchange_scan=self.serviced,
                    pump_draw_kg=self.pull,remaining_cup_kg=self.mass,remaining_line_kg=self.line,
                    remaining_receiver_kg=self.tank,suppressed_home=self.home,permit_scan=ready,
                    deadline_scan=368,permit_minus_deadline_s=(ready-368)/10,
                    late_permission=ready>368,actual_packages=0)


def plc_status(trace,t):
    qw,ql,hr = trace['qw'],trace['ql'],trace['written']
    validate_words(qw,122,16)
    validate_words(ql,21,64,True)
    validate_words(hr,108,16)
    check(trace['tick']==trace['seq']==qw[0]==ql[0]==t and qw[1:4]==[0,1,0] and
          qw[5:8]+[qw[14]]==[2,0,561,306] and trace['diff']==[] and
          finite(trace['exchange_ms']) and trace['exchange_ms']>=0,'PLC status or trace clock')
    phases = [wire.PHASES[qw[k]] for k in (48,72)]
    check(trace['plc_phases']==trace['twin_phases']==phases and
          trace['plc_phase']==trace['twin_phase']==phases[0],'line phase disagreement')
    check(trace['rq']==[qw[112:114],qw[114:116],qw[116:118]] and qw[111]==1 and
          trace['planned_stop']==dict(on=1,held=[0,0],hold=0) and qw[118:122]==[1,0,0,0],
          'release hold or planned stop')
    check(trace['req']==[0.,float(qw[28])] and trace['dose']==[qw[66],qw[91]] and
          qw[42]==1000*qw[28] and qw[25]==qw[26]==qw[41]==0,
          'grant witness or inactive head')


def validate_collector_image(qw,ql,prior,commanded,state,grant,hot,cold):
    """Reconstruct the full wet channel during the isolated interval.

    No dry bodies exist. The two first-batch recipes are now in CIP drain
    and heat. The retained status and plan words come from the real v4 join.
    Both utility relays are recalculated from the new public temperatures.
    """
    w,l = prior['qw'].copy(),prior['ql'].copy()
    for k,key in zip(META,KEYS):
        w[k] = commanded[key]
    t = commanded['echo']
    w[0] = l[0] = t
    w[12],w[13] = hot,cold
    w[42],w[91],w[93] = 1000*commanded['dose'],state,int(grant is not None)
    if grant:
        l[17],l[18] = J+50,grant[1]
    check(qw==w and ql==l,f'IEC output differs from independently reconstructed image at {t}')


def expected_grant(t,state):
    return dict(wet_tick=t,A=dict(batch=1,granted=False),B=dict(batch=1,granted=state==2))


def confirm_scan(observed,t,signals,commands,state,delta):
    fields = {'tick','frame','signals','command','grant','delta','exchange'}
    check(set(observed)==fields and observed['tick']==t and observed['frame']==(t-J)*12 and
          exact(observed['signals'],signals) and exact(observed['command'],commands) and
          exact(observed['grant'],expected_grant(t,state)) and exact(observed['delta'],delta),
          f'inconsistent left switch, right delta or attribution at tick {t}')


def signal_regs(sig,t):
    return [1,*[int(sig[k]) for k in SIGNALS[:-1]],t,int(sig['clear'])]

def verify_rpc(record,index,folder,sig=None,expected=None):
    op = 'initialize' if not index else 'close' if index==SCANS+1 else 'step'
    if not index:
        path = ('/mnt/'+folder.drive[0].lower()+'/'+folder.as_posix()[3:]
                if folder.drive else folder.as_posix())
        payload = dict(folder=path)
    else:
        payload = {} if op=='close' else dict(frame=(index-1)*12,signals=sig)
    check(set(record)=={'request','response'} and
          exact(record['request'],dict(operation=op,payload=payload,sequence=index+1)),
          'unexpected external command or replay')
    data = record['response']
    check(set(data)=={'sequence','ok','result','snapshot'} and data['ok'] is True
          and data['sequence']==index+1 and exact(data['result'],expected if index else data['snapshot']),
          'RPC acknowledgment')
    return data['snapshot']


def verify_snapshot(x,row,j):
    check(x['time']==j/10 and x['dt']==.1 and x['native_time_s']==float(row['time']),
          'wet RPC clock')
    for lane in 'AB':
        prefix = 'line[1].fillA.' if lane=='A' else HEAD
        for src,key in zip(('transferredMass','transferredTracer','transferredEnthalpy','drive.position','massFlow'),
                           ('outletMass','outletTracer','outletEnergy','valvePosition','nozzleFlow')):
            check(x[lane][key]==float(row[prefix+src]),'wrong snapshot '+key)


def check_protocol(folder):
    protocol = read(folder/'protocol.json')
    check(protocol['arm'] in ('recovery','matched') and protocol['api']=='s1.collector.v1'
          and protocol['whole_testbed_qualified'] is False,'wrong protocol')
    check(exact(protocol['settings'],read(ROOT/'configs/design/s1_collector_join_v1.json'))
          and protocol['scene']=='bacc5a4aacaa271e19233a50e1ec46967ac56cc3083e9704552130b1cb65e3a3',
          'unknown plan')
    check(exact(protocol['carriage'],dict(read(ROOT/'configs/design/s1_prime_carriage_v1.json'),
                                          end_frame=SCANS*12)),'carriage settings')
    files = protocol['sources']
    check(sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()==
          '84f7524e8230f7621eed131b2b0fda8213dd7c8e0653580f010305c53c66c7bf','driver source pins')
    check(all(sha(ROOT/k)==v for k,v in files.items()),'changed dependency')
    check(files['setup/run_collector_join.py']=='278aef4202b4b1aa7ce6e3aeddebc946d25dfe0d47c77ae42e26e3322afa0592',
          'driver drift')
    return protocol['arm']


def check_result(folder,arm):
    result = read(folder/'result.json')
    check(result['status']=='complete' and result['arm']==arm and
          result['whole_testbed_qualified'] is result['customer_release'] is result['assay'] is False and
          result['closed_loop'] is result['live_wet'] is True and result['frames']==12*SCANS+1 and
          result['package_grants']==0 and result['return_start_frame']==2400 and
          not {'failure','close_failure'}.intersection(result),'incomplete or different scope')
    expected = {'clock.json','native_line/line_res.csv','native_line/join.json','native_line/result.json',
                'native_line/wet_plc_trace.jsonl','plc/runtime.log','plc/ready.json','plc/exit.json',
                'wet_transactions.jsonl','rpc_timing.jsonl','receipts.jsonl','waste.jsonl','waste_summary.json',
                'frames.jsonl','scene.usda','protocol.json'}
    check(set(result['files'])==expected and all(sha(folder/k)==v for k,v in result['files'].items()),
          'changed or missing acquisition')
    line = read(folder/'native_line/result.json')
    join = read(folder/'native_line/join.json')
    check(line['last_tick']==STOP and line['join_tick']==join['join_tick']==J and join['released']==[1,1]
          and join['lane_heads']=={'A':[1,'A'],'B':[2,'B']} and
          join['join_rule']==line['release_hold']['join_rule']=='first_batch' and
          line['native_process_exit_code']==0 and 'restored_from' not in line and
          line['whole_testbed_qualified'] is line['release_hold']['python_grant'] is False and
          line['release_hold']['key']==read(QA/'preflight/manifest.json')['plan']['native_line']['release_hold'],
          'missing or incorrect PLC mode')
    stats = line['wet_plc']
    check(stats['transactions']==stats['last_tick']==STOP-1 and stats['first_tick']==1 and
          stats['port']==15206 and not any(stats[k] for k in ('command_differences','dose_differences',
          'protocol_errors','phase_disagreements','release_hold_differences','planned_stop_differences')),
          'wet runtime divergence')
    return line,result


def native_rows(folder):
    """Join intermediate raw owner returns to each 100 ms grid sample."""
    f = folder/'native_line'
    raw = records(f/'owner/native_frames.jsonl')
    count = 0
    with (f/'line_res.csv').open(newline='') as fp:
        csv_rows = csv.DictReader(fp)
        check(len(csv_rows.fieldnames)==len(set(csv_rows.fieldnames))==388,'native field count')
        initial = next(csv_rows)
        check(float(initial['time'])==0.,'time origin')
        last = 0.
        yield initial,0
        for t,row in enumerate(csv_rows,1):
            check(t<=STOP and abs(float(row['time'])-t/10)<1e-6,'wet sample clock')
            while True:
                rec = next(raw,None)
                check(rec and rec['phase']=='advance' and rec['sequence']==count+1
                      and abs(rec['target_s']-t/10)<1e-6 and last<=rec['time']<=t/10+1e-7,
                      'solver return order')
                count+=1
                last = rec['time']
                check(rec['requestedEpoch']==rec['consumedEpoch'] and
                      rec['commitRequest'] is bool(int(rec['consumedEpoch'])%2) and
                      all(rec[f'requested[{k}]']==rec[f'applied[{k}]'] for k in range(1,29)),
                      'request was not applied')
                if abs(last-t/10)<=1e-7:
                    break
            check(all(str(rec[k])==v for k,v in row.items()),'export differs from raw solver')
            yield row,count
        check(t==STOP and next(raw,None) is None,'native horizon')


def edge(t,applied_values,epoch,transactions):
    tx = transactions.get('native-line-'+str(t))
    check(tx and tx['status']=='consumed' and tx['payload_matches'] is True and
          tx['epoch']==epoch==tx['receipt']['epoch'] and tx['commit_bit'] is bool(epoch%2) and
          tx['payload']==tx['receipt']['payload']==dict(zip(PAYLOAD,applied_values)),
          'unmatched applied command change')
    proof = tx['receipt']
    check(close([tx['prepared_at_s'],proof['consumed_at_s'],proof['observed_at_s'],
                 tx['first_receipt_observation_s']],[t/10,t/10,(t+1)/10,(t+1)/10],1e-6),
          'command timestamp')


def read_pair(folder,arm,line):
    observer = Collector(arm)
    chain = sha256()
    wet_log = records(folder/'native_line/wet_plc_trace.jsonl',chain)
    old_log = records(QA_WET)
    frames = list(records(folder/'frames.jsonl'))
    check([v['frame'] for v in frames]==list(range(12*SCANS+1)),'frame coverage')
    receipts = list(records(folder/'receipts.jsonl'))
    waste = list(records(folder/'waste.jsonl'))
    calls = list(records(folder/'wet_transactions.jsonl'))
    check(len(receipts)==SCANS and len(waste)==SCANS-230 and len(calls)==SCANS+2,'sensor counts')
    previous = read(PREV/'live_review/hr01.json')
    ref = PREV/'live02/native_line/line_res.csv'
    check(previous['passed'] and sha(ref)==previous['files']['native_line/line_res.csv'],'reference changed')
    csv_path = folder/'native_line/line_res.csv'
    with ref.open('rb') as old, csv_path.open('rb') as current:
        for i,raw in enumerate(old):
            check(raw==current.readline(),f'live02 solver history differs at file row {i}')
        check(i==J+241,'previous horizon')
    source = iter(native_rows(folder))
    next(source)
    current,_ = next(source)
    epoch,hot,cold = 0,0,0
    values = [0.]*28
    public_names = wire.input_names()
    qa_changes = Counter()
    public_diff = []
    transitions = []
    for t in range(1,STOP):
        right,count = next(source)
        tx = next(wet_log)
        qa = next(old_log)
        plc_status(tx,t)
        qw,ql = tx['qw'],tx['ql']
        instruments = [float(current[k]) for k in public_names]
        quantized = [round(x*SCALE) for x in instruments]
        hot = 1000 if quantized[18]/SCALE<347.15 else 0 if quantized[18]/SCALE>349.15 else hot
        cold = 1000 if quantized[19]/SCALE>294.15 else 0 if quantized[19]/SCALE<292.15 else cold
        check(qw[12:14]==[hot,cold],'utility relay mismatch')
        if t<J:
            sensors = [0]*11
        else:
            j = t-J
            if j==0:
                join = qa
                verify_snapshot(verify_rpc(calls[0],0,folder),current,0)
            quiet = abs(float(current[HEAD+'massFlow']))<1e-6 and abs(float(current[HEAD+'drive.position']))<1e-4
            sig,cmd,state = observer.step(j,frames[12*j],quantized[15],quiet)
            sensors = signal_regs(sig,t)
            check(quantized[13]/SCALE>=1.99775 and qw[50]==qw[74]==1 and
                  qw[48]==14 and qw[72]==12 and qw[53]==qw[77]==0 and
                  quantized[1]/SCALE>.6 and quantized[17]/SCALE<318.15,
                  'CIP or release conditions differ')
            validate_collector_image(qw,ql,join,cmd,state,observer.recorded_q,hot,cold)
            delta = [float(right[k])-float(current[k]) for k in TRANSFERS]
            confirm_scan(receipts[j],t,sig,cmd,state,delta)
            exchange = receipts[j]['exchange']
            check((exchange is not None)==(observer.serviced==j),'exchange permission')
            if exchange is not None:
                check(exchange['tick']==t and exchange['service_since']==t-50 and
                      exchange['sealed_receiver_id']=='WASTE-B-001' and exchange['replacement_id']=='WASTE-B-002'
                      and exchange['recipient_id']=='sealed-storage','sealed custody')
            if j>=230:
                w = waste[j-230]
                check(w['tick']==t and w['end_tick']==t+1 and w['drain'] is bool(cmd['drain']) and
                      w['switches']==dict(parked=True,high=not sig['available'],available=sig['available'],
                                          low=sig['low'],fault=sig['fault']) and
                      close([w[k][0] for k in ('cup','line','receiver')],
                            [observer.mass,observer.line,observer.tank],1e-10),'drain timing or stock')
            result = dict(collector=cmd,grant=expected_grant(t,state))
            answer = verify_rpc(calls[j+1],j+1,folder,sig,result)
            verify_snapshot(answer,right,j+1)
            if cmd['destination']==1:
                h = frames[12*(j+1)]['transfer']
                check(h and h['tick']==t and exact(h['delta'],delta),'missing right-edge cup custody')
            else:
                check(all(abs(x)<=eps for x,eps in zip(delta,(1e-9,1e-14,1e-5))) and
                      frames[12*(j+1)]['transfer'] is None,'unassigned discharge')
            check(bool(cmd['drain'])==(frames[12*(j+1)]['withdrawal'] is not None),'incorrect draw edge')
        check(tx['written']==submitted(t,instruments,sensors),f'public image at tick {t}')
        if t<J:
            check((tx['written'],qw,ql)==(qa['written'],qa['qw'],qa['ql']),'changed prejoin PLC behavior')
        if tx['written'][16:]!=qa['written'][16:]:
            public_diff.append(t)
        actual = [float(right[f'applied[{i}]']) for i in range(1,29)]
        applied(qw,actual,t)
        check(all(float(right[f'line[{n}].effectiveFill{h}'])==qw[k]/1000
                  for n,h,k in ((1,'A',25),(1,'B',26),(2,'A',41),(2,'B',42))),
              'effective outlet differs from commanded head')
        for key,k in zip(PAYLOAD,OUTPUTS):
            if qa['qw'][k]!=qw[k]:
                qa_changes[key]+=1
        if actual!=values:
            epoch+=1
            edge(t,actual,epoch,line['transactions'])
            if actual[-1]!=values[-1]:
                transitions.append([t,actual[-1]])
            values = actual
        check(float(right['consumedEpoch'])==epoch and float(right['rejectedCommits'])==0,
              'latch epoch drift')
        current = right
    check(next(wet_log,None) is next(source,None) is None and len(line['transactions'])==epoch and
          line['native_requests']==count and chain.hexdigest()==line['wet_plc']['trace_sha256_chain'],
          'PLC or native tail, chain or count')
    check(exact(verify_rpc(calls[-1],SCANS+1,folder),answer),'changed close snapshot')
    check(transitions==[[J+50,1.],[J+140,0.]] and public_diff[0]==J+51,'unexpected opening or baseline')
    return dict(scans=STOP-1,prejoin_identical=J-1,postjoin_scans=SCANS,
                native_returns=count,all_applied_channels=28,checked_command_values=(STOP-1)*28,
                checked_input_registers=(STOP-1)*108,checked_return_words=(STOP-1)*(122+21),
                prejoin_comparison='All submitted values and complete QW and QL vectors.',
                live02_equal_through_sample_tick=J+240,native_epochs=epoch,
                first_public_difference_from_qa=public_diff[0],qa_command_differences=dict(qa_changes),
                head_command_changes=transitions,wet_chain_sha256=chain.hexdigest(),
                collector=observer.report())

def audit(folder,only_probe=False):
    base = dict(version='s1.collector.iec.review.v1',reader_sha256=sha(Path(__file__)),
                whole_testbed_qualified=False,customer_release=False,formal_rank=None)
    base['build'] = build_check()
    base['probe'] = probe()
    if only_probe:
        return dict(base,verified=True,scope='build and early-start rejection probe only')
    folder = folder.resolve()
    check(folder.parent==D.resolve(),'unexpected acquisition root')
    arm = check_protocol(folder)
    line,result = check_result(folder,arm)
    base['runtime'] = runtime(folder)
    plc = read_pair(folder,arm,line)
    check(result['permit_at']==plc['collector']['permit_scan'],'reported readiness')
    check(all(sha(folder/k)==v for k,v in result['files'].items()),'evidence changed during review')
    evidence = dict(result['files'])
    evidence['native_line/owner/native_frames.jsonl'] = sha(folder/'native_line/owner/native_frames.jsonl')
    evidence['result.json'] = sha(folder/'result.json')
    return dict(base,verified=True,passed=True,arm=arm,folder=folder.name,files=evidence,plc=plc,
                scope='OpenPLC IEC control path for the declared isolated collector trial',
                limitations=[
                  'The plant runtime executed its wet channel. No S transaction, dry package or robot was requested. No dry command gate or actual delivery outcome is qualified.',
                  'The collector destination is independent of the wet state 2 grant. A grant in this run belongs to the cup only. The reported head total at grant settlement excludes a later numerical tail.',
                  'Positions and loads reconstruct the switches only. Separate motion, material and timing reviews are necessary. No inference of unmeasured equipment dynamics.',
                  'Live02 is the earlier 24 s Python-grant trial. Its native solver rows are compared as a historical reference. The guarded QA trace is used before the join and as the retained CIP state.',
                  'The observed interlocks do not cover every failure branch. A late permit is a counterfactual readiness result and does not fail the controller evidence check.'])


def ranges(indices):
    """Half-open contiguous scan intervals."""
    res = []
    for j in indices:
        if res and res[-1][1]==j:
            res[-1][1] = j+1
        else:
            res.append([j,j+1])
    return res


def changed_words(first,second):
    """Verify that the fault arm never changes the primary process inputs or actuators."""
    hr = [k for k,(a,b) in enumerate(zip(first['written'],second['written'],strict=True)) if a!=b]
    qw = [k for k,(a,b) in enumerate(zip(first['qw'],second['qw'],strict=True)) if a!=b]
    check(set(hr)<={7,10,11,12},'changed public plant or other collector input')
    check(set(qw)<={15,29,30,45} and first['ql']==second['ql'],'changed recipe, command or dose meter')
    return hr,qw


def compare(paths):
    """Contrast completed reviews only after rechecking the raw evidence bindings."""
    by_arm = {}
    for path in paths:
        check(path.resolve().parent==(D/'reader').resolve(),'unexpected arm report')
        data = read(path)
        check(data['reader_sha256']==sha(Path(__file__)) and data['verified'] is data['passed'] is True
              and data['whole_testbed_qualified'] is False,'arm report scope')
        folder = (D/data['folder']).resolve()
        check(folder.parent==D.resolve() and check_protocol(folder)==data['arm'],'arm identity')
        check(all(sha(folder/k)==v for k,v in data['files'].items()),'arm evidence drift')
        by_arm[data['arm']] = (folder,data)
    check(set(by_arm)=={'matched','recovery'},'two distinct arms required')
    (a,x),(b,y) = by_arm['matched'],by_arm['recovery']
    check(x['build']==y['build'] and x['files']['native_line/line_res.csv']==y['files']['native_line/line_res.csv'],
          'unmatched build or wet simulation')
    check(x['files']['scene.usda']==y['files']['scene.usda'],'different physical scene')
    public,commanded = {},{}
    joined = {}
    for i,(one,two) in enumerate(zip(records(a/'native_line/wet_plc_trace.jsonl'),
                                      records(b/'native_line/wet_plc_trace.jsonl'),strict=True),1):
        check(one['tick']==two['tick']==i,'paired timing')
        h,w = changed_words(one,two)
        for k in h:
            public.setdefault(k,[]).append(i-J)
        for k in w:
            commanded.setdefault(k,[]).append(i-J)
        if i>=J:
            for arm,row in [('matched',one),('recovery',two)]:
                if row['qw'][30]:
                    joined.setdefault(arm,i-J)
    check(i==STOP-1 and joined=={'matched':325,'recovery':388},'paired permissions')
    ins = {k:ranges(v) for k,v in public.items()}
    outs = {k:ranges(v) for k,v in commanded.items()}
    check(ins=={7:[[230,233]],10:[[245,295]],11:[[325,388]],12:[[300,310]]},'unexplained switch deltas')
    check(outs=={15:[[230,233],[245,295],[300,310],[325,388]],
                 29:[[230,233],[245,295],[300,310],[325,388]],
                 30:[[325,388]],45:[[245,295],[300,310]]},'unexplained control deltas')
    return dict(verified=True,passed=True,scope='paired collector permissions only',
                reader_sha256=sha(Path(__file__)),reports={p.name:sha(p) for p in paths},
                paired_samples=i,wet_csv_sha256=x['files']['native_line/line_res.csv'],
                identical_native_commands=i*28,identical_physical_scene=True,
                changed_IW_offsets_half_open=ins,changed_QW_offsets_half_open=outs,
                first_permission_scan=joined,permission_shift_s=(joined['recovery']-joined['matched'])/10,
                permit_relative_to_historical_request_s={k:(v-368)/10 for k,v in joined.items()},
                limitations=['The interventions form a composite scenario. These intervals describe switch and command changes. They do not isolate individual causal effects.',
                             'No package was requested or delivered. Late readiness is relative to the earlier B000 request.'],
                whole_testbed_qualified=False,customer_release=False,formal_rank=None)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path,nargs='?',default=D/'live01')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--probe',action='store_true')
    mode.add_argument('--pair',type=Path,nargs=2,help='two separately verified arm reports')
    p.add_argument('--output',type=Path,required=True)
    args = p.parse_args()
    check(args.output.resolve().parent==(D/'reader').resolve(),'choose a fresh output in reader')
    args.output.parent.mkdir(exist_ok=True)
    with args.output.open('x',encoding='utf8',newline='\n') as out:
        try:
            report = compare(args.pair) if args.pair else audit(args.folder,args.probe)
        except Exception as exc:
            json.dump(dict(verified=False,passed=False,error=repr(exc),folder=args.folder.name,
                           reader_sha256=sha(Path(__file__)),whole_testbed_qualified=False),out)
            raise
        json.dump(report,out,indent=2,allow_nan=False)
        out.write('\n')
    print(args.output,report.get('plc',{}).get('collector',report.get('probe',report.get('first_permission_scan'))))


if __name__=='__main__':
    main()
