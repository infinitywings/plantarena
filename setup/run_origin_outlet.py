"""Extend the dual source fixture to original first-article nozzle windows.

Build and run in separate folders with no externally controlled model service.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
from runpy import run_path
import shutil
import time

ROOT=Path(__file__).resolve().parents[1]
tools=run_path(str(ROOT/'setup/run_origin_fixture.py'))
LIBS, MSL, BASE, BUILDINGS, sha, put, check, execute, ORIGIN, MODEL = (
    tools[k] for k in ('LIBS','MSL','BASE','BUILDINGS','sha','put','check','execute','ORIGIN','MODEL'))
PLAN=ROOT/'configs/design/recovery_outlet_v1.json'
PIN='610c2a79225eec4f8901d5bae18365e968e2d4d842bbf906e3c9f3c27f9fe5c3'
OLD='b6389efdb00674f5b3bd4e3efbab9924d4cfbdb9354415094c3723510604620c'
TOP='CPSOriginOutlet.Pulse'


def generate(plan):
    check(sha(MODEL)==OLD and sha(tools['SPEC'])==plan['stock_fixture'],'Changed commissioning source')
    src=MODEL.read_text().replace('CPSOriginBench','CPSOriginOutlet').replace('StopTime=160,','StopTime=3038,')
    events=plan['events']
    check(len(events)==52 and all(i==e['epoch'] for i,e in enumerate(events)),'Unordered control input')
    # Explicit Modelica time events avoid interpolation across discrete input changes.
    source=src[:src.index('  equation')]
    for j in (1,2):
        for head in ('A','B'):
            key=f'plant.line[{j}].fill{head}'
            source+=f'    output Real head{j}{head}[2]={key}.transferredOrigin;\n'
            source+=f'    output Real mass{j}{head}={key}.transferredMass;\n'
            source+=f'    output Real chem{j}{head}={key}.transferredTracer;\n'
        source+=f'    output Real waste{j}[2]=plant.line[{j}].waste.originMass;\n'
    source+='  equation\n    instruction='
    source+='\n      else'.join('if time<'+str(e['tick']/10)+' then '+str(e['epoch']-1) for e in events[1:])
    source+=' else 51;\n    plant.requestedEpoch=instruction;\n    plant.commitRequest=mod(instruction,2)==1;\n'
    for j in range(1,29):
        changes=[]
        previous=0.
        for e in events[1:]:
            value=e['nonzero'].get(str(j),0.)
            if value!=previous:
                changes.append((e['epoch'],value))
                previous=value
        rule=''.join(f'if instruction>={n} then {v} else ' for n,v in reversed(changes))+'0.0'
        source+=f'    plant.requested[{j}]={rule};\n'
    return source+src[src.index('    flowA='):]


def build(folder):
    check(sha(PLAN)==PIN, 'Unregistered protocol')
    plan=json.loads(PLAN.read_text())
    manifest=ORIGIN/'origin_manifest.json'
    m=json.loads(manifest.read_text())
    check(sha(manifest)==plan['origin'] and all(sha(ORIGIN/k)==v for k,v in m['files'].items()),
          'Different origin overlay')
    folder.mkdir(exist_ok=False)
    (folder/'CPSOriginOutlet.mo').write_text(generate(plan))
    for src in (Path(__file__),PLAN,MODEL,manifest,ROOT/'setup/check_origin_dual.py',ROOT/'setup/run_recovery_bench.py',
                ROOT/'setup/run_origin_fixture.py'):
        shutil.copyfile(src,folder/src.name)
    paths=[*LIBS,Path(BUILDINGS),*[ORIGIN/x for x in m['load_order']]]
    lines=[f'setModelicaPath("{MSL}");','setCommandLineOptions("--numProcs=2");']
    lines += [f'loadFile("{p}");' for p in paths]+['loadFile("CPSOriginOutlet.mo");']
    fields=('time|sourceA|sourceB|flowA|flowB|instruction|massLeft|rawOrigins.*|[mf][12].*|'
            'head[12].*|mass[12].*|chem[12].*|waste[12].*|'
            'plant[.](applied.*|consumedEpoch|consumedAt|rejectedCommits|admitted.*|reverseMass|'
            'storedOrigin.*|exportedOrigin.*|originResidual.*|admissionFlow|stock[.]raw[.](mass|tracerMass))')
    lines+=['getErrorString();',f'checkModel({TOP});','getErrorString();',
        f'buildModel({TOP},stopTime=3038,numberOfIntervals=30380,tolerance=1e-9,'
        'fileNamePrefix="outlet",outputFormat="csv",variableFilter="'+fields+'");','getErrorString();']
    (folder/'build.mos').write_text('\n'.join(lines)+'\n')
    put(folder/'inputs.json',{p.name:sha(p) for p in sorted(folder.iterdir())})
    execute(['omc','build.mos'],folder,'compile',timeout=900)
    log=(folder/'compile.log').read_text()
    pair=re.search(r'has (\d+) equation\(s\) and (\d+) variable\(s\)',log)
    check(pair and pair[1]==pair[2] and (folder/'outlet').is_file(),'Inspect compile log')
    files=['inputs.json','compile.log','outlet','outlet_init.xml',*sorted(p.name for p in folder.glob('outlet_Jac*.bin'))]
    put(folder/'build.json',{k:sha(folder/k) for k in files})
    print('Compiled',pair[1],sha(folder/'build.json'),flush=True)
    return plan


def trial(folder, arm, code, pin):
    path=folder/arm
    path.mkdir()
    put(path/'plan.json',dict(arm=arm,value=code,build=pin,protocol=PIN))
    try:
        check(sha(folder/'build.json')==pin,'Build changed')
        for k,v in json.loads((folder/'build.json').read_text()).items():
            check(sha(folder/k)==v,'Changed input')
            if k.endswith('.bin'):
                shutil.copyfile(folder/k,path/k)
                check(sha(path/k)==v,'Different sparsity file')
        execute(['../outlet','-f=../outlet_init.xml','-s=dassl','-noEventEmit','-maxStepSize=0.1',
                 '-r=trace.csv',f'-override=arm={code}'],path,'simulation',timeout=7200)
        check((path/'trace.csv').exists() and 'simulation finished successfully' in
              (path/'simulation.log').read_text().lower(),'Missing completion')
        put(path/'receipt.json',{p.name:sha(p) for p in sorted(path.iterdir())})
        record=dict(receipt=sha(path/'receipt.json'))
    except Exception as exc:
        record=dict(error=repr(exc))
    print(arm,record,flush=True)
    return record


def campaign(name):
    check(re.fullmatch(r'outlet[0-9]{2}',name),'Fresh numbered directory')
    folder=BASE/name
    plan=build(folder)
    pin=sha(folder/'build.json')
    with ThreadPoolExecutor(max_workers=3) as pool:
        trials={k:pool.submit(trial,folder,k,v,pin) for k,v in plan['arms'].items()}
        results={k:v.result() for k,v in trials.items()}
    put(folder/'series.json',dict(build=pin,arms=results,whole_testbed_qualified=False,formal_rank=None))
    print('Final',sha(folder/'series.json'),flush=True)
    check(all('receipt' in v for v in results.values()),'Incomplete. Retain original arms.')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('name')
    campaign(ap.parse_args().name)
