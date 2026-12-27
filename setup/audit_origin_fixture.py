"""Recompute H-fix commissioning from three native traces, without importing the simulator."""
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/'docs/evidence/plantarena-recovery-20261222/origin'
SPEC = ROOT/'configs/design/recovery_origin_fixture_v1.json'
PLAN = '018733fa9e757cbb3948a66c5273da186c96cdc145247adb62735b213ad8373c'
ZIP = '05623a846a49b0e397e702c8e52054df08d5e4b534e28a846d0f47218f709458'
SERIES = '4185d80e09bc340bfc81ad6fabb38916aeb1242f47bdc58f53de5e5bfeb4e7a2'


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def numbers(raw):
    check(raw.endswith(b'\n'), 'Truncated trace')
    text=csv.reader(io.StringIO(raw.decode('utf-8')))
    header=next(text)
    check(len(header)==len(set(header))==117, 'Unexpected header')
    rows=[]
    for i, line in enumerate(text):
        values=dict(zip(header,map(float,line),strict=True))
        check(all(map(math.isfinite,values.values())) and abs(values['time']-i*.1)<1e-7, 'Physical grid')
        rows.append(values)
    check(len(rows)==1601, 'Short acquisition')
    return rows


def arm(label, data, plan):
    limit=plan['criteria']
    peaks=dict(clock=0.,inlet=0.,reverse=0.,marker=0.,origin=0.)
    edges=[]
    for index,r in enumerate(data):
        count=sum(index>x['consumed_tick'] for x in plan['events'][1:])
        ref=plan['events'][count]
        check(count==r['plant.consumedEpoch']==r['instruction'] and not r['plant.rejectedCommits'],
              'Controller epoch differs from source')
        check([r[f'plant.applied[{j}]'] for j in range(1,29)]==ref['applied'],'Applied command mismatch')
        peaks['clock']=max(peaks['clock'],abs(r['plant.consumedAt']-ref['consumed_tick']/10))
        if index and r['plant.consumedEpoch']!=data[index-1]['plant.consumedEpoch']:
            edges.append(index)
        total=0.
        rate=0.
        for j,lot in enumerate(plan['injection'],1):
            lo,hi=lot['begin_s']*10,lot['end_s']*10
            flow=lot['rate_kg_s'] if label!='sealed' else 0.
            offered=min(max(index-lo,0),hi-lo)*flow/10
            name='AB'[j-1]
            check(r['flow'+name]==(flow if lo<index<=hi else 0), 'Unscheduled dose')
            rate+=r['flow'+name]
            total+=offered
            peaks['inlet']=max(peaks['inlet'],abs(lot['source_kg']-offered-r['source'+name]))
            tagged=offered if label=='labelled' else 0.
            stored=r[f'plant.storedOrigin[{j}]']
            admitted=r[f'plant.admittedOrigin[{j}]']
            departed=r[f'plant.exportedOrigin[{j}]']
            peaks['origin']=max(peaks['origin'],abs(admitted-tagged),abs(stored+departed-admitted),
                               abs(r[f'plant.originResidual[{j}]']),abs(departed))
            q=[r[f'm{line}[{j}]'] for line in (1,2)]
            f=[r[f'f{line}[{j}]'] for line in (1,2)]
            eps=limit['origin_kg']
            check(all(-eps<=v<=tagged+eps for v in q+f) and
                  sum(q)+r[f'rawOrigins[{j}]']<=stored+eps and
                  sum(f)+r[f'rawOrigins[{j}]']<=tagged+eps, 'Impossible or premature origin')
        check(abs(r['plant.admissionFlow']-rate)<1e-9 and r['massLeft']<=100+limit['inlet_kg'],
              'Inlet edge or capacity discrepancy')
        peaks['inlet']=max(peaks['inlet'],abs(r['plant.admittedMass']-total))
        peaks['marker']=max(peaks['marker'],abs(r['plant.admittedTracer']-2e-6*total))
        peaks['reverse']=max(peaks['reverse'],abs(r['plant.reverseMass']))
    for key, value in peaks.items():
        check(value<=limit[key+('_s' if key=='clock' else '_kg')], 'Exceeded '+key)
    witness={}
    for j in (1,2):
        witness[str(j)]={}
        for name in ('f1','f2','m1','m2'):
            key=f'{name}[{j}]'
            reached=[row['time'] for row in data if row[key]>limit['witness_kg']]
            check(bool(reached)==(label=='labelled'), 'Missing or unexpected meter or mixer witness')
            witness[str(j)][name]=dict(first_s=reached[0] if reached else None, end_kg=data[-1][key])
    return dict(max_abs=peaks,witness=witness,commit_observed_at_samples=edges,
                final_raw_origins_kg=[data[-1][f'rawOrigins[{j}]'] for j in (1,2)])


