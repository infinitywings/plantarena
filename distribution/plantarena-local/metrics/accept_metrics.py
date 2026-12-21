"""Check the dev2 physical evidence, inherited source identity and rejection tests."""
from hashlib import sha256
from pathlib import Path
import argparse
import json
import zipfile

from check_archives import FROZEN, require, sha, read

ORIGINAL='105d9837a76c31f9a58b727c36b90b14b438c69ffe77fdf3dd153d4490b40cb2'
NEGATIVE = {
    'metrics_bad_pin':2,'metrics_inside':2,'metrics_existing':2,'metrics_missing_asset':2,
    'metrics_old_study_version':4,'metrics_wrong_backend':4,'metrics_stale_receipt':2,
    'metrics_missing_pin':2,'metrics_rehashed_late_score':2,
    'missing_node':2,'missing_asset':2,'changed_asset':2,'altered':2,
    'quality':4,'robot':4,'unsupported':4,'ambiguous':3
}


def unchanged(path):
    evidence={f.relative_to(path).as_posix():sha(f) for f in path.rglob('*')
              if f.is_file() and f!=path/'receipt.json'}
    require(evidence==read(path/'receipt.json'),'changed study '+str(path))
    return evidence


def inspect(base):
    root=base/'plantarena_install_metrics_20261221'
    prev=base/'plantarena_install_20261221'
    original=read(prev/'build01/build.json')
    require(sha(prev/'build01/plantarena-local-water.zip')==original['bundle_sha256']==ORIGINAL,'dev1 changed')
    require(sha(prev/'build01/release'/original['wheel'])==original['wheel_sha256'],'dev1 wheel changed')
    sources=read(prev/'build01/release/sources.json')['sha256']
    info=read(root/'build01/build.json')
    require(info['version']=='0.1.0.dev2' and info['coverage_sha256']==FROZEN['service'],'Version mismatch')
    doctor=None
    replay=None
    recorded=None
    checks={}
    for name,slot in [('build01','clean A'),('build02','clean B')]:
        b=root/name
        e=root/slot
        lab=e/'evidence01'
        require(read(b/'build.json')==info and sha(b/info['bundle'])==info['bundle_sha256'],'Release mismatch')
        installed=e/'release'/info['wheel']
        require(sha(installed)==info['wheel_sha256'] and sha(e/'release/sources.json')==info['source_identity'],'Wheel drift')
        files=read(e/'release/sources.json')['sha256']
        require(all(files[k]==v for k,v in sources.items() if k!='__main__.py'),'Original runtime changed')
        require(set(files)-set(sources)=={'water_coverage.py','metrics_entry.py','sim/profile_demo/service_coverage.py'},
                'Unexpected additions')
        with zipfile.ZipFile(installed) as z:
            require(all(sha256(z.read('plantarena_local/'+k)).hexdigest()==h for k,h in files.items()),'Asset integrity')
        env=read(lab/'environment.json')
        require(env['isolated']==1 and env['installed']['plantarena-local']==info['version'],'Interpreter isolation')
        locked={l for l in (e/'release/requirements-win-py312.lock').read_text().splitlines() if '==' in l}
        installed={l for l in (e/'installed.txt').read_text().splitlines() if '==' in l}
        require(installed==locked and len(locked)==24,'Installed package mismatch')
        require('All installed packages are compatible' in (e/'check.log').read_text(),'pip check')
        current=read(e/'doctor.json')
        require(current['status']=='ready' and current['runtime']['epanet']=='2.2' and
                current['assets']['manifest_sha256']==info['source_identity'],'Doctor check')
        if doctor is not None:
            require(current==doctor,'Different runtime')
        doctor=current
        test=(e/'test01.log').read_text()
        require('Ran 8 tests' in test and test.strip().endswith('OK'),'Failed installed checks')
        statuses={}
        for path in sorted(lab.glob('*.json')):
            if path.name=='environment.json':
                continue
            step=read(path)
            require(step['exit']==step['expected'],'Unexpected CLI status '+path.name)
            statuses[path.stem]=step['exit']
        require(all(statuses.get(k)==code for k,code in NEGATIVE.items()),'Missing negative control')
        metrics=read(lab/'user files/coverage result.json')
        preserved=lab/'user files/metrics input'
        unchanged(preserved)
        require(metrics['receipt_sha256']==sha(preserved/'receipt.json') and metrics['external_receipt_checked']
                and not metrics['admitted'] and metrics['formal_rank'] is None and metrics['participant_code_executed'] is False,
                'Supplement scope changed')
        require(metrics['source_sha256']==files and metrics['reader_sha256']==FROZEN['service'],'Changed sources')
        require(metrics['original_study_sha256']==sha(preserved/'study.json') and
                read(preserved/'study.json')==json.loads(read(lab/'metrics_original_still_verifies.json')['stdout']),
                'Original verdict changed')
        require(not (lab/'user files/invalid coverage.json').exists(),'Unexpected failed output')
        if recorded is not None:
            require(metrics['cells']==recorded,'Different fresh coverage results')
        recorded=metrics['cells']
        for cell in recorded:
            require(cell['rules']['threshold']==.4 and cell['service']['alarm_right_censored'],'Threshold or censoring')
        case=read(e/'archives01/reconciliation.json')
        require(case['passed'] and case['blind_full_cells_equal'] and case['blind_cells']==15 and
                case['original_wheel_cells']==5 and case['right_censored_cells']==2 and case['no_shortage_cells']==8,
                'Archive coverage mismatch')
        if replay is not None:
            require(case==replay,'Different archived replay')
        replay=case
        for label,claim in replay['studies'].items():
            report=e/'archives01'/(label.replace('/','_')+'.json')
            require(sha(report)==claim['sha256'],'Archive receipt changed')
            study=base/'plantarena_blind_20261221'/label
            unchanged(study)
            require(sha(study/'receipt.json')==read(report)['receipt_sha256'],'Archive changed')
        checks[slot]=dict(installed_tests=8,observed_commands=len(statuses),rejections=NEGATIVE,
                          archived_sha256=sha(e/'archives01/reconciliation.json'),
                          fresh_coverage_sha256=sha(lab/'user files/coverage result.json'),
                          original_receipt=sha(preserved/'receipt.json'))
    return dict(passed=True,release=info,doctor=doctor,identical_builds=True,
                unchanged_original_runtime_files=len(sources)-1,original_release_sha256=ORIGINAL,
                checks=checks,identical_fresh_cell_contents=True,original_archive=replay,admitted=False,formal_rank=None)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('base',type=Path,help='Project outputs root')
    ap.add_argument('destination',type=Path)
    args=ap.parse_args()
    data=inspect(args.base)
    with args.destination.open('x',encoding='utf8') as out:
        json.dump(data,out,indent=2,allow_nan=False)
    print('accepted',sha(args.destination))
