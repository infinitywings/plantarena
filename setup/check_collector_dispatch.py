"""Compile two isolated S1 collector blocks and test pre-dispatch hold invariance.

This offline fixture executes generated methods on saved or synthetic scans.
It does not load a simulator, emulator plugin or installed plant program.
"""
from __future__ import annotations

import argparse
import hashlib
from itertools import islice
import json
import os
from pathlib import Path
import subprocess
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'setup'))
from setup import check_collector_v2_block as fixtures
import build_collector_v3 as generator

POOL = ROOT/'outputs/plantarena_plc_20261221'
BUILD = POOL/'build03'
ORIGINAL = '358ac252dbe9050dbe1947088955505867974047f1434c450f4ced9c6fcd2077'
V3 = '50bf6c8856a40a8d7b774634bd0088e02211eb1520185345e509556c8f39e63c'
CPP = '2f022816a513d952df714defbe10317df230466204bd254782c634cd53606a9c'
LENGTHS = (0,1,19,20,49,50,79,80,81,82,98,99,100,101,250,1000,30001)
sha, require = fixtures.sha, fixtures.require
read = lambda p: json.loads(p.read_bytes())


def dispatch_source():
    """Age is time since dispatch. A phase-0 hold must consume no movement time."""
    v3 = generator.BLOCK.read_bytes()
    require(sha(v3)==V3, 'Unexpected V3 source')
    old = b'IF Age < 30000 THEN Age := Age + 1; END_IF;'
    new = b'IF Phase <> 0 AND Age < 30000 THEN Age := Age + 1; END_IF;'
    require(v3.count(old)==1, 'Timer expression drift')
    return v3.replace(old,new)


def production():
    """Return the first 31 s of captured FB inputs and the real output words."""
    run = POOL/'plant01/short/run01/attempt_1'
    def sample(name, start, pin):
        with (run/name).open('rb') as source:
            rows = list(islice(source,start,start+310))
        require(len(rows)==310 and sha(b''.join(rows))==pin,'Physical prefix changed')
        return [json.loads(row) for row in rows]
    wet = sample('native_line/wet_plc_trace.jsonl',29317,
                 'ceb517ee8c722680d9cffc44319cff2bac337c2e293a57bec65cef1636c02633')
    signals = sample('collector_signals.jsonl',0,
                     '25080cccf1600df32e791d8c4c2f6544aa8e7f9758b2bdf6848c80bab624de3e')
    scans, expected = [], []
    head = 1
    for i,(tx,obs) in enumerate(zip(wet,signals,strict=True)):
        q, s = tx['qw'],obs['signals']
        value = struct.unpack('>23q',struct.pack('>92H',*tx['written'][16:]))
        require(tx['tick']==obs['tick']==29318+i and not q[121] and not obs['prior_s']['B']['feed']
                and s['clear'] and s['up'] and not tx['diff'], 'Not an empty pre-fill station')
        ready = value[16]/2**40 >= 1.99775 and all(
            q[k+2]>0 and q[k]!=8 and not q[k+5] for k in (48,72))
        scans.append(dict(Enabled=True,Valid=True,AtFill=s['indexed'],AtHome=s['home'],
            Raised=s['up'],CupHigh=s['high'],WasteFree=s['available'],CupLow=s['low'],
            PumpFault=s['fault'],HeadQuiet=s['quiet'],StationFree=s['clear'],ProductionOK=ready,
            Held=False,HeadState=head,TotalKg=value[18]/2**40,CupG=s['cup_g'],DrawG=s['draw_g']))
        head=q[91]
        expected.append(dict(zip(fixtures.prior.OUTPUTS,
            (q[j] for j in [15,27,31,43,44,45,46,28,29,30]),strict=True)))
    return scans,expected


def inputs():
    cases = fixtures.fixtures()
    baseline = cases['nominal']
    for count in LENGTHS:
        cases[f'held_{count}'] = [dict(baseline[0], Held=True) for _ in range(count)] + baseline
    measured,_ = production()
    for count in LENGTHS:
        cases[f'captured_{count}'] = [dict(measured[0],Held=True) for _ in range(count)] + measured
    # Delaying or dropping the position indication after dispatch must
    # still produce the same timeout, even with a fresh hold while moving.
    for n in (0, 100):
        for held in (False, True):
            cases[f'lost_index_{n}_{int(held)}'] = (
                [dict(baseline[0],Held=True) for _ in range(n)] +
                [dict(baseline[0],Held=(held and j>0),AtHome=(j==0)) for j in range(105)])
    for name,patch in [('bad_home',{'AtHome':False}),('body_present',{'StationFree':False}),
                       ('nozzle_down',{'Raised':False}),('invalid',{'Valid':False})]:
        series = [dict(baseline[0],Held=True) for _ in range(120)]
        series[87].update(patch)
        cases['hold_fault_'+name] = series+baseline[:2]
    return cases


