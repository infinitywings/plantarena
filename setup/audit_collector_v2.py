"""Independent readback for S1 collector V2. Never starts a simulator or PLC.

Re-run the frozen V1 reader on its own evidence. Require the V2 revision to
reproduce that arm's observations and every controller decision, while
independently reconstructing the newly transmitted measurements. Only the
offline V1 reader and its original public wire definitions are imported.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from decimal import Decimal, ROUND_HALF_EVEN
import difflib
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit_collector_plc as v1

ROOT,D,J,STOP,SCANS = v1.ROOT,v1.D,v1.J,v1.STOP,v1.SCANS
check,read,records,sha,exact = v1.check,v1.read,v1.records,v1.sha,v1.exact
BUILD = D/'build02'
REPORTS = D/'v2_reader'
BLOCK = ROOT/'plc/collector/StartupCollectorV2.st'
GENERATOR = ROOT/'setup/build_collector_v2.py'
V1RUN = {'matched':'live02','recovery':'live01'}
PINS = {
    ROOT/'setup/audit_collector_plc.py':'beaa8e04051c83edcf71210aa642157399399c929112e277b1a9a31319b3d09d',
    ROOT/'tests/test_collector_plc_reader.py':'3645775fb6586753f24b17e7f5e36cc6cca6c2a256c541d5a09567b3a232d2d5',
    D/'reader/recovery01.json':'84180c0277d80f3bfc5f96770b79189479d78c0d9c09bea4b78c6620c972de1e',
    D/'reader/matched01.json':'060efeb7f54bf6340eb3fe20d730e3ad6c2fc9add0aca6fa2d4a73a72601a286',
    D/'reader/pair01.json':'6e41ad31dff765b6d4962ef5060fd93bf8bf6ec979f3f1b765e5242fa0f02b7e',
    BLOCK:'67ec1ef871b408299376703bf867406c3c3b1f9666192990cfa65a988f0ae1d9',
    GENERATOR:'e202162cb73d2882ffdb489ea25faf7411d10ee88b2fb9061ed8d2bd3c757010',
    BUILD/'build_receipt.json':'d6bbb9d63158fa3e33dff32f25e72cbb53f4249722d5143ef696fc3166fe7895',
    BUILD/'plant_gc/PlantControl.st':'c42fda5fe60c0a325a9052a238576184af3c4cea8f032f1995e30b1a1b3800c4',
    BUILD/'plant_gc/plan_constants.json':'07d11b8a2ac9e88f452e3bc58fcc29f1a2f762ebab7acd15bee17c0be1d3757f',
    BUILD/'generated/generated.cpp':'dcff1e6ac52a4d9e7d2e796ef13e1d834be17d996652a883557cff7f8325c9eb',
    BUILD/'generated/generated.hpp':'6ae1e68c6b28c850f09bd5cce820e68de62154acd0e8662b777d2f74b8b9cc92',
    BUILD/'generated/generated_debug.cpp':'584862199d2ff4fc505712e93a2e356eb60fa00356ea963cf2e05d6683e2b9c1',
    BUILD/'generated/debug-map.json':'f3fc3da8330c8e43640a57c9917df3b2f0dae614f2b31f6fa52e4c1535847e7e',
    BUILD/'generated/defines.h':'e54aa2d40c3585237c6832a35b72725c9bccdf91206f1df2d9f276dbdc052c62',
    BUILD/'build/libplc_plant.so':'533dc7bb3e0cc5526ffd5acd0ee1379a51448cda27c205a14ccf7cab18c65e78',
    BUILD/'plugins.conf':'15a52e0eeedd01e3211f2b5fb27d6abcc01dc45029c30bd7a7fcaa96ed1b4f24',
}
EDITS = [(2176,2178,2176,2179),(2184,2184,2185,2186),(2192,2192,2194,2197),
         (2208,2208,2213,2245),(2246,2246,2283,2284),(2294,2295,2332,2337),
         (2296,2296,2338,2339),(2302,2305,2345,2349),(4981,4982,5025,5029),
         (4984,4985,5031,5032)]
GRAM_KEYS = {'cup_g','draw_g'}
INPUTS = ['mode','cup_g','draw_g','up','high','available','low','fault','quiet','echo','clear']


def addresses(st):
    slots = [(loc,name) for name,loc in re.findall(r'\b(\w+) AT %(\w+\d+)\b',st)]
    check(len(dict(slots))==len(slots),'duplicate physical word')
    return dict(slots)


def source_compare(old,new,block):
    changes = [(i,j,k,l) for mode,i,j,k,l in difflib.SequenceMatcher(None,old.splitlines(),new.splitlines(),
               autojunk=False).get_opcodes() if mode!='equal']
    check(changes==EDITS and new.count(block.strip())==1,'unreviewed PLC edits')
    before,after = addresses(old),addresses(new)
    revised = {'IW605':'C_inFlags','IW606':'C_inCupG','IW607':'C_inDrawG'}
    check(len(before)==1421 and after==before|revised,'different input/output map')
    for expression in ('C_inActive := WORD_TO_UINT(UINT_TO_WORD(C_inFlags) AND WORD#1);',
                       'C_inIndexed := WORD_TO_UINT(SHR(UINT_TO_WORD(C_inFlags), 1) AND WORD#1);',
                       'C_inHome := WORD_TO_UINT(SHR(UINT_TO_WORD(C_inFlags), 2) AND WORD#1);',
                       'C_Valid := C_inEcho = W_Req AND C_inActive = 1 AND C_inFlags <= 7',
                       'C_Collector(Enabled := C_inFlags <> 0, Valid := C_Valid, CupG := C_inCupG, DrawG := C_inDrawG,'):
        check(new.count(expression)==1,'wrong V2 decode')
    return dict(line_ranges_zero_based_half_open=changes,original_locations=len(before),
                changed_inputs=revised,unchanged_locations=len(before)-3)


def build():
    for path,digest in PINS.items():
        check(sha(path)==digest,'unrecognized input '+path.name)
    v1.build_check()
    old = v1.BUILD
    source = source_compare((old/'plant_gc/PlantControl.st').read_text(),(BUILD/'plant_gc/PlantControl.st').read_text(),
                            BLOCK.read_text())
    constants = read(BUILD/'plant_gc/plan_constants.json')
    parent = read(old/'plant_gc/plan_constants.json')
    check(constants.pop('program_sha256')==PINS[BUILD/'plant_gc/PlantControl.st'] and
          constants.pop('collector')==dict(version=2,source=PINS[BLOCK],generator=PINS[GENERATOR],inputs=INPUTS,
            outputs=parent['collector']['outputs'],gram_resolution=1,stroke_g=2.5,heel_g=20,
            flags=['enabled','indexed','home'],whole_testbed_qualified=False),'variant constants')
    parent.pop('program_sha256')
    parent.pop('collector')
    constants['gate_c_dose_coupling']['request'] = parent['gate_c_dose_coupling']['request']
    check(constants==parent,'original plan drift')
    receipts = []
    for base in (old,BUILD):
        manifest = read(base/'build_receipt.json')
        tree = {}
        for f in manifest.pop('files'):
            path = ROOT/f['path']
            key = path.relative_to(base if path.is_relative_to(base) else ROOT).as_posix()
            check(path.stat().st_size==f['bytes'] and sha(path)==f['sha256'] and key not in tree,
                  'receipt member '+key)
            tree[key] = f['sha256']
        receipts.append((manifest,tree))
    (before,left),(current,right) = receipts
    check(before==current and len(left)==len(right)==24 and left.keys()==right.keys(),'toolchain or members')
    changed = sorted(k for k in left if left[k]!=right[k])
    check(changed==['build/libplc_plant.so','generated/compile_receipt.json','plant_gc/PlantControl.st',
                    'plant_gc/plan_constants.json'] and sha(old/'plugins.conf')==sha(BUILD/'plugins.conf'),
          'runtime or I/O plugin drift')
    stamp = (BUILD/'generated/defines.h').read_text().split('"')[1]
    check(stamp.encode() in (BUILD/'build/libplc_plant.so').read_bytes(),'application source stamp')
    compilation = read(BUILD/'generated/compile_receipt.json')
    check(compilation==dict(read(old/'generated/compile_receipt.json'),source_sha256=right['plant_gc/PlantControl.st'])
          and current['compiler_revision']==compilation['compiler_revision'],'compilation mismatch')
    cpp = (BUILD/'generated/generated.cpp').read_text()
    for line in ('C_COLLECTOR.CUPG = C_INCUPG;','C_COLLECTOR.DRAWG = C_INDRAWG;',
                 'PREDICTEDG = 2.5 * TO_LREAL(DRAWS);','C_FILL = (C_DRY) | (C_COLLECTOR.DOSE);',
                 'W_GB2.REQUEST = C_FILL;','W_R11 = TO_UINT(W_GB2.FILL * 1000.0);'):
        check(cpp.count(line)==1,'generated code '+line)
    return dict(verified=True,toolchain=current,compiler=compilation,changed=changed,
                source_delta=source,sha256={p.relative_to(ROOT).as_posix():s for p,s in PINS.items()},
                identical_io_runtime={k:right[k] for k in ('external/openplc-runtime/build/plc_main',
                                                           'build/cps_modbus.so','build/cps_wet.so')})


def validate_previous(arm):
    old = D/V1RUN[arm]
    path = D/'reader'/(arm+'01.json')
    check(sha(path)==PINS[path],'changed V1 outcome')
    recorded = read(path)
    recomputed = v1.audit(old)
    check(exact(recomputed,recorded) and recorded['verified'] is recorded['passed'] is True,
          'V1 independent re-read differs')
    pair = read(D/'reader/pair01.json')
    check(pair['reports'][path.name]==sha(path) and pair['passed'] and pair['verified'] and
          pair['first_permission_scan'][arm]==recorded['plc']['collector']['permit_scan'],'changed V1 pair')
    return recorded


def runtime(folder):
    runtime_path = folder/'plc'
    local = ('build_receipt.json','plugins.conf','build/libplc_plant.so','build/cps_modbus.so','build/cps_wet.so')
    check(all(sha(runtime_path/k)==sha(BUILD/k) for k in local),'mismatched running copy')
    info = read(runtime_path/'ready.json')
    check(info['pid']>0 and info['port']==15205 and
          info['runtime_revision']==read(BUILD/'build_receipt.json')['runtime_revision'] and
          read(runtime_path/'exit.json')=={'runtime_exit':0},'runtime receipt')
    text = (runtime_path/'runtime.log').read_text()
    check(text.count('PLC State: RUNNING')==text.count('PLC State: STOPPED')==1
          and text.index('PLC State: RUNNING')<text.index('PLC State: STOPPED') and
          '[CPS_WET_IO] Modbus/TCP loopback:15206' in text and
          '[CPS_DRY_IO] Modbus/TCP loopback:15205' in text,'missing PLC operation')
    messages = Counter(line.split('[ERROR] ',1)[1] for line in text.splitlines() if '[ERROR] ' in line)
    return dict(runtime=info,errors=dict(messages),warnings=text.count('[WARN]'),
                local_sha256={k:sha(runtime_path/k) for k in local})

CONFIG = ROOT/'configs/design/s1_collector_join_v2.json'
PINS.update({
    CONFIG:'ba0c495fa1e0fceb8c569e325dd96d850d6a825c38fb8e8a8a043530cd4fe29e',
    ROOT/'setup/run_collector_join_v2.py':'cdf73eb6b78c48507280d749df93e8c65ffd8894fa2a99a08ae7c4cee19b9b8a',
    ROOT/'setup/launch_collector_join_v2.ps1':'df410d3faff209aace482397c8c8a2a847216bbf58b8d6f4645015c398c3b37b',
    ROOT/'sim/materialflow/collector_worker_v2.py':'80be56191061fbac9a69ebd0793e1cb55903cacc92ee9d3c6136a428edfcdbc7',
})
SOURCES = '72fdc6a453787272efe3c93b73d298d4d43ce82877b068cdb643587f82ea0d60'
EQUAL_FILES = ('native_line/line_res.csv','native_line/join.json','native_line/owner/native_frames.jsonl',
               'scene.usda','clock.json','frames.jsonl','waste.jsonl','waste_summary.json')


def protocol(folder):
    record = read(folder/'protocol.json')
    arm = record['arm']
    check(arm in V1RUN and folder.parent==D.resolve(),'unexpected collection')
    prior = read(D/V1RUN[arm]/'protocol.json')
    cfg = read(CONFIG)
    stripped = {k:v for k,v in cfg.items() if k not in ('version','toolchain','metrology','previous','comparison')}
    check(stripped=={k:v for k,v in prior['settings'].items() if k not in ('version','toolchain')},
          'scenario drift')
    files = record['sources']
    check(sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()==SOURCES and
          all(sha(ROOT/k)==v for k,v in files.items()),'new or changed driver dependencies')
    check(exact(record,dict(prior,settings=cfg,sources=files,api='s1.collector.v2')),'unfrozen protocol')
    return arm


def reference_binding():
    old = {}
    for arm in V1RUN:
        old[arm] = validate_previous(arm)
    pair = v1.compare([D/'reader'/'matched01.json',D/'reader'/'recovery01.json'])
    check(same_report(pair,read(D/'reader/pair01.json')),'V1 comparison no longer reproducible')
    return dict(reverified=True,sha256={arm:PINS[D/'reader'/(arm+'01.json')] for arm in V1RUN},
                permit_scans={name:r['plc']['collector']['permit_scan'] for name,r in old.items()},
                pair_sha256=PINS[D/'reader/pair01.json'])


def same_report(recomputed,stored):
    """JSON object keys in the report are decimal strings even for numeric register indices."""
    return exact(v1.decode(json.dumps(recomputed,allow_nan=False)),stored)


def integer_tie_even(micrograms):
    """Integer arithmetic on the total indication, without per-stroke gram rounding."""
    check(type(micrograms) is int and micrograms>=0,'invalid cumulative reading')
    grams,part = divmod(micrograms,1_000_000)
    return grams+int(part>500000 or (part==500000 and grams%2))


def increment(rate):
    """Convert measured kg/s over one decisecond to the nearest microgram."""
    check(type(rate) is float and math.isfinite(rate) and 0<=rate<=.025000001,'pump rate')
    return int((Decimal(str(rate))*Decimal('0.1')*Decimal('1e9')).to_integral_value(rounding=ROUND_HALF_EVEN))


def weight(gross):
    check(v1.finite(gross) and .12-2e-6<=gross<=.470002,'invalid rigid mass')
    return max(0,round((gross-.12)*1000))


def verify_signals(before,now,cup,draw):
    check(set(before)==set(v1.SIGNALS) and all(type(v) is bool for v in before.values()),'invalid V1 switches')
    check(set(now)==set(before)|GRAM_KEYS and all(type(now[k]) is int and 0<=now[k]<=350 for k in GRAM_KEYS)
          and exact(now,dict(before,cup_g=cup,draw_g=draw)),'added, inconsistent or changed input')


def image(v1_words,cup,draw):
    v1.validate_words(v1_words,108,16)
    enabled,indexed,home = v1_words[5:8]
    check(enabled==1 and indexed in (0,1) and home in (0,1) and not (indexed and home),'position switches')
    return v1_words[:5]+[1+2*indexed+4*home,cup,draw]+v1_words[8:]


def compare_image(original,actual,expected,t):
    v1.plc_status(actual,t)
    check(actual['written']==expected,f'wrong field packing at {t}')
    check(all(original[k]==actual[k] for k in ('qw','ql')),'changed IEC decision '+str(t))
    check(set(original)==set(actual) and all(exact(original[k],actual[k]) for k in original.keys()-
          {'exchange_ms','written','qw','ql'}),'changed metadata at '+str(t))


class Meter:
    """Check independent measurement indications before consuming this interval's flow."""
    def __init__(self):
        self.ug = 0
        self.strokes = 0
        self.head_at_rest = None
        self.peak_cup = 0
        self.errors = [0.]*3
        self.tie_count = 0
        self.modes = Counter()
        self.last_draw = 0
        self.last_drain = False
        self.previous_phase = 0
        self.trace = sha256()

    def indications(self,j,frame,head_q,sig,cmd):
        v1.position(frame,j)
        kg = frame['mass_kg']
        c,h = weight(kg),integer_tie_even(self.ug)
        check(type(head_q) is int and head_q>=0 and type(sig['low']) is bool,'missing meter')
        meter_g = head_q*1000/v1.SCALE
        check(h>=self.last_draw and (self.last_drain or self.last_draw==h),'suction advance without pump')
        if self.previous_phase in (0,1):
            check(c==h==0 and meter_g<=.001,'non-empty at entry')
        if self.previous_phase in (2,3):
            check(h==0 and abs(c-meter_g)<=.51,'unreconciled fill')
            self.errors[0] = max(self.errors[0],abs(c-meter_g))
        if self.previous_phase in (4,5,7,6):
            held = self.head_at_rest
            # There are no downstream packages in either arm, including after permission.
            check(held is not None and abs(held-meter_g)<=.001,'head meter drift')
            predicted = min(self.strokes*2.5,held-20.)
            error = [abs(c-(held-predicted)),abs(h-predicted),abs(c+h-held)]
            check(all(x<=tol for x,tol in zip(error,(.51,.51,1.01))),'inconsistent discharge instruments')
            self.errors = list(map(max,self.errors,error))
            complete = self.strokes>0 and self.strokes*2.5+1e-5>=held-20.
            check(sig['low']==complete and (not complete or c==20),'false low')
        if self.previous_phase==3 and cmd['phase']==4:
            check(j==200,'incorrect terminal sample')
            self.head_at_rest = meter_g
        check(not cmd['permit'] or (c==20 and sig['low'] and sig['home'] and h>0
              and not cmd['drain'] and not cmd['dose']),'unsubstantiated permit')
        self.peak_cup = max(self.peak_cup,c)
        self.tie_count += int(self.ug%1_000_000==500000)
        mode = 1+2*int(sig['indexed'])+4*int(sig['home'])
        self.modes[mode]+=1
        self.last_draw,self.last_drain,self.previous_phase = h,bool(cmd['drain']),cmd['phase']
        self.trace.update(f'{j},{mode},{c},{h}\n'.encode())
        return c,h

    def observe(self,j,record,cmd,right):
        check(record['tick']==J+j and record['end_tick']==J+j+1 and record['drain'] is bool(cmd['drain']),
              'pump interval')
        flow = record['flow_kg_s']
        amount = increment(flow)
        check(abs(flow*.1-record['delta'][0])<=1e-12 and bool(amount)==bool(cmd['drain']),
              'suction flow without corresponding command')
        check(exact(right['withdrawal'],record['delta'] if amount else None),'unmatched withdrawal')
        self.strokes += int(amount>0)
        self.ug += amount

    def summary(self):
        check(self.strokes==95 and self.ug==235742136 and self.last_draw==236 and self.previous_phase==6,
              'incomplete metering')
        return dict(measurement_trace_sha256=self.trace.hexdigest(),fields='scan,flags,cup_g,draw_g',
                    mode_counts=dict(self.modes),suction_ug=self.ug,strokes=self.strokes,
                    half_gram_tie_samples=self.tie_count,peak_cup_g=self.peak_cup,
                    final_draw_g=self.last_draw,settled_head_g=self.head_at_rest,
                    maximum_error_g=dict(zip(('cup','draw','sum'),self.errors)))


