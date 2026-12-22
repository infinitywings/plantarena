"""Acquisition host readback of the clean install and retained diagnostics."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

from build_dev5 import ROOT,HERE,ARCHIVE,WHEEL,VERSION,MODULE,SOURCE,check,digest

sys.path.insert(0,str(ROOT))
from sim.profile_demo import intake_dev5 as current, intake_precision as frozen

DATA=ROOT/'outputs/plantarena_dev5_20261221'
PREV=ROOT/'outputs/plantarena_dev4_20261221/build01'
PROMPT='I want to test an anomaly detector for water delivery. There is a pump and one storage tank, and customer demand is 14.292 m³/h. I have no tank size yet.'
EXPECTED='3f30c29614d507474c101ab156c182313423243f2502b02ceadc343e6961d207'


def read(path):
    return json.loads(path.read_bytes())


def files(folder):
    return {p.name:digest(p) for p in sorted(folder.iterdir()) if p.is_file()}


def build():
    check(digest(PREV/'PlantArena-Local-dev4.zip')==ARCHIVE and
          digest(PREV/'release/plantarena_local-0.1.0.dev4-py3-none-any.whl')==WHEEL,'Previous build changed')
    first=read(DATA/'build02/build.json')
    for key in ('build02','build03'):
        folder=DATA/key
        info=read(folder/'build.json')
        check(info==first and info['version']==VERSION and info['old_zip']==ARCHIVE and
              info['old_wheel']==WHEEL and info['new_sources']=={MODULE:SOURCE} and
              digest(ROOT/MODULE)==SOURCE,'Release identity')
        for name,h in info['build_inputs'].items():
            check(digest((HERE.parent if name.endswith('.lock') else HERE)/name)==h,'Changed build input')
        release=folder/'release'
        check(digest(folder/info['bundle'])==info['bundle_sha256'] and
              digest(release/info['wheel'])==info['wheel_sha256'] and
              digest(release/'sources.json')==info['source_index'],'Changed release output')
        with zipfile.ZipFile(folder/info['bundle']) as z:
            check(sorted(z.namelist())==sorted(files(release)),'Bundle membership')
            for name in z.namelist():
                check(z.read(name)==(release/name).read_bytes(),'Archive mismatch')
        pin=read(release/'sources.json')['sha256']
        previous=read(PREV/'release/sources.json')['sha256']
        check({k for k,h in previous.items() if pin[k]!=h}=={'intake_entry.py','water_coverage.py','decimal_entry.py'}
              and set(pin)-set(previous)=={MODULE},'Historical component changed')
    return first


def reproduce():
    repro=DATA/'repro'
    original=read(repro/'original.json')
    corrected=read(repro/'changed.json')
    opts=dict(layout='level-guard',alternatives=True)
    check(original['brief']==PROMPT and original==frozen.resolve(PROMPT,**opts) and
          original['status']=='unsupported' and read(repro/'as-written.json')['exit']==4,'Original exclusion')
    check(corrected==frozen.resolve(PROMPT.replace('I have no tank size yet.','Tank capacity is unspecified.'),**opts)
          and corrected['status']=='ready' and len(corrected['candidates'])==3 and
          read(repro/'rephrased.json')['exit']==0,'Reworded control changed')
    uv=read(repro/'uv-default.json')
    check(uv['exit']==2 and 'python3.12.exe' in uv['stderr'] and
          read(repro/'explicit.json')['exit']==0,'Interpreter discovery incident')
    error=DATA/'clean 01/install.stderr'
    check('File not found' in error.read_text() and 'clean'+chr(96) in error.read_text(),
          'First installation failure not retained')
    return dict(original_legacy_status=original['status'],original_exit=4,original_question=original['question'],
                reformulated_legacy_status=corrected['status'],reformulated_exit=0,
                ambiguous_python_exit=uv['exit'],explicit_interpreter_exit=0,
                evidence_sha256=files(repro),install01_failure_sha256=digest(error),
                withdrawn_install_zip=digest(DATA/'build01/PlantArena-Local-dev5.zip'))


def install(info,clean):
    package=clean/'package'
    installed=read(clean/'install.stdout')
    doctor=read(clean/'doctor.stdout')
    venv=package/'.venv'
    command=installed['commands']
    check(files(package)==files(DATA/'build02/release') and installed['installed']==VERSION and
          installed['python_bits']==64 and installed['wheel_sha256']==info['wheel_sha256'] and
          installed['python']==doctor['runtime']['python'] and installed['release_members']==6,'Install inputs')
    check(all('--offline' in row and '--no-config' in row for row in command) and
          Path(installed['selected_python']).is_absolute() and
          command[0][command[0].index('--python')+1]==installed['selected_python'] and
          all(Path(row[row.index('--python')+1])==venv/'Scripts/python.exe' for row in command[1:]),
          'Unbound interpreter')
    check('Choose a new environment directory' in (clean/'refusal.stderr').read_text() and
          'All installed packages are compatible' in (clean/'install.stderr').read_text(),'Installer error')
    pins=read(package/'sources.json')['sha256']
    app=venv/'Lib/site-packages/plantarena_local'
    check(all(digest(app/k)==h for k,h in pins.items()) and digest(app/'sources.json')==info['source_index'],
          'Installed source changed')
    lock={row for row in (package/'requirements-win-py312.lock').read_text().splitlines() if '==' in row}
    packages=set((clean/'freeze.stdout').read_text().splitlines())
    check(len(lock)==24 and len(packages)==25 and lock<packages,'Wrong dependencies')
    return dict(runtime=doctor['runtime'],base_interpreter_explicit=True,offline=True,
                dependency_count=len(lock),checked_existing_destination_refusal=True,
                install_receipt_sha256=digest(clean/'install.stdout'),freeze_sha256=digest(clean/'freeze.stdout'))


def verify():
    info=build()
    failures=reproduce()
    clean=DATA/'clean 02'
    setup=install(info,clean)
    for log,count in [(DATA/'source01.log',6),(clean/'test01.log',4)]:
        lines=log.read_text(encoding='utf8')
        check(f'Ran {count} tests' in lines and lines.strip().endswith('OK') and 'skipped' not in lines,'Tests failed')
    trial=clean/'trial01'
    logs={p.stem:read(p) for p in sorted((trial/'logs').glob('*.json'))}
    check(len(logs)==20 and all(i['exit']==i['expected'] for i in logs.values()) and
          sum(i['exit']!=0 for i in logs.values())==13,'Invocation matrix')
    success={k:json.loads(log['stdout']) for k,log in logs.items() if log['exit']==0}
    check(all(not logs[k]['node'] and success[k]['external_input_pin']
              for k in ('verify','verify_dev4','verify_robot')),'Missing external pin or offline verification')
    root=trial/'researcher files'
    plan=current.load_plan(root/'plan.json')
    folder=root/'run'
    check(plan==current.resolve(PROMPT,layout='level-guard',alternatives=True) and
          plan==read(folder/'intake.json') and success['plan']['file_sha256']==digest(root/'plan.json')==
          read(folder/'receipt.json')['intake.json'],'User plan changed')
    result=current.verify(folder,EXPECTED)
    check(result['brief_sha256']==hashlib.sha256(PROMPT.encode('utf8')).hexdigest() and
          result['explicit_unknowns']==plan['explicit_unknowns'] and
          result['cells']==success['verify']['cells']==success['evaluate']['cells'] and
          len(result['cells'])==3 and result['status']=='verified','Outcome mismatch')
    baseline=read(DATA/'repro/changed.json')
    for a,b in zip(plan['candidates'],baseline['candidates'],strict=True):
        check(a['profile']['objects']==b['profile']['objects'] and
              a['flow']=={'lps':'3.97','m3_s':'0.00397'},'Generated equipment, demand or controls changed')
        for path in ('profile.json','pair/approved-profile.json','pair/profile.json'):
            check(read(folder/a['key']/path)['brief']==PROMPT,'User text lost')
    return dict(verified=True,build=info,reader_sha256=digest(Path(__file__)),original_failures=failures,
                directory=DATA.relative_to(ROOT).as_posix(),hosts=1,new_installations=1,installation=setup,
                source_tests=6,installed_groups=4,cli_calls=len(logs),deliberate_refusals=13,
                test_scripts={p:digest(ROOT/'tests'/p) for p in ('test_intake_dev5.py','test_installed_dev5.py')},
                source_log=digest(DATA/'source01.log'),installed_log=digest(clean/'test01.log'),
                command_log_sha256=files(trial/'logs'),original_brief=PROMPT,plan_sha256=digest(root/'plan.json'),
                receipt_sha256=EXPECTED,physical_and_alarm_readback=result,decisions=sum(c['decisions'] for c in result['cells']),
                earlier_water_pin=success['verify_dev4']['input_receipt_sha256'],
                robot_recording_pin=success['verify_robot']['input_receipt_sha256'],
                external_blind_trial=False,formal_rank=None,admitted=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    report=verify()
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        json.dump(report,f,ensure_ascii=False,allow_nan=False,indent=2)
        f.write('\n')
    print(digest(args.output))
