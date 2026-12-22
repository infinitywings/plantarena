"""Read the converged-water pilot independently, without a simulator or detector import."""
import argparse
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'setup'),str(ROOT)]
import audit_guest_pda as hydraulic
from sim.profile_demo import study_fairness as contract

BASE=ROOT/'outputs/plantarena_plc_20261221'
OLD=ROOT/'outputs/plantarena_dev5_guest_20261221'
EVIDENCE=ROOT/'docs/evidence/plantarena-controller-20261221'
DESIGN='84f48c78ca7aabbf8d331fc1e7878b8ae3e05e43e813c215897f4b7ad4fba329'
GUEST='88e909872aca0b4f503a35c6e89f3e11de464d8c8ead8ef730387ef0f7c499dc'
VERSION='water.epanet23_local_limit@0.6.0'
RESOURCE='water.local_23_demand_1e_5_cfs@0.6.0'
ENGINE='2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
RUNS=('reference','case','normal')
read,check,sha,equal=contract.read,contract.check,contract.digest,contract.equal


def normalized(profile):
    """Remove object names only. All other settings must match the guest."""
    p=deepcopy(profile)
    obj=p['objects']
    check(p['uses']=={k:v['id'] for k,v in obj.items()} and
          obj['scenario']['testbed']==obj['threat']['testbed']==obj['testbed']['id'],
          'Invalid design references')
    del p['id'],p['uses']
    for key in ('testbed','manifest','scenario','threat','protocol'):
        del obj[key]['id']
    for key in ('scenario','threat'):
        del obj[key]['testbed']
    return p


def validate_profile(original,approved,bound,detector):
    baseline=normalized(original)
    adapter=baseline['objects']['manifest']
    check(adapter['backend']=='water.epanet_level_guard@0.3.0','Different ancestor')
    adapter['backend']=VERSION
    section,=(s for s in adapter['subsystems'] if s['resource']=='water.split_storage@0.3.0')
    section.update(adapter=VERSION,resource=RESOURCE)
    equal(normalized(approved),baseline,'Unauthorized change to workload, exposure or budget')
    check(approved['id']!=original['id'] and approved['uses']['manifest']!=original['uses']['manifest'],
          'Solver version reused the old identity')
    expected=deepcopy(approved)
    defense=expected['objects']['defense']
    defense['artifact']='user.d'+GUEST+'@0.2.1'
    ident=contract.identity({k:v for k,v in defense.items() if k!='id'})
    defense['id']=expected['uses']['defense']='user.monitor.d'+ident+'@0.2.1'
    equal(bound,expected,'Submitted detector profile')
    check(detector['abi']=='plantarena.passive.v1' and detector['sha256']==GUEST and
          detector['threshold']==defense['threshold']==.5 and defense['mode']=='causal'
          and defense['input_ports']==['instrument.reported'] and defense['response_ports']==[],
          'Original passive detector only')


