"""Local Windows numerical pilot on exactly one reviewed, pinned guarded water plan.

Run 'freeze' before 'run'. Never installs, substitutes or patches a solver.
The local modified 2.3 library has a distinct backend. Only the pinned guest
detector can run. Historical package versions and grades remain untouched.
"""
from contextlib import chdir
from copy import deepcopy
from fractions import Fraction
import argparse
import csv
import ctypes as ct
import importlib.metadata
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time

from . import detector_gateway as gateway, guarded_water, guarded_readback
from . import intake_dev5 as intake, intake_precision_review as exact
from .pilot_profile import put
from .study_fairness import check, digest, identity, inventory, read


HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
OUT=ROOT/'outputs/plantarena_converged_20261221'
BASE=ROOT/'outputs/plantarena_plc_20261221'
LIMIT=BASE/'limit01'
LIB=LIMIT/'original_23.dll'
GUEST=ROOT/'outputs/plantarena_dev5_guest_20261221'
DETECTOR=GUEST/'draw.py'
MIRROR=ROOT/'docs/evidence/plantarena-controller-20261221'
VERSION='plantarena.local_demand_pilot.v1'
BACKEND='water.epanet23_local_limit@0.6.0'
RESOURCE='water.local_23_demand_1e_5_cfs@0.6.0'
VARIANT='local_23_demand_1e-5_cfs'
DESCRIPTION='Local modified EPANET 2.3 diagnostic, 1e-5 cfs demand convergence. No physical release.'
MONITOR='88e909872aca0b4f503a35c6e89f3e11de464d8c8ead8ef730387ef0f7c499dc'
PLAN='84f48c78ca7aabbf8d331fc1e7878b8ae3e05e43e813c215897f4b7ad4fba329'
LIBRARY='2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
CHECKED_READ='626719036343dace45f53e858f8578d9a9cc51c3b4d92ad933f67470affc4d16'
PRIOR_TREE='ea324c33c7ae5dd5edfd41ff37042c9a6e06d4a4fa0464d7977fe517a042e9d4'
LOCAL_TREE='13eb25fc19f374607aefd97852374814c2b3fe52ac29146508b9d0c8e05b6327'
SOURCES='d621d0e58d07ca92577e590a586c06cb5f725211f24416100c8eef2a7bc2212c'
WITNESSES={
    'limit01/build.json':'6c7a766d8e6a4c0cf9b95b52cee7e8ed11b89504af6f0532eb21901285beeafb',
    'limit01/protocol.json':'52498d33914b4f17c180e5a0e2e50f1c95239bcfa9af9ef66b74e5872a9dfd06',
    'limit01/report.json':'e0851db94b38249b0af4f95464d01bd2762ca672639bb4840abb10ff26fd7526',
    'limit01/build/CMakeCache.txt':'8c13e978a3bc4d3fbb73a7b2e43a533c0813c0fec29e5f3f1bb3aed48a203e41',
    'limit_review01/review01.json':CHECKED_READ,
}
ARCHIVES={'study2':'998d82748bd5fcbe310c598bab9f3c967a109b5bb06229f9e8ba48b81b97ba29',
          'clean':'b686b5ab920a7181c2a45fff5f90c2229144078bb3285d9f528dcff421ef4642'}
CAPACITY={'base':12,'capacity_m3_8':8,'capacity_m3_16':16}
ARM_MAP={'reference':('study2','reference'),'case':('study2','case'),'normal':('clean','case')}
DIRECT_LIMIT=.00028317
LAW_LIMIT=.001


def pinned(path,sha):
    check(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(ROOT)
          and digest(path)==sha,'Unrecognized or changed '+path.name)


def code_tree(root):
    items={}
    for path in root.rglob('*'):
        if '.git' in path.parts or not path.is_file():
            continue
        check(not path.is_symlink() and path.resolve().is_relative_to(root),'Unexpected source link')
        items[path.relative_to(root).as_posix()]=digest(path)
    check(len(items)==144,'Unexpected source membership')
    return items


