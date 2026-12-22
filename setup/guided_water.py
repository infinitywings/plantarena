"""Resolve a small set of water-delivery phrases before entering the frozen planner.

Keep the exact user text and every substitution. No numerical quantity, known
connection or ambiguity between contradictory topologies may be erased.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sim.profile_demo import family_study as s

EQUAL=re.compile(r'\b(two|2) equally served (customers|outlets|consumers)\b',re.I)
UNKNOWN=re.compile(r'(?:^|(?<=[.!?]))\s*(?:(?:I|we) (?:do not|don’t|don\x27t) know where (?:the )?'
                   r'(?:backup|reserve) (?:line|supply|source) (?:joins|connects)|'
                   r'(?:the )?(?:backup|reserve) (?:connection|placement) is unknown)\s*(?:[.!?]|$)',re.I)
PLURAL=re.compile(r'(?:^|(?<=,)|(?<=;)|(?<=\band)|(?<=\bwith)|(?<=\bhas)|(?<=\bhave))'
                  r'(?P<pad>\s*)parallel filters(?=[.!?,;]|$)',re.I)
LIMITS=dict(admitted=False,formal_rank=None)


def interpret(request):
    text=request['brief']
    s.check(isinstance(text,str) and 0<len(text)<=4096,'Supply a brief of up to 4096 characters')
    opts=dict(request)
    edits=[]
    uncertainty=[]
    def change(pattern,field,render):
        matches=list(pattern.finditer(text))
        s.check(len(matches)<=1,'Conflicting or repeated '+field+' declaration')
        if not matches:
            return False
        m=matches[0]
        edits.append(dict(field=field,start=m.start(),end=m.end(),original=m[0],replacement=render(m)))
        return True
    change(EQUAL,'outlets',lambda m:m[1]+' '+m[2]+' sharing equally')
    if change(UNKNOWN,'reserve_join',lambda m:' '):
        s.check(not s.fp.bridge.TAG.search(re.sub(r'\bparallel\b','',UNKNOWN.sub('',text).casefold())),
                'The unknown reserve location conflicts with another connection description')
        s.check(opts.get('reserve_join','both')=='both','Unknown reserve location requires both settings')
        opts['reserve_join']='both'
        uncertainty.append('The reserve placement is unknown. Compare both joins and report them separately.')
    if change(PLURAL,'filters',lambda m:m['pad']+'two parallel filters'):
        s.check(opts.get('filters',2)==2,'Plural parallel filters require two filters within the supported family')
        if 'filters' not in opts:
            uncertainty.append('Parallel filters were stated without a count. Two identical paths are a modelling assumption.')
    converted=text
    for edit in sorted(edits,key=lambda v:v['start'],reverse=True):
        converted=converted[:edit['start']]+edit['replacement']+converted[edit['end']:]
    opts['brief']=converted.strip()
    result=s.fp.plan(opts)
    bindings=dict(version='plantarena.water.guide.v1',original=request,translated=opts,
                  edits=edits,uncertain=uncertainty,status=result['status'],
                  interpreter_sha256=hashlib.sha256(Path(__file__).read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
                  **LIMITS)
    return bindings,result


def create(request,detector,folder):
    mapping,panel=interpret(request)
    if panel['status']!='ready':
        raise ValueError(panel.get('question','Clarify the delivery requirement'))
    candidate=s.ev.fixed_study.value_or_error(detector) if detector else None
    plan=s.envelope([panel],candidate)
    mapping['plan_sha256']=hashlib.sha256(s.data(plan)).hexdigest()
    folder.mkdir(parents=True,exist_ok=False)
    s.put(folder/'plan.json',plan)
    s.put(folder/'interpretation.json',mapping)
    return mapping,s.digest(folder/'interpretation.json')


def check_mapping(folder,pin):
    path=folder/'interpretation.json'
    s.check(s.digest(path)==pin,'Interpretation digest mismatch')
    original=s.read(path)
    mapping,panel=interpret(original['original'])
    plan=s.approved(s.read(folder/'plan.json'))
    mapping['plan_sha256']=s.digest(folder/'plan.json')
    s.check(mapping==original and panel['status']=='ready' and not plan['registered'] and
            s.data(mapping)==path.read_bytes() and s.data(plan)==(folder/'plan.json').read_bytes()
            and s.identity(plan['panels'])==s.identity([panel]),'Interpretation or reviewed plan changed')
    return plan


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='mode',required=True)
    for mode in ('plan','run','verify'):
        cmd=sub.add_parser(mode)
        cmd.add_argument('--folder',type=Path,required=True)
        if mode=='verify':
            cmd.add_argument('--interpretation-sha256',required=True)
            cmd.add_argument('--receipt-sha256',required=True)
        else:
            cmd.add_argument('--brief',required=True)
            cmd.add_argument('--candidate',type=Path)
            cmd.add_argument('--filters',type=int,choices=(1,2))
            cmd.add_argument('--outlets',type=int,choices=(1,2))
            cmd.add_argument('--reserve-join',choices=('both','upstream','downstream'))
    args=parser.parse_args()
    folder=args.folder.resolve()
    def show(value):
        print(json.dumps(value,allow_nan=False),flush=True)
    if args.mode=='verify':
        plan=check_mapping(folder,args.interpretation_sha256)
        receipt=args.receipt_sha256
    else:
        request={k:v for k,v in vars(args).items() if k in s.fp.FIELDS and v is not None}
        mapping,pin=create(request,args.candidate,folder)
        plan=check_mapping(folder,pin)
        show(dict(interpretation_sha256=pin,plan_sha256=mapping['plan_sha256'],uncertainty=mapping['uncertain'],
                  defaults=[a for a in plan['panels'][0]['assumptions'] if a['uncertain']],
                  settings=[c['spec'] for c in plan['panels'][0]['cells']]))
        if args.mode=='plan':
            return 0
        # Restore the native solver's working directory to our new writable
        # workspace, even when the extracted source tree is read-only.
        os.chdir(folder)
        receipt=s.execute(folder/'study',plan,show)
        check_mapping(folder,pin)
    s.check((folder/'study/plan.json').read_bytes()==s.data(plan),'Run used a different interpretation')
    result=s.verify(folder/'study',receipt)
    show(result)
    return 0 if result['verified'] else 3


if __name__=='__main__':
    try:
        sys.exit(main())
    except (OSError,ValueError,KeyError,TypeError,IndexError) as exc:
        print(json.dumps(dict(error=str(exc),verified=False,**LIMITS)))
        sys.exit(2)
