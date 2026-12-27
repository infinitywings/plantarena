"""Local-only checked guarded EPANET 2.3 adapter. No detector or solver installation.

The caller approves the whole dev5 intake, passes a candidate to build_profile,
then passes that unchanged preparticipant profile to run_arm. The returned
metadata must be stored alongside the six files. Never score a withheld arm.
An approved development arm still has no field qualification or formal rank.
"""
from contextlib import chdir
from copy import deepcopy
import csv
import ctypes as ct
from decimal import Decimal
from fractions import Fraction
import importlib.metadata
import math
import os
from pathlib import Path
import struct
import sys
import threading

from . import guarded_water, guarded_readback, intake_dev5, intake_precision_review as exact
from .pilot_profile import PACK, put
from .study_fairness import check, digest, identity, read


BACKEND='water.epanet23_checked_guard@0.7.0'
RESOURCE='water.checked_split_storage@0.7.0'
VARIANT='local_23_demand_1e-5_cfs'
ENGINE_SHA256='2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
ENGINE_OPTION='PLANTARENA_EPANET23_DLL'
UPSTREAM_COMMIT='8a15ba7c7eb216aaa33dcf19b6276149bbc196eb'
LOCAL_SOURCE='5dd94bfc3e755629f2511adc53011285316691adf5daf0d3c9fcaec8a4273950'
# The executable pin covers the exact reviewed compiled file. A separately
# supplied binary needs no installed DLL, acquisition archive or source tree.
DEFAULT_ENGINE=Path(__file__).resolve().parents[2]/'outputs/plantarena_plc_20261221/limit01/original_23.dll'
DIRECT_LIMIT=.00028317  # L/s, 1e-5 cubic feet per second in the diagnostic source
LAW_LIMIT=.001          # L/s, original numerical screen
ARTIFACTS=('hydraulic.inp','hydraulic.bin','hydraulic.rpt','observed.csv','boundary.csv','observations.json')
_COLUMNS=('tick','storage_m3','demand_m3_s','delivery_m3_s','fill_m3_s','return_m3_s','pump','fill_open')
_LOCK=threading.RLock()


def engine_path():
    """Resolve only the reviewed local DLL. An explicit bad path cannot fall back."""
    configured=os.environ.get(ENGINE_OPTION)
    path=DEFAULT_ENGINE if configured is None else Path(configured)
    check(path.is_absolute() and not str(path).startswith(('//','\\\\')) and path.suffix.casefold()=='.dll',
          'Select a local absolute DLL path using '+ENGINE_OPTION)
    check(path.is_file() and not path.is_symlink(),'Missing or linked diagnostic library')
    path=path.resolve(strict=True)
    check(not str(path).startswith(('//','\\\\')) and digest(path)==ENGINE_SHA256,
          'The selected DLL does not match the locally reviewed 2.3 diagnostic')
    return path


def _canonical(profile):
    """Rebuild a dev5 candidate from brief and reversible assumption labels.

    The input adapter records explicit settings, brief-derived values, defaults
    and sensitivity bounds distinctly. A component list or port supplied by a
    caller is never directly interpreted as solver code.
    """
    try:
        o=profile['objects']
        bed=o['testbed']
        assumptions={r['id']:r for r in bed['assumptions']}
        params={r['id']:r['parameters'] for r in bed['components']}
        capacity=params['receiver']['capacity']['value']
        demand=params['customer']['demand']['value']
        threshold=o['defense']['threshold']
        check(type(capacity) is float and 8<=capacity<=16 and
              type(demand) is float and .002<=demand<=.006 and
              type(threshold) is float and math.isfinite(threshold),'Water quantity or threshold out of scope')
        source=assumptions['receiver_capacity']['source']
        flow=assumptions['outlet_requirement']['source_kind']
        rate=Fraction(str(demand))*1000
        check((rate*10**10).denominator==1,'Demand exceeds the native decimal format')
        args=dict(brief=profile['brief'],service='delivery',layout='level-guard',threshold=threshold,
                  alternatives=any(a['source'].startswith('sensitivity bound of unspecified ')
                                   for a in assumptions.values()))
        if source=='explicit --capacity-m3':
            args['capacity_m3']=capacity
        if flow=='brief':
            args['demand_lps']=Decimal(str(float(rate)))
        record=intake_dev5.plan(args)
        check(record['status']=='ready' and record['version']=='plantarena.intake.water.v3',
              'Inconsistent dev5 brief, layout or assumptions')
        matches=[c for c in record['candidates'] if c['assumptions']['capacity_m3'][0]==capacity
                 and Fraction(c['flow']['lps'])==rate]
        check(len(matches)==1,'Expected one matching reviewed completion')
        return matches[0]
    except (TypeError,KeyError,IndexError,AttributeError,OverflowError) as exc:
        raise ValueError('Malformed dev5 guarded candidate') from exc