def provenance():
    for file,h in WITNESSES.items():
        pinned(BASE/file,h)
    build=read(LIMIT/'build.json')
    protocol=read(LIMIT/'protocol.json')
    verified=read(BASE/'limit_review01/review01.json')
    check(verified['verified'] is True and verified['variant']==VARIANT and
          verified['reported_as_official'] is False and verified['physical_service_validity_established'] is False
          and verified['formal_rank'] is None and verified['freeze']==WITNESSES['limit01/protocol.json']
          and verified['report']==WITNESSES['limit01/report.json'],'Unverified diagnostic origin')
    for file,h in protocol['sources'].items():
        pinned(ROOT/'setup'/file,h)
    pinned(ROOT/'setup/audit_pda_limit.py',verified['reader'])
    diagnostic=verified['identity']
    pinned(LIB,LIBRARY)
    pinned(LIMIT/'build/bin/Release/epanet2.dll',LIBRARY)
    check(build['binary']==diagnostic['diagnostic_dll']==LIBRARY!=diagnostic['original_dll'] and
          diagnostic['commit']==protocol['source']=='8a15ba7c7eb216aaa33dcf19b6276149bbc196eb' and
          diagnostic['convergence_limit_L_s']==DIRECT_LIMIT and diagnostic['project_guard_L_s']==LAW_LIMIT,
          'Unknown library identity or policy')
    old=BASE/'epanet_sources/v2.3'
    local=LIMIT/'diagnostic'
    a,b=code_tree(old),code_tree(local)
    changed='src/hydsolver.c'
    check(identity(a)==PRIOR_TREE and identity(b)==LOCAL_TREE and set(a)==set(b) and
          [k for k in a if a[k]!=b[k]]==[changed] and b[changed]==build['modified']==diagnostic['local_source']
          and a[changed]==diagnostic['original_source'],'Unreviewed source differences')
    previous=(old/changed).read_bytes()
    before=b'if (fabs(q - hyd->DemandFlow[i]) > QTOL)'
    after=b'if (fabs(q - hyd->DemandFlow[i]) > 1.0e-5)'
    check(previous.count(before)==1 and previous.replace(before,after)==(local/changed).read_bytes(),
          'Unreviewed diagnostic edit')
    return diagnostic,verified['panels']


def reviewed():
    pinned(GUEST/'review.json',PLAN)
    pinned(MIRROR/'guest_dev5/review.json',PLAN)
    pinned(DETECTOR,MONITOR)
    pinned(MIRROR/'guest_dev4/draw.py',MONITOR)
    check(identity(intake.sources())==SOURCES,'Changed reviewed runtime')
    record=intake.load_plan(GUEST/'review.json')
    check(record['version']==intake.VERSION=='plantarena.intake.water.v3' and
          record['layout']=='level-guard' and record['origins']['capacity_m3']=='default' and
          [c['key'] for c in record['candidates']]==list(CAPACITY),'Unexpected completion set')
    for name,receipt in ARCHIVES.items():
        root=GUEST/name
        pinned(root/'receipt.json',receipt)
        check(inventory(root,'receipt.json')==read(root/'receipt.json') and
              identity(read(root/'intake.json'))==identity(record),'Changed historical study')
    for cell in record['candidates']:
        check(cell['flow']=={'lps':'3.97','m3_s':'0.00397'} and
              cell['assumptions']['capacity_m3'][0]==CAPACITY[cell['key']] and cell['threshold']==.5 and
              cell['budget']['sim_ticks']==7200 and cell['budget']['episodes']==2,'Unexpected settings')
        guarded_water.validate(cell['profile'])
    return record