def compare_native_receipts(prior,current):
    omit = {'trace_sha256_chain','exchange_wall_s','max_exchange_ms','mean_exchange_ms'}
    for key in ('exchange_wall_s','max_exchange_ms','mean_exchange_ms'):
        check(v1.finite(current['wet_plc'][key]) and current['wet_plc'][key]>0,'invalid PLC wall stats')
    def redact(obj):
        return dict(obj,wet_plc={k:v for k,v in obj['wet_plc'].items() if k not in omit})
    check(exact(redact(prior),redact(current)),'native receipt, recipe or command change')


def review_trace(folder,old,arm,result):
    """Bind all wet words and all added measurements to their actual sample edges."""
    chain = sha256()
    prior = records(old/'native_line/wet_plc_trace.jsonl')
    actual = records(folder/'native_line/wet_plc_trace.jsonl',chain)
    calls = list(records(folder/'wet_transactions.jsonl'))
    earlier = list(records(old/'wet_transactions.jsonl'))
    original = list(records(old/'receipts.jsonl'))
    receipts = list(records(folder/'receipts.jsonl'))
    frames = list(records(folder/'frames.jsonl'))
    waste = list(records(folder/'waste.jsonl'))
    check(len(calls)==len(earlier)==SCANS+2 and len(receipts)==len(original)==SCANS
          and len(frames)==5041 and len(waste)==190,'missing live evidence')
    for n,(new,base) in enumerate(zip(calls,earlier)):
        check(exact(new['response'],base['response']),f'changed RPC response {n}')
    v1.verify_rpc(calls[0],0,folder)
    v1.verify_rpc(calls[-1],SCANS+1,folder)
    meter = Meter()
    applied_changed = 0
    phases = Counter()
    permit = None
    with (folder/'native_line/line_res.csv').open(newline='') as f:
        rows = csv.reader(f)
        header = next(rows)
        slots = [header.index(f'applied[{k}]') for k in range(1,29)]
        names = [header.index(k) for k in v1.wire.input_names()]
        check(len(header)==len(set(header))==388 and len(slots)==28,'CSV schema')
        next(rows)
        row = next(rows)
        for t,(prev,tx) in enumerate(zip(prior,actual,strict=True),1):
            following = next(rows)
            public = [float(row[k]) for k in names]
            if t<J:
                expected = v1.submitted(t,public,[0]*11)
                check(expected==prev['written'],'prejoin register reconstruction')
            else:
                j = t-J
                before,after = original[j],receipts[j]
                sig = before['signals']
                cmd = v1.command(prev['qw'])
                head = round(float(row[names[15]])*v1.SCALE)
                cup,draw = meter.indications(j,frames[12*j],head,sig,cmd)
                verify_signals(sig,after['signals'],cup,draw)
                check(exact(after,dict(before,signals=after['signals'])),'changed sensor receipt or command')
                expected = image(prev['written'],cup,draw)
                legacy = v1.submitted(t,public,v1.signal_regs(sig,t))
                check(legacy==prev['written'],'public instrument reconstruction')
                v1.verify_rpc(calls[j+1],j+1,folder,after['signals'],
                              dict(collector=cmd,grant=v1.expected_grant(t,prev['qw'][91])))
                if j>=230:
                    meter.observe(j,waste[j-230],cmd,frames[12*(j+1)])
                phases[cmd['phase']]+=1
                if permit is None and cmd['permit']:
                    permit = j
            compare_image(prev,tx,expected,t)
            v1.applied(tx['qw'],[float(following[i]) for i in slots],t)
            applied_changed += int(tx['written'][5:8]!=prev['written'][5:8])
            row = following
        check(next(rows,None) is None and t==STOP-1,'incorrect scan count')
    check(result['wet_plc']['trace_sha256_chain']==chain.hexdigest(),'wrong wet digest')
    check(permit==(388 if arm=='recovery' else 325),'changed readiness')
    return dict(scans=t,prejoin_exact=J-1,joined=SCANS,repacked_words_per_scan=3,
                changed_triplets=applied_changed,input_words=t*108,output_words=t*(122+21),
                applied_channels=t*28,phases=dict(phases),permission_scan=permit,
                command_decisions_changed=0,trace_sha256=chain.hexdigest(),meter=meter.summary())