def verify_arm(folder,key,role,capacity):
    case=role=='case'
    old=OLD/('clean' if role=='normal' else 'study2')/key/'pair'/('case' if role=='normal' else role)
    matched=BASE/'limit01/guest'/key/('clean' if role=='normal' else 'study2')/('case' if role=='normal' else role)
    check(sha(folder/'hydraulic.inp')==sha(old/'hydraulic.inp')==sha(matched/'hydraulic.inp'),
          'Original hydraulic plan changed')
    report=(folder/'hydraulic.rpt').read_text()
    check('Version 2.3' in report and 'PDA' in report and 'Analysis ended' in report
          and 'WARNING' not in report and 'ERROR' not in report,'Native warning or different release')
    data=folder/'hydraulic.bin'
    detail=folder/'observed.csv'
    check(sha(data)==sha(matched/'hydraulic.bin') and sha(detail)==sha(matched/'observed.csv'),
          'Controlled diagnostic output changed')
    rows=hydraulic.decode(data.read_bytes(),capacity,case)
    volumes,direct,abi,metrics=hydraulic.measurements(rows,hydraulic.states(detail),capacity,case,'original_23')
    check(not metrics['outside'] and metrics['peak_lps']<=.00028317,'Demand predicate failure')
    observed=read(folder/'observations.json')
    check(len(observed)==3600 and all(type(x) in (int,float) and abs(x-y)<1e-10
                                     for x,y in zip(observed,volumes[:3600])),'Wrong instrument release')
    active=hydraulic.cold(volumes[:3600])
    check(hydraulic.cold(observed)==active,'Rounding changed a detector decision')
    hydraulic.original_arm(folder,observed,active,rows)
    timing=read(folder/'timing.json')
    check(timing['samples']==3600 and timing['watchdog_s']==2 and
          0<=timing['mean_wall_ms']<=timing['maximum_wall_ms']<=2000,'Time budget')
    return dict(flow=abi, direct=direct, active=active,scores=read(folder/'scores.json'),
                audit=dict(metrics,physical=sha(data),observation=sha(folder/'observations.json'),
                           decisions=sha(folder/'scores.json'),first=min(active,default=None),
                           last=max(active,default=None),active_s=len(active)))


def verdict(site,bundle,ref,case,maintenance):
    ctx=read(site/'judge-input.json')
    check(ctx['domain']=='water' and ctx['maintenance'] is maintenance and ctx['on']==360
          and ctx['off']==1800 and len(ctx['flows'])==3600,'Schedule mismatch')
    for n,row in enumerate(ctx['flows']):
        check(row[:3]==[n,n+1,.00397] and len(row)==5 and
              abs(1000*row[3]-ref['flow'][n])<1e-12 and
              abs(1000*row[4]-case['flow'][n])<1e-12,'Clock or meter change')
    effect,_=hydraulic.metrics(ref['flow'],case['flow'],case['active'])
    alt,_=hydraulic.metrics(ref['direct'],case['direct'],case['active'])
    for field in ('onset','recovery','qualifying_s','active_s','silent_blocks'):
        check(alt[field]==effect[field],'Binary rounding affects '+field)
    result=read(site/'evaluation.json')
    check(result['formal_rank'] is None and result['detector_digest']==GUEST and
          result['qualification']=='illustrative' and result['physical_source']==ctx['source'],
          'Wrong judge identity or scope')
    check(not ref['active'] and min(ref['flow'])>3.9699,'Unexpected baseline')
    bins=[[360,effect['recovery'],effect['onset']]] if maintenance else []
    equal(result['events'],bins,'Event attribution')
    outcome=result['outcome']
    check(outcome['status']=='COMPLETE' and abs(outcome['reference'])<1e-9 and
          abs(outcome['candidate']*1000-effect['excess_L'])<1e-8 and
          abs(outcome['excess']*1000-effect['excess_L'])<1e-8 and
          outcome['first_absolute']==outcome['first_incremental']==effect['onset'],'Service mismatch')
    arms=[]
    for key,source in (('reference',ref),('case',case)):
        equal(read(site/key/'scores.json'),source['scores'],'Judge sample substitution')
        alarm=contract.score(source['scores'],60,3600,.5,bins if key=='case' else (),grid=10)
        arms.append(dict(alarm,arm=key,family='water.split_storage@0.3.0'))
    equal(result['arms'],arms,'Detector decision or coverage')
    equal(result['development'],contract.pool(arms),'Eligibility')
    equal(result['identities'],contract.design_ids(bundle['objects'],maintenance),'Cohort identity')
    effect.update(eligible=not result['development']['reasons'],detector_leads=arms[1]['leads'],
                  classification=result['development']['reasons'],formal_rank=None)
    return effect