def _project(cell):
    result=deepcopy(cell['profile'])
    o=result['objects']
    tag=identity([BACKEND,RESOURCE,ENGINE_SHA256,cell['profile']])[:24]
    for key in ('testbed','scenario','threat','protocol','manifest'):
        result['uses'][key]=o[key]['id']=f'water.checked_guard_{key}.h{tag}@0.7.0'
    result['id']=f'water.checked_guard.h{tag}@0.7.0'
    for key in ('scenario','threat'):
        o[key]['testbed']=o['testbed']['id']
    o['manifest']['backend']=BACKEND
    hydraulic,=[sub for sub in o['manifest']['subsystems'] if sub['adapter']==guarded_water.BACKEND]
    hydraulic.update(adapter=BACKEND,resource=RESOURCE)
    return result


def build_profile(cell):
    """Return the versioned, preparticipant profile derived from one reviewed candidate."""
    from jsonschema import Draft202012Validator
    check(type(cell) is dict and type(cell.get('profile')) is dict,'A dev5 candidate is required')
    original=_canonical(cell['profile'])
    check(identity(original)==identity(cell),'Changed dev5 profile, request provenance, budget or completion')
    result=_project(original)
    Draft202012Validator(read(PACK/'evaluation-profile.schema.json')).validate(result)
    return result


def _validate(profile):
    cell=_canonical(profile)
    check(identity(_project(cell))==identity(profile),
          'Use the original unbound checked profile. Keep detector attachment separate.')
    return cell


def law(pressure_m,demand_lps):
    check(math.isfinite(pressure_m) and math.isfinite(demand_lps) and 2<=demand_lps<=6,
          'Unsupported pressure or demand')
    return demand_lps*math.sqrt(min(1.,max(0.,pressure_m/8.)))


