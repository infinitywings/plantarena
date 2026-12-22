"""Reconstruct the wet energy failure using only the sealed live05 4,010 s grid.

Run CPython 3.12 -I -S -B. Every transfer plane is the downstream meter.
Each zone includes the retained pipes on its outlets. No upstream valve flux
or flow between meter readings is inferred. No simulated controller is run.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
EVIDENCE=ROOT/'docs/evidence/plantarena-recovery-20261222/joint'
PRIOR='18442b772ed4774e45410d251312cea6048cc76ac29289d5da62ef75d6bdd968'
CONTROL='04a8a9dc06316a85e4a6c494e2d0356adc510987de97cfb2bdecce9dcb3d089c'
PARTS=(('shared.zip','instruments.csv',
        '67bb04d965a65161f873ffb572b9e806bcd809a4500a07ca61fc1c5cadf1e76b',80179934),
       ('live05/rows12001-40100.zip','rows12001-40100.csv',
        '0a693a884585a386f3545f4fd5a4fdcd24204f8c0b124fa55d11f163e2bb90ae',206075189))
FULL='f4ab83c24ec6b15a5b66ad0fb930b715040bf8685803a98624a2b411c11bcccf'
COMPILED='9cc5f3cd8c8be6a1b61e9c6dcc780fbf95381ece0d6656fdadc632adefcd113f'
# Pin reviewed source contracts used to place each crossing, with normalized newlines.
TEMPLATES={
    'CPSWetSmoothCheck':'a727d7e04533ac35d6d1a7c14718f439a4d6c59a7d878466018d1008a51be9bb',
    'CPSWetProduction':'3b544a0a1dd6471cc0471ca4ec843a39bdd66c357ef9b4f4263b75edb0d85d48',
    'CPSWetThermal':'773dbba8d11cc721a07e61f36d372275ba406461eda4601b407305301080526e',
    'CPSWetBuildings':'8200694e444078bd8491b7164362d6e1c9f776feb24807f4beae26ab28d665b1',
    'CPSWetMaterial':'306062a543a99f13e41916844a95651d4b893a6a75c41d696e94d12fda110917'}
LANES=('wet.line[1].','wet.line[2].')
KEYS=('water','stock','prepare1','reactor1','buffer1','receiver1','waste1',
      'prepare2','reactor2','buffer2','receiver2','waste2')
PUMPS=('pump','recirculation')
HEADS=[p+k for p in LANES for k in ('fillA','fillB')]
WITNESS=(0,30000,32900,33400,33544,33689,33989,34140,34198,34199,34200,35000,36000,37000,37489,37500,39028,40100)
LIMITS=dict(verified=False,admitted=False,whole_testbed_qualified=False,formal_rank=None)
# LinearWater_pT_Ambient at the fixed atmospheric vessel pressure. Compiled
# equations 17582-94 and 17599-17608 for A, 17179-91 and 17196-17205 for B.
RHO=997.0480319717385
SLOPE=RHO*2.571314017648316e-4
D0=RHO*(1-1325*4.5154260364919865e-10)
CP=4181.885502948851
H0=104929.29464256502-1325*9.260700016004721e-4
AREA={'buffer':.03,'receiver':.05}


def require(ok,message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def sources():
    for name,pin in TEMPLATES.items():
        path=ROOT/'models/materialflow'/(name+'.mo')
        require(not path.is_symlink() and sha(path.read_bytes().replace(b'\r\n',b'\n'))==pin,'Template '+name)
    config=(ROOT/'configs/design/recovery_wet_control_v1.json').read_bytes()
    require(CONTROL in (sha(config),sha(config.replace(b'\r\n',b'\n'))),'Policy changed')
    prior=(EVIDENCE/'live05/live05-prefix06.json').read_bytes()
    require(sha(prior)==PRIOR,'Changed checkpoint')
    return json.loads(config)['gates'],json.loads(prior)


def records():
    for path,member,digest,length in PARTS:
        source=EVIDENCE/path
        require(source.is_file() and not source.is_symlink(),'Missing archive')
        with source.open('rb') as f:
            require(hashlib.file_digest(f,'sha256').hexdigest()==digest,'Changed archive')
            f.seek(0)
            with zipfile.ZipFile(f) as z:
                require(z.namelist().count(member)==1 and z.getinfo(member).file_size==length,'Changed member')
                with z.open(member) as stream:
                    for raw in stream:
                        require(raw.endswith(b'\r\n') and len(raw)<65536,'Incomplete row')
                        yield raw


def zones():
    """Assign the pipe before each measured check outlet to its upstream store."""
    result={}
    for supply in ('water','stock'):
        common=['wet.'+supply+'.'+x for x in ('raw','suction','pump','header','bypass')]
        branches=[p+supply+'Feed' for p in LANES]
        result[supply]=dict(stores=common+branches,inlets=[],outlets=branches,heat=[])
    for i,p in enumerate(LANES,1):
        for name,stores,inputs,outputs in (
            ('prepare',('mix1','mix2','suction','recirculation','circulation','equalizer','toReactor'),
             ('waterFeed','stockFeed'),('toReactor',)),
            ('reactor',('reactor','toBuffer','toWaste'),('toReactor',),('toBuffer','toWaste')),
            ('buffer',('buffer','toReceiver'),('toBuffer',),('toReceiver',)),
            ('receiver',('receiver','fillA','fillB'),('toReceiver',),('fillA','fillB')),
            ('waste',('waste',),('toWaste',),())):
            heat=[f'wet.{kind}.deliveredHeat[{i}]' for kind in ('hot','cold')] if name=='reactor' else []
            result[name+str(i)]=dict(stores=[p+x for x in stores],inlets=[p+x for x in inputs],
                                     outlets=[p+x for x in outputs],heat=heat)
    return result


def validate(graph,columns):
    def gather(field):
        return [key for zone in graph.values() for key in zone[field]]
    def observed(suffix):
        return [name.removesuffix(suffix) for name in columns if name.startswith('wet.') and name.endswith(suffix)]
    stores=gather('stores')
    require(tuple(graph)==KEYS and len(stores)==len(set(stores))==46 and
            sorted(stores)==sorted(observed('.mass'))==sorted(observed('.energy')),'Wet stores')
    require(sorted(gather('inlets')+HEADS)==sorted(gather('outlets'))==
            sorted(observed('.transferredMass'))==sorted(observed('.transferredEnthalpy')),'Meter pairing')
    mech=[s for s in observed('.mechanicalExchange') if s not in ('wet.hot','wet.cold')]
    require(sorted(stores)==sorted(mech+observed('.work')),'Wet mechanical and pump scopes')
    require(sorted(gather('heat'))==sorted(n for n in columns if n.startswith('wet.') and '.deliveredHeat[' in n),
            'Jacket heat scope')


def paths(zone,stock=False):
    return dict(stored_J=[s+'.energy' for s in zone['stores']],stored_kg=[s+'.mass' for s in zone['stores']],
                work_J=[s+'.work' for s in zone['stores'] if s.endswith(PUMPS)],
                mechanical_J=[s+'.mechanicalExchange' for s in zone['stores'] if not s.endswith(PUMPS)],
                heat_J=zone['heat'],
                inlet_J=[s+'.transferredEnthalpy' for s in zone['inlets']]+(['wet.admittedEnthalpy'] if stock else []),
                inlet_kg=[s+'.transferredMass' for s in zone['inlets']]+(['wet.admittedMass'] if stock else []),
                outlet_J=[s+'.transferredEnthalpy' for s in zone['outlets']],
                outlet_kg=[s+'.transferredMass' for s in zone['outlets']])


def ledger(row,opening,channels):
    d={k:math.fsum(row[x]-opening[x] for x in names) for k,names in channels.items()}
    d['J']=math.fsum([d['stored_J'],d['outlet_J'],-d['inlet_J'],-d['heat_J'],-d['work_J'],-d['mechanical_J']])
    d['kg']=math.fsum([d['stored_kg'],d['outlet_kg'],-d['inlet_kg']])
    return d


def tank(volume,mass):
    """Reconstruct the equation of state, without assuming temperature was measured."""
    require(volume>0 and mass>0,'Invalid vessel state')
    density=mass/volume
    T=298.15+(D0-density)/SLOPE
    h=H0+CP*(T-298.15)
    return dict(rho=density,derived_K=T,U=mass*h-100000.*volume,V=volume)


def curvature(a,b):
    """Directional midpoint curvature of m=V*rho and U=V*(rho*h(rho)-p).
    Ratio has units J/kg. It describes coordinates, not transported enthalpy.
    """
    dv=b['V']-a['V']
    dr=b['rho']-a['rho']
    hm=2*dv*dr
    if hm==0.:
        return None
    coefficient=CP/SLOPE
    hu=(H0+coefficient*(D0-a['rho']-b['rho']))*hm-coefficient*(a['V']+b['V'])*dr**2
    return hu/hm


def block(prefix,kind):
    """A closed transfer command and stationary hose observations bound the subwindow."""
    outlets=['toReceiver'] if kind=='buffer' else ['fillA','fillB']
    activation=['effective[6]'] if kind=='buffer' else ['effectiveFillA','effectiveFillB',
                                                'fillA.drive.position','fillB.drive.position']
    tags=('energy','mass','mechanicalExchange','transferredMass','transferredEnthalpy','massFlow')
    return [prefix+x for x in activation]+[prefix+x+'.'+t for x in outlets for t in tags]


class ClosedExit:
    """Before the first outlet request, report the tank and its outlet observations separately.
    End the witness on the first nonzero request, movement, or change in outlet stores.
    """
    def __init__(self,kind,i):
        self.kind=kind
        self.p=LANES[i-1]
        self.key=self.p+kind+'.'
        self.names=block(self.p,kind)
        self.channels=paths(dict(stores=[self.p+kind],inlets=[self.p+('toBuffer' if kind=='buffer' else 'toReceiver')],
                                 outlets=[],heat=[]))
        self.result=dict(apparent_until_s=None,first_outlet_change=None,latest=None,
                         peak_state_reconstruction_J=0.,signed_peak=None,examples=[])
        self.previous=None

    def add(self,k,z,opening):
        v=tank(AREA[self.kind]*z[self.key+'level'],z[self.key+'mass'])
        d=self.result
        d['peak_state_reconstruction_J']=max(d['peak_state_reconstruction_J'],abs(v['U']-z[self.key+'energy']))
        if d['first_outlet_change'] is not None:
            return
        changed=[key for key in self.names if z[key]!=opening[key]]
        if changed:
            d['first_outlet_change']=dict(tick=k,fields=changed)
            return
        if not k:
            require(all(z[key]==0. for key in self.names if not key.endswith(('.mass','.energy'))),
                    'Initial outlet not quiescent')
        here=ledger(z,opening,self.channels)
        point=dict(tick=k,apparent_J=here['J'],apparent_kg=here['kg'],level_m=z[self.key+'level'],
                   derived_K=v['derived_K'],mechanical_J=here['mechanical_J'],
                   inlet_J=here['inlet_J'],inlet_kg=here['inlet_kg'])
        if self.previous and k in WITNESS:
            pv,prev=self.previous
            dm=here['kg']-prev['kg']
            de=here['J']-prev['J']
            point.update(increment_J=de,increment_kg=dm,
                         increment_J_per_kg=de/dm if abs(dm)>1e-12 else None,
                         curvature_J_per_kg=curvature(pv,v))
        self.previous=(v,here)
        if k in WITNESS and here['inlet_kg']>0.:
            d['examples'].append(point)
        if d['signed_peak'] is None or abs(here['J'])>abs(d['signed_peak']['apparent_J']):
            d['signed_peak']=point
        d['latest']=point
        d['apparent_until_s']=k/10


def direct(columns):
    """Second whole wet sum based only on stores and external boundaries."""
    def ending(suffix):
        return [x for x in columns if x.startswith('wet.') and x.endswith(suffix)]
    return dict(stored_J=ending('.energy'),stored_kg=ending('.mass'),work_J=ending('.work'),
                mechanical_J=[x for x in ending('.mechanicalExchange') if x not in
                              ('wet.hot.mechanicalExchange','wet.cold.mechanicalExchange')],
                heat_J=[n for n in columns if n.startswith('wet.') and '.deliveredHeat[' in n],
                inlet_J=['wet.admittedEnthalpy'],inlet_kg=['wet.admittedMass'],
                outlet_J=[x+'.transferredEnthalpy' for x in HEADS],outlet_kg=[x+'.transferredMass' for x in HEADS])


REGIONS=('evapJ','condJ','bJ','lineJ','condensateJ','rejectJ')
PHASE=['rec.'+x for x in (*REGIONS,'rawKg','shaftJ','acceptedJ','hotJ','coldJ','bColdJ')]
UTILITY=['wet.'+branch+'.'+key for branch in ('cold','hot') for key in
         ('storedEnergy','mechanicalExchange','ambientHeat','sourceHeat','pumpWork')]


def context(z,opening,wet):
    def change(n):
        return z[n]-opening[n]
    inventory=math.fsum([change('rec.'+s) for s in REGIONS]+
                        [104928.0675118963*change('rec.rawKg'),-change('rec.shaftJ')])
    phase=math.fsum([inventory,change('rec.acceptedJ'),-change('rec.hotJ'),-change('rec.coldJ'),
                     -change('rec.bColdJ')])
    utility=math.fsum((1 if n.endswith('.storedEnergy') else -1)*change(n) for n in UTILITY)
    total=math.fsum([inventory,utility,wet['stored_J'],wet['outlet_J'],-wet['work_J'],-wet['mechanical_J']])
    return dict(wet_J=wet['J'],phase_J=phase,whole_J=total,
                utility_plus_junction_J=total-wet['J']-phase)


def inspect():
    gates,prior=sources()
    stream=records()
    header=next(stream)
    h=hashlib.sha256(header)
    columns=next(csv.reader([header.decode('ascii')]))
    require(len(columns)==len(set(columns))==618,'Changed capture width')
    graph=zones()
    validate(graph,columns)
    metered={name:paths(zone,name=='stock') for name,zone in graph.items()}
    all_wet=direct(columns)
    tanks={kind+str(i):ClosedExit(kind,i) for i in (1,2) for kind in AREA}
    required=set(['time',*PHASE,*UTILITY])
    for group in [all_wet,*metered.values()]:
        for names in group.values():
            required.update(names)
    for vessel in tanks.values():
        required.update(vessel.names)
        required.add(vessel.key+'level')
    select={key:columns.index(key) for key in sorted(required)}
    peaks={}
    first={}
    snapshots=[]
    largest={}
    sum_discrepancy={'J':0.,'kg':0.}
    count=0
    for k,raw in enumerate(stream):
        count+=1
        h.update(raw)
        fields=raw.split(b',')
        require(len(fields)==len(columns),'Changed row width')
        z={key:float(fields[j]) for key,j in select.items()}
        require(all(map(math.isfinite,z.values())) and abs(z['time']-k/10)<gates['clock_s'],'Invalid row')
        if not k:
            opening=z
        wet=ledger(z,opening,all_wet)
        parts={key:ledger(z,opening,names) for key,names in metered.items()}
        values=context(z,opening,wet)
        for key,v in values.items():
            if key not in peaks or abs(v)>abs(peaks[key]['value']):
                peaks[key]=dict(value=v,tick=k)
            if abs(v)>gates['energy_J']:
                first.setdefault(key,dict(tick=k,value=v))
        for key,x in parts.items():
            if key not in largest or abs(x['J'])>abs(largest[key]['J']):
                largest[key]=dict(tick=k,**x)
        for name,vessel in tanks.items():
            vessel.add(k,z,opening)
        for field,bound in (('J',1e-7),('kg',1e-11)):
            err=abs(math.fsum(x[field] for x in parts.values())-wet[field])
            require(err<bound,'Overlapping or unpaired internal crossing')
            sum_discrepancy[field]=max(sum_discrepancy[field],err)
        if k in WITNESS:
            downstream=math.fsum(v['J'] for key,v in parts.items() if key.startswith(('buffer','receiver')))
            snapshots.append(dict(tick=k,wet=wet,totals=values,downstream_J=downstream,
                                  other_wet_J=wet['J']-downstream,zones=parts))
    require(h.hexdigest()==FULL==prior['source_prefixes']['native.csv']['sha256'] and count==40101,
            'Changed checkpoint')
    require(set(first)=={'phase_J','whole_J','wet_J'} and len(prior['balance']['failures'])==3,
            'Failure categories differ')
    for item in prior['balance']['failures']:
        name=item['check'].replace('_energy_J','_J')
        require(first[name]['tick']==item['sample'] and abs(first[name]['value']-item['residual'])<1e-7 and
                abs(abs(peaks[name]['value'])-prior['balance']['peaks'][item['check']])<1e-7,'Different readback')
    return dict(version='wet.release.localization.v1',reader_sha256=sha(Path(__file__).read_bytes()),
                checkpoint_sha256=PRIOR,native_sha256=FULL,control_sha256=CONTROL,
                rows=count,gates_J=gates['energy_J'],first_excess=first,signed_extrema=peaks,
                zone_extrema=largest,maximum_partition_difference=sum_discrepancy,topology=graph,
                records=snapshots,unchanged_outlet_windows={key:t.result for key,t in tanks.items()},
                template_sources=TEMPLATES,compiled_metadata_reference_sha256=COMPILED,
                conventions='Storage change plus downstream crossings minus upstream crossings, heat, '
                            'mechanical work and pump work. Each hose belongs upstream of its downstream meter. '
                            'Vessel-only readings end at the first detectable outlet change, even numerical noise. '
                            'Derived temperatures and curvature use the recorded level and mass with the pinned '
                            'atmospheric linear-water equations. Increment ratios below 1e-12 kg are omitted.',
                scope='Reproduced failures only. Flow at valve inlets was unmetered. No such flux was reconstructed. '
                      'Stationary outlet observations do not exclude motion between samples. A shared error '
                      'direction can motivate a state selection test but cannot identify a solver defect. '
                      'No production, throughput, filling or terminal qualification.',**LIMITS)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,help='Optional new JSON file outside the acquisition')
    args=parser.parse_args()
    try:
        data=inspect()
        raw=(json.dumps(data,indent=2,allow_nan=False)+'\n').encode()
        if args.output:
            monitor=ROOT/'outputs/plantarena_recovery_20261222/monitor'
            require(args.output.resolve().parent==monitor.resolve() and args.output.suffix=='.json' and
                    not monitor.is_symlink() and not monitor.is_junction(),'Use a new monitor JSON')
            with args.output.open('xb') as f:
                f.write(raw)
            print(json.dumps(dict(sha256=sha(raw),rows=data['rows'],first_excess=data['first_excess'],
                                  partition=data['maximum_partition_difference'],**LIMITS)))
        else:
            print(raw.decode(),end='')
        return 0
    except (ValueError,TypeError,ArithmeticError,KeyError,IndexError,OSError,zipfile.BadZipFile) as err:
        print(json.dumps(dict(error=str(err),**LIMITS)))
        return 2


if __name__=='__main__':
    raise SystemExit(main())
