"""Recheck the two installed dev4 suites and the cross-installation copy offline."""
from pathlib import Path
import argparse
import hashlib
import json
import zipfile

from build_dev4 import DECIMAL, ROOT, VERSION, ZIP, PREVIOUS, HERE, check, module, BASE

DATA=ROOT/'outputs/plantarena_dev4_20261221'
DEV3=ROOT/'outputs/plantarena_intake_install_20261221/build01'
ORIGINAL=ROOT/'outputs/plantarena_diag_20261221'
DECIMAL_RECEIPT=ROOT/'docs/evidence/plantarena-controller-20261221/decimal/acceptance.json'
PIN='4407a18379f24bfbb8fbdf653df561e63c3ca23ddcbb6bcd71e70f13b18fe00c'
ROBOT='d2657fae0219b571d4e63cf474d7cec06da8d9fdcb20dfee4f070a38f992f5a1'
NATIVE='591cf457d29587ffcf01a6437a78dd542f58bde2d78b2a521a6bc2a15c6a12de'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def inventory(folder):
    return {p.relative_to(folder).as_posix():sha(p) for p in sorted(folder.rglob('*')) if p.is_file()}


def verify_build():
    check(sha(DEV3/'plantarena-local-intake.zip')==ZIP and sha(DEV3/'release/plantarena_local-0.1.0.dev3-py3-none-any.whl')==PREVIOUS,
          'Previous package changed')
    first=read(DATA/'build01/build.json')
    for build in ['build01','build02']:
        base=DATA/build
        release=base/'release'
        ref=read(base/'build.json')
        check(ref==first and ref['previous_wheel']==PREVIOUS and ref['previous_zip']==ZIP and
              ref['decimal_sources']==DECIMAL,'Nonreproducible build')
        for name,h in ref['build_inputs'].items():
            check(sha((BASE if name.endswith('.lock') else HERE)/name)==h,'Changed packaging inputs')
        check(sha(release/ref['wheel'])==ref['wheel_sha256'] and sha(base/ref['bundle'])==ref['bundle_sha256']
              and sha(release/'sources.json')==ref['source_index'],'Changed kit')
        index=read(release/'sources.json')
        assets=index['sha256']
        check(index['version']==ref['version']==VERSION and len(assets)==36 and
              all(assets[k]==sha(ROOT/k)==v for k,v in DECIMAL.items()),'Release identity')
        prev=read(DEV3/'release/sources.json')['sha256']
        check({k for k,v in prev.items() if assets[k]!=v}=={'intake_entry.py','__main__.py','water_coverage.py'},
              'Unexpected prior asset drift')
        module(BASE/'build.py').validate_archive(release/ref['wheel'],assets)
        with zipfile.ZipFile(base/ref['bundle']) as archive:
            check(sorted(archive.namelist())==sorted(inventory(release)),'Archive members')
            for name in archive.namelist():
                check(archive.read(name)==(release/name).read_bytes(),'Archive mismatch')
    return first


