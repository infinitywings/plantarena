"""Isolated 300 s numerical sensitivity experiment using the same closed-loop wet owner.

Prepare variants in private copies, verify every template byte against the original
plus one stated change, and never edit an accepted build or a running directory.
Not an admission or a new production design. The full 2 J gates remain binding.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time
import traceback
from xml.etree import ElementTree as ET

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path[:0]=[str(HERE),str(ROOT)]
import run_recovered_plant as wet
from recovered_balance import Balance
from review_wet_progress import numeric

BASE=wet.BASE
HOME=BASE/'monitor'
BUILD=BASE/'coupledBuild01'
XML='CPSRecoveredPlant.Coupled_init.xml'
EXP='wet.numerical.screen.v1'
REG='562c88441021ff0f04546acd77a5f1f9235751502e199104fe6a7c99106551c1'
INIT='53a5dc8431d197f787379f3f2f2fc2855d28550a759be6bea2cec90138c48b0b'
BASELINE='e179e221d5feb3d3635a70fa9dc3058fba3145b169b6695546ed7ee6e071975e'
POLICY='04a8a9dc06316a85e4a6c494e2d0356adc510987de97cfb2bdecce9dcb3d089c'
SOURCES={'setup/recovered_balance.py':'40d8a479b20ed81a0bb9cd8f65011f215f2d9f0fbb0de73e3e1c806635209033',
         'setup/review_wet_progress.py':'68bf42d80d120d1b1aeb91a522ecf3a064a7a8c40222a620f922b2d787155123'}
TRIALS=('unchanged','tolerance','scales','combined')
SCALES={'rec.cond.p':'15000','rec.evap.p':'20000','rec.cond.V_l':'0.001','rec.evap.V_l':'0.001'}
LIMITS=dict(verified=False,whole_testbed_qualified=False,admitted=False,formal_rank=None)
check,sha,read,save=wet.check,wet.sha,wet.read,wet.save


def controls():
    check(sha(BASE/'live05/registration.json')==REG and sha(wet.PLAN)==POLICY,'Changed wet policy')
    prior=read(BASE/'live05/registration.json')
    check(sha(BUILD/'bundle.json')==prior['build'] and sha(HERE/'run_recovered_plant.py')==prior['runner'],
          'Changed owner or build')
    bundle=read(BUILD/'bundle.json')
    for name,pin in {**prior['inputs'],**bundle['dependencies'],**SOURCES}.items():
        check(sha(ROOT/name)==pin,'Changed source '+name)
    for name,pin in bundle['artifacts'].items():
        check(sha(BUILD/name)==pin,'Changed build '+name)
    manifest=read(BUILD/'manifest.json')
    check(manifest['passed'] and manifest['requested_solver']=='dassl' and
          manifest['model']=='CPSRecoveredPlant.Coupled','Unexpected runtime')
    cfg=read(wet.PLAN)
    check(cfg['gates']['energy_J']==2 and cfg['stages']['connection']==300 and
          cfg['clock']['wet_s']==.1 and cfg['clock']['recovery_s']==.2,'Unexpected preregistration')
    check(sha(BUILD/'runtime'/XML)==INIT and sha(BASE/'live02/native.csv')==BASELINE,
          'Initial template or comparator changed')
    return manifest


def change(raw,arm):
    """Select a DASSL tolerance and/or four drum-state numerical scales only."""
    check(arm in TRIALS and hashlib.sha256(raw).hexdigest()==INIT,'Unknown treatment or initialization')
    tight=arm in ('tolerance','combined')
    scaled=arm in ('scales','combined')
    if tight:
        initial=b'tolerance      = "1e-09"'
        check(raw.count(initial)==1,'Tolerance declaration')
        raw=raw.replace(initial,b'tolerance      = "1e-10"')
    if scaled:
        for key,value in SCALES.items():
            block=re.compile(rb' name = "'+re.escape(key.encode())+rb'"[^>]*>\s*(<Real[^>]+>)')
            matches=list(block.finditer(raw))
            check(len(matches)==1 and b'classType = "rSta"' in matches[0][0],'Missing drum state')
            m=matches[0]
            original=m[1]
            old=b'nominal="1e6"' if key.endswith('.p') else b'useNominal="false"'
            new=(b'' if key.endswith('.p') else b'useNominal="true" ')+b'nominal="'+value.encode()+b'"'
            check(original.count(old)==1,'Unexpected original scale')
            raw=raw[:m.start(1)]+original.replace(old,new)+raw[m.end(1):]
    tree=ET.fromstring(raw)
    meta=tree.find('DefaultExperiment')
    check(meta.get('solver')=='dassl' and float(meta.get('stepSize'))==.1
          and float(meta.get('tolerance'))==(1e-10 if tight else 1e-9),'Changed solve policy')
    fields={n.get('name'):n.find('Real') for n in tree.iter('ScalarVariable') if n.get('name') in SCALES}
    for name,value in SCALES.items():
        expected=value if scaled else ('1e6' if name.endswith('.p') else None)
        check(fields[name].get('nominal')==expected and
              fields[name].get('useNominal')==('false' if expected is None else 'true'),'Wrong numerical scales')
    return raw


def prepare(dest,arm,manifest):
    dest.mkdir()
    runtime=dest/'runtime'
    runtime.mkdir()
    meta=json.loads(json.dumps(manifest))
    for member in meta['runtime_members']:
        filename=member['path']
        check(Path(filename).name==filename,'Unexpected source name')
        src=BUILD/'runtime'/filename
        check(sha(src)==member['sha256'],'Runtime differs')
        if filename==XML:
            content=change(src.read_bytes(),arm)
            with (runtime/filename).open('xb') as f:
                f.write(content)
            member['sha256']=sha(runtime/filename)
            member['bytes']=len(content)
        else:
            shutil.copyfile(src,runtime/filename)
    save(dest/'manifest.json',meta)
    return check_build(dest,arm,manifest)


def check_build(dest,arm,manifest):
    original=BUILD/'runtime'
    runtime=dest/'runtime'
    check({p.name for p in runtime.iterdir()}=={m['path'] for m in manifest['runtime_members']},'Template layout')
    expected=json.loads(json.dumps(manifest))
    for member in expected['runtime_members']:
        name=member['path']
        f=runtime/name
        if name==XML:
            data=change((original/name).read_bytes(),arm)
            member.update(sha256=hashlib.sha256(data).hexdigest(),bytes=len(data))
        check(f.is_file() and not f.is_symlink() and sha(f)==member['sha256'] and f.stat().st_size==member['bytes'],
              'Changed member '+name)
    check(read(dest/'manifest.json')==expected,'Unexpected change in numerical template')
    return dict(xml=sha(runtime/XML),manifest=sha(dest/'manifest.json'),exe=sha(dest/expected['artifact']))


def metrics(path):
    balance=Balance(read(wet.PLAN))
    changes=[]
    prev=0
    h=hashlib.sha256()
    with path.open(encoding='ascii',newline='') as stream:
        rows=csv.reader(stream)
        keys=next(rows)
        check(keys==read(BUILD/'contract.json')['spec']['read_channels'],'Unexpected channel set')
        for n,row in enumerate(rows):
            z=dict(zip(keys,map(numeric,row),strict=True))
            balance.add(z)
            if z['consumedEpoch']!=prev:
                check(z['consumedEpoch']==prev+1,'Skipped command')
                prev+=1
                changes.append(n)
            check(z['rejectedCommits']==0,'Rejected command')
            h.update(json.dumps([z['consumedEpoch'],z['consumedAt'],z['rejectedCommits'],
                                 *[z['applied['+str(i)+']'] for i in range(1,29)]],allow_nan=False).encode())
    check(balance.n==3001 and changes,'Wrong horizon')
    result=balance.report()
    return dict(samples=balance.n,changes=changes,applied_sha256=h.hexdigest(),
                failures=result['failures'],peaks=result['peaks'],native_sha256=sha(path))


def sources():
    return dict(screen=sha(Path(__file__)),launcher=sha(HERE/'launch_wet_screen.ps1'),
                registration=REG,protocol=POLICY,baseline=BASELINE,original_xml=INIT)


def freeze(folder):
    manifest=controls()
    folder.mkdir(parents=True,exist_ok=False)
    base=metrics(BASE/'live02/native.csv')
    variants={arm:prepare(folder/arm,arm,manifest) for arm in TRIALS}
    check(not base['failures'] and len(set(p['xml'] for p in variants.values()))==4
          and len(set(p['exe'] for p in variants.values()))==1,'Invalid reference or repeated variant')
    plan=dict(version=EXP,sources=sources(),order=list(TRIALS),settings=variants,baseline=base,
              endpoint_s=300,tolerance=[1e-9,1e-10],scales=SCALES,
              question='Does tighter tolerance or drum state scaling reduce early energy drift under matched commands?',
              selection='Describe the four settings separately. Require original control reproduction. Retain all failures. '
                        'Only compare effects on equal control histories and original clocks. No later inference from startup.',
              **LIMITS)
    save(folder/'screen.json',plan)
    return sha(folder/'screen.json')


def validate(folder,pin):
    manifest=controls()
    check(sha(folder/'screen.json')==pin,'Frozen design pin')
    plan=read(folder/'screen.json')
    check(plan['version']==EXP and plan['sources']==sources() and plan['order']==list(TRIALS)
          and plan['endpoint_s']==300 and plan['scales']==SCALES,'Wrong screen')
    for arm in TRIALS:
        check(check_build(folder/arm,arm,manifest)==plan['settings'][arm],'Changed variant')
    check(plan['baseline']==metrics(BASE/'live02/native.csv'),'Historical audit changed')
    return plan


def run(folder,pin):
    check(os.environ.get('PLANTARENA_WET_SCREEN')=='held' and os.environ.get('CPS_WET_EXCLUSIVE')=='1',
          'Use the exclusive launcher')
    protocol=validate(folder,pin)
    check(not any((folder/arm/'attempt').exists() for arm in TRIALS),'Never resume a partially recorded screen')
    plan,cfg,native,bridge=wet.validate('connection',None)
    save(folder/'started.json',dict(screen_sha256=pin))
    trials={}
    for arm in TRIALS:
        print('Beginning',arm,flush=True)
        root=folder/arm
        out=root/'attempt'
        out.mkdir()
        at=time.perf_counter()
        try:
            check(check_build(root,arm,controls())==protocol['settings'][arm],'Template changed')
            # Only the in-process path to the private runtime changes. The production
            # process, original script, model sources and compiled template stay intact.
            check(wet.BUILD==BUILD,'Wrong initial template')
            wet.BUILD=root
            try:
                job=wet.acquire('connection',out,plan,cfg,native,bridge)
                asyncio.run(asyncio.wait_for(job,timeout=plan['max_wall_s']['connection']))
            finally:
                wet.BUILD=BUILD
            duration=time.perf_counter()-at
            check(sha(out/'owner/runtime'/XML)==protocol['settings'][arm]['xml'],'Runtime XML changed')
            descriptor=metrics(out/'native.csv')
            cost=read(out/'result.json')
            check(cost['exit_code']==0 and cost['end_tick']==3000,'Premature native termination')
            paths=('native.csv','progress.jsonl','initialization.json','history.json','terminal.json',
                   'result.json','owner/native.log','owner/native_res.csv','owner/io_events.jsonl',
                   'owner/native_frames.jsonl')
            files={k:sha(out/k) for k in paths}
            descriptor.update(elapsed_s=duration,files=files,matched_commands=descriptor['applied_sha256']==
                              protocol['baseline']['applied_sha256'])
            save(out/'results.json',descriptor)
            trials[arm]=descriptor
            print(arm,descriptor['peaks']['phase_energy_J'],descriptor['matched_commands'],flush=True)
            if arm=='unchanged':
                check(descriptor['native_sha256']==BASELINE,'Control failed to reproduce original startup')
        except BaseException as exc:
            save(out/'failure.json',dict(arm=arm,exception=repr(exc),traceback=traceback.format_exc(),
                                         elapsed_s=time.perf_counter()-at,**LIMITS))
            raise
    validate(folder,pin)
    save(folder/'comparison.json',dict(protocol=pin,results=trials,**LIMITS))
    print('Closed',sha(folder/'comparison.json'),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['freeze','check','run'])
    p.add_argument('name')
    p.add_argument('--pin')
    options=p.parse_args()
    check(re.fullmatch(r'screen[0-9]{2}',options.name),'Use screenNN')
    folder=HOME/options.name
    check(not HOME.is_symlink() and not folder.is_symlink(),'Use original diagnostic folder')
    if options.mode=='freeze':
        check(not options.pin,'New registration does not take an earlier digest')
        print(freeze(folder))
    elif options.mode=='check':
        print(validate(folder,options.pin)['baseline']['peaks']['phase_energy_J'])
    else:
        run(folder,options.pin)


if __name__=='__main__':
    main()
