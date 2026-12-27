"""Run a water-delivery diagnostic. Results are local and carry no formal rank."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sim.profile_demo import family_study as study


def show(result):
    print(json.dumps(result,ensure_ascii=True,allow_nan=False),flush=True)


def cli():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest='command',required=True)
    for name in ('plan','run'):
        cmd=sub.add_parser(name)
        source=cmd.add_mutually_exclusive_group(required=True)
        source.add_argument('--brief',help='Short English or Chinese water delivery request')
        if name=='run':
            source.add_argument('--plan',type=Path,help='Reviewed body produced by plan')
            cmd.add_argument('--plan-sha256')
        for key in ('filters','outlets'):
            cmd.add_argument('--'+key,choices=('1','2','both'))
        cmd.add_argument('--reserve-join',choices=('downstream','upstream','both'))
        cmd.add_argument('--capacity-m3')
        cmd.add_argument('--demand-lps')
        cmd.add_argument('--alternatives',action='store_true')
        cmd.add_argument('--candidate',type=Path,help='Optional bounded JSON detector, never executable code')
        cmd.add_argument('--output',type=Path,required=True,help='New file for plan, new directory for run')
    example=sub.add_parser('example')
    example.add_argument('--output',type=Path,required=True)
    record=sub.add_parser('study',help='Predefined 32 matched settings plus 8 separate repetition controls')
    record.add_argument('--output',type=Path,required=True)
    check=sub.add_parser('verify')
    check.add_argument('folder',type=Path)
    check.add_argument('--receipt-sha256',required=True)
    args=ap.parse_args()
    if args.command=='example':
        study.put(args.output,study.rules.example('quiet'))
        show(dict(example=str(args.output),edit='Replace the stored_volume condition before submitting.'))
        return 0
    if args.command=='verify':
        result=study.verify(args.folder,args.receipt_sha256)
        show(result)
        return 0 if result['verified'] else 3
    if args.command=='study':
        plan=study.registered_plan()
    else:
        options={k:v for k,v in vars(args).items() if k in study.fp.FIELDS and v is not None and v is not False}
        for key in ('filters','outlets'):
            if options.get(key) in ('1','2'):
                options[key]=int(options[key])
        if getattr(args,'plan',None):
            study.check(not options and not args.candidate,'A reviewed plan already fixes every setting and rule')
            raw=args.plan.read_bytes()
            study.check(study.hashlib.sha256(raw).hexdigest()==args.plan_sha256,'Supply the original --plan-sha256')
            plan=json.loads(raw)
            study.check(study.data(plan)==raw,'Unexpected plan encoding')
        else:
            study.check(not getattr(args,'plan_sha256',None),'Use --plan-sha256 with --plan only')
            panel=study.fp.plan(options)
            if panel['status']!='ready':
                show(panel)
                return 2
            candidate=study.ev.fixed_study.value_or_error(args.candidate) if args.candidate else None
            plan=study.envelope([panel],candidate)
        if args.command=='plan':
            study.put(args.output,plan)
            show(dict(plan_sha256=study.digest(args.output),scheduled=panel['scheduled'],assumptions=panel['assumptions']))
            return 0
    pin=study.execute(args.output,plan,show)
    show(dict(receipt_sha256=pin,report=str(args.output/'report.html')))
    result=study.verify(args.output,pin)
    show(result)
    return 0 if result['verified'] else 3


if __name__=='__main__':
    try:
        sys.exit(cli())
    except (ValueError,TypeError,KeyError,IndexError,OSError,RuntimeError,OverflowError) as exc:
        show(dict(error=str(exc),admitted=False,formal_rank=None))
        sys.exit(2)
