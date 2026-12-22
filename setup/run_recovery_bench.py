"""Build and acquire the isolated G1 recovery bench in a fresh local folder under WSL."""
from pathlib import Path
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'outputs/plantarena_recovery_20261222'
SPEC = ROOT / 'configs/design/recovery_gate_v1.json'
CONTROL = ROOT / 'configs/design/recovery_control_v2.json'
CONTROL_PIN = '559e5c3d746f366e12ac74a946959fd7bfda3f97f085253fe6dd453ebc264bc5'
FROZEN = '12f4540682dcd154d997172266e1eb830e9ccfbd09c716ba99f31520e94509ea'
MODELS = ['models/processnet/CPSProcess.mo', 'models/materialflow/CPSWetRecovery.mo',
          'models/materialflow/CPSWetRecoveryBench.mo']
MSL = Path('/opt/cps-modelica/libraries')
LIBS = [MSL/'Complex.mo', MSL/'ModelicaServices 4.1.0/package.mo', MSL/'Modelica 4.1.0/package.mo']


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def put(path, value):
    with path.open('x') as f:
        json.dump(value, f, indent=2, allow_nan=False)
        f.write('\n')


def execute(cmd, cwd, name, timeout=600):
    start = time.monotonic()
    env = os.environ.copy()
    env.update(OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
    with (cwd/(name+'.log')).open('xb') as f:
        try:
            status = subprocess.run(cmd, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, env=env, timeout=timeout)
        except subprocess.TimeoutExpired:
            put(cwd/(name+'-timeout.json'),dict(command=cmd,limit_s=timeout,elapsed_s=time.monotonic()-start))
            raise
    put(cwd/(name+'-exit.json'), dict(command=cmd, status=status.returncode, elapsed_s=time.monotonic()-start))
    check(status.returncode == 0, 'Inspect '+name+'.log')


def build(path):
    check(sha(SPEC) == FROZEN and sha(CONTROL)==CONTROL_PIN, 'Protocol changed')
    rev = subprocess.check_output(['omc','--version'], text=True).strip()
    check(rev == 'OpenModelica 1.27.1', 'Unexpected compiler')
    path.mkdir(parents=True, exist_ok=False)
    snapshots = [ROOT / name for name in MODELS] + [SPEC, CONTROL, Path(__file__).resolve()]
    for src in snapshots:
        shutil.copyfile(src, path/src.name)
    files = {p.name:sha(p) for p in snapshots + LIBS[:1]}
    lines = [f'setModelicaPath("{MSL}");', 'setCommandLineOptions("--numProcs=2");']
    lines += [f'loadFile("{p}");' for p in LIBS + [Path(p).name for p in MODELS]]
    fields = ('time|stock.*|draw.*|levelSignal|hOpening|hotKg|coldKg|hotE|coldE|sourceJ|ambientJ|'
              'utilityWork|mechanicalJ|hotSupply|coldSupply|hotMeter|coldMeter|bMeter|rec[.][^.]+')
    lines += ['getErrorString();','checkModel(CPSWetRecoveryBench.Bench);','getErrorString();',
              'buildModel(CPSWetRecoveryBench.Bench,stopTime=7200,numberOfIntervals=36000,'
              'tolerance=1e-9,outputFormat="csv",fileNamePrefix="recover",variableFilter="'+fields+'");',
              'getErrorString();']
    (path/'build.mos').write_text('\n'.join(lines)+'\n')
    put(path/'inputs.json',dict(spec=FROZEN,compiler=rev,sources=files,
        started=datetime.datetime.now(datetime.timezone.utc).isoformat(),script=sha(path/'build.mos')))
    execute(['omc','build.mos'],path,'compile')
    log = (path/'compile.log').read_text()
    match = re.search(r'has (\d+) equation\(s\) and (\d+) variable\(s\)',log)
    check(match and match[1]==match[2] and (path/'recover').exists(), 'Build incomplete. Keep compile.log')
    put(path/'build.json',dict(equations=int(match[1]),binary=sha(path/'recover'),init=sha(path/'recover_init.xml'),
                               jacobian=sha(path/'recover_JacA.bin'),
                               inputs=sha(path/'inputs.json'),compile_log=sha(path/'compile.log')))
    print(path.name,match[1],sha(path/'build.json'),flush=True)


def run(path, trial, pin):
    check(sha(path/'build.json')==pin and sha(SPEC)==FROZEN and sha(CONTROL)==CONTROL_PIN,'Pin mismatch')
    receipt=json.loads((path/'build.json').read_text())
    check(sha(path/'inputs.json')==receipt['inputs'] and sha(path/'recover')==receipt['binary']
          and sha(path/'recover_init.xml')==receipt['init'],'Changed binary, init or manifest')
    for name,h in json.loads((path/'inputs.json').read_text())['sources'].items():
        check(sha(MSL/name if name=='Complex.mo' else path/name)==h,'Changed snapshot '+name)
    check(sha(Path(__file__))==sha(path/Path(__file__).name),'Changed runner')
    job,=[r for r in json.loads(SPEC.read_text())['runs'] if r['name']==trial]
    dest=path/trial
    dest.mkdir(exist_ok=False)
    shutil.copyfile(path/'recover_JacA.bin',dest/'recover_JacA.bin')
    check(sha(dest/'recover_JacA.bin')==receipt['jacobian'],'Changed sparse Jacobian pattern')
    put(dest/'plan.json',dict(job, build=pin, control=CONTROL_PIN, admitted=False, formal_rank=None))
    cmd=['../recover','-f=../recover_init.xml','-s=dassl','-noEventEmit','-r=trace.csv',
         '-maxStepSize='+str(job['max_step_s'])]
    if job['overrides']:
        cmd.append('-override='+','.join(f'{k}={v}' for k,v in job['overrides'].items()))
    execute(cmd,dest,'simulation',timeout=7200)
    check((dest/'trace.csv').is_file() and 'simulation finished successfully' in
          (dest/'simulation.log').read_text().lower(),'Missing complete simulation')
    put(dest/'receipt.json',{p.name:sha(p) for p in sorted(dest.iterdir()) if p.is_file()})
    print(trial,sha(dest/'receipt.json'),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('name')
    parser.add_argument('--trial',choices=('normal','refined','full','unheated'))
    parser.add_argument('--build')
    args=parser.parse_args()
    check(re.fullmatch(r'bench[0-9]{2,3}',args.name),'Fresh numbered bench required')
    target=BASE/args.name
    if args.trial:
        run(target,args.trial,args.build)
    else:
        build(target)
