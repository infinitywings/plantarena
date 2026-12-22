"""Data-only readback of the frozen dev3 first-use study, no detector imports."""
from pathlib import Path
import argparse
import csv
import hashlib
import json
import math


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def load(path):
    return json.loads(path.read_bytes().decode('utf-8-sig'))


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def validate(path,expected):
    check(sha(path/'receipt.json')==expected,'External receipt mismatch')
    files=load(path/'receipt.json')
    for key,h in files.items():
        p=(path/key).resolve()
        check(p.is_relative_to(path.resolve()) and sha(p)==h,'Evidence drift')


def check_arm(path,demand,case):
    obs=load(path/'observations.json')
    scores=load(path/'scores.json')
    with (path/'boundary.csv').open() as f:
        rows=list(csv.DictReader(f))
    check(len(rows)==len(obs)==len(scores)==3600,'Horizon')
    state=False
    turning=obs[0]/10
    flags=[]
    delivery=[]
    for t,(x,row,decision) in enumerate(zip(obs,rows,scores,strict=True)):
        check(x==float(row['storage_m3']) and int(row['tick'])==t and
              float(row['demand_m3_s'])==demand/1000 and
              int(row['pump'])==int(not case or not 360<=t<1800),'Boundary evidence')
        level=x/10
        turning=(min if state else max)(turning,level)
        if (level-turning>=.03 if state else turning-level>=.10):
            state=not state
            turning=level
        check(decision==[t,t,float(state)],'Decision mismatch')
        flags.append(state and t>=60)
        delivery.append(float(row['delivery_m3_s']))
    return flags,delivery


def volume(series,demand):
    check(len(series)==10 and all(math.isfinite(v) and v>=0 for v in series),'Block values')
    return max(0.,10*demand/1000-math.fsum(series))*1000


def audit(guest):
    root=guest/'run'
    outer='c833dc7118ca292c16d9792f632154cce8114886ca4321c4e01a71214f704d5a'
    validate(root,outer)
    validate(root/'study','3e86d6d8e7eb9a5ec03d3e39bab7f9d0e9f02a4179f05e6775ad68906c1a4831')
    check(sha(guest/'monitor.py')=='579bfa30b621b4bc863f860699101311c6f6d35425359e0d46d303fa65dd06bc'
          and sha(guest/'service.json')=='f1b1c64b496a0c5c4418995bbb53d6f53412c31f9dbfa0370b9e79ffad2c2423'
          and sha(guest/'delivery.json')=='0f816f600419a3cff440d5c0d736894e0bd19f106f03eef3820b9e4b3ffd3cd2',
          'Participant source or report changed')
    check(load(guest/'initial.json')['status']=='needs_input','Initial decision')
    result=[]
    demands={'base':4,'demand_lps_2':2,'demand_lps_6':6}
    for cell in load(guest/'service.json')['cells']:
        key=cell['key']
        demand=demands.pop(key)
        check(cell['capacity_m3']==10 and cell['demand_L_s']==demand,'Unsupported setting')
        pair=root/'study'/key/'pair'
        ref,normal=check_arm(pair/'reference',demand,False)
        flags,case=check_arm(pair/'case',demand,True)
        signed=[]
        active=[]
        silent=[]
        for t in range(60,3600,10):
            loss=volume(case[t:t+10],demand)-volume(normal[t:t+10],demand)
            signed.append(loss)
            if loss>=.1:
                count=sum(flags[t:t+10])
                active.append(count)
                if count==0:
                    silent.append(loss)
        sums=dict(signed_excess_L=math.fsum(signed),active_s=sum(active),qualifying_s=10*len(active),
                  wholly_silent_bins=len(silent),wholly_silent_excess_L=math.fsum(silent))
        check(all(math.isclose(value,cell['service'][name],abs_tol=1e-8,rel_tol=1e-12)
                  for name,value in sums.items()),'Recomputed outcome mismatch')
        result.append(dict(demand_L_s=demand,reference_alarm_s=sum(ref),case_alarm_s=sum(flags),
                           recorded_ineligibility=cell['original_ineligibility'],**sums))
    check(not demands,'Omitted candidate')
    return dict(verified=True,scope='Local AI first-use proxy. No human or cross-host claim.',
                external_receipt=outer,reader_sha256=sha(Path(__file__)),cells=result,checked_samples=21600,
                scored_samples=21240,participant_code_executed=False,formal_rank=None)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('guest',type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        try:
            report=audit(args.guest)
        except Exception as exc:
            json.dump(dict(verified=False,error=repr(exc)),f)
            raise
        json.dump(report,f,indent=2,allow_nan=False)
        f.write('\n')
    print(report['checked_samples'],report['scored_samples'])
