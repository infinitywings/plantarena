"""Freeze, then acquire a local offline sensitivity study. No service qualification."""
import argparse
from contextlib import chdir
import csv
from fractions import Fraction
import importlib.metadata
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from . import intake_dev5 as intake, intake_precision_review as exact, detector_gateway
from . import water_structure as compiler
from .study_fairness import check, digest, identity, inventory, read
from .pilot_profile import put

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
POOL=ROOT/'outputs/plantarena_structure_20261221'
OLD=ROOT/'outputs/plantarena_decimal_20261221/suite02'
BASELINE=ROOT/'docs/evidence/plantarena-controller-20261221/decimal/acceptance.json'
BIND='4407a18379f24bfbb8fbdf653df561e63c3ca23ddcbb6bcd71e70f13b18fe00c'
DETECTOR=HERE/'rolling_monitor.py'
RATES={'lower':'2.0000000001','litres':'3.97','upper':'5.9999999999'}
ARMS=('reference','case')
RAW=('hydraulic.inp','hydraulic.bin','boundary.csv','observations.json','scores.json')
VERSION='plantarena.structure.pilot.v1'


def node():
    executable=shutil.which(os.environ.get('PLANTARENA_NODE','node'))
    check(executable,'Select a Node 22+ executable')
    return Path(executable).resolve()


def sources():
    paths=[Path(compiler.__file__),Path(__file__)]
    return {**intake.sources(),**{p.relative_to(ROOT).as_posix():digest(p) for p in paths}}


def artifacts(key,join):
    source=OLD/key
    record=intake.plan(read(source/'plan.json')['request'])
    check(record['status']=='ready' and record['candidates'][0]['flow']['lps']==RATES[key],
          'Reviewed service settings changed')
    graph=compiler.describe(record,join)
    profile=compiler.project(record,graph)
    return {'input.json':record,'graph.json':graph,'profile.json':profile}


def contract():
    import wntr
    from wntr.epanet.toolkit import ENepanet
    engine=Path(ENepanet(version=2.2).ENlib._name)
    version=subprocess.check_output([str(node()),'--version'],text=True,timeout=15).strip()
    check(int(version.removeprefix('v').split('.')[0])>=22 and wntr.__version__=='1.3.2','Pilot runtime changed')
    check(digest(BASELINE)==BIND,'Missing prior acceptance')
    pins=read(BASELINE)
    check(sources().items()>=pins['frozen']['sources'].items() and
          digest(DETECTOR)==pins['detector_sha256'],'Source or detector drift')
    runtime=dict(python=sys.version.split()[0],node=version,node_sha256=digest(node()),wntr=wntr.__version__,
                 engine='EPANET 2.2',engine_sha256=digest(engine),
                 numpy=importlib.metadata.version('numpy'),pandas=importlib.metadata.version('pandas'))
    cells={}
    for key,rate in RATES.items():
        base=OLD/key/'evaluation'
        trusted=pins['runs'][key]
        check(digest(base/'receipt.json')==trusted['receipt_sha256'] and
              digest(OLD/key/'plan.json')==trusted['plan_sha256'] and
              inventory(base,'receipt.json')==read(base/'receipt.json'),'Archived control changed')
        meta=read(base/'base/pair/backend.json')
        check(all(meta[a]['engine_sha256']==runtime['engine_sha256'] for a in ARMS),'Different native engine')
        comparison={arm:{f:digest(base/'base/pair'/arm/f) for f in RAW} for arm in ARMS}
        for join in compiler.JOINS:
            descriptors=artifacts(key,join)
            tag=key+'_'+join
            cells[tag]=dict(case=key,reserve_join=join,demand_lps=rate,capacity_m3=10,
                            parent_receipt_sha256=trusted['receipt_sha256'],
                            descriptors={k:identity(v) for k,v in descriptors.items()},
                            baseline= comparison,zero_reserve_expected=['reference','case'] if key=='lower' else ['reference'])
    return dict(version=VERSION,scope='Development descendants of one split-storage lineage. No ranking, holdout, or operating claim.',
                source_pins=sources(),prior_decimal_acceptance_sha256=BIND,runtime=runtime,
                detector_sha256=digest(DETECTOR),detector_abi=detector_gateway.ABI,threshold=.5,watchdog_s=2.,
                controls=dict(reference='always enabled',case_off_half_open_s=[360,1800],warmup_s=60,
                              episodes_per_cell=2,ticks_per_arm=3600,opportunities_per_arm=3540,
                              sample_s=1,accounting_s=10,deadline_ticks=0,wall_limit_s=21600,model_calls=0),
                criteria=dict(tank_step_m3=1e-5,global_balance_m3=1e-4,junction_m3_s=1e-6,
                              reverse_tolerance_m3_s=1e-8,null_stock_m3=2e-5,null_delivery_m3_s=1e-6,
                              exposure_above_m3_s=1e-6,baseline_exact=list(RAW),
                              pda_review_m3_s=1e-6,
                              pressure_guard='Report pressure law disagreement separately. Do not infer physical service validity or alter native deliveries.',
                              effect='No target magnitude or direction. Keep null, failed, unresolved and opposing outcomes.'),
                arms=list(ARMS),order=list(cells),cells=cells,planned_cells=6,planned_opportunities=42480,
                qualification='requires independent native review',admitted=False,formal_rank=None)


