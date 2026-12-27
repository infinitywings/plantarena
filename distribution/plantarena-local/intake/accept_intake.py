"""Check both isolated dev3 builds, inventory, logs and previous archive identities."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
V1='105d9837a76c31f9a58b727c36b90b14b438c69ffe77fdf3dd153d4490b40cb2'
V2='146d8612c3e33817e1fce2e9646fec428473741111d6e2d1248952bcf1b0c723'
COMMIT='5dca76457ec558b742d0e0c9e84d426a558424cd'
EXPECTED={
    2:'changed_reader coverage_bad_pin coverage_inside edited_plan missing_archive missing_detector missing_pin '
      'missing_reader no_node override tamper_receipt tamper_rehashed wrong_pair wrong_receipt wrong_review_pin wrong_workload',
    3:'ambiguous chlorine fractional_jobs precision range two_domains',
    4:'chlorine_as_delivery live_guard no_unsplit_coverage quality robot_guard_reviewed robot_no_coverage two_pumps'}


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def require(ok,why):
    if not ok:
        raise ValueError(why)


def inventory(folder):
    return {p.relative_to(folder).as_posix():sha(p) for p in sorted(folder.rglob('*')) if p.is_file()}


def compare_receipt(root):
    names={'intake.json','independent.json','execution.json','study/receipt.json'}
    require(read(root/'receipt.json')=={name:sha(root/name) for name in names},'Outer evidence changed')
    contents=inventory(root/'study')
    receipt=contents.pop('receipt.json')
    require(contents==read(root/'study/receipt.json'),'Inner evidence changed')
    original=read(root/'independent.json')
    require(original['study_receipt_sha256']==receipt and original['reader']=='plantarena.offline_fairness.v1' and
            original['status']=='verified' and original['formal_rank'] is None and not original['admitted'],'Dual readback')
    return original


def verify(root):
    outputs=root.parent
    dev1=outputs/'plantarena_install_20261221/build01'
    dev2=outputs/'plantarena_install_metrics_20261221/build01'
    old=outputs/'plantarena_diag_20261221/intake'
    require(sha(dev1/'plantarena-local-water.zip')==V1 and sha(dev2/'plantarena-local-water-metrics.zip')==V2,
            'Prior release changed')
    require(sha(old/'robot02/receipt.json')=='d2657fae0219b571d4e63cf474d7cec06da8d9fdcb20dfee4f070a38f992f5a1'
            and sha(old/'water02/receipt.json')=='66ebc920a4e4c6ff40e310a623614aad59c02d419a0c7c9696fdc51df155c2a2',
            'Frozen receipts changed')
    originals={name:compare_receipt(old/name) for name in ('water02','robot02')}
    prior=read(dev2/'release/sources.json')['sha256']
    pins=read(HERE/'inputs.json')['inputs']
    build=read(root/'build01/build.json')
    require(build['version']=='0.1.0.dev3' and build['source_commit']==COMMIT,'Wrong version')
    require(read(root/'clean A/evidence01/logs/quality.json')['exit']==3 and
            'FAILED (failures=1)' in (root/'clean A/test01.log').read_text(),'First test failure not retained')
    expected={name:k for k,names in EXPECTED.items() for name in names.split()}
    verify_reports={}
    archive=None
    runtime=None
    for slot,num,trial in [('clean A','01','02'),('clean B','02','01')]:
        installed=root/slot
        source=root/('build'+num)
        lab=installed/('evidence'+trial)
        receipts=lab/'logs'
        data=lab/'study files'
        require(build==read(source/'build.json') and sha(source/build['bundle'])==build['bundle_sha256']
                and sha(installed/'release'/build['wheel'])==build['wheel_sha256'],'Release identity changed')
        require(sha(source/'prerequisite/release'/read(dev2/'build.json')['wheel'])==build['previous_wheel']
                ==read(dev2/'build.json')['wheel_sha256'],'Wrong prerequisite')
        index=read(installed/'release/sources.json')
        require(sha(installed/'release/sources.json')==build['source_index'] and len(index['sha256'])==33,'Source index')
        with ZipFile(installed/'release'/build['wheel']) as wheel:
            for key,h in index['sha256'].items():
                content=wheel.read('plantarena_local/'+key)
                require(hashlib.sha256(content).hexdigest()==h,'Changed bundled source '+key)
                if key in pins:
                    require(h==pins[key],'Unexpected source '+key)
                if key in prior and key not in ('__main__.py','water_coverage.py'):
                    require(h==prior[key],'Dev2 input changed '+key)
                if key=='water_coverage.py':
                    require(hashlib.sha256(content.replace(b"PACKAGE_VERSION='0.1.0.dev3'",
                         b"PACKAGE_VERSION='0.1.0.dev2'")).hexdigest()==prior[key],'Coverage adapter drift')
        env=read(lab/'environment.json')
        require(env['isolated']==1 and env['packages']['plantarena-local']==build['version'],'Unexpected environment')
        locked={l for l in (installed/'release/requirements-win-py312.lock').read_text().splitlines() if '==' in l}
        installed_versions={l for l in (installed/'installed.txt').read_text().splitlines() if '==' in l}
        require(locked==installed_versions and len(locked)==24 and 'All installed packages are compatible' in
                (installed/'check.log').read_text(),'Dependency drift')
        doctor=read(installed/'doctor.json')
        require(doctor['distribution']==build['version'] and not doctor['live_robot'] and
                doctor['archived_robot'] and doctor['runtime']['epanet']=='2.2','Scope')
        if runtime is not None:
            require(runtime==doctor['runtime'],'Runtime mismatch')
        runtime=doctor['runtime']
        log=installed/f'test{trial}.log'
        require('Ran 7 tests' in log.read_text() and log.read_text().strip().endswith('OK'),'Test suite failed')
        commands={f.stem:read(f) for f in receipts.glob('*.json')}
        require({key:c['exit'] for key,c in commands.items() if c['exit']}==expected and
                all(c['exit']==c['expect'] for c in commands.values()),'Unexpected CLI outcome')
        results={n:compare_receipt(data/n) for n in ('reviewed','direct','control','archived handoff')}
        require(results['direct']['cells']==results['reviewed']['cells'][:1] and
                results['control']['cells'][0]['physical']['excess']==0 and
                not results['control']['cells'][0]['eligible'],'Water direct or control mismatch')
        require(results['reviewed']['cells']==originals['water02']['cells'] and
                results['archived handoff']['cells']==originals['robot02']['cells'] and
                results['archived handoff']['source']=='archived_isaac_ros2','Original records differ')
        require(read(data/'archived handoff/execution.json')['recorded_manifest_sha256']==
                '591cf457d29587ffcf01a6437a78dd542f58bde2d78b2a521a6bc2a15c6a12de','Wrong source recording')
        for key in ('verify_reviewed','robot_verified','robot_original','water_original'):
            parsed=json.loads(commands[key]['stdout'])
            require(parsed['dual_review'] and parsed['external_input_pin'] and
                    parsed['formal_rank'] is None and commands[key]['node_missing'],'Pinned review failed')
        output=read(data/'coverage.json')
        require(output['study_verified'] and output['version']=='plantarena.service_coverage.v1' and
                output['receipt_sha256']==results['reviewed']['study_receipt_sha256'] and
                output['source_sha256']==index['sha256'] and not output['participant_code_executed'],
                'Coverage scope')
        require([c['service']['recovery_state'] for c in output['cells']]==
                ['confirmed','no_incremental_shortage','right_censored'],'Censoring')
        before=outputs/'plantarena_install_metrics_20261221/clean A/archives01/participant_a_paired.json'
        require(sha(before)=='d7c829769cc4187877b367e6f987be2c5d0dcadd1b2ad3cc02492f4037db9c3d' and
                read(before)['cells']==read(data/'prior coverage.json')['cells'],'Earlier coverage differs')
        current={n:r['cells'] for n,r in results.items()}
        current['coverage']=output['cells']
        if archive is not None:
            require(current==archive,'Across-installation disagreement')
        archive=current
        verify_reports[slot]=dict(commands=len(commands),rejections=len(expected),tests=7,log_sha256=sha(log),
                                   logs=inventory(receipts),reviewed_receipt=sha(data/'reviewed/receipt.json'),
                                   direct_receipt=sha(data/'direct/receipt.json'),
                                   robot_receipt=sha(data/'archived handoff/receipt.json'),
                                   coverage=sha(data/'coverage.json'),
                                   water_decisions=sum(c['decisions'] for name in ('reviewed','direct','control')
                                                       for c in results[name]['cells']),
                                   archived_decisions=results['archived handoff']['cells'][0]['decisions'])
    return dict(accepted=True,admitted=False,formal_rank=None,build=build,previous_release_zips=[V1,V2],
                shared_runtime=runtime,initial_test_failure_retained=True,checks=verify_reports,
                identical_cell_results=True,original_receipts_preserved=True,coverage_verified=True,
                fresh_robot_runs=0,robot_replays_add_physical_pairs=0)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    receipt=verify(args.root.resolve())
    with args.output.open('x',encoding='utf8') as f:
        json.dump(receipt,f,indent=2,allow_nan=False)
    print('verified',sha(args.output))