def compare(v3, candidate):
    old_cases = fixtures.fixtures()
    require(all(v3[name] == candidate[name] for name in old_cases), 'Existing regression changed')
    ref = v3['nominal']
    critical = ('Dose','Drain','Permit','Move')
    delays = []
    for length in LENGTHS:
        name = f'held_{length}'
        prev, fixed = v3[name], candidate[name]
        for log in (prev,fixed):
            require(all(x['Phase']==0 and x['Blocked']==4 and not x['Failure'] and
                        not any(x[k] for k in critical) for x in log[:length]), 'Activity before authorization')
        require(all(x['Age']==0 for x in fixed[:length]) and fixed[length:]==ref,
                'Changed schedule or elapsed age after release')
        old = prev[length:]
        first = next((i for i,x in enumerate(old) if x['Failure']), None)
        if length >= 82:
            require(first==max(0,100-length) and old[first]['Failure']==5,'Missing movement timeout')
        elif length:
            # Historical synthetic switch goes high at scan 20. A premature
            # opening before that observation trips the high interlock at 20.
            require(first==20 and old[first]['Failure']==7 and
                    next(i for i,x in enumerate(old) if x['Dose'])==max(18,20-length),
                    'Unexpected early authorization')
        else:
            require(first is None,'Unexpected baseline fault')
        physical = f'captured_{length}'
        prior_shift = v3[physical][length:]
        current = candidate[physical]
        require(all(not x['Age'] and not x['Failure'] and not any(x[k] for k in critical)
                    for x in current[:length]) and current[length:]==v3['captured_0'],
                'Pre-dispatch hold affected captured suffix')
        action = next(((i,'fault' if x['Failure'] else 'dose') for i,x in enumerate(prior_shift)
                       if x['Dose'] or x['Failure']),None)
        require(action == ((max(0,100-length),'fault') if length>=81 else
                           ((19,'dose') if length else (20,'dose'))), 'Unexpected first captured action')
        delays.append(dict(held_scans=length, v3_first_failure_after_release=first,
                           v3_failure_code=old[first]['Failure'] if first is not None else 0,
                           v3_captured_first_action=action,
                           candidate_exact_reproduction=fixed[length:]==ref))
    require(v3['captured_0']==production()[1], 'Generated V3 does not reproduce observed outputs')
    require(any(r['v3_failure_code']==5 for r in delays), 'Missing legacy control')
    for n in (0,100):
        for hold in (0,1):
            log = candidate[f'lost_index_{n}_{hold}'][n:]
            require(all(not x['Failure'] for x in log[:100]) and
                    all(x['Failure']==5 and not any(x[k] for k in critical) for x in log[100:]),
                    'Dispatch timeout lost')
    for k,code in [('bad_home',4),('body_present',3),('nozzle_down',3),('invalid',2)]:
        signals = candidate['hold_fault_'+k]
        require(all(x['Failure']==code and not any(x[c] for c in critical)
                    for x in signals[87:]), 'Hold masked protection')
    return dict(original_cases=len(old_cases), unchanged_scans=sum(len(v) for v in old_cases.values()),
                observed_v3_scans=310, captured_suffixes=len(LENGTHS),
                held_cases=delays, genuine_timeout_controls=4, independent_fault_controls=4)


def block(path):
    raw = (path/'generated.cpp').read_bytes()
    start = b'#include "generated.hpp"\n\nnamespace strucpp {\n\nSTARTUPCOLLECTOR::'
    end = b'}  // namespace strucpp\n'
    require(raw.count(start)==1, 'Generated methods changed')
    i = raw.index(start)
    return raw[i:raw.index(end,i)+len(end)]


