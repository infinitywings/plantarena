"""Inverse consistency of two rigid, closed equilibrium drums in live05.

CPython 3.12 -I -B, with the external phase_reference.lock environment.
Inputs are the observed opening fluid mass and drum energy, then only the
accumulated utility heat. Downstream comparisons cannot validate the solver,
unknown inputs, elapsed time or recovery service. Never replaces a failed run.
"""
from __future__ import annotations

import argparse
from functools import lru_cache
import hashlib
from importlib.metadata import version
import json
import math
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'outputs/plantarena_recovery_20261222'
MONITOR=BASE/'monitor'
TRIAL=BASE/'live05'
START,END=28700,30000
CHECKPOINT='51d4b11fb258766f29b6b2acaa8bc84512a375e9935384a372b86ab8291007eb'
REGISTRATION='562c88441021ff0f04546acd77a5f1f9235751502e199104fe6a7c99106551c1'
LOCK='6589e7da2ba6c101de8f8c4f1f1347e57705f39461b68c9d257ba21c4b446398'
HEADER='2c6cede83630f89a50d1234990c931a33fedf71836a2f422b4c058b02eda98d0'
MODEL='278a1214c4e479312f4e1c333d0fc845e129a4416ef7838e26cfcaced3e61f46'
# Fixed vessel data in CPSWetRecovery.mo. Enforce the strict design limits.
DRUMS={'evap':(.005,'rec.hotJ','wet.recoveryHeat[1]'),
       'cond':(.010,'rec.coldJ','wet.recoveryHeat[2]')}
METAL_J_K=2*500.
REFERENCE_K=273.15
BRACKET=(math.nextafter(700.,math.inf),math.nextafter(50000.,0.))
MARGIN=1e-5
FIXED=('rec.rawKg','rec.pumped[1]','rec.pumped[2]','rec.vaporKg','rec.evaporatedJ',
       'rec.condensateKg','rec.condensateJ','rec.shaftJ','rec.acceptedKg','rec.rejectKg',
       'rec.since','rec.acceptedJ','rec.rejectJ','wet.admittedMass')
ZERO=('rec.feed','rec.product','rec.purge','rec.transfer','rec.accepted','rec.rejected')
KEYS=('time',*FIXED,*ZERO,*[k for _,heat,alias in DRUMS.values() for k in (heat,alias)],
      *['rec.'+name+k for name in DRUMS for k in ('Total','J','P','Vol','T')])
LIMITS=dict(verified=False,admitted=False,formal_rank=None,whole_testbed_qualified=False)


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def pinned(path,sha):
    require(path.is_file() and not path.is_symlink(),'Missing or indirect '+path.name)
    data=path.read_bytes()
    require(hashlib.sha256(data).hexdigest()==sha,'Wrong SHA-256 for '+path.name)
    return data


def recorded():
    prior=json.loads(pinned(MONITOR/'margin3000.json',CHECKPOINT))
    info=json.loads(pinned(TRIAL/'registration.json',REGISTRATION))
    require(prior['registration_sha256']==REGISTRATION and prior['through_tick']==END and
            info['stage']=='production','Unexpected checkpoint')
    build=BASE/'coupledBuild01'
    bundle=json.loads(pinned(build/'bundle.json',info['build']))
    require(bundle['dependencies']['models/materialflow/CPSWetRecovery.mo']==MODEL,'Unregistered drums')
    pinned(build/'CPSWetRecovery.mo',MODEL)
    source=TRIAL/'native.csv'
    witness=prior['source_prefixes']['native.csv']
    require(source.is_file() and not source.is_symlink(),'Missing direct capture')
    digest=hashlib.sha256()
    rows=[]
    with source.open('rb') as stream:
        header=stream.readline(65536)
        require(hashlib.sha256(header).hexdigest()==HEADER,'Unexpected channel contract')
        digest.update(header)
        names=header.decode('ascii').strip().split(',')
        indices={k:names.index(k) for k in KEYS}
        trip=names.index('rec.trip')
        for k in range(END+1):
            raw=stream.readline(65536)
            require(raw.endswith(b'\n'),'Incomplete prefix')
            digest.update(raw)
            if k<START:
                continue
            fields=raw.rstrip().split(b',')
            require(len(fields)==len(names) and fields[trip]==b'False','Invalid row or trip')
            rows.append({k:float(fields[i]) for k,i in indices.items()})
        require(dict(bytes=stream.tell(),sha256=digest.hexdigest())==witness,'Changed prefix or row count')
    return rows,witness