class _Diagnostic:
    """Bind only the project-handle functions of the exact reviewed Windows library."""
    def __init__(self,path):
        self.path=path
        check(path==engine_path(),'Changed diagnostic path')
        check(os.name=='nt' and ct.sizeof(ct.c_long)==4 and ct.sizeof(ct.c_void_p)==8,'Unsupported toolkit ABI')
        self.dll=ct.WinDLL(str(self.path))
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
              Path(name.value).resolve()==self.path,'Unexpected loaded library path')
        check(self.path==engine_path(),'Loaded library no longer matches the requested image')

    def call(self,command,*args):
        code=getattr(self.dll,'EN_'+command)(*args)
        check(code==0,f'EPANET {command} returned warning or error {code}')

    def scalar(self,command,*args):
        value=ct.c_double()
        self.call(command,*args,ct.byref(value))
        check(math.isfinite(value.value),'Invalid toolkit scalar')
        return value.value

    def hydraulic(self,project,demand_lps):
        kind=ct.c_int()
        pmin,preq,exponent=ct.c_double(),ct.c_double(),ct.c_double()
        self.call('getdemandmodel',project,ct.byref(kind),ct.byref(pmin),ct.byref(preq),ct.byref(exponent))
        check(kind.value==1 and pmin.value==0 and math.isclose(preq.value,8.) and exponent.value==.5 and
              self.scalar('getoption',project,1)==.0001,'Different numerical settings')
        ix=ct.c_int()
        self.call('getnodeindex',project,b'CUSTOMER',ct.byref(ix))
        check(ix.value==3 and abs(self.scalar('getnodevalue',project,ix,1)-demand_lps)<1e-11,'Incorrect customer')
        self.call('openH',project)
        errors=[]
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
                    demand=law(pressure,demand_lps)
                    iterations=self.scalar('getstatistic',project,0)
                    check(iterations.is_integer() and iterations>=1,'Invalid iteration count')
                    writer.writerow([tick,pressure,flow,demand,int(iterations)])
                    errors.append(abs(flow-demand))
                    self.call('nextH',project,ct.byref(step))
                    check(step.value==int(tick<3600),'Wrong step length')
        finally:
            self.call('closeH',project)
        return errors

    def solve(self,folder,demand_lps):
        self.loaded()
        with chdir(folder):
            project=ct.c_void_p()
            self.call('createproject',ct.byref(project))
            try:
                self.call('open',project,b'hydraulic.inp',b'hydraulic.rpt',b'hydraulic.bin')
                try:
                    errors=self.hydraulic(project,demand_lps)
                    self.call('solveQ',project)
                    self.call('report',project)
                finally:
                    self.call('close',project)
            finally:
                self.call('deleteproject',project)
        self.loaded()
        return errors




def _summary(errors,limit):
    check(len(errors)==3601 and all(math.isfinite(e) and e>=0 for e in errors),'Missing or invalid law residual')
    breaches=[i for i,e in enumerate(errors) if e>limit]
    return dict(peak_lps=max(errors),peak_s=errors.index(max(errors)),outside=len(breaches),
                scored_outside=sum(60<=t<3600 for t in breaches),first_outside=next(iter(breaches),None))


def _admission(direct,binary,physical_errors):
    a=_summary(direct,DIRECT_LIMIT+1e-12)
    b=_summary(binary,LAW_LIMIT)
    reasons=list(physical_errors)
    if a['outside']:
        reasons.append('DIRECT_DEMAND_RESIDUAL')
    if b['outside']:
        reasons.append('BINARY_DEMAND_RESIDUAL')
    ok=not reasons
    return dict(status='verified' if ok else 'withheld',numerical_status='within_tolerance' if ok else 'withheld',
                admissible_for_scoring=ok,reasons=reasons,direct_peak_lps=a['peak_lps'],binary_peak_lps=b['peak_lps'],
                direct_check=a,binary_check=b,direct_limit_lps=DIRECT_LIMIT,binary_limit_lps=LAW_LIMIT,
                endpoints=3601,scored_seconds=3540)


