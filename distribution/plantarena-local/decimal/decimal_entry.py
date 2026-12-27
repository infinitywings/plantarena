"""Opt in to decimal water studies while preserving the installed dev3 commands."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import argparse
import json
from pathlib import Path
import sys

from . import entry, intake_entry as previous

VERSION='0.1.0.dev4'
SCOPE='reviewed-decimal-water-delivery'
require=previous.require
pin=previous.pin


def cli(argv):
    parser=argparse.ArgumentParser(prog='plantarena-local decimal',allow_abbrev=False,
        description='Exact customer water demand and independent review. Trusted detectors only.')
    commands=parser.add_subparsers(dest='command',required=True)
    for cmd in ('plan','evaluate'):
        p=commands.add_parser(cmd,allow_abbrev=False)
        source=p.add_mutually_exclusive_group(required=True)
        source.add_argument('--brief')
        source.add_argument('--brief-file',type=Path)
        if cmd=='evaluate':
            source.add_argument('--plan',type=Path)
            p.add_argument('--plan-sha256')
            p.add_argument('--detector',type=Path,required=True)
            p.add_argument('--detector-python',type=Path)
            p.add_argument('--normal-control',action='store_true')
            p.add_argument('--timeout',type=Decimal,default=2.)
        p.add_argument('--layout',choices=['original','level-guard'])
        p.add_argument('--service',choices=['delivery','quality','handoff'])
        p.add_argument('--alternatives',action='store_true',default=None)
        for k in ('capacity-m3','demand-lps','threshold'):
            p.add_argument('--'+k)
        p.add_argument('--output',type=Path,required=True)
    verify=commands.add_parser('verify',allow_abbrev=False)
    verify.add_argument('folder',type=Path)
    verify.add_argument('--receipt-sha256')
    return parser.parse_args(argv)


def dispatch(args):
    index,_=previous.release_info()
    from .sim.profile_demo import intake_precision as decimal, intake
    require(index['version']==VERSION and decimal.VERSION=='plantarena.intake.water.v2'
            and all(index['sha256'].get(k)==h for k,h in decimal.sources().items()),
            'Unexpected decimal input dependencies')
    if args.command=='verify':
        path=args.folder/'receipt.json'
        receipt=pin(path,args.receipt_sha256)
        result=decimal.verify(args.folder,receipt)
        require(pin(path,receipt)==receipt,'Changed evidence')
        return dict(result,input_receipt_sha256=receipt,external_input_pin=args.receipt_sha256 is not None,
                    dual_review=True)

    fields={k:getattr(args,k) for k in ('layout','service','alternatives','capacity_m3','demand_lps','threshold')
            if getattr(args,k) is not None}
    if getattr(args,'plan',None):
        require(not fields,'Create a new plan to change a reviewed setting.')
        plan_hash=pin(args.plan,args.plan_sha256)
        plan=decimal.load_plan(args.plan)
        require(pin(args.plan,plan_hash)==plan_hash,'Changed plan')
    else:
        require(not getattr(args,'plan_sha256',None),'--plan-sha256 requires --plan')
        text=args.brief if args.brief_file is None else args.brief_file.read_bytes().decode('utf-8-sig')
        for k in ('demand_lps','capacity_m3','threshold'):
            pattern=decimal.PLAIN if k=='demand_lps' else intake.NUMERIC
            if k in fields and pattern.fullmatch(fields[k]):
                fields[k]=Decimal(fields[k])
        plan=decimal.resolve(text,**fields)
    if args.command=='plan' or plan['status']!='ready':
        path=args.output
        if args.command=='evaluate':
            path.mkdir(parents=True,exist_ok=False)
            path=path/'intake.json'
        else:
            path.parent.mkdir(parents=True,exist_ok=True)
        decimal.pilot.put(path,plan)
        result=dict(plan,file=str(path),file_sha256=pin(path,None))
        if 'candidates' in result:
            result['candidates']=[{k:v for k,v in c.items() if k!='profile'} for c in plan['candidates']]
        return result

    require(args.detector.is_file() and args.detector.suffix=='.py','Expected a trusted Python detector.')
    require(args.detector_python is None or args.detector_python.is_file(),'Detector interpreter missing.')
    entry.check_node()
    result=decimal.evaluate(plan,args.detector,args.output,normal=args.normal_control,
                            timeout=args.timeout,python=args.detector_python)
    if result['status']=='verified':
        result=dict(result,receipt_sha256=pin(args.output/'receipt.json',None),
                    file=str(args.output/'independent.json'))
    return result


def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    if argv[:1]!=['decimal']:
        if argv in (['-h'],['--help']):
            print('For exact water demand, run plantarena-local decimal {plan,evaluate,verify} --help.\n')
        return previous.main(argv)
    args=cli(argv[1:])
    try:
        result=dispatch(args)
        entry.emit(result)
        return {'needs_input':3,'unsupported':4,'incomplete':5}.get(result['status'],0)
    except (OSError,ValueError,KeyError,TypeError,IndexError,OverflowError,InvalidOperation,
            RuntimeError,ImportError,AttributeError) as exc:
        print(json.dumps(dict(status='error',scope=SCOPE,error=str(exc),formal_rank=None)),file=sys.stderr)
        return 2