def audit(folder):
    verification = build()
    folder = folder.resolve()
    arm = protocol(folder)
    prior = validate_previous(arm)
    previous = D/V1RUN[arm]
    line,result = v1.check_result(folder,arm)
    running = runtime(folder)
    files = dict(result['files'])
    for name in ('native_line/owner/native_frames.jsonl','result.json'):
        files[name] = sha(folder/name)
    for name in EQUAL_FILES:
        check(files[name]==prior['files'][name],'historical mismatch '+name)
    compare_native_receipts(read(previous/'native_line/result.json'),line)
    trace = review_trace(folder,previous,arm,line)
    check(trace['permission_scan']==result['permit_at']==prior['plc']['collector']['permit_scan'],
          'incorrect clearance receipt')
    check(all(sha(folder/k)==v for k,v in files.items()),'input changed during read')
    return dict(api='s1.collector.iec.review.v2',verified=True,passed=True,arm=arm,folder=folder.name,
                build=verification,runtime=running,reader_sha256=sha(Path(__file__)),files=files,
                old_review_sha256=PINS[D/'reader'/(arm+'01.json')],prior_reverified=True,
                byte_identical_to_v1=list(EQUAL_FILES),controller=trace,
                whole_testbed_qualified=False,physical_grading=False,customer_release=False,
                production_ranking=False,actual_packages=0,limitations=[
                    'The V2 measurement logic was reviewed using its local emulator records. The two measured inputs describe the same simulated liquid. They are not independent calibration standards.',
                    'Joined comparisons cover the 420 controller calls after the wet join. A historical package request is only a timing reference. No package was requested or moved.',
                    'The V1 and V2 matched trajectories cannot by themselves exercise new fault branches. Separate compiled-block tests are needed.',
                    'Native clocks, mechanics and material custody require their own reviews. This readback does not certify them.'])


