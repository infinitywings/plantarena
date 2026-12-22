"""Run a private, self-contained water exam on Windows x64, CPython 3.12 and uv."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


HOME=Path(__file__).resolve().parent
PINS={'fixed':'84fcd26030f7ea20fb3af88bf2bbc3026815860747dd54b84f077593bac1100f',
      'diagnostic':'f6451076afb2c8783cd1a3da08e20d1fc79dca310d21098cfca88863a1f4bf29'}
APP='1ba3f0a7ee971c99dacd13dd9a8324659481f645481abfa3be8e2b9cf101a334'


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def digest(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def read(file):
    return json.loads(file.read_bytes())


def check_inputs():
    manifest=read(HOME/'bundle.json')
    require(manifest['version']=='plantarena.offline.demo.v1' and manifest['sources']==PINS and
            manifest['app_sha256']==APP and digest(HOME/'app/sources.json')==APP,'Wrong demonstration bundle')
    for name,h in manifest['files'].items():
        path=HOME/name
        require(path.resolve().is_relative_to(HOME) and path.is_file() and not path.is_symlink()
                and digest(path)==h,'Changed bundle member '+name)
    for name,h in PINS.items():
        require(digest(HOME/'data'/name/'receipt.json')==h,'Study receipt mismatch')
    return manifest


def command(args,folder,label):
    start=time.monotonic()
    env={k:v for k,v in os.environ.items() if k.upper() not in ('PYTHONPATH','PYTHONHOME','VIRTUAL_ENV')}
    env.update(PLANTARENA_NODE=str(folder/'missing-node'),PLANTARENA_EPANET23_DLL=str(folder/'missing-engine.dll'),
               UV_OFFLINE='1',PIP_NO_INDEX='1',TEMP=str(folder/'scratch'),TMP=str(folder/'scratch'))
    print('Running',label,flush=True)
    out=folder/(label+'.json')
    with out.open('xb') as stdout,(folder/(label+'.log')).open('xb') as stderr:
        result=subprocess.run([str(a) for a in args],cwd=folder,env=env,stdout=stdout,stderr=stderr,timeout=360)
    record=dict(step=label,exit=result.returncode,elapsed_s=time.monotonic()-start,output_sha256=digest(out))
    with (folder/'steps.jsonl').open('a',encoding='utf8') as f:
        f.write(json.dumps(record,allow_nan=False)+'\n')
    require(result.returncode==0,'See '+str(out)+' and '+str(folder/(label+'.log')))
    return read(out)


def run(folder,selected):
    require(sys.flags.isolated and sys.dont_write_bytecode,'Use py -3.12 -I -B run_demo.py')
    require(sys.prefix==sys.base_prefix and sys.version_info[:2]==(3,12),'Use a base CPython 3.12 executable')
    manifest=check_inputs()
    require(not folder.is_relative_to(HOME),'Select a new results folder outside this distribution')
    folder.mkdir(parents=True,exist_ok=False)
    (folder/'scratch').mkdir()
    root=HOME/'app'
    interpreter=folder/'venv/Scripts/python.exe'
    installer=[sys.executable,'-I','-B',root/'install_dependencies.py','--wheels',HOME/'wheels','--venv',folder/'venv']
    setup=command(installer,folder,'install')
    require(setup['offline'] and setup['empty_cache'] and len(setup['installed'])==24,'Incomplete offline install')
    tool=[interpreter,'-I','-B',root/'plantarena.py','exam']
    source=[('--'+k,HOME/'data'/k,h) for k,h in PINS.items()]
    original=[x for parts in source for x in parts]
    dirs=[x for parts in source for x in parts[:2]]
    plan=folder/'plan.json'
    results=folder/'exam'
    rules=HOME/'examples'
    candidate=selected or rules/'inventory.json'
    require(candidate.is_file() and candidate.suffix.lower()=='.json','Supply only a bounded JSON monitor')
    frozen=command(tool+['freeze',*original,'--policy',rules/'coverage.json','--monitor','rolling',rules/'rolling.json',
                          '--monitor','candidate',candidate,'--output',plan],folder,'freeze')
    pin=frozen['plan_sha256']
    require(pin==digest(plan),'Frozen plan changed')
    acquired=command(tool+['run',*dirs,'--plan',plan,'--plan-sha256',pin,'--output',results],folder,'run')
    receipt=acquired['receipt_sha256']
    audited=command(tool+['verify',results,*dirs,'--plan-sha256',pin,'--receipt-sha256',receipt],folder,'verify')
    require(audited==acquired and audited['status']=='verified','Independent readback differs')
    require(digest(HOME/'demo_report.py')==manifest['files']['demo_report.py'],'Report code changed')
    html=folder/'report.html'
    subprocess.run([str(interpreter),'-I','-B',str(HOME/'demo_report.py'),str(results),'--receipt-sha256',receipt,
                    '--output',str(html)],check=True,cwd=folder,timeout=60)
    require(html.is_file() and digest(results/'receipt.json')==receipt,'Report or release pin changed')
    summary=dict(plan_sha256=pin,receipt_sha256=receipt,report_sha256=digest(html),
                 verified=True,new_physical_runs=0,detector_code_loaded=False,admitted=False,formal_rank=None)
    with (folder/'verified.json').open('x',encoding='utf8',newline='\n') as f:
        json.dump(summary,f,indent=2)
        f.write('\n')
    print('Verified',receipt)
    print('Open',html)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,help='Fresh directory outside the unpacked kit')
    parser.add_argument('--candidate',type=Path,help='Optional user JSON rule file')
    args=parser.parse_args()
    try:
        output=args.output.resolve() if args.output else HOME.parent/time.strftime('PlantArena-%Y%m%d-%H%M%S')
        run(output,args.candidate.resolve() if args.candidate else None)
    except Exception as error:
        print(str(error),file=sys.stderr)
        raise SystemExit(2)
