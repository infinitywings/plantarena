"""Local service study entry for elevated water, split storage and UR10 handoff."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'setup'),str(ROOT)]
from sim.profile_demo import gravity_study as gravity
from sim.profile_demo.study_fairness import read, digest, check


def show(obj):
    print(json.dumps(obj,allow_nan=False),flush=True)


def mode(argv):
    if not argv or argv[0] in ('-h','--help','study'):
        return 'gravity'
    if argv[0]=='example':
        return 'guided'
    parser=argparse.ArgumentParser(add_help=False,allow_abbrev=False)
    for arg in ('plan','brief','layout','folder'):
        parser.add_argument('--'+arg)
    args,_=parser.parse_known_args(argv[1:])
    if args.folder or args.plan:
        path=Path(args.folder)/'plan.json' if args.folder else Path(args.plan)
        return 'gravity' if read(path)['version']==gravity.VERSION else 'guided'
    if args.layout:
        return 'gravity'
    if args.brief:
        from sim.profile_demo import gravity_profile
        from sim.profile_demo.pilot_profile import normalize
        if gravity_profile.ELEVATED.search(normalize(args.brief)) or re.search(
                r'\b(?:elevated|gravity|overhead|water tower)\b|水塔|高位|重力供水',args.brief,re.I):
            return 'gravity'
        return 'guided'
    return 'gravity'


def main():
    if mode(sys.argv[1:])=='guided':
        import plantarena
        return plantarena.main()
    parser=argparse.ArgumentParser(description=__doc__+' Use --layout to select elevated supply explicitly. '
        'Other supported briefs and archived guided plans use the original guided options.')
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('study',help='Registered 24 primary pairs and three repeats').add_argument(
                    '--output',type=Path,required=True)
    verify=sub.add_parser('verify')
    verify.add_argument('--folder',type=Path,required=True)
    verify.add_argument('--plan-sha256',required=True)
    verify.add_argument('--receipt-sha256',required=True)
    verify.add_argument('--rebuild-plan',action='store_true')
    for action in ('plan','run'):
        cmd=sub.add_parser(action,allow_abbrev=False)
        source=cmd.add_mutually_exclusive_group(required=True)
        source.add_argument('--brief')
        if action=='run':
            source.add_argument('--plan',type=Path)
            cmd.add_argument('--plan-sha256')
        cmd.add_argument('--layout',choices=('direct','trunk','both'))
        cmd.add_argument('--outlets',type=int,choices=(1,2))
        cmd.add_argument('--capacity-m3')
        cmd.add_argument('--demand-lps')
        cmd.add_argument('--alternatives',action='store_true')
        cmd.add_argument('--candidate',type=Path)
        cmd.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    if args.command=='verify':
        report=gravity.verify(args.folder,args.plan_sha256,args.receipt_sha256,args.rebuild_plan)
        show(report)
        return 0 if report['verified'] else 3
    if args.command=='study':
        plan=gravity.make(registered=True)
    else:
        from sim.profile_demo import gravity_profile as profile, fixed_study
        request={k:v for k,v in vars(args).items() if k in profile.FIELDS and v is not None and v is not False}
        if getattr(args,'plan',None):
            check(not request and not args.candidate,'A reviewed plan already fixes the request and detector')
            check(digest(args.plan)==args.plan_sha256,'Wrong reviewed plan digest')
            plan=gravity.approve(read(args.plan))
            check(digest(args.plan)==args.plan_sha256,'Reviewed plan changed')
        else:
            check(not getattr(args,'plan_sha256',None),'Use --plan-sha256 with --plan')
            candidate=fixed_study.value_or_error(args.candidate) if args.candidate else None
            plan=gravity.make(request,candidate)
        show(dict(backend='water.epanet23_gravity@0.1.0',assumptions=plan['panels'][0]['assumptions'],
                  primary=plan['primary'],detector_ids={n:gravity.identity(v) for n,v in plan['rules'].items()}))
        if args.command=='plan':
            gravity.check_plan(plan)
            gravity.put(args.output,plan)
            show(dict(plan_sha256=digest(args.output)))
            return 0
    target=args.output.resolve()
    check(not target.exists(),'Use a fresh result directory')
    target.parent.mkdir(exist_ok=True,parents=True)
    os.chdir(target.parent)
    pin,receipt=gravity.execute(target,plan,show)
    show(dict(receipt_sha256=receipt,plan_sha256=pin,report='report.html'))
    result=gravity.verify(target,pin,receipt)
    show(result)
    return 0 if result['verified'] else 3


if __name__=='__main__':
    try:
        sys.exit(main())
    except (ValueError,KeyError,TypeError,ArithmeticError,IndexError,ImportError,OSError,RuntimeError) as err:
        show(dict(error=str(err),verified=False,admitted=False,formal_rank=None))
        sys.exit(2)
