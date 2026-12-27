"""Recheck the archived EPANET runs without launching detectors or native solvers.

python -B tests/test_intake_precision_evidence.py --output <unused local file>
"""
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
import argparse
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.profile_demo import intake, intake_precision as v2
from sim.profile_demo.study_fairness import check, digest, read

STORE=ROOT/'outputs/plantarena_decimal_20261221'
DATA=STORE/'suite02'
TRIAL=STORE/'suite01'
EQUIVALENT=('litres','cubic','hourly','option')


def grid():
    flows=set()
    rejected=0
    inverse=0
    for n in range(2000,6001):
        x=Fraction(n,1000)
        flow=v2.encode(x)
        lps=float(x)
        si=float(x/1000)
        rejected+=int(lps/1000*1000!=lps)
        inverse+=int(si*1000/1000!=si)
        check(Fraction(flow['lps'])==x and Fraction(flow['m3_s'])==x/1000,'Grid conversion')
        check(Decimal(str(si))==Decimal(flow['m3_s']) and
              Decimal(format(si*1000,'.11g'))==Decimal(flow['lps']),'Grid formatting')
        flows.add(flow['m3_s'])
    check(len(flows)==4001,'Grid collision')
    return dict(grid='2 to 6 L/s in 0.001 L/s steps, arithmetic only',values=len(flows),
                legacy_binary_roundtrip_rejections=rejected,naive_si_roundtrip_failures=inverse)


def inspect():
    manifest=read(DATA/'freeze.json')
    check(manifest['sources']==v2.sources(),'Source drift')
    records=read(DATA/'summary.json')
    attempts=manifest['cases']
    labels=[row[0] for row in attempts]
    check(labels==[*EQUIVALENT,'alternate','original','lower','upper','legacy','normal'] and
          list(records)==labels and manifest['control']=='normal','Study inventory changed')
    check(manifest['detector']=='sim/profile_demo/rolling_monitor.py','Wrong detector')
    sha=digest(ROOT/manifest['detector'])
    identities={}
    runs={}
    for key,brief,options in attempts:
        trial=DATA/key
        report=records[key]
        plan=v2.load_plan(trial/'plan.json')
        requested=plan['request']
        check(requested['brief']==brief and digest(trial/'plan.json')==report['plan_sha256'] and
              read(trial/'record.json')==report,'Plan or acquisition record changed')
        check(requested['layout']==options[options.index('--layout')+1] and
              requested.get('alternatives',False)==('--alternatives' in options) and
              requested.get('demand_lps')==(3.97 if key=='option' else None),'Different user options')
        folder=trial/'evaluation'
        check(v2.load_plan(folder/'intake.json')==plan and
              read(folder/'execution.json')['normal_control'] is (key=='normal'),'Unbound plan')
        verified=v2.verify(folder,report['receipt'])
        check(verified==report['result'] and verified['detector_sha256']==sha,'Readback disagreement')
        cells=verified['cells']
        designs=[read(folder/c['key']/'pair/evaluation.json')['identities'] for c in cells]
        check(designs==report['designs'],'Design disagreement')
        if key!='legacy':
            prior=read(TRIAL/key/'record.json')
            check(prior['result']['cells']==cells and prior['designs']==designs,'Earlier repeat differs')
        runs[key]=dict(receipt_sha256=report['receipt'],plan_sha256=report['plan_sha256'],
                       wall_s=report['wall_s'],cells=cells,physical_designs=[d['physical'] for d in designs])
        for c in cells:
            label=key+'/'+c['key']
            identities.setdefault(c['pair_id'],[]).append(label)
    for key in EQUIVALENT[1:]:
        check(records['litres']['designs']==records[key]['designs'] and
              runs[key]['cells']==runs['litres']['cells'],'Equivalent units disagree')
    check(len({runs[key]['plan_sha256'] for key in EQUIVALENT})==4,'Original briefs lost')
    check(len(identities)==9 and sorted(map(len,identities.values()))==[1]*8+[4],'Duplicate native evidence')
    frozen=read(DATA/'compatibility.json')
    old=intake.verify(DATA/'frozen_dev3',frozen['v1_receipt_sha256'])
    reference=records['legacy']['result']
    check(old==frozen['v1'] and old['summary']==reference['summary'] and old['cells']==[
          {k:x for k,x in row.items() if k!='flow'} for row in reference['cells']],'Legacy control changed')
    measurements=[c for run in runs.values() for c in run['cells']]
    tests={}
    for script in ['test_intake_precision.py','test_study_intake.py']:
        log=DATA/(script+'.log')
        content=log.read_text()
        check('Ran 11 tests' in content and content.strip().endswith('OK') and
              'skipped' not in content,'Failed or skipped test')
        tests[script]=dict(script_sha256=digest(ROOT/'tests'/script),passed=11,log_sha256=digest(log))
    failure=TRIAL/'source/initial-failures.log'
    check('FAILED (failures=1, errors=1)' in failure.read_text(),'Missing first failure')
    return dict(verified=True,version=v2.VERSION,authority='Trusted local hydraulic development study only',
                directory=DATA.relative_to(ROOT).as_posix(),reader_sha256=digest(Path(__file__)),
                frozen=manifest,freeze_sha256=digest(DATA/'freeze.json'),detector_sha256=sha,
                grid=grid(),runs=runs,tests=tests,plans=len(runs),executed_pairs=len(measurements),
                unique_pairs=len(identities),pair_groups=identities,
                decisions=sum(c['decisions'] for c in measurements),
                observed_wall_s=sum(r['wall_s'] for r in runs.values()),
                earlier=dict(exploratory_suite=TRIAL.relative_to(ROOT).as_posix(),
                   first_failures=failure.relative_to(ROOT).as_posix(),first_failure_sha256=digest(failure),
                   failure_scope=['explicit customer demand after pump with', 'sub-ULP JSON fixture crossed a float boundary'],
                   retained_sources_sha256={f.name:digest(f) for f in sorted((TRIAL/'source').glob('*.py'))},
                   note='Repeated study cell results match. The first suite and probe are excluded from coverage.'),
                frozen_4_lps_receipt_sha256=frozen['v1_receipt_sha256'],legacy_compatibility=True,
                formal_rank=None,admitted=False)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path)
    args=p.parse_args()
    result=inspect()
    if args.output:
        with args.output.open('x',encoding='utf8',newline='\n') as out:
            json.dump(result,out,ensure_ascii=False,indent=2,allow_nan=False)
            out.write('\n')
        print(digest(args.output))
    else:
        print(json.dumps(result,indent=2))