def quiet(rows,start=START,end=END):
    """Review every interval, not just the two terminal readings."""
    require(len(rows)==end-start+1 and len(rows)>1,'Wrong dwell length')
    for tick,z in enumerate(rows,start):
        require(all(math.isfinite(z[k]) for k in KEYS) and abs(z['time']-tick/10)<1e-7,
                'Invalid grid or reading at '+str(tick))
        require(all(z[k]==0. for k in ZERO),'Flow at '+str(tick))
        require(all(z[k]==rows[0][k] for k in FIXED),'Meter or transition changed at '+str(tick))
        for stem,(cap,heat,alias) in DRUMS.items():
            require(z[heat]==z[alias],'Heat alias differs at '+str(tick))
            require(700<z['rec.'+stem+'P']<50000 and MARGIN<z['rec.'+stem+'Vol']<cap-MARGIN
                    and z['rec.'+stem+'Total']>0,'Drum out of bounds at '+str(tick))
    return dict(ticks=len(rows),intervals=len(rows)-1,constant_meters={k:rows[0][k] for k in FIXED},
                zero_flows=list(ZERO),all_sampled_trips_clear=True,
                heat_aliases=[alias for _,_,alias in DRUMS.values()])


def reference():
    pinned(ROOT/'configs/modelica/phase_reference.lock',LOCK)
    versions={mod:version(mod) for mod in ('iapws','numpy','scipy')}
    require(versions==dict(iapws='1.5.5',numpy='2.4.6',scipy='1.17.1'),'Use phase_reference.lock')
    from iapws import IAPWS97
    from scipy.optimize import brentq
    pe=max(abs(float(IAPWS97(T=t,x=0).P)-p)/p for t,p in
           [(300.,.00353658941),(500.,2.63889776),(600.,12.3443146)])
    te=max(abs(float(IAPWS97(P=p,x=0).T)-t) for p,t in [(.1,372.755919),(1.,453.035632),(10.,584.149488)])
    require(pe<1e-8 and te<1e-6,'IF97 reference table error')

    @lru_cache(maxsize=512)
    def saturated(p):
        a,b=[IAPWS97(P=p/1e6,x=x) for x in (0,1)]
        require(abs(a.T-b.T)<1e-8,'Saturation temperature disagreement')
        return float(a.rho),float(b.rho),1000*float(a.u),1000*float(b.u),float(a.T)

    return saturated,brentq,dict(versions=versions,lock_sha256=LOCK,table35_relative=pe,table36_K=te)


def state(p,capacity,mass,saturation):
    """Algebraic mass closure at trial pressure eliminates liquid volume."""
    require(700.<p<50000. and math.isfinite(mass) and mass>0,'Pressure or mass outside envelope')
    rl,rv,ul,uv,t=saturation(p)
    require(all(map(math.isfinite,(rl,rv,ul,uv,t))) and rl>rv>0 and t>0,'Invalid saturation data')
    vl=(mass-capacity*rv)/(rl-rv)
    require(MARGIN<vl<capacity-MARGIN,'Insufficient liquid or vapor headroom')
    ml,mv=rl*vl,rv*(capacity-vl)
    metal=METAL_J_K*(t-REFERENCE_K)
    return dict(pressure_Pa=p,liquid_m3=vl,temperature_K=t,metal_J=metal,
                total_J=math.fsum([ml*ul,mv*uv,metal]),fluid_kg=ml+mv)


def inverse(capacity,mass,target,saturation,solver):
    """Search only the predeclared pressure envelope, without any reported p, V_l or T."""
    require(math.isfinite(target),'Nonfinite target')
    def defect(p):
        return state(p,capacity,mass,saturation)['total_J']-target
    lo,hi=BRACKET
    require(defect(lo)<0<defect(hi),'Unbracketed energy or pressure boundary')
    p=float(solver(defect,lo,hi,xtol=1e-10,rtol=1e-14,maxiter=80))
    solved=state(p,capacity,mass,saturation)
    solved.update(numerical_closure_J=solved['total_J']-target,numerical_closure_kg=solved['fluid_kg']-mass)
    require(abs(solved['numerical_closure_J'])<1e-7 and abs(solved['numerical_closure_kg'])<1e-12,
            'Unresolved inverse solution')
    return solved


def reconstruct(opening,stem,meter,saturation,solver):
    capacity,_,alias=DRUMS[stem]
    mass=opening['rec.'+stem+'Total']
    heat=meter-opening[alias]
    target=opening['rec.'+stem+'J']+heat
    solution=inverse(capacity,mass,target,saturation,solver)
    return dict(**solution,heat_J=heat,target_J=target,opening_mass_kg=mass)