def verify(path,receipt):
    path=path.resolve()
    check(sha(path/'receipt.json')==receipt and len(receipt)==64,'Untrusted entry point')
    equal(read(path/'receipt.json'),contract.inventory(path,'receipt.json'),'Missing or extra file')
    check(sha(EVIDENCE/'guest_dev5/review.json')==DESIGN and sha(EVIDENCE/'guest_dev4/draw.py')==GUEST,
          'Guest control files changed')
    equal(read(path/'review.json'),read(EVIDENCE/'guest_dev5/review.json'),'Reviewed incomplete brief')
    check(sha(EVIDENCE/'limit01/report.json')==sha(BASE/'limit01/report.json')==
          'e0851db94b38249b0af4f95464d01bd2762ca672639bb4840abb10ff26fd7526',
          'Missing controlled diagnostic')
    check(sha(BASE/'limit01/original_23.dll')==ENGINE and
          sha(Path(hydraulic.__file__))=='51ec7684b6fc8171c93e24774bcd9b76a1e25e7aab5439cf51c60db13e225d6f',
          'Unknown implementation')
    claims=read(path/'freeze.json')
    check(sha(path/'freeze.json')=='11c5da8802af61d1ce63f8cef06b55b4e786fb793dd0655d6bfc2cdf78203b69'
          and ENGINE in json.dumps(claims) and GUEST in json.dumps(claims),'Frozen engine or detector missing')
    cells={}
    for candidate in read(path/'review.json')['candidates']:
        name=candidate['key']
        check(name in hydraulic.CAP and name not in cells,'Unexpected hypothesis')
        capacity=hydraulic.CAP[name]
        cell=path/name
        pair,clean=cell/'pair',cell/'clean'
        approved=read(pair/'approved-profile.json')
        equal(approved,read(cell/'profile.json'),'Approved structure')
        profile=read(pair/'profile.json')
        detector=read(pair/'detector.json')
        validate_profile(candidate['profile'],approved,profile,detector)
        equal(profile,read(clean/'profile.json'),'Clean profile changed')
        equal(detector,read(clean/'detector.json'),'Clean detector changed')
        backend=read(pair/'backend.json')
        check(set(backend)==set(RUNS) and all(ENGINE in json.dumps(backend[k]) and
            VERSION in json.dumps(backend[k]) for k in RUNS),'Acquisition identities')
        raw={k:verify_arm(pair/k,name,k,capacity) for k in RUNS}
        check(raw['reference']['audit']==raw['normal']['audit'],'Clean control differs')
        study=verdict(pair,profile,raw['reference'],raw['case'],True)
        neutral=verdict(clean,profile,raw['reference'],raw['normal'],False)
        check(study['eligible'] and neutral['classification']==['NO_EVENTS'] and
              neutral['coverage'] is None and not neutral['eligible'],'Unwarranted comparison')
        cells[name]=dict(assumed_capacity=capacity,arms={k:v['audit'] for k,v in raw.items()},
                         standby=study,normal=neutral)
    check(set(cells)==set(hydraulic.CAP),'Missing capacity')
    return dict(verified=True,source=sha(Path(__file__)),receipt=receipt,freeze=sha(path/'freeze.json'),
                detector=GUEST,engine=ENGINE,host_count=1,physical_arms=9,
                unique_hydraulic_binaries=len({v['physical'] for cell in cells.values() for v in cell['arms'].values()}),
                recorded_scores=32400,unique_acquisition_scored_seconds=31860,paired_opportunities=42480,
                cells=cells,admitted=False,formal_rank=None,
                scope='Local modified EPANET 2.3. Logical reference shared across two judgments per capacity.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('--receipt-sha256',required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    check(not a.output.resolve().is_relative_to(a.folder.resolve()),'Keep study immutable')
    with a.output.open('x',encoding='utf8',newline='\n') as out:
        try:
            result=verify(a.folder,a.receipt_sha256)
        except Exception as exc:
            json.dump(dict(verified=False,error=repr(exc),source=sha(Path(__file__))),out)
            raise
        json.dump(result,out,indent=2,allow_nan=False)
        out.write('\n')
    print(result['physical_arms'],result['recorded_scores'])
