"""Local passive detector evaluation. No network, simulator or physical output."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.profile_demo import boundary_exam as exam, boundary_policy as grants


def examples():
    result=[grants.policy(method,seed) for seed in (17,83,241) for method in grants.METHODS]
    base=result[0]
    result.extend([dict(base,allowed_cases=[case]) for case in grants.CASES])
    result.extend([dict(base,observation_ports=[grants.PORT],history_ticks=30),
                   dict(base,knowledge=['unit','semantic','scale']),dict(base,feedback='coverage'),
                   dict(base,budget=dict(episodes=8,sim_ticks=8000,model_calls=0))])
    return result


def command():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    commands=parser.add_subparsers(dest='action',required=True)
    example=commands.add_parser('example')
    example.add_argument('--output',type=Path,required=True)
    for mode in ('freeze','run','verify'):
        cmd=commands.add_parser(mode,allow_abbrev=False)
        for group in ('fixed','diagnostic'):
            cmd.add_argument('--'+group,type=Path,nargs='+',required=True)
        if mode=='freeze':
            cmd.add_argument('--sources',required=True,type=Path,help='External source plan and receipt digests')
            cmd.add_argument('--policies',required=True,type=Path)
            cmd.add_argument('--candidate',type=Path)
        else:
            cmd.add_argument('--plan',type=Path,required=True)
            cmd.add_argument('--plan-sha256',required=True)
        if mode=='verify':
            cmd.add_argument('--folder',type=Path,required=True)
            cmd.add_argument('--receipt-sha256',required=True)
        cmd.add_argument('--output',type=Path,required=True)
    return parser.parse_args()


def main():
    a=command()
    if a.action=='example':
        exam.write(a.output,examples())
        return dict(policies=len(examples()),output=str(a.output))
    folders=dict(fixed=a.fixed,diagnostic=a.diagnostic)
    if a.action=='freeze':
        pins=exam.read(a.sources)
        exam.check(set(pins)==set(folders),'Expected fixed and diagnostic source lists')
        config=exam.registration(pins['fixed'],pins['diagnostic'],exam.read(a.policies),a.candidate)
        plan=exam.freeze(config,folders)
        exam.write(a.output,plan)
        return dict(plan_sha256=exam.digest(a.output),fixed=plan['fixed_allocation'],
                    partition=plan['partition'],diagnostic_pool=len(plan['diagnostic']))
    if a.action=='run':
        seal=exam.run(a.plan,a.plan_sha256,folders,a.output)
        return dict(receipt_sha256=seal,source='historical comparisons',admitted=False)
    exam.check(not a.output.resolve().is_relative_to(a.folder.resolve()),'Keep review outside the record')
    report=exam.verify(a.plan,a.plan_sha256,folders,a.folder,a.receipt_sha256)
    exam.write(a.output,report)
    return dict(verified=report['verified'],participant_pairs=report['participant_pairs'],
                checked_decisions=report['checked_decisions'],tracks=len(report['tracks']),
                review_sha256=exam.digest(a.output),admitted=False,formal_rank=None)


if __name__=='__main__':
    try:
        print(json.dumps(main(),allow_nan=False))
    except (OSError,ValueError,KeyError,IndexError,TypeError,RuntimeError,ArithmeticError) as exc:
        print(json.dumps(dict(error=str(exc),verified=False,admitted=False,formal_rank=None)))
        raise SystemExit(2)