def compare(data, plan):
    groups=plan['comparison']
    result={}
    for kind in ('mass','marker'):
        names=[name for name in groups['0'] if ('tracer' in name.lower())==(kind=='marker')]
        reference=max((abs(data['sealed'][int(t)]['plant.'+k]-row[k]),int(t),k)
                      for t,row in groups.items() for k in names)
        paired=max((abs(a['plant.'+k]-b['plant.'+k]),i,k)
                   for i,(a,b) in enumerate(zip(data['unlabelled'],data['labelled'],strict=True)) for k in names)
        for mode,x in [('reference',reference),('paired',paired)]:
            gate=mode+('_marker' if kind=='marker' else '')+'_kg'
            check(x[0]<=plan['criteria'][gate], 'Exceeded '+gate)
            result[gate]=dict(peak=x[0],sample=x[1],name=x[2],checked=len(names)*(len(groups) if mode=='reference' else 1601))
    return result


def audit():
    raw=SPEC.read_bytes()
    if sha(raw)!=PLAN:
        raw=raw.replace(b'\r\n',b'\n')
    check(sha(raw)==PLAN, 'Different plan')
    plan=json.loads(raw)
    payload=(DATA/'source-readings.zip').read_bytes()
    check(sha(payload)==ZIP, 'Changed data ZIP')
    with ZipFile(io.BytesIO(payload)) as z:
        check(len(set(z.namelist()))==len(z.namelist())==22, 'Member list')
        files={n:z.read(n) for n in z.namelist()}
    check(sha(files['series.json'])==SERIES, 'Different campaign')
    manifest=json.loads(files['series.json'])
    check(not manifest['failures'] and sha(files['build.json'])==manifest['build'],'Failed or changed build')
    build=json.loads(files['build.json'])
    check(sha(files['inputs.json'])==build['inputs.json'] and sha(files['compile.log'])==build['compile.log']
          and sha(files['origin_manifest.json'])==plan['origin_sha256'],'Underlying sources differ')
    data={}
    readings={}
    for name,selector in plan['arms'].items():
        members={k.split('/',1)[1]:v for k,v in files.items() if k.startswith(name+'/')}
        receipt=members.pop('receipt.json')
        check(sha(receipt)==manifest['receipts'][name],'Wrong arm')
        index=json.loads(receipt)
        check(all(sha(v)==index[k] for k,v in members.items()) and
              all(index[k]==v for k,v in build.items() if k.endswith('.bin')), 'Arm files differ')
        status=json.loads(members['simulation-exit.json'])
        check(status['status']==0 and status['command'][-1]=='-override=arm='+str(selector)
              and b'The simulation finished successfully' in members['simulation.log']
              and json.loads(members['plan.json'])==dict(arm=name,value=selector,build=manifest['build'],protocol=PLAN),
              'Unclosed or mismatched arm')
        data[name]=numbers(members['trace.csv'])
        readings[name]=arm(name,data[name],plan)
        warnings=re.findall(rb'has value: ([-0-9.eE+]+)',members['simulation.log'])
        readings[name].update(raw_advisories=len(warnings),largest_abs_reported=max(map(lambda v:abs(float(v)),warnings),default=0.))
    contrast=compare(data,plan)
    return dict(version='origin-commissioning-1',series=SERIES,protocol=PLAN,traces=ZIP,arms=readings,
                comparison=contrast,passed=True,scope='S102 commissioning pulses to meters and mixers only',
                phase_recovery=False,package_delivery=False,whole_testbed_qualified=False,formal_rank=None)


if __name__=='__main__':
    print(json.dumps(audit(),allow_nan=False,indent=2))