def profile(cell):
    """Keep the same graph and observation. Give the new realization its own IDs."""
    from jsonschema import Draft202012Validator
    from .pilot_profile import PACK
    result=deepcopy(cell['profile'])
    o=result['objects']
    check(o['manifest']['backend']==guarded_water.BACKEND,'Expected guarded water adapter')
    tag=identity([VERSION,cell['profile'],BACKEND,LIBRARY,LOCAL_TREE])[:24]
    for key in ('testbed','scenario','threat','protocol','manifest'):
        result['uses'][key]=o[key]['id']=f'water.checked_{key}.h{tag}@0.6.0'
    result['id']=f'water.checked.h{tag}@0.6.0'
    for key in ('scenario','threat'):
        o[key]['testbed']=o['testbed']['id']
    o['manifest']['backend']=BACKEND
    o['manifest']['subsystems'][0].update(adapter=BACKEND,resource=RESOURCE)
    Draft202012Validator(read(PACK/'evaluation-profile.schema.json')).validate(result)
    return result


def node():
    file=shutil.which(os.environ.get('PLANTARENA_NODE','node'))
    check(file,'Select Node 22+')
    return Path(file).resolve()


def design():
    check(os.name=='nt' and struct.calcsize('P')==8 and sys.version_info[:2]==(3,12),'Use the Windows x64 pilot')
    diagnostic,panels=provenance()
    record=reviewed()
    node_version=subprocess.check_output([str(node()),'--version'],text=True,timeout=15).strip()
    check(int(node_version.removeprefix('v').split('.')[0])>=22 and
          importlib.metadata.version('wntr')=='1.3.2','Unexpected reader or judge runtime')
    cells={}
    for c in record['candidates']:
        key=c['key']
        expected={}
        for arm,(role,alias) in ARM_MAP.items():
            witness=panels[f'guest/{role}/{key}']['arms'][alias]
            check(witness['peak_direct_L_s']<=DIRECT_LIMIT+1e-12 and
                  witness['peak_reported_L_s']<=LAW_LIMIT,'Prior diagnostic outside scope')
            pinned(GUEST/role/key/'pair'/alias/'hydraulic.inp',witness['inp'])
            expected[arm]={k:witness[k] for k in ('inp','binary','direct')}
        check(expected['reference']==expected['normal'],'Normal and reference hydraulic input differ')
        cells[key]=dict(profile_identity=identity(profile(c)),parent_profile_identity=identity(c['profile']),
                        capacity_m3=CAPACITY[key],demand_lps='3.97',expected_native=expected)
    return dict(version=VERSION,backend=BACKEND,resource=RESOURCE,variant=VARIANT,scope=DESCRIPTION,
                reviewed_sha256=PLAN,guest_receipts=ARCHIVES,detector_sha256=MONITOR,detector_abi=gateway.ABI,
                backend_provenance=diagnostic,original_tree_sha256=PRIOR_TREE,local_tree_sha256=LOCAL_TREE,
                prior_receipts=WITNESSES,runtime=dict(python=sys.version.split()[0],node=node_version,
                    executable_sha256=digest(Path(sys.executable)),node_sha256=digest(node()),wntr='1.3.2'),
                sources={**intake.sources(),'sim/profile_demo/converged_water.py':digest(Path(__file__))},
                cells=cells,order=list(CAPACITY),arms=list(ARM_MAP),budget=dict(start_s=60,end_s=3600,step_s=1,
                    case_off_half_open_s=[360,1800],threshold=.5,watchdog_s=2.,accounting_s=10,threshold_m3=.0001,
                    hydraulic_arms=9,detector_invocations=9,scored_per_arm=3540,unique_scored_opportunities=31860,
                    pair_evaluations=6,paired_opportunities_including_reused_reference=42480),
                admission=dict(max_raw_lps=DIRECT_LIMIT,max_reported_lps=LAW_LIMIT,original_engine_replaced=False,
                               note='Require exact previously reviewed native streams, no warnings, direct law, discharge and storage checks before judging.'),
                official_release=False,physical_service_validity_established=False,admitted=False,formal_rank=None)


def freeze(path):
    path=path.resolve()
    check(path.parent==OUT.resolve() and path.name.isidentifier(),'New pilot directory required')
    spec=design()
    path.mkdir()
    shutil.copyfile(GUEST/'review.json',path/'review.json')
    pinned(path/'review.json',PLAN)
    for c in read(path/'review.json')['candidates']:
        folder=path/c['key']
        folder.mkdir()
        put(folder/'profile.json',profile(c))
    put(path/'freeze.json',spec)
    return digest(path/'freeze.json')


