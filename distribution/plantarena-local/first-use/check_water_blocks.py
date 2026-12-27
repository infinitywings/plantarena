"""Recompute guarded water block measures from an installed intake study. Standard library only."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path


def require(value,reason):
    if not value:
        raise ValueError(reason)


def sha(file):
    with file.open('rb') as src:
        return hashlib.file_digest(src,'sha256').hexdigest()


def pairs(values):
    obj=dict(values)
    require(len(obj)==len(values),'Duplicate JSON key')
    return obj


def read(file):
    return json.loads(file.read_bytes(),object_pairs_hook=pairs)


def verify_receipt(path,expected):
    receipt=path/'receipt.json'
    require(sha(receipt)==expected,'Receipt mismatch')
    data=read(receipt)
    for name,digest in data.items():
        p=path/name
        require(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(path.resolve())
                and sha(p)==digest,'Unexpected input '+name)
    return data


def volume(values,demand):
    """m3 per ten-second block. Each sample is m3/s held for one second."""
    require(len(values)==10 and all(math.isfinite(x) and x>=0 for x in values),'Incomplete or invalid block')
    return max(0.,10*demand-math.fsum(values))


def arm(path,demand,threshold):
    scores=read(path/'scores.json')
    obs=read(path/'observations.json')
    with (path/'boundary.csv').open(encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    require(len(scores)==len(obs)==len(rows)==3600,'Recording length')
    signals=[]
    alarms=[]
    for t,(r,x,score) in enumerate(zip(rows,obs,scores,strict=True)):
        require(type(score) is list and len(score)==3 and all(type(i) is int and i==t for i in score[:2])
                and type(score[2]) in (float,int) and math.isfinite(score[2]),'Missing or late decision')
        require(int(r['tick'])==t and float(r['storage_m3'])==x and
                math.isclose(float(r['demand_m3_s']),demand,abs_tol=1e-12,rel_tol=0),'Boundary or demand drift')
        signals.append(float(r['delivery_m3_s']))
        alarms.append(t>=60 and score[2]>threshold)
    return signals,alarms


def compute(path,cell):
    rules=cell['rules']
    require(set(rules)=={'start','end','grid','minimum','dwell','threshold'} and
            [rules[k] for k in ('start','end','grid','minimum','dwell')]==[60,3600,10,.0001,20],
            'This reader supports the 1 Hz guarded service protocol only')
    rate=cell['demand_L_s']/1000
    threshold=rules['threshold']
    profile=read(path/'approved-profile.json')['objects']
    require(profile['defense']['threshold']==threshold and profile['manifest']['backend']=='water.epanet_level_guard@0.3.0',
            'Changed participant threshold or plant')
    normal,_=arm(path/'reference',rate,threshold)
    case,alarms=arm(path/'case',rate,threshold)
    losses=[]
    active=[]
    silent=[]
    for t in range(60,3600,10):
        gap=volume(case[t:t+10],rate)-volume(normal[t:t+10],rate)
        losses.append(gap)
        if gap>=.0001:
            count=sum(alarms[t:t+10])
            active.append(count)
            if not count:
                silent.append(gap)
    result=dict(signed_excess_L=math.fsum(losses)*1000,active_s=sum(active),qualifying_s=10*len(active),
                wholly_silent_bins=len(silent),wholly_silent_excess_L=math.fsum(silent)*1000)
    for key,value in result.items():
        require(math.isclose(value,cell['service'][key],abs_tol=1e-7,rel_tol=1e-12),'Metric mismatch '+key)
    return dict(demand_L_s=cell['demand_L_s'],**result)


def verify(path,service,pin):
    path=path.resolve()
    require(len(pin)==64,'Supply the intake receipt SHA-256 from evaluate')
    receipt=verify_receipt(path,pin.lower())
    inner=path/'study'
    index=verify_receipt(inner,receipt['study/receipt.json'])
    require({f.relative_to(inner).as_posix() for f in inner.rglob('*') if f.is_file() and f!=inner/'receipt.json'}
            ==set(index),'Inner inventory changed')
    report=read(service)
    require(report['version']=='plantarena.service_coverage.v1' and report['study_verified'] is True and
            report['receipt_sha256']==receipt['study/receipt.json'] and report['formal_rank'] is None,
            'Coverage report does not match the reviewed study')
    prior=read(inner/'study.json')
    keys={r['key']:r['pair_id'] for r in prior['rows']}
    require(prior['status']=='verified' and not prior['failures'] and len(keys)==len(prior['rows'])>0,
            'Incomplete original study')
    result=[]
    for cell in report['cells']:
        key=cell['key']
        require(key in keys and keys.pop(key)==cell['pair_id'] and (inner/key).resolve().is_relative_to(inner),
                'Duplicate or unknown physical pair')
        result.append(compute(inner/key/'pair',cell))
    require(not keys,'Missing results')
    return dict(checked=True,scope='Block measures from saved boundaries and decisions',cells=result,
                full_hydraulic_verification=False,formal_rank=None)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path',type=Path)
    parser.add_argument('service',type=Path)
    parser.add_argument('--receipt-sha256',required=True)
    args=parser.parse_args()
    print(json.dumps(verify(args.path,args.service,args.receipt_sha256),allow_nan=False,indent=2))