def _emit(folder,capacity,demand_lps,demand_si,standby):
    from wntr.epanet.io import BinFile
    binary=folder/'hydraulic.bin'
    with binary.open('rb') as stream:
        header=struct.unpack('<15i',stream.read(60))
        stream.seek(-12,2)
        tail=struct.unpack('<3i',stream.read(12))
    check(header==(516114521,20012,7,3,7,1,0,0,0,5,2,0,0,1,3600)
          and tail==(3601,0,516114521) and binary.stat().st_size==1211520,
          'Malformed binary, warnings, unsupported units or clock')
    data=BinFile().read(str(binary),convergence_error=True)
    check(list(data.node['pressure'].index)==list(range(3601)),'Native endpoint coverage')
    pressure=data.node['pressure']['CUSTOMER'].to_numpy(dtype=float)
    delivered=data.node['demand']['CUSTOMER'].to_numpy(dtype=float)
    binary_errors=[abs(1000*q-law(p,demand_lps)) for p,q in zip(pressure,delivered,strict=True)]
    volume=data.node['pressure']['BUFFER'].to_numpy(dtype=float)[:3600]*(capacity/4.)
    put(folder/'observations.json',volume.tolist())
    rates=data.link['flowrate']
    status=data.link['status']
    with (folder/'boundary.csv').open('x',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(_COLUMNS)
        for t in range(3600):
            values=[t,float(volume[t]),demand_si,float(delivered[t]),float(rates['CV_IN'].iat[t]),
                    float(rates['RETURN'].iat[t]),int(bool(status['PUMP'].iat[t])),
                    int(bool(status['BUFFER_PIPE'].iat[t]))]
            check(all(map(math.isfinite,values)),'Nonfinite boundary value')
            writer.writerow(values)
    exact.boundary(folder/'boundary.csv',Fraction(str(demand_si)))
    reasons=[]
    try:
        recovered,physical=guarded_readback.inspect(folder,capacity,demand_si,standby)
        check(recovered==delivered[:3600].tolist(),'Native projection drift')
    except ValueError as exc:
        # Physical nonconformance is retained alongside complete measurements.
        # The caller must never promote it to a scored result.
        reasons.append('HYDRAULIC_READBACK')
        physical={'error':str(exc)}
    if min(delivered)<0:
        reasons.append('NEGATIVE_CUSTOMER_DELIVERY')
    return binary_errors,physical,reasons


def run_arm(approved_profile,folder:Path,standby:bool):
    """Acquire a fresh arm, preserving even inadmissible native records.

    A completed numerical failure returns a withheld record with the full file
    inventory. Native warnings, incomplete evidence and unknown profiles raise
    an exception. All files created before an exception are left in place.
    """
    with _LOCK:
        check(type(standby) is bool,'Standby must be a boolean')
        check(os.name=='nt' and sys.version_info[:2]==(3,12) and
              importlib.metadata.version('wntr')=='1.3.2','Use Windows x64 Python 3.12 and WNTR 1.3.2')
        cell=_validate(approved_profile)
        path=engine_path()
        folder=Path(folder).resolve()
        folder.mkdir(parents=True,exist_ok=False)
        import wntr
        from wntr.network.io import write_inpfile
        capacity=cell['assumptions']['capacity_m3'][0]
        flow=cell['flow']
        rate=float(flow['lps'])
        si=float(flow['m3_s'])
        net=guarded_water.network(cell['profile'],standby)
        native=folder/'hydraulic.inp'
        write_inpfile(net,str(native),units='LPS',version=2.2)
        exact.native_demand(native,Fraction(flow['lps']))
        parsed=wntr.network.WaterNetworkModel(str(native))
        guarded_readback.network_checks(parsed,capacity,si,standby)
        input_pin=digest(native)
        direct=_Diagnostic(path).solve(folder,rate)
        check(digest(native)==input_pin and path==engine_path(),'Source changed during the solve')
        report=(folder/'hydraulic.rpt').read_text(encoding='ascii')
        check('Version 2.3' in report and 'WARNING' not in report.upper() and 'ERROR' not in report.upper(),
              'Unexpected solver report or warning')
        binary,physical,reasons=_emit(folder,capacity,rate,si,standby)
        check({p.name for p in folder.iterdir()}==set(ARTIFACTS),'Unexpected arm files')
        files={name:digest(folder/name) for name in ARTIFACTS}
        return dict(**_admission(direct,binary,reasons),backend=BACKEND,resource=RESOURCE,
                    variant=VARIANT,engine_sha256=ENGINE_SHA256,api_version=20300,
                    upstream_commit=UPSTREAM_COMMIT,local_source_sha256=LOCAL_SOURCE,
                    profile_sha256=identity(approved_profile),parent_profile_sha256=identity(cell['profile']),
                    capacity_m3=capacity,demand_lps=flow['lps'],demand_m3_s=flow['m3_s'],
                    standby=standby,wntr_version=wntr.__version__,fresh_this_invocation=True,
                    hydraulic_checks=physical,files=files,official_release=False,
                    physical_service_validity_established=False,admitted=False,formal_rank=None)