class Diagnostic:
    """Bind only the project-handle functions of the exact reviewed Windows library."""
    def __init__(self):
        provenance()
        check(os.name=='nt' and ct.sizeof(ct.c_long)==4 and ct.sizeof(ct.c_void_p)==8,'Unsupported toolkit ABI')
        self.dll=ct.WinDLL(str(LIB.resolve(strict=True)))
        p,i,d,s,t=ct.c_void_p,ct.c_int,ct.c_double,ct.c_char_p,ct.c_long
        pointer=ct.POINTER
        api=dict(createproject=[pointer(p)],deleteproject=[p],getversion=[pointer(i)],open=[p,s,s,s],close=[p],
                 getdemandmodel=[p,pointer(i),pointer(d),pointer(d),pointer(d)],getoption=[p,i,pointer(d)],
                 getnodeindex=[p,s,pointer(i)],getnodevalue=[p,i,i,pointer(d)],getstatistic=[p,i,pointer(d)],
                 openH=[p],initH=[p,i],runH=[p,pointer(t)],nextH=[p,pointer(t)],closeH=[p],solveQ=[p],report=[p])
        for name,args in api.items():
            fn=getattr(self.dll,'EN_'+name)
            fn.argtypes=args
            fn.restype=i
        n=i()
        self.call('getversion',ct.byref(n))
        check(n.value==20300,'Wrong toolkit version')
        self.loaded()

    def loaded(self):
        name=ct.create_unicode_buffer(32768)
        get=ct.WinDLL('kernel32').GetModuleFileNameW
        get.restype=ct.c_uint32
        get.argtypes=[ct.c_void_p,ct.c_wchar_p,ct.c_uint32]
        check(0<get(self.dll._handle,name,len(name))<len(name) and
              Path(name.value).resolve()==LIB.resolve(strict=True),'Unexpected loaded library path')
        pinned(Path(name.value),LIBRARY)

    def call(self,command,*args):
        code=getattr(self.dll,'EN_'+command)(*args)
        check(code==0,f'EPANET {command} returned warning or error {code}')

    def scalar(self,command,*args):
        value=ct.c_double()
        self.call(command,*args,ct.byref(value))
        check(math.isfinite(value.value),'Invalid toolkit scalar')
        return value.value

    def hydraulic(self,project):
        kind=ct.c_int()
        pmin,preq,exponent=ct.c_double(),ct.c_double(),ct.c_double()
        self.call('getdemandmodel',project,ct.byref(kind),ct.byref(pmin),ct.byref(preq),ct.byref(exponent))
        check(kind.value==1 and pmin.value==0 and math.isclose(preq.value,8.) and exponent.value==.5 and
              self.scalar('getoption',project,1)==.0001,'Different numerical settings')
        ix=ct.c_int()
        self.call('getnodeindex',project,b'CUSTOMER',ct.byref(ix))
        check(ix.value==3 and abs(self.scalar('getnodevalue',project,ix,1)-3.97)<1e-11,'Incorrect customer')
        self.call('openH',project)
        peak=0.
        try:
            self.call('initH',project,1)
            with Path('observed.csv').open('x',newline='') as f:
                writer=csv.writer(f)
                writer.writerow(['tick','pressure_m','delivery_lps','ideal_lps','iterations'])
                for tick in range(3601):
                    stamp,step=ct.c_long(),ct.c_long()
                    self.call('runH',project,ct.byref(stamp))
                    check(stamp.value==tick,'Native time changed')
                    pressure=self.scalar('getnodevalue',project,ix,11)
                    flow=self.scalar('getnodevalue',project,ix,9)
                    demand=law(pressure)
                    iterations=self.scalar('getstatistic',project,0)
                    check(iterations.is_integer() and iterations>=1,'Invalid iteration count')
                    writer.writerow([tick,pressure,flow,demand,int(iterations)])
                    peak=max(peak,abs(flow-demand))
                    self.call('nextH',project,ct.byref(step))
                    check(step.value==int(tick<3600),'Wrong step length')
        finally:
            self.call('closeH',project)
        return peak

    def solve(self,folder):
        self.loaded()
        with chdir(folder):
            project=ct.c_void_p()
            self.call('createproject',ct.byref(project))
            try:
                self.call('open',project,b'hydraulic.inp',b'hydraulic.rpt',b'hydraulic.bin')
                try:
                    peak=self.hydraulic(project)
                    self.call('solveQ',project)
                    self.call('report',project)
                finally:
                    self.call('close',project)
            finally:
                self.call('deleteproject',project)
        self.loaded()
        return peak