def verify_install(arm,build):
    base=DATA/('clean '+arm)
    env=base/'venv'
    app=env/'Lib/site-packages/plantarena_local'
    record=base/'evidence01'
    files=record/'work area'
    commands=[json.loads(row) for row in (base/'commands.jsonl').read_text().splitlines()]
    check([row['name'] for row in commands]==['create','install','check','freeze','doctor']
          and all(row['code']==0 for row in commands) and all('--offline' in row['args'] for row in commands[:4]),
          'Installation did not run offline')
    info=read(record/'environment.json')
    check(info['installed']==VERSION and info['isolated'] and not info['has_unrelated'] and
          Path(info['package'])==app and Path(info['prefix'])==env and ROOT not in map(Path,info['paths']),
          'Unisolated study')
    deps=set(x for x in (base/'package/requirements-win-py312.lock').read_text().splitlines() if '==' in x)
    found=(base/'freeze.stdout').read_text().splitlines()
    check(len(deps)==24 and set(found)>=deps and len(found)==25 and
          'All installed packages are compatible' in (base/'check.stderr').read_text(),'Dependency drift')
    check(inventory(base/'package')==inventory(DATA/'build01/release'),'Extracted files differ')
    check(sha(app/'sources.json')==build['source_index'] and
          all(sha(app/k)==h for k,h in read(app/'sources.json')['sha256'].items()),'Installed source drift')
    doctor=read(base/'doctor.stdout')
    check(doctor['distribution']==VERSION and doctor['assets']['files']==36 and
          doctor['archived_robot'] and not doctor['live_robot'],'Release scope')
    passed=(base/'test01.log').read_text()
    check('Ran 5 tests' in passed and passed.strip().endswith('OK') and 'skipped' not in passed,'Test log')
    logs={p.stem:read(p) for p in sorted((record/'logs').glob('*.json'))}
    statuses={k:v['exit'] for k,v in logs.items()}
    check(len(logs)==31 and sum(x!=0 for x in statuses.values())==17 and
          all(c['expected']==c['exit'] for c in logs.values()),'Incorrect conformance verdicts')
    answers={k:json.loads(v['stdout']) for k,v in logs.items() if v['exit']==0}
    check(answers['doctor']==doctor and all(logs[n]['no_node'] and answers[n]['external_input_pin']
          for n in ('offline','checkout','previous_verify','robot_verify','coverage')),'Offline verification scope')
    originals=read(DECIMAL_RECEIPT)['runs']
    trial=files/'trial'
    plan=read(trial/'intake.json')
    expected='litres' if arm=='A' else 'hourly'
    check(sha(files/'review.json')==sha(trial/'intake.json')==answers['plan']['file_sha256']
          and plan['brief']==answers['plan']['brief'] and plan['flow_mentions']==(
              ['3.97 l/s'] if arm=='A' else ['14.292 m3/h']),'Inconsistent user plan')
    check(('--plan' in logs['fresh']['command'])==(arm=='A') and
          ('--brief' in logs['fresh']['command'])==(arm=='B'),'Wrong execution route')
    tree=inventory(trial)
    receipt=tree.pop('receipt.json')
    result=read(trial/'independent.json')
    check(tree==read(trial/'receipt.json') and answers['fresh']['receipt_sha256']==receipt==
          answers['offline']['input_receipt_sha256'],'Decimal evidence changed')
    check(result['cells']==answers['fresh']['cells']==answers['checkout']['cells']==answers['offline']['cells']
          ==originals[expected]['cells'],'Fresh and checkout decimal results differ')
    for sub,command,prior in [('previous','legacy','previous_verify'),('reprojected','robot_reprojection','robot_verify')]:
        folder=files/sub
        study=inventory(folder/'study')
        study_pin=study.pop('receipt.json')
        answer=read(folder/'independent.json')
        check(sha(folder/'receipt.json')==answers[command]['receipt_sha256'] and
              read(folder/'receipt.json')=={k:sha(folder/k) for k in ['intake.json','execution.json','independent.json','study/receipt.json']}
              and read(folder/'study/receipt.json')==study and study_pin==answer['study_receipt_sha256'],'Historical study inventory')
        check(answer['cells']==answers[command]['cells']==answers[prior]['cells'] and
              not answer['admitted'] and answer['formal_rank'] is None,'Historical study outcome')
    coverage=read(files/'coverage.json')
    check(sha(files/'coverage.json')==answers['coverage']['sha256'] and coverage['verified_cells']==1
          and not coverage['participant_code_executed'],'Water coverage changed')
    robot=answers['robot_verify']
    check(robot['input_receipt_sha256']==ROBOT and robot['source']=='archived_isaac_ros2' and
          answers['robot_reprojection']['source']=='archived_isaac_ros2' and
          robot['cells'][0]['decisions']==618 and not robot['cells'][0]['eligible'],'Robot scope')
    return dict(arm=arm,test_groups=5,cli_calls=len(logs),deliberate_rejections=17,statuses=statuses,
                test_log_sha256=sha(base/'test01.log'),logs_sha256=inventory(record/'logs'),
                environment_sha256=sha(record/'environment.json'),runtime=doctor['runtime'],dependencies=len(deps),
                route='reviewed' if arm=='A' else 'direct',flow_mentions=plan['flow_mentions'],
                plan_sha256=sha(files/'review.json'),receipt_sha256=receipt,decimal=result['cells'][0],
                previous=answers['legacy']['cells'][0],coverage_sha256=sha(files/'coverage.json'),
                archive_reprojection=robot['cells'][0],new_robot_pairs=0)


def verify():
    check(sha(DECIMAL_RECEIPT)==PIN and sha(ORIGINAL/'robot01/base/pair/manifest.json')==NATIVE and
          sha(ORIGINAL/'intake/robot02/receipt.json')==ROBOT,'Original evidence drift')
    build=verify_build()
    a,b=[verify_install(k,build) for k in 'AB']
    for key in ('decimal','previous','runtime','archive_reprojection'):
        check(a[key]==b[key],'Cross-installation disagreement '+key)
    copied=DATA/'clean B/relocated'
    original=DATA/'clean A/evidence01/work area/trial'
    answer=read(DATA/'clean B/relocation.stdout')
    check(a['plan_sha256']!=b['plan_sha256'] and inventory(original)==inventory(copied)
          and answer['input_receipt_sha256']==a['receipt_sha256']==sha(copied/'receipt.json')
          and answer['cells']==[a['decimal']] and answer['external_input_pin'],'Relocated evidence')
    return dict(verified=True,reader_sha256=sha(Path(__file__)),suite_sha256=sha(ROOT/'tests/test_decimal_dev4.py'),
                build=build,installations=[a,b],hosts=1,new_decimal_runs=2,new_previous_water_runs=2,
                new_distinct_physical_pairs_beyond_previous_evidence=0,new_robot_pairs=0,
                moved_files=len(inventory(copied)),relocation_report_sha256=sha(DATA/'clean B/relocation.stdout'),
                earlier_decimal_receipt=PIN,archived_robot_receipt=ROBOT,robot_recording=NATIVE,
                acquisition_root=DATA.relative_to(ROOT).as_posix(),external_user=False,
                scope='Local Windows development kit. Trusted detector. Existing robot recording only.',
                formal_rank=None,admitted=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    result=verify()
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        json.dump(result,f,indent=2,allow_nan=False)
        f.write('\n')
    print(sha(args.output))