def freeze(path):
    path=path.resolve()
    check(path.parent==POOL.resolve() and path.name.isidentifier(),'Use a new pilot folder')
    path.mkdir(parents=True,exist_ok=False)
    spec=contract()
    for tag,c in spec['cells'].items():
        folder=path/tag
        folder.mkdir()
        for name,body in artifacts(c['case'],c['reserve_join']).items():
            check(identity(body)==c['descriptors'][name],'Descriptor drift at preparation')
            put(folder/name,body)
    put(path/'freeze.json',spec)
    return digest(path/'freeze.json')


def arm(path,record,graph,enabled):
    import wntr
    from wntr.epanet.toolkit import ENepanet
    path.mkdir()
    wn=compiler.network(record,graph,enabled)
    end=graph['solver']['duration_s']
    area=math.pi*wn.get_node('BUFFER').diameter**2/4
    requested=wn.get_node('CUSTOMER').base_demand
    with chdir(path):
        result=wntr.sim.EpanetSimulator(wn).run_sim(file_prefix='hydraulic',version=2.2,convergence_error=True)
    check(result.error_code is None and list(result.node['pressure'].index)==list(range(end+1)),'Incomplete solve')
    volume=result.node['pressure']['BUFFER'].to_numpy(dtype=float)*area
    flow=result.link['flowrate']
    out=result.node['demand']['CUSTOMER']
    status=result.link['status']
    rows=[]
    with (path/'boundary.csv').open('x',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['tick','storage_m3','demand_m3_s','delivery_m3_s','fill_m3_s','return_m3_s','pump','fill_open'])
        for t in range(end):
            on=bool(status['PUMP'].iat[t])
            check(on==(not enabled or not 360<=t<1800),'Wrong pump state')
            row=[t,float(volume[t]),requested,float(out.iat[t]),float(flow['CV_IN'].iat[t]),
                 float(flow['RETURN'].iat[t]),int(on),int(bool(status['BUFFER_PIPE'].iat[t]))]
            check(all(map(math.isfinite,row)),'Nonfinite hydraulic record')
            rows.append(row)
            writer.writerow(row)
    return rows,dict(backend=compiler.BACKEND,engine_sha256=digest(Path(ENepanet(version=2.2).ENlib._name)),
                     wntr_version=wntr.__version__,fresh_this_invocation=True)