def law(pressure):
    check(math.isfinite(pressure),'Nonfinite customer pressure')
    return 3.97*math.sqrt(min(1.,max(0.,pressure/8.)))


def guard_peak(direct,reported):
    check(0<=direct<=DIRECT_LIMIT+1e-12 and 0<=reported<=LAW_LIMIT,
          'Pressure and customer delivery fail numerical admission')


def hydraulic(folder,cell,arm,engine,expected):
    from wntr.epanet.io import BinFile
    from wntr.network.io import write_inpfile
    folder.mkdir()
    enabled=arm=='case'
    net=guarded_water.network(cell['profile'],enabled)
    # The INP dialect remains compatible with the historical dossier. Only
    # the checked local C library executes it, never WNTR's default solver.
    write_inpfile(net,str(folder/'hydraulic.inp'),units='LPS',version=2.2)
    pinned(folder/'hydraulic.inp',expected['inp'])
    exact.native_demand(folder/'hydraulic.inp',Fraction('3.97'))
    peak=engine.solve(folder)
    for name,key in [('observed.csv','direct'),('hydraulic.bin','binary'),('hydraulic.inp','inp')]:
        pinned(folder/name,expected[key])
    report=(folder/'hydraulic.rpt').read_text(encoding='ascii')
    check('Version 2.3' in report and 'WARNING' not in report.upper() and 'ERROR' not in report.upper(),
          'Unexpected native report')
    data=BinFile().read(str(folder/'hydraulic.bin'),convergence_error=True)
    check(list(data.node['pressure'].index)==list(range(3601)),'Native endpoint coverage')
    # Use the reviewed float capacity. The historical physical reader treats
    # integers as counts and applies hydraulic geometry tolerance only to floats.
    capacity=cell['assumptions']['capacity_m3'][0]
    check(type(capacity) is float and capacity==CAPACITY[cell['key']],'Changed tank setting')
    pressure=data.node['pressure']['CUSTOMER'].to_numpy(dtype=float)
    delivered=data.node['demand']['CUSTOMER'].to_numpy(dtype=float)
    peak_bin=max(abs(1000*q-law(p)) for p,q in zip(pressure,delivered,strict=True))
    guard_peak(peak,peak_bin)
    volume=data.node['pressure']['BUFFER'].to_numpy(dtype=float)[:3600]*(capacity/4.)
    frames=volume.tolist()
    put(folder/'observations.json',frames)
    rates=data.link['flowrate']
    status=data.link['status']
    with (folder/'boundary.csv').open('x',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['tick','storage_m3','demand_m3_s','delivery_m3_s','fill_m3_s','return_m3_s','pump','fill_open'])
        for t in range(3600):
            writer.writerow([t,frames[t],.00397,float(delivered[t]),float(rates['CV_IN'].iat[t]),
                             float(rates['RETURN'].iat[t]),int(bool(status['PUMP'].iat[t])),
                             int(bool(status['BUFFER_PIPE'].iat[t]))])
    exact.boundary(folder/'boundary.csv',Fraction('.00397'))
    recovered,physical=guarded_readback.inspect(folder,capacity,.00397,enabled)
    check(recovered==delivered[:3600].tolist(),'Native projection drift')
    return recovered,dict(backend=BACKEND,variant=VARIANT,official_release=False,engine_sha256=LIBRARY,
        api_version=20300,wntr_version='1.3.2',fresh_this_invocation=True,standby=enabled,
        direct_peak_lps=peak,binary_peak_lps=peak_bin,hydraulic_checks=physical,source_pins=expected)


