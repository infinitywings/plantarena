"""Audit the extracted source kit while retaining deployment-specific evidence outside Git."""
import argparse
import json
from pathlib import Path
import sys
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_source import HERE,ROOT,ENGINE,VERSION,collect,sha,check


POOL=ROOT/'outputs/plantarena_checked_20261222/kit'


def digest(file):
    return sha(file.read_bytes())


def read(file):
    return json.loads(file.read_bytes())


def directory(root):
    return {p.relative_to(root).as_posix():digest(p) for p in sorted(root.rglob('*')) if p.is_file()}


def builds():
    assets=collect()
    release=read(POOL/'build01/build.json')
    for name in ('build01','build02'):
        base=POOL/name
        check(read(base/'build.json')==release and release['version']==VERSION,'Build identity changed')
        archive=base/release['bundle']
        check(digest(archive)==release['bundle_sha256'] and digest(base/'sources.json')==release['sources_sha256']
              and release['members']==len(assets) and release['bytes']==archive.stat().st_size,'Wrong export')
        with zipfile.ZipFile(archive) as z:
            check(sorted(z.namelist())==sorted(assets) and all(z.read(k)==v for k,v in assets.items()),
                  'Export or current checkout changed')
    return release,{k:sha(v) for k,v in assets.items()}


def deployment(location,pins):
    app=location/'app'
    engine=location/'engine'
    venv=location/'v'
    check(not location.resolve().is_relative_to(ROOT) and directory(app)==pins,'Deployment tree drift')
    check(not (app/'outputs').exists() and not (app/'setup').exists(),'Unexpected local acquisitions')
    info=read(POOL/'install.stdout')
    check(info['status']=='installed' and info['offline'] and info['empty_cache'] and
          info['other_app_modules']==[] and len(info['installed'])==24 and
          'plantarena-local' not in info['installed'],'Expected exactly 24 external dependencies')
    check(not any(Path(v).resolve().is_relative_to(ROOT) for v in info['sys_path'])
          and Path(info['python']).resolve()==(venv/'Scripts/python.exe').resolve(),'Checkout import or interpreter drift')
    for cmd in info['commands']:
        check({'--no-config','--offline','--no-cache','--no-python-downloads'}<=set(cmd),'Online setup or cache')
    check({'--no-index','--no-deps','--require-hashes'}<=set(info['commands'][1]),'Unbound installation')
    check('Select a new target' in (POOL/'existing.stderr').read_text() and
          'Unexpected diagnostic binary' in (POOL/'wrong_engine.stderr').read_text() and
          not (location/'bad_engine').exists(),'Provisioning refusal lost')
    copy=read(POOL/'engine.stdout')
    dll=Path(copy['engine'])
    check(dll.parent==engine and digest(dll)==ENGINE==copy['sha256'] and not copy['loaded'],'Wrong engine')
    provenance=read(engine/'DIAGNOSTIC.json')
    check(provenance['sha256']==ENGINE and provenance['official_epanet_release'] is False and
          all(digest(engine/n)==pins['notices/EPANET-v2.3/'+n]==h for n,h in copy['notices'].items()),
          'Detached diagnostic notices or origin')
    return dict(outside_checkout=True,python=info['version'],dependencies=info['installed'],
                offline=True,empty_cache=True,other_app_modules=[],engine_separate=True,
                engine_provenance=provenance,dependency_selection_sha256=info['index_sha256'],
                dependency_lock_sha256=info['lock_sha256'],application_wheel=False,
                installation_record_sha256=digest(POOL/'install.stdout'),
                engine_copy_receipt_sha256=digest(POOL/'engine.stdout'))


def verify(root):
    release,pins=builds()
    environment=deployment(root,pins)
    run=root/'tests01'
    evidence=run/'data'
    logs={f.stem:read(f) for f in sorted((run/'logs').glob('*.json'))}
    good={k:json.loads(v['stdout']) for k,v in logs.items() if v['exit']==0}
    check(all(v['expected']==v['exit'] for v in logs.values()),'Unexpected CLI disposition')
    check(all(Path(v['command'][0])==root/'v/Scripts/python.exe' and
              v['command'][1:3]==['-I','-B'] for v in logs.values()),'Isolation mismatch')
    check(all(Path(logs[n]['command'][3])==root/'app/plantarena.py' for n in good),'Wrong application')
    check(all(not r['engine'] for name,r in logs.items() if name not in ('water_evaluate','doctor_selected')),
          'Unexpected engine capability')
    check(not logs['water_verify']['node'] and not logs['recording_verify']['node'],'Unexpected JS dependency')
    check(logs['robot_live_refused']['exit']==2 and logs['robot_switch_refused']['exit']==2 and
          logs['recording_wrong_pin']['exit']==2 and logs['water_missing_engine']['exit']==5,
          'Incomplete recording checks')
    suites={}
    for name,tag in [('water','water'),('robot','recording')]:
        path=evidence/name
        trial=good[tag+'_evaluate']
        verified=good[tag+'_verify']
        pin=digest(path/'receipt.json')
        check(pin in logs[tag+'_verify']['command'],'Study not externally pinned')
        check(trial==verified and trial['formal_rank'] is None and not trial['admitted'] and
              trial['version']=='plantarena.checked_study.v1' and trial['verified'] and
              trial['completed']==trial['scheduled']==1 and trial['receipt_sha256']==pin,'Unexpected disposition')
        tree=directory(path)
        tree.pop('receipt.json')
        check(tree==read(path/'receipt.json'),'Archived results changed')
        check({**read(path/'results.json'),'receipt_sha256':pin}==trial,'Unexpected evidence summary')
        execution=read(path/'execution.json')
        check(all(pins[k]==h for k,h in execution['sources'].items()),'Runtime source drift')
        row,=trial['cells']
        check(row['decisions']==(7080 if name=='water' else 618) and
              trial['source']==('fresh_checked_epanet23' if name=='water' else 'archived_isaac_ros2'),
              'Changed domain or evidence')
        suites[name]=dict(receipt_sha256=pin,files=len(tree),plan_id=trial['plan_id'],
                          outcome=row['physical'],decisions=row['decisions'],eligible=row['eligible'],
                          source=trial['source'],detector_sha256=trial['detector_sha256'],
                          evaluated=True,verified_offline=True)
    log=POOL/'tests01.log'
    check('Ran 6 tests' in log.read_text() and 'skipped' not in log.read_text() and
          log.read_text().strip().endswith('OK'),'Installed suite incomplete')
    return dict(verified=True,release=release,installation=environment,studies=suites,
                source_manifest_sha256=pins['sources.json'],source_members=len(pins)-1,
                script_sha256=digest(Path(__file__)),suite_sha256=digest(ROOT/'tests/test_checked_kit.py'),
                groups=6,invocations=len(logs),exits={k:v['exit'] for k,v in logs.items()},
                logs_sha256=directory(run/'logs'),test_receipt_sha256=digest(log),
                windows_hosts=1,operator='local developer',live_robot=False,external_trial=False,
                hardware_qualification=False,admitted=False,formal_rank=None)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('deployment',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    result=verify(args.deployment.resolve(strict=True))
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        json.dump(result,f,indent=2,allow_nan=False)
        f.write('\n')
    print(digest(args.output))