def compare(estimate,observed,stem):
    prefix='rec.'+stem
    return dict(pressure_Pa=estimate['pressure_Pa']-observed[prefix+'P'],
                liquid_m3=estimate['liquid_m3']-observed[prefix+'Vol'],
                temperature_K=estimate['temperature_K']-observed[prefix+'T'],
                native_inventory_error_J=observed[prefix+'J']-estimate['target_J'],
                native_inventory_error_kg=observed[prefix+'Total']-estimate['opening_mass_kg'],
                numerical_closure_J=estimate['numerical_closure_J'],
                numerical_closure_kg=estimate['numerical_closure_kg'])


def analyze():
    rows,witness=recorded()
    no_flow=quiet(rows)
    sat,solver,metadata=reference()
    panels={}
    for stem,(capacity,heat,alias) in DRUMS.items():
        first=rows[0]
        pressure_checks=[state(BRACKET[0]+(BRACKET[1]-BRACKET[0])*i/64,
                               capacity,first['rec.'+stem+'Total'],sat)['total_J'] for i in range(65)]
        require(all(b>a for a,b in zip(pressure_checks,pressure_checks[1:])),
                'Nonmonotone sampled bracket')
        peaks={}
        snapshots=[]
        checksum=hashlib.sha256()
        for k,z in enumerate(rows,START):
            estimate=reconstruct(first,stem,z[alias],sat,solver)
            departures=compare(estimate,z,stem)
            for name,val in departures.items():
                if name not in peaks or abs(val)>abs(peaks[name]['signed_value']):
                    peaks[name]=dict(signed_value=val,tick=k)
            point=dict(tick=k,estimate=estimate,departures=departures)
            checksum.update((json.dumps(point,sort_keys=True,allow_nan=False)+'\n').encode())
            if k%100==0 or k in (28786,28787,28790,28791):
                snapshots.append(point)
        panels[stem]=dict(capacity_m3=capacity,opening_kg=first['rec.'+stem+'Total'],
                          opening_energy_J=first['rec.'+stem+'J'],opening_heat_J=first[alias],
                          meter=alias,bracket_energies_J=[pressure_checks[0],pressure_checks[-1]],
                          bracket_samples=len(pressure_checks),signed_absolute_peaks=peaks,
                          predicted_points=len(rows),all_predictions_sha256=checksum.hexdigest(),
                          selected=snapshots)
    return dict(version='wet.closed_dwell.flash.v1',reader_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                start_s=START/10,end_s=END/10,prefix=witness,monitor_sha256=CHECKPOINT,
                registration_sha256=REGISTRATION,model_sha256=MODEL,metal_J_per_K=METAL_J_K,
                reference_K=REFERENCE_K,pressure_bracket_Pa=BRACKET,liquid_margin_m3=MARGIN,
                reference=metadata,closed_dwell=no_flow,drums=panels,diagnostic_completed=True,
                conventions='Pressure, liquid volume and temperature use predicted minus recorded values. '
                            'Native inventory errors use recorded minus the imposed target. '
                            'Numerical closure is the solved inventory minus that target.',
                scope='Retrospective inverse consistency of two rigid equilibrium vessels. Opening inventories '
                      'and subsequent simulator heat meters are shared inputs. Algebraic closure is imposed. '
                      'Only the differences from native pressure, liquid volume and temperature test the '
                      'correspondence. No proof of actual process behavior, derivative accuracy, time-step '
                      'convergence, independent calorimetry or a repaired solver.',**LIMITS)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,help='Optional new JSON file under the independent monitor folder')
    args=parser.parse_args()
    try:
        result=analyze()
        raw=(json.dumps(result,indent=2,allow_nan=False)+'\n').encode()
        if args.output:
            require(args.output.resolve().parent==MONITOR.resolve() and args.output.suffix=='.json'
                    and not MONITOR.is_symlink() and not MONITOR.is_junction(),'Use a new monitor JSON')
            with args.output.open('xb') as f:
                f.write(raw)
            print(json.dumps(dict(sha256=hashlib.sha256(raw).hexdigest(),end={
                key:result['drums'][key]['selected'][-1]['departures'] for key in DRUMS},**LIMITS)))
        else:
            print(raw.decode(),end='')
        return 0
    except (ValueError,TypeError,IndexError,KeyError,ArithmeticError,ImportError,RuntimeError,OSError) as exc:
        print(json.dumps(dict(error=str(exc),diagnostic_completed=False,**LIMITS)))
        return 2


if __name__=='__main__':
    raise SystemExit(main())