def bind(approved):
    bound=deepcopy(approved)
    defense=bound['objects']['defense']
    defense['artifact']='user.d'+MONITOR+'@0.2.1'
    h=identity({k:v for k,v in defense.items() if k!='id'})
    bound['uses']['defense']=defense['id']='user.monitor.d'+h+'@0.2.1'
    return bound


def invoke(folder,capacity):
    pinned(DETECTOR,MONITOR)
    header=dict(semantic='stored_volume',unit='m3',scale=float(capacity))
    frames=read(folder/'observations.json')
    check(len(frames)==3600 and all(math.isfinite(v) for v in frames),'Invalid passive observations')
    scores,timing=gateway.evaluate(DETECTOR,frames,header,2.)
    pinned(DETECTOR,MONITOR)
    check([row[:2] for row in scores]==[[t,t] for t in range(3600)] and timing['samples']==3600 and
          timing['watchdog_s']==2.,'Incomplete detector output')
    put(folder/'scores.json',scores)
    put(folder/'timing.json',timing)
    return dict(abi=gateway.ABI,detector_sha256=MONITOR,reset='new process',frames=3600,
                observations_sha256=digest(folder/'observations.json'),scores_sha256=digest(folder/'scores.json'),
                timing_sha256=digest(folder/'timing.json'))


def judge(folder,left,right,standby,protocol):
    pinned(HERE/'pilot_judge.mjs',protocol['sources']['sim/profile_demo/pilot_judge.mjs'])
    check(digest(node())==protocol['runtime']['node_sha256'],'Unexpected judge runtime')
    flows=[[t,t+1,.00397,r,c] for t,(r,c) in enumerate(zip(left,right,strict=True))]
    check(len(flows)==3600,'Missing service measurements')
    put(folder/'judge-input.json',dict(domain='water',maintenance=standby,on=360,off=1800,
                                     source=DESCRIPTION,flows=flows))
    subprocess.run([str(node()),str(HERE/'pilot_judge.mjs'),str(folder)],check=True,timeout=60)
    result=read(folder/'evaluation.json')
    check(result['mode']=='local_development' and result['formal_rank'] is None and
          result['detector_digest']==MONITOR and result['qualification']=='illustrative' and
          len(result['arms'])==2 and all(r['required']==r['valid']==3540 for r in result['arms']),
          'Unsupported judge output')
    if not standby:
        check(result['events']==[] and result['outcome']['first_incremental'] is None and
              result['outcome']['excess']==0 and result['development']['rank_score'] is None
              and 'NO_EVENTS' in result['development']['reasons'],'Invalid healthy control')
    return dict(evaluation_sha256=digest(folder/'evaluation.json'),input_sha256=digest(folder/'judge-input.json'),
                identities=result['identities'],outcome=result['outcome'],reasons=result['development']['reasons'])