def run(folder, node):
    folder = folder.resolve()
    require(folder.parent==POOL and folder.name.startswith('dispatch') and
            folder.name.isidentifier() and not folder.exists(), 'Use a fresh dispatch folder')
    source = BUILD/'plant_gc/PlantControl.st'
    require(sha(source.read_bytes()) == ORIGINAL and sha((BUILD/'generated/generated.cpp').read_bytes())==CPP,
            'Archived controller changed')
    require(sha((BUILD/'generated/generated.hpp').read_bytes())==fixtures.HEADER, 'V3 header drift')
    include = fixtures.prior.INCLUDE
    headers = {p.name:sha(p.read_bytes()) for p in include.glob('*.hpp')}
    require(sha(fixtures.prior.encode(headers)) == fixtures.prior.HEADERS, 'Header drift')
    folder.mkdir()
    relative = lambda p: p.relative_to(ROOT).as_posix()
    def call(label,args,stdin=b''):
        p = subprocess.run(args, cwd=ROOT, input=stdin, capture_output=True, timeout=180)
        for ext, data in [('stdout',p.stdout),('stderr',p.stderr)]:
            (folder/(label+'.'+ext)).write_bytes(data)
        require(p.returncode==0,'Inspect '+label+' logs')
        return p.stdout

    def cc(args):
        if os.name != 'nt':
            return args
        path = '/mnt/'+ROOT.drive[0].lower()+ROOT.as_posix()[2:]
        return ['wsl.exe','-d','Ubuntu-22.04','--cd',path,'--exec',*args]

    version = call('compiler',cc(['/usr/bin/g++','--version'])).decode().splitlines()[0]
    fb = dispatch_source()
    (folder/'StartupCollectorV4.st').write_bytes(fb)
    candidate = folder/'plant_gc'
    candidate.mkdir()
    st = candidate/'PlantControl.st'
    base = generator.metered.original.BASE/'PlantControl.st'
    program = generator.generate(base.read_text(),fb.decode())
    st.write_text(program,encoding='utf8',newline='\n')
    require(st.read_bytes()==source.read_bytes().replace(generator.BLOCK.read_bytes(),fb),
            'Unexpected controller change')
    generated = folder/'generated'
    call('translate',[str(node),'setup/compile_plant_plc.mjs',relative(generated),relative(candidate)])
    metadata = read(generated/'compile_receipt.json')
    require(metadata['source_sha256']==sha(st.read_bytes()) and
            metadata['compiler_revision']==read(BUILD/'generated/compile_receipt.json')['compiler_revision'],
            'Compiler binding')
    cases = inputs()
    data = fixtures.wire(cases)
    (folder/'scans.txt').write_bytes(data)
    ids, runs = {}, {}
    for key,path in [('v3',BUILD/'generated'),('v4',generated)]:
        methods = block(path)
        unit = folder/(key+'.cpp')
        exe = folder/key
        unit.write_bytes(fixtures.translation_unit(methods))
        call(key+'_compile',cc(['/usr/bin/g++','-std=c++17','-O1','-DSTRUCPP_THREADED','-fno-gnu-unique',
                                '-I',relative(path),'-I',relative(include),relative(unit),'-o',relative(exe)]))
        raw = call(key+'_run',cc([relative(exe)]),data)
        ids[key]=dict(block=sha(methods),driver=sha(unit.read_bytes()),binary=sha(exe.read_bytes()),trace=sha(raw))
        runs[key]=fixtures.prior.decode(cases,raw)
    summary=compare(runs['v3'],runs['v4'])
    return dict(verified=True,scope='Isolated generated functions on fixed observed and synthetic 100 ms inputs.',
                source=sha(Path(__file__).read_bytes()), controller=ORIGINAL, candidate=metadata,
                generated=ids, compiler=version, inputs=sha(data), cases=len(cases),
                total_scans_each=sum(len(x) for x in cases.values()),**summary,
                installed=False, plant_runtime_runs=0, whole_testbed_qualified=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--node',default='node')
    args=parser.parse_args()
    before=args.folder.exists()
    try:
        result=run(args.folder,args.node)
    except Exception as e:
        if not before and args.folder.is_dir():
            with (args.folder/'failure.json').open('x') as f:
                json.dump(dict(verified=False,error=repr(e)),f)
        raise
    with (args.folder/'report.json').open('x',encoding='utf8',newline='\n') as f:
        json.dump(result,f,indent=2)
        f.write('\n')
    print(result['cases'],result['total_scans_each'],result['candidate']['source_sha256'])
