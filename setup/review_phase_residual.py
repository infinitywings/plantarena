"""Reconstruct signed thermal defects in one bounded live05 record.

Use CPython 3.12 -I -S -B. Reads a pinned checkpoint from review_joint_margin,
the associated native.csv/progress prefixes and the coupled model metadata.
A successful diagnosis is never a passing grade for the underlying trial.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from xml.etree import ElementTree as ET


ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'outputs/plantarena_recovery_20261222'
MONITOR=BASE/'monitor'
REG='562c88441021ff0f04546acd77a5f1f9235751502e199104fe6a7c99106551c1'
REVIEWER='a467d30b37388e9df5b338fcc0196be13d4d8779f1f4c288b0ae07cec22454d5'
SNAPSHOT='51d4b11fb258766f29b6b2acaa8bc84512a375e9935384a372b86ab8291007eb'
ORIGINAL='40d8a479b20ed81a0bb9cd8f65011f215f2d9f0fbb0de73e3e1c806635209033'
RAW_H=104928.0675118963
PHASE=('rawKg','evapJ','condJ','lineJ','bJ','condensateJ','rejectJ','acceptedJ','shaftJ',
       'hotJ','coldJ','bColdJ','evaporatedJ','evapTotal','condTotal','vaporKg','condensateKg',
       'pumped[1]','pumped[2]','transfer','product','feed','purge','evapP','condP','evapVol','condVol',
       'evapT','condT','since','acceptedKg','rejectKg')
BOUNDARIES=('phase_J','whole_J')
SPLIT=('evap_before_liquid_out_J','cond_with_purge_J','liquid_path_J','shaft_J')
WITNESSES=('rawKg','pumped[1]','pumped[2]','vaporKg','evaporatedJ','condensateKg',
           'condensateJ','shaftJ','acceptedKg','rejectKg','feed','product','purge','transfer','since')
NO_CREDIT=dict(verified=False,admitted=False,formal_rank=None,whole_testbed_qualified=False)
# Retain named design edges and the first reported excessive residuals.
CUTS=(0,2000,2426,3500,5000,12000,15000,18000,19232,24000,28000,
      28310,28360,28650,28700,28786,28787,28791,29000,29500,30000)


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def exact(raw,pin):
    require(hashlib.sha256(raw).hexdigest()==pin,'Evidence digest mismatch')
    return raw


def pinned(path,pin):
    require(path.is_file() and not path.is_symlink(),'Missing or indirect '+path.name)
    return exact(path.read_bytes(),pin)


def project(columns):
    """Collect stores, outlet integrals, work and utilities from the observed contract."""
    groups={}
    for suffix,n in (('.energy',46),('.work',4),('.mechanicalExchange',44),
                     ('.storedEnergy',2),('.sourceHeat',2),('.ambientHeat',2),('.pumpWork',2)):
        names=[x for x in columns if x.startswith('wet.') and x.endswith(suffix)]
        require(len(names)==n,'Unexpected inventory '+suffix)
        groups[suffix]=names
    groups['out']=[x for x in columns if re.fullmatch(r'wet\.line\[[12]\]\.fill[AB]\.transferredEnthalpy',x)]
    require(len(groups['out'])==4,'Four head enthalpy meters required')
    names=['time','consumedEpoch','wet.stock.raw.mass','wet.admittedMass']+['rec.'+key for key in PHASE]
    names+=sum(groups.values(),[])
    require(len(columns)==618==len(set(columns)) and all(n in columns for n in names),'Wrong capture schema')
    return groups,{name:columns.index(name) for name in names}


def reservoir(z,groups):
    """Internal utility transfers cancel. Never add stock admission or jacket heat twice."""
    return math.fsum((1 if k in ('.energy','.storedEnergy','out') else -1)*z[n]
                     for k,names in groups.items() for n in names)


def terms(z,initial,wet_delta):
    """All changes from the observed opening. Bulk enthalpy is that of the raw supply.
    The separate sums below are not individual drum balances during liquid pumping.
    """
    def change(k):
        return z[k]-initial[k]
    evaporator=math.fsum([change('evapJ'),RAW_H*change('rawKg'),-change('hotJ'),change('evaporatedJ')])
    condenser=math.fsum([change('condJ'),change('condensateJ'),-change('coldJ'),-change('evaporatedJ')])
    path=math.fsum([change(k) for k in ('lineJ','bJ','rejectJ','acceptedJ')]+[-change('bColdJ')])
    shaft=change('shaftJ')
    inventory=math.fsum([change(k) for k in ('evapJ','condJ','lineJ','bJ','condensateJ','rejectJ')]
                        +[RAW_H*change('rawKg')])
    phase=math.fsum([inventory,change('acceptedJ'),-shaft,-change('hotJ'),-change('coldJ'),-change('bColdJ')])
    whole=math.fsum([wet_delta,inventory,-shaft])
    require(abs(math.fsum([evaporator,condenser,path,-shaft])-phase)<1e-7,'Split and total disagree')
    return dict(phase_J=phase,whole_J=whole,evap_before_liquid_out_J=evaporator,
                cond_with_purge_J=condenser,liquid_path_J=path,shaft_J=shaft,
                evaporator_kg=math.fsum(change(k) for k in ('evapTotal','rawKg','vaporKg','pumped[1]','pumped[2]')),
                condenser_kg=math.fsum([change('condTotal'),change('condensateKg'),-change('vaporKg')]))


def segment(start,end,rows):
    """A condenser-only witness needs motionless mass meters and no steam or liquid pump work."""
    require(0<=start<end<=len(rows)-1,'Invalid interval')
    a,b=rows[start],rows[end]
    duration=(end-start)/10
    change=lambda k:b[k]-a[k]
    values=rows[start:end+1]
    ranges={k:max(z[k] for z in values)-min(z[k] for z in values) for k in WITNESSES}
    quiet=all(value==0. for value in ranges.values()) and all(a[k]==0 for k in ('feed','product','purge','transfer'))
    phase=change('phase_J')
    drift=math.fsum([change('condJ'),-change('coldJ')])
    require(abs(change('whole_J')-phase-(change('nonphase_J')))<1e-7,'Whole sum')
    return dict(start_s=start/10,end_s=end/10,seconds=duration,phase_change_J=phase,
                whole_change_J=change('whole_J'),phase_mean_W=phase/duration,
                even_endpoint_J=math.fsum(rows[k]['phase_J']-rows[k-1]['phase_J']
                                          for k in range(start+1,end+1) if k%2==0),
                odd_endpoint_J=math.fsum(rows[k]['phase_J']-rows[k-1]['phase_J']
                                         for k in range(start+1,end+1) if k%2==1),
                changes={k:change(k) for k in (*SPLIT,'evaporator_kg','condenser_kg','condJ','coldJ',
                                                'condP','condT','evapP','evapT')},
                sampled_no_flow=quiet,witness_spans=ranges,raw_cond_dU_minus_Q_J=drift if quiet else None,
                other_phase_change_J=phase-drift if quiet else None)


def metadata():
    build=BASE/'coupledBuild01'
    registration=json.loads(pinned(BASE/'live05/registration.json',REG))
    cfg=json.loads(pinned(ROOT/'configs/design/recovery_wet_control_v1.json',registration['control']))
    require(cfg['gates']['energy_J']==2 and cfg['clock']['wet_s']==.1 and cfg['clock']['recovery_s']==.2,
            'Unexpected policy')
    bundle=json.loads(pinned(build/'bundle.json',registration['build']))
    manifest=json.loads(pinned(build/'manifest.json',bundle['artifacts']['manifest.json']))
    contract=json.loads(pinned(build/'contract.json',bundle['artifacts']['contract.json']))
    members={m['path']:m['sha256'] for m in manifest['runtime_members']}
    def source(name):
        return pinned(build/'runtime'/name,members[name])
    info='CPSRecoveredPlant.Coupled_info.json'
    init='CPSRecoveredPlant.Coupled_init.xml'
    content=json.loads(source(info))
    xml=ET.fromstring(source(init))
    variables=content['variables']
    keep=['rec.'+part+'.'+field for part in ('cond','evap') for field in ('V_l','p','m','U')]
    keep+=['rec.coldJ','rec.hotJ','rec.evaporatedJ']
    kinds={k:dict(kind=variables[k]['kind']) for k in keep}
    for item in xml.iter('ScalarVariable'):
        key=item.get('name')
        if key in kinds:
            real=item.find('Real')
            kinds[key]['nominal']=float(real.get('nominal')) if real.get('useNominal')=='true' else None
    require(all('nominal' in item for item in kinds.values()),'Missing state declarations')
    equations={}
    for q in content['equations']:
        if q.get('section')=='regular' and q.get('eqIndex') in (18184,18187,18241,18243,18251,18252,18253):
            equations[str(q['eqIndex'])]=dict(defines=q.get('defines',[]),equation=q['equation'])
    require(len(equations)==7,'Missing compiled balance equations')
    solver=xml.find('DefaultExperiment')
    return cfg,contract['spec']['read_channels'],dict(model=manifest['model'],compiler=manifest['compiler'],
           declared_solver=manifest['requested_solver'],tolerance=solver.get('tolerance'),step=solver.get('stepSize'),
           kinds=kinds,cond_equations=equations,hashes={k:members[k] for k in (info,init)})


def read_inputs(end,columns,witness):
    trial=BASE/'live05'
    def record(stream,hashing):
        raw=stream.readline(65536)
        require(raw.endswith(b'\n'),'Truncated prefix')
        hashing.update(raw)
        return raw
    digests=witness['source_prefixes']
    groups,selected=project(columns)
    rows=[]
    movements=[]
    require(all(not (trial/name).is_symlink() for name in ('native.csv','progress.jsonl')),'Indirect stream')
    with (trial/'native.csv').open('rb') as source,(trial/'progress.jsonl').open('rb') as marks:
        wet,progress=hashlib.sha256(),hashlib.sha256()
        require(record(source,wet).decode('ascii').strip().split(',')==columns,'Header changed')
        for k in range(end+1):
            raw=record(source,wet).split(b',')
            require(len(raw)==len(columns),'Changed record width')
            z={name:float(raw[i]) for name,i in selected.items()}
            require(all(map(math.isfinite,z.values())) and abs(k/10-z['time'])<1e-7,'Invalid physical grid')
            if not k%100:
                point=json.loads(record(marks,progress))
                require(point['tick']==k and all(point[key]==z[n] for key,n in
                        [('pressure','rec.evapP'),('rework_kg','rec.rawKg'),('epoch','consumedEpoch'),
                         ('stock_kg','wet.stock.raw.mass'),('admitted_kg','wet.admittedMass')]),'Checkpoint disagreement')
            row={n:z['rec.'+n] for n in PHASE}
            other=reservoir(z,groups)
            if not k:
                initial=row.copy()
                initial_other=other
                require(abs(initial['rawKg']-8)<1e-8 and abs(initial['evapJ']-308485.5181872741)<1e-6 and
                        abs(initial['condJ']-278963.1803629891)<1e-6,'Different opening')
            row.update(terms(row,initial,other-initial_other))
            row.update(second=k/10,nonphase_J=row['whole_J']-row['phase_J'],epoch=z['consumedEpoch'])
            if not k or row['since']!=rows[-1]['since']:
                movements.append(dict(first_grid_s=k/10,reported_since_s=row['since']))
            rows.append(row)
        for name,stream,h in (('native.csv',source,wet),('progress.jsonl',marks,progress)):
            require(dict(sha256=h.hexdigest(),bytes=stream.tell())==digests[name],'Prefix mismatch '+name)
    return rows,movements


def crossing(rows,key,limit):
    peak=max(range(len(rows)),key=lambda t:abs(rows[t][key]))
    first=next((t for t,r in enumerate(rows) if abs(r[key])>limit),None)
    return dict(peak_tick=peak,peak_signed_J=rows[peak][key],first_tick=first,
                before_J=rows[first-1][key] if first else None,
                first_J=None if first is None else rows[first][key],
                exceeded_samples=sum(abs(r[key])>limit for r in rows))


def if97_readback(rows,cuts,everywhere=False):
    from importlib.metadata import version
    from iapws import IAPWS97
    versions={n:version(n) for n in ('iapws','numpy','scipy')}
    require(versions=={'iapws':'1.5.5','numpy':'2.4.6','scipy':'1.17.1'},'Use the phase_reference.lock environment')
    p_err=max(abs(float(IAPWS97(T=t,x=0).P)-p)/p for t,p in
              [(300.,.00353658941),(500.,2.63889776),(600.,12.3443146)])
    t_err=max(abs(float(IAPWS97(P=p,x=0).T)-t) for p,t in
              [(.1,372.755919),(1.,453.035632),(10.,584.149488)])
    require(p_err<1e-8 and t_err<1e-6,'IF97 table disagreement')
    chosen=set(cuts)
    chosen.update(range(0,len(rows),1 if everywhere else 10))
    chosen.update(range(28300,min(len(rows),30001)))
    peaks={}
    selected={}
    first=None
    initial=rows[0]
    for k in sorted(chosen):
        z=rows[k]
        errors={}
        for stem,capacity in [('evap',.005),('cond',.010)]:
            p,vl=z[stem+'P'],z[stem+'Vol']
            require(700<p<50000 and 0<vl<capacity,'Invalid phase point')
            liquid,vapor=[IAPWS97(P=p*1e-6,x=x) for x in (0,1)]
            ml=vl*float(liquid.rho)
            mv=(capacity-vl)*float(vapor.rho)
            temperature=float(liquid.T)
            energy=1000*(ml*float(liquid.u)+mv*float(vapor.u))+1000*(temperature-273.15)
            errors.update({stem+'_K':temperature-z[stem+'T'],stem+'_kg':ml+mv-z[stem+'Total'],
                           stem+'_J':energy-z[stem+'J']})
        if k==0:
            initial=errors.copy()
        correction=math.fsum(errors[a+'_J']-initial[a+'_J'] for a in ('evap','cond'))
        errors['phase_correction_J']=correction
        for key,value in errors.items():
            require(math.isfinite(value),'Nonfinite reference result')
            if key not in peaks or abs(value)>abs(peaks[key]['signed_error']):
                peaks[key]=dict(signed_error=value,tick=k)
        if first is None and abs(z['phase_J']+correction)>2:
            first=k
        if k in cuts:
            selected[str(k)]=dict(**errors,independent_phase_J=z['phase_J']+correction,
                                  independent_whole_J=z['whole_J']+correction)
    return dict(versions=versions,table35_relative=p_err,table36_K=t_err,points=len(chosen),
                first_sampled_phase_exceedance_tick=first,sampled_errors=selected,peaks=peaks,
                grid='every wet grid row' if everywhere else 'every second plus named edges and 2830 to 3000 s every 100 ms',
                scope='Pointwise saturation and stored fluid plus metal, evaluated at recorded p and V_l. '
                      'This cannot validate time integration, property derivatives or unrecorded interior states.')


def diagnose(name='margin3000.json',pin=SNAPSHOT,properties=False,everywhere=False):
    require(re.fullmatch(r'[a-zA-Z0-9_-]+\.json',name),'Use a monitor basename')
    snapshot=json.loads(pinned(MONITOR/name,pin))
    require(snapshot['registration_sha256']==REG and snapshot['reader_sha256']==REVIEWER
            and snapshot['balance_sha256']==ORIGINAL,'Unexpected monitor')
    end=snapshot['through_tick']
    require(type(end) is int and 0<end<=115000 and end%100==0,'Invalid checkpoint')
    cfg,columns,model=metadata()
    limit=cfg['gates']['energy_J']
    rows,moves=read_inputs(end,columns,snapshot)
    results={key:crossing(rows,key,limit) for key in BOUNDARIES}
    for key,data in results.items():
        field=key.replace('_J','_energy_J')
        prior=snapshot['energy'][field]
        first=next((p for p in snapshot['balance_failures'] if p['check']==field),None)
        require(abs(prior['peak_J']-abs(data['peak_signed_J']))<1e-7 and
                (first is None and data['first_tick'] is None or first is not None and
                 first['sample']==data['first_tick'] and abs(first['residual']-data['first_J'])<1e-7),
                'Independent sum disagrees with prior energy witness')
    cuts=sorted({k for k in CUTS if k<end}|{end})
    inspect=sorted(set(cuts)|{k for k in range(28783,28796) if k<=end})
    intervals=list(zip(cuts,cuts[1:]))
    for edge in [(0,5000),(28700,30000)]:
        if edge[1]<=end:
            intervals.append(edge)
    report=dict(version='wet.phase.signed_residual.v1',diagnosis_complete=True,
                reader_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                monitor_sha256=pin,registration_sha256=REG,source_prefixes=snapshot['source_prefixes'],
                through_s=end/10,energy_limit_J=limit,opening_raw_h_J_per_kg=RAW_H,
                boundaries=results,model=model,phase_transition_indicators=moves,
                intervals=[segment(a,b,rows) for a,b in intervals],
                endpoint_rows=[rows[k] for k in inspect],
                if97=if97_readback(rows,inspect,everywhere) if properties or everywhere else None,
                scope='Signed residuals from observed opening. Existing gates unchanged. Evaporation and line '
                      'subtotals exchange unmetered liquid enthalpy. Pump work is a combined ledger. Only the '
                      'sum is an unconditional phase residual. A quiet condenser difference requires constant '
                      'steam and withdrawal meters. Odd/even increments are descriptive, not an attribution to '
                      'solver restarts. No thermal, recipe, custody or terminal qualification.',**NO_CREDIT)
    return report


def main():
    cmd=argparse.ArgumentParser(description=__doc__)
    cmd.add_argument('--checkpoint',default='margin3000.json')
    cmd.add_argument('--sha256',default=SNAPSHOT)
    cmd.add_argument('--if97',action='store_true',help='Read back saturated properties with the pinned iapws environment')
    cmd.add_argument('--if97-all',action='store_true',help='Read back properties every 100 ms')
    cmd.add_argument('--output',type=Path,help='Optional new JSON file in the independent monitor directory')
    args=cmd.parse_args()
    try:
        data=diagnose(args.checkpoint,args.sha256,args.if97,args.if97_all)
        raw=(json.dumps(data,indent=2,allow_nan=False)+'\n').encode()
        if args.output:
            require(args.output.resolve().parent==MONITOR.resolve() and args.output.suffix=='.json'
                    and not MONITOR.is_symlink() and not MONITOR.is_junction(),'Use an independent monitor JSON')
            with args.output.open('xb') as stream:
                stream.write(raw)
            print(json.dumps(dict(sha256=hashlib.sha256(raw).hexdigest(),boundaries=data['boundaries'],
                                  properties=data['if97']['points'] if data['if97'] else None,**NO_CREDIT)))
        else:
            print(raw.decode(),end='')
        return 0
    except (ArithmeticError,OSError,KeyError,TypeError,ValueError,IndexError,ImportError) as exc:
        print(json.dumps(dict(error=str(exc),diagnosis_complete=False,**NO_CREDIT)))
        return 2


if __name__=='__main__':
    raise SystemExit(main())