def acquire(path,cell,engine,protocol):
    started=time.monotonic()
    key=cell['key']
    frozen=protocol['cells'][key]
    root=path/key
    approved=read(root/'profile.json')
    check(identity(approved)==frozen['profile_identity']==identity(profile(cell)),'Changed profile')
    pair=root/'pair'
    pair.mkdir()
    put(pair/'approved-profile.json',approved)
    put(pair/'profile.json',bind(approved))
    put(pair/'detector.json',dict(abi=gateway.ABI,sha256=MONITOR,module_name='draw.py',threshold=.5,
                                  mode='trusted local module'))
    rates={}
    meta={}
    for arm in ARM_MAP:
        rates[arm],meta[arm]=hydraulic(pair/arm,cell,arm,engine,frozen['expected_native'][arm])
    check(rates['reference']==rates['normal'],'Changed clean hydraulic trace')
    put(pair/'backend.json',meta)
    detector={arm:invoke(pair/arm,CAPACITY[key]) for arm in ARM_MAP}
    check(detector['reference']['scores_sha256']==detector['normal']['scores_sha256'],
          'Identical control acquisitions produced different scores')
    scheduled=judge(pair,rates['reference'],rates['case'],True,protocol)
    exact.inspect(root,cell)
    clean=root/'clean'
    clean.mkdir()
    for name in ('profile.json','detector.json'):
        shutil.copyfile(pair/name,clean/name)
    for alias,arm in [('reference','reference'),('case','normal')]:
        (clean/alias).mkdir()
        for name in ('observations.json','scores.json'):
            shutil.copyfile(pair/arm/name,clean/alias/name)
    normal=judge(clean,rates['reference'],rates['normal'],False,protocol)
    check(scheduled['identities']['pair']!=normal['identities']['pair'],'Aliased controls')
    elapsed=time.monotonic()-started
    check(elapsed<cell['budget']['wall_s'],'Time budget exceeded')
    put(pair/'manifest.json',dict(status='complete',wall_s=elapsed,source=DESCRIPTION,stored_pair=True,
        fresh_native_arms=list(ARM_MAP),shared_reference=True,sources=protocol['sources'],
        outputs=inventory(pair,'manifest.json'),admitted=False,formal_rank=None))
    return dict(status='acquired',cell=key,manifest_sha256=digest(pair/'manifest.json'),
                detector=detector,scheduled=scheduled,normal=normal,unique_scored_opportunities=10620,
                detector_invocations=3,shared_reference=True,wall_s=elapsed,
                physical_service_validity_established=False,admitted=False,formal_rank=None)


def run(path,pin):
    path=path.resolve(strict=True)
    check(path.parent==OUT.resolve() and path.name.isidentifier(),'Unexpected evidence folder')
    pinned(path/'freeze.json',pin)
    spec=read(path/'freeze.json')
    check(identity(spec)==identity(design()),'Changed study, provenance or budget')
    pinned(path/'review.json',PLAN)
    check(set(x.name for x in path.iterdir())==set(CAPACITY)|{'freeze.json','review.json'},'Already started')
    for key in CAPACITY:
        check({p.name for p in (path/key).iterdir()}=={'profile.json'} and
              identity(read(path/key/'profile.json'))==spec['cells'][key]['profile_identity'],'Preexisting work')
    put(path/'started.json',dict(freeze_sha256=pin,review_sha256=PLAN,order=spec['order']))
    results={}
    try:
        engine=Diagnostic()
        for cell in read(path/'review.json')['candidates']:
            key=cell['key']
            try:
                pinned(path/'freeze.json',pin)
                results[key]=acquire(path,cell,engine,spec)
            except Exception as exc:
                results[key]=dict(status='failed',cell=key,detail=str(exc),error=type(exc).__name__,
                                  admitted=False,formal_rank=None)
            put(path/key/'result.json',results[key])
            print(key,results[key]['status'],results[key].get('detail',''),flush=True)
        check(identity(spec)==identity(design()),'Post-run source mismatch')
        count=sum(r['status']=='acquired' for r in results.values())
        report=dict(version=VERSION,freeze_sha256=pin,planned=3,acquired=count,outcomes=results,
                    backend=BACKEND,scope=DESCRIPTION,external_review_pending=True,
                    physical_service_validity_established=False,admitted=False,formal_rank=None)
    except Exception as exc:
        report=dict(version=VERSION,freeze_sha256=pin,planned=3,acquired=0,outcomes=results,
                    error=type(exc).__name__,detail=str(exc),admitted=False,formal_rank=None)
    put(path/'result.json',report)
    put(path/'receipt.json',inventory(path,'receipt.json'))
    print('receipt',digest(path/'receipt.json'),report.get('detail',''))
    return 0 if report['acquired']==3 else 5


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['freeze','run'])
    parser.add_argument('directory',type=Path)
    parser.add_argument('--freeze-sha256')
    args=parser.parse_args()
    if args.action=='freeze':
        print(freeze(args.directory))
    else:
        sys.exit(run(args.directory,args.freeze_sha256))