def pair(paths):
    results = {}
    for path in paths:
        check(path.resolve().parent==REPORTS.resolve(),'report location')
        doc = read(path)
        check(doc['verified'] is doc['passed'] is True and doc['whole_testbed_qualified'] is False and
              doc['reader_sha256']==sha(Path(__file__)) and doc['prior_reverified'] is True,'unverified input')
        key = doc['arm']
        folder = (D/doc['folder']).resolve()
        check(protocol(folder)==key and all(sha(folder/k)==v for k,v in doc['files'].items()),
              'arm identity or file changes')
        results[key] = doc
    check(set(results)==set(V1RUN),'two distinct arms required')
    nominal,test = results['matched'],results['recovery']
    for k in ('native_line/line_res.csv','native_line/owner/native_frames.jsonl','scene.usda','clock.json'):
        check(nominal['files'][k]==test['files'][k],'paired native mismatch')
    check(nominal['build']==test['build'] and
          nominal['controller']['permission_scan']==325 and test['controller']['permission_scan']==388,
          'wrong build or permit comparison')
    baseline = v1.compare([D/'reader'/'matched01.json',D/'reader'/'recovery01.json'])
    check(same_report(baseline,read(D/'reader/pair01.json')),'prior comparison')
    left,right = (records(D/results[k]['folder']/'native_line/wet_plc_trace.jsonl') for k in ('matched','recovery'))
    changes = {}
    outputs = {}
    for t,(one,two) in enumerate(zip(left,right,strict=True),1):
        check(one['tick']==two['tick']==t and one['ql']==two['ql'],'paired clock or head change')
        for key,changeset in (('written',changes),('qw',outputs)):
            for k,(a,b) in enumerate(zip(one[key],two[key],strict=True)):
                if a!=b:
                    changeset.setdefault(k,[]).append(t-J)
    check(t==STOP-1 and set(changes)=={5,6,7,10,11,12},'unexpected paired signal differences')
    check(exact({k:v1.ranges(v) for k,v in outputs.items()},baseline['changed_QW_offsets_half_open']),
          'V2 changed prior intervention response')
    check(changes[5]==[230,231,232] and changes[6]==changes[7]==list(range(231,388)),
          'unexpected measured change timing')
    return dict(api='s1.collector.iec.pair.v2',verified=True,passed=True,
                reader_sha256=sha(Path(__file__)),reports={p.name:sha(p) for p in paths},
                changed_input_offsets={k:v1.ranges(v) for k,v in changes.items()},
                changed_output_offsets={k:v1.ranges(v) for k,v in outputs.items()},
                identical_applied_values=t*28,per_arm_native_scans=t,
                permit_scans={'matched':325,'recovery':388},permission_shift_s=6.3,
                changed_decisions_from_v1=0,whole_testbed_qualified=False,actual_packages=0,
                customer_release=False,production_ranking=False,
                scope='Paired IEC decisions on two declared traces. No independent failure attribution or delivery claim.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path,nargs='?',default=D/'v2_recovery01')
    p.add_argument('--output',type=Path,required=True)
    k = p.add_mutually_exclusive_group()
    k.add_argument('--pair',type=Path,nargs=2)
    k.add_argument('--reference',action='store_true')
    args = p.parse_args()
    check(args.output.resolve().parent==REPORTS.resolve(),'choose a new file under v2_reader')
    REPORTS.mkdir(exist_ok=True)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        try:
            if args.reference:
                doc = dict(verified=True,scope='historical re-read and static V2 build only',build=build(),
                           previous=reference_binding(),reader_sha256=sha(Path(__file__)),whole_testbed_qualified=False)
            else:
                doc = pair(args.pair) if args.pair else audit(args.folder)
        except Exception as exc:
            json.dump(dict(verified=False,passed=False,folder=args.folder.name,error=repr(exc),
                           reader_sha256=sha(Path(__file__)),whole_testbed_qualified=False),f)
            raise
        json.dump(doc,f,indent=2,allow_nan=False)
        f.write('\n')
    print(args.output,doc.get('controller',doc.get('permit_scans',doc['verified'])))


if __name__=='__main__':
    main()
