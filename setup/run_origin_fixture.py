"""Isolated open-loop H-fix measured-stock commissioning. No external simulator service."""
from pathlib import Path
from runpy import run_path
import argparse
import json
import re
import shutil

ROOT=Path(__file__).resolve().parents[1]
checkers=run_path(str(ROOT/'setup/check_origin_dual.py'))
LIBS,MSL,BASE,BUILDINGS,sha,put,check=(checkers[k] for k in
        ('LIBS','MSL','BASE','BUILDINGS','sha','put','check'))
execute=checkers['tools']['execute']
SPEC=ROOT/'configs/design/recovery_origin_fixture_v1.json'
PLAN='018733fa9e757cbb3948a66c5273da186c96cdc145247adb62735b213ad8373c'
ORIGIN=BASE/'origin_preview/v1'
MODEL=ROOT/'models/materialflow/CPSOriginBench.mo'


def acquire(folder, reuse=False):
    check(sha(SPEC)==PLAN,'Protocol changed')
    job=json.loads(SPEC.read_text())
    snap=ORIGIN/'origin_manifest.json'
    check(sha(snap)==job['origin_sha256'],'Source overlay identity')
    m=json.loads(snap.read_text())
    check(all(sha(ORIGIN/k)==v for k,v in m['files'].items()),'Changed source')
    folder.mkdir(exist_ok=False)
    for p in [SPEC,snap,MODEL,Path(__file__),ROOT/'setup/check_origin_dual.py',ROOT/'setup/run_recovery_bench.py']:
        shutil.copyfile(p,folder/p.name)
    paths=[*LIBS,Path(BUILDINGS),*[ORIGIN/x for x in m['load_order']]]
    lines=[f'setModelicaPath("{MSL}");','setCommandLineOptions("--numProcs=2");']
    lines += [f'loadFile("{p}");' for p in paths]+[f'loadFile("{MODEL.name}");']
    fields=('time|sourceA|sourceB|flowA|flowB|instruction|massLeft|rawOrigins.*|[mf][12].*|'
            'plant[.](applied.*|consumedEpoch|consumedAt|rejectedCommits|admitted.*|reverseMass|'
            'storedOrigin.*|exportedOrigin.*|originResidual.*|admissionFlow|'
            '(water|stock)[.]raw[.](mass|tracerMass)|line.*[.](mix1|mix2)[.](mass|tracerMass)|'
            'line.*[.](stockFeed|waterFeed)[.](transferredMass|transferredTracer))')
    lines+=['getErrorString();','checkModel(CPSOriginBench.Pulse);','getErrorString();',
        'buildModel(CPSOriginBench.Pulse,stopTime=160,numberOfIntervals=1600,tolerance=1e-9,'
        'fileNamePrefix="pulse",outputFormat="csv",variableFilter="'+fields+'");','getErrorString();']
    (folder/'build.mos').write_text('\n'.join(lines)+'\n')
    put(folder/'inputs.json',{p.name:sha(p) for p in sorted(folder.iterdir())})
    if reuse:
        original=BASE/'pulse01'
        check(sha(original/'series.json')=='6b5244ce9f2350a55d709be2cf4bb1ac7651a90e0114d62180a22ede1c613103'
              and sha(original/'build.json')=='5f016b4717e7033545ebde75d0e21912040f34abf77eee32749a844140859f90',
              'Not the original failed launch')
        built=json.loads((original/'build.json').read_text())
        original_inputs=json.loads((original/'inputs.json').read_text())
        for name in ('build.mos',MODEL.name,SPEC.name,snap.name):
            check(sha(folder/name)==original_inputs[name],'Different model or parameters')
        for name,digest in built.items():
            check(sha(original/name)==digest,'Changed original build')
        for src in [original/'pulse',original/'pulse_init.xml',original/'compile.log',*original.glob('pulse_Jac*.bin')]:
            shutil.copy2(src,folder/src.name)
        put(folder/'reuse.json',dict(original=sha(original/'build.json'),first_series=sha(original/'series.json'),
                                      byte_identical_executable=sha(folder/'pulse')==built['pulse']))
    else:
        execute(['omc','build.mos'],folder,'compile',timeout=900)
    log=(folder/'compile.log').read_text()
    pair=re.search(r'has (\d+) equation\(s\) and (\d+) variable\(s\)',log)
    check(pair and pair[1]==pair[2] and (folder/'pulse').is_file(),'Review retained build')
    jacobians=sorted(p.name for p in folder.glob('pulse_Jac*.bin'))
    check('pulse_JacA.bin' in jacobians and 'pulse_JacLSJac3.bin' in jacobians,'Missing generated sparsity data')
    put(folder/'build.json',{name:sha(folder/name) for name in
           ('inputs.json','compile.log','pulse','pulse_init.xml',*jacobians)})
    pin=sha(folder/'build.json')
    print('Build',pin,flush=True)
    failures={}
    for label,value in job['arms'].items():
        path=folder/label
        path.mkdir()
        try:
            check(all(sha(folder/n)==v for n,v in json.loads((folder/'build.json').read_text()).items()),
                  'Native input changed')
            for item in jacobians:
                shutil.copyfile(folder/item,path/item)
                check(sha(path/item)==sha(folder/item),'Jacobians changed in transit')
            put(path/'plan.json',dict(arm=label,value=value,build=pin,protocol=PLAN))
            execute(['../pulse','-f=../pulse_init.xml','-s=dassl','-noEventEmit','-r=trace.csv',
                     '-maxStepSize=0.1',f'-override=arm={value}'],path,'simulation',timeout=1200)
            check((path/'trace.csv').exists() and 'simulation finished successfully' in
                  (path/'simulation.log').read_text().lower(),'Incomplete solver evidence')
            put(path/'receipt.json',{p.name:sha(p) for p in sorted(path.iterdir())})
            print(label,sha(path/'receipt.json'),flush=True)
        except Exception as error:
            failures[label]=repr(error)
            print(label,repr(error),flush=True)
    put(folder/'series.json',dict(build=pin,failures=failures,
        receipts={k:sha(folder/k/'receipt.json') for k in job['arms'] if k not in failures},
        production_admission=False,formal_rank=None))
    print('Series',sha(folder/'series.json'),flush=True)
    check(not failures,'Keep all failed attempts')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('name')
    ap.add_argument('--reuse-pulse01',action='store_true')
    a=ap.parse_args()
    check(re.fullmatch(r'pulse[0-9]{2}',a.name),'Fresh pulse directory required')
    acquire(BASE/a.name,a.reuse_pulse01)