def acquire(folder,spec,cell):
    start=time.monotonic()
    data={name:read(folder/name) for name in cell['descriptors']}
    check({k:identity(v) for k,v in data.items()}==cell['descriptors'],'Changed study input')
    record,graph,profile=(data[name] for name in ('input.json','graph.json','profile.json'))
    check(identity(compiler.project(record,graph))==identity(profile),'Graph/profile mismatch')
    exact.plan_demands(folder/'input.json',record)
    pair=folder/'pair'
    pair.mkdir()
    put(pair/'approved-profile.json',profile)
    defense=profile['objects']['defense']
    sha=spec['detector_sha256']
    check(defense['threshold']==spec['threshold'],'Threshold mismatch')
    defense['artifact']='user.d'+sha+'@0.2.1'
    key=identity({k:v for k,v in defense.items() if k!='id'})
    profile['uses']['defense']=defense['id']='user.monitor.d'+key+'@0.2.1'
    put(pair/'profile.json',profile)
    put(pair/'detector.json',dict(abi=detector_gateway.ABI,sha256=sha,module_name=DETECTOR.name,
              threshold=spec['threshold'],mode='trusted local module'))
    header=dict(semantic='stored_volume',unit='m3',scale=record['candidates'][0]['assumptions']['capacity_m3'][0])
    meta={}
    ledgers={}
    for label in ARMS:
        dst=pair/label
        rows,info=arm(dst,record,graph,label=='case')
        check(info['engine_sha256']==spec['runtime']['engine_sha256'],'Solver changed')
        meta[label]=info
        exact.native_demand(dst/'hydraulic.inp',Fraction(cell['demand_lps']))
        exact.boundary(dst/'boundary.csv',Fraction(cell['demand_lps'])/1000)
        ledgers[label]=rows
        frames=[r[1] for r in rows]
        put(dst/'observations.json',frames)
        check(digest(DETECTOR)==sha,'Detector changed')
        scores,timing=detector_gateway.evaluate(DETECTOR,frames,header,spec['watchdog_s'])
        check(digest(DETECTOR)==sha,'Detector changed during study')
        put(dst/'scores.json',scores)
        put(dst/'timing.json',timing)
    put(pair/'backend.json',meta)
    flows=[[a[0],a[0]+1,a[2],a[3],b[3]] for a,b in zip(ledgers['reference'],ledgers['case'],strict=True)]
    put(pair/'judge-input.json',dict(domain='water',maintenance=True,source='fresh EPANET 2.2 with typed reserve junction',
                                   flows=flows,on=360,off=1800))
    check(digest(node())==spec['runtime']['node_sha256'],'Different JS runtime')
    subprocess.run([str(node()),str(HERE/'pilot_judge.mjs'),str(pair)],check=True,timeout=60)
    elapsed=time.monotonic()-start
    check(elapsed<spec['controls']['wall_limit_s'],'Wall budget exceeded')
    put(pair/'manifest.json',dict(status='complete',wall_s=elapsed,stored_pair=True,reused_pair=None,
              sources=spec['source_pins'],outputs=inventory(pair,'manifest.json')))
    checked=exact.inspect(folder,record['candidates'][0])
    baseline={a:{file:digest(pair/a/file)==cell['baseline'][a][file] for file in RAW} for a in ARMS}
    return dict(status='acquired',manifest_sha256=digest(pair/'manifest.json'),wall_s=elapsed,
                decimal_receipt=checked,matches_prior=baseline,admitted=False,formal_rank=None)


def run(path,expected):
    path=path.resolve(strict=True)
    check(path.parent==POOL.resolve() and path.name.isidentifier(),'Unknown pilot directory')
    freeze_file=path/'freeze.json'
    check(digest(freeze_file)==expected,'Wrong freeze receipt')
    spec=read(freeze_file)
    check(identity(spec)==identity(contract()),'Frozen study differs from current executable contract')
    check(set(p.name for p in path.iterdir())==set(spec['order'])|{'freeze.json'},'Not a fresh frozen study')
    for tag,c in spec['cells'].items():
        check(set(p.name for p in (path/tag).iterdir())==set(c['descriptors']),'Existing or missing execution evidence')
        check(all(identity(read(path/tag/k))==h for k,h in c['descriptors'].items()),'Input changed before acquisition')
    put(path/'started.json',dict(freeze_sha256=expected,planned=spec['order']))
    outcomes={}
    for tag in spec['order']:
        folder=path/tag
        try:
            check(digest(freeze_file)==expected and sources()==spec['source_pins'],'Acquisition drift')
            result=acquire(folder,spec,spec['cells'][tag])
        except Exception as error:
            result=dict(status='failed',error=type(error).__name__,detail=str(error),formal_rank=None,admitted=False)
        put(folder/'acquisition.json',result)
        outcomes[tag]=result
        print(tag,result['status'],result.get('detail',''),flush=True)
    count=sum(v['status']=='acquired' for v in outcomes.values())
    summary=dict(freeze_sha256=expected,planned=6,acquired=count,outcomes=outcomes,
                 scope='Unqualified acquisitions pending independent native checks',admitted=False,formal_rank=None)
    put(path/'acquisition.json',summary)
    put(path/'receipt.json',inventory(path,'receipt.json'))
    print('receipt',digest(path/'receipt.json'))
    return 0 if count==6 else 5


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('freeze','run'))
    parser.add_argument('directory',type=Path)
    parser.add_argument('--freeze-sha256')
    args=parser.parse_args()
    if args.action=='freeze':
        print(freeze(args.directory))
    else:
        sys.exit(run(args.directory,args.freeze_sha256))
