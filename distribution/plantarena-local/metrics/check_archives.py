"""Exercise the installed command against immutable dev1 studies and the original blind archive."""
from hashlib import sha256
from pathlib import Path
import argparse
import json
import os
import subprocess
import sys

FROZEN = {
    'coverage03.json': 'c03f645dedda8bded7ab4d57d8e56f8c4681abb85b7c8cd04a9d01b9bf716758',
    'intake.json': 'b4c42e9f7b3cf65b81c5e520ad25d4587d463b6dfbeae4fd67f190f1a110a45e',
    'dev1': '2b1c141a87eea31ca00e52c69b09f15571545bffce29a036a8e25f8bedd7f35e',
    'service': '910b6e064a56b4320b067377f68cb2514c1e08abb601263c6d6f65e760e16adc',
}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def run(study, expected, out):
    source_hash=sha(study/'study.json')
    require(sha(study/'receipt.json')==expected,'Original receipt changed')
    cp=subprocess.run([sys.executable,'-I','-B','-m','plantarena_local','coverage',str(study),
                       '--receipt-sha256',expected,'--output',str(out)],cwd=out.parent,
                      env={**os.environ,'PYTHONPATH':'','PLANTARENA_NODE':'absent-for-coverage'},
                      stdin=subprocess.DEVNULL,capture_output=True,timeout=300)
    out.with_suffix('.stdout').write_bytes(cp.stdout)
    out.with_suffix('.stderr').write_bytes(cp.stderr)
    require(cp.returncode==0,cp.stderr[-600:].decode(errors='replace'))
    direct=json.loads(cp.stdout)
    report=read(out)
    require(direct['sha256']==sha(out) and direct['status']=='verified','Summary mismatch')
    require(report['reader_sha256']==FROZEN['service'] and report['study_verified'] and
            report['receipt_sha256']==expected and report['external_receipt_checked'],'Unverified input or wrong source')
    require(sha(study/'study.json')==source_hash==report['original_study_sha256'] and
            sha(study/'receipt.json')==expected,'Changed archive')
    require(report['participant_code_executed'] is False and not report['admitted'] and
            report['formal_rank'] is None,'Scope drift')
    return report['cells']


def check(base,out):
    base=base.resolve()
    out=out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    original=base/'plantarena_install_20261221/clean A/evidence01/user files/separate study'
    first=run(original,FROZEN['dev1'],out/'dev1.json')
    require(len(first)==5,'Old wheel candidate count')
    require(next(c for c in first if c['key']=='demand_lps_2')['service']['recovery_state']=='no_incremental_shortage',
            'Expected zero-effect case')
    frozen=base/'plantarena_service_20261221'
    for file in ('intake.json','coverage03.json'):
        require(sha(frozen/file)==FROZEN[file],'Original study reference drift')
    archived=read(frozen/'coverage03.json')
    intake=read(frozen/'intake.json')
    require(archived['reader_sha256']==FROZEN['service'] and archived['pins_sha256']==FROZEN['intake.json'] and
            archived['all_reconciled'],'Incomplete reconciliation')
    require(archived['studies'].keys()==intake['studies'].keys(),'Inconsistent frozen study set')
    all_cells=[]
    reports={}
    for label,prior in archived['studies'].items():
        filename=out/(label.replace('/','_')+'.json')
        actual=run(base/'plantarena_blind_20261221'/label,intake['studies'][label]['receipt'],filename)
        require(actual==prior['cells'],'Frozen full coverage disagreement '+label)
        reports[label]=dict(cells=len(actual),sha256=sha(filename))
        all_cells.extend(actual)
        print(label,len(actual),flush=True)
    require(len(all_cells)==15 and len({c['pair_id'] for c in all_cells})==10,'Coverage denominator')
    censored=[c for c in all_cells if c['service']['recovery_state']=='right_censored']
    none=[c for c in all_cells if c['service']['recovery_state']=='no_incremental_shortage']
    require(censored and none and all(c['service']['post_recovery'] is None for c in censored+none),
            'Undefined recovery burden')
    a=read(out/'participant_a_paired.json')['cells'][0]
    b=read(out/'participant_b_matched.json')['cells'][0]
    require(a['pair_id']==b['pair_id'] and a['service']['post_recovery']['active_s']==810 and
            a['service']['alarm_right_censored'] and a['service']['warning']['classification']=='early' and
            b['service']['wholly_silent_bins']==98 and b['service']['partly_active_bins']==1 and
            abs(b['service']['wholly_silent_excess_L']-75.72804003)<1e-7,'Expected detector contrast')
    receipt=dict(passed=True,reader=FROZEN['service'],intake=FROZEN['intake.json'],prior=FROZEN['coverage03.json'],
                 blind_full_cells_equal=True,studies=reports,blind_cells=len(all_cells),distinct_physical_pairs=10,
                 original_wheel_cells=len(first),original_wheel_report_sha256=sha(out/'dev1.json'),
                 right_censored_cells=len(censored),no_shortage_cells=len(none),
                 early_warning_post_recovery_s=a['service']['post_recovery']['active_s'],
                 wholly_silent_excess_L=b['service']['wholly_silent_excess_L'],formal_rank=None,admitted=False)
    with (out/'reconciliation.json').open('x',encoding='utf8') as f:
        json.dump(receipt,f,indent=2)
    return receipt


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base',type=Path,help='Project outputs root')
    parser.add_argument('output',type=Path)
    a=parser.parse_args()
    print(json.dumps(check(a.base,a.output)))
