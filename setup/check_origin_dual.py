"""Compile-time structural checks for the isolated H-fix origin model and recovery ports."""
import argparse
import json
from pathlib import Path
import re
from runpy import run_path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
tools = run_path(str(ROOT/'setup/run_recovery_bench.py'))
check, sha, put = (tools[k] for k in ('check','sha','put'))
LIBS, MSL, BASE = (tools[k] for k in ('LIBS','MSL','BASE'))
BUILDINGS = '/opt/cps-modelica/buildings-v14-pinned/Buildings 14.0.0/package.mo'
TOP = ['CPSOriginHFix.ClosedDual','CPSOriginHFix.OpenDual','CPSOriginHFix.RecoveryDual']


def structural(origin, pin, dest, integrated=None):
    manifest=origin/'origin_manifest.json'
    check(sha(manifest)==pin,'Mismatched input')
    m=json.loads(manifest.read_text())
    check(m['generator_sha256']==sha(ROOT/'setup/generate_origin_medium.py') and
          set(m['load_order'])==set(m['files']) and
          all(Path(k).name==k and sha(origin/k)==v for k,v in m['files'].items()),'Source set')
    check(dest.resolve().parent==BASE and origin.resolve().parent==BASE/'origin_preview','Study location')
    dest.mkdir(exist_ok=False)
    paths=[*LIBS,Path(BUILDINGS),*[origin/x for x in m['load_order']]]
    targets=list(TOP)
    if integrated:
        paths.extend([ROOT/'models/materialflow/CPSWetRecovery.mo',integrated])
        targets.append('CPSRecoveredPlant.Coupled')
    lines=[f'setModelicaPath("{MSL}");','setCommandLineOptions("--numProcs=2");']
    lines += [f'loadFile("{p}");' for p in paths]
    lines+=['getErrorString();']
    for model in targets:
        lines += [f'checkModel({model});','getErrorString();']
    (dest/'check.mos').write_text('\n'.join(lines)+'\n')
    put(dest/'inputs.json',dict(reader=sha(Path(__file__)),identity=pin,
        files={p.as_posix():sha(p) for p in paths},mos=sha(dest/'check.mos')))
    with (dest/'check.log').open('xb') as log:
        r=subprocess.run(['omc','check.mos'],cwd=dest,stderr=subprocess.STDOUT,stdout=log,timeout=320)
    text=(dest/'check.log').read_text()
    counts={key:[int(a),int(b)] for key,a,b in re.findall(
            r'Class ([\w.]+) has (\d+) equation\(s\) and (\d+) variable\(s\)',text)}
    passed=r.returncode==0 and 'Error:' not in text and set(counts)==set(targets) and all(a==b for a,b in counts.values())
    put(dest/'review.json',dict(counts=counts,structural_check=passed,inputs=sha(dest/'inputs.json'),
        log=sha(dest/'check.log'),warnings=text.count('Warning:'),whole_testbed_qualified=False))
    print(counts,passed)
    check(passed,'Inspect retained compiler log')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('origin',type=Path)
    parser.add_argument('digest')
    parser.add_argument('output',type=Path)
    parser.add_argument('--integrated',action='store_true')
    args=parser.parse_args()
    structural(args.origin.resolve(),args.digest,args.output.resolve(),
               ROOT/'models/materialflow/CPSRecoveredPlant.mo' if args.integrated else None)
