"""Read historical frozen phase and S1 channels offline. No simulator or controller calls."""
from pathlib import Path
import csv, hashlib, json, math, datetime
ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
P=ROOT/'outputs/processnet_phase_qualification_v1'
A=ROOT/'outputs/s1_speed_20261213/optimized/campaign/run02/attempt_1'
V=ROOT/'outputs/rq_hfix_20261204/dual_build_v2'
F=ROOT/'outputs/processnet_factory_recovery_v2/compiled_source/CPSProcess.mo'
Y=ROOT/'outputs/s1_diagnostics_20261220/long1.json'
D=ROOT/'docs/evidence/rq-hfix-20261130/dc1_audit_v1_readback.json'
def read(p):return json.loads(p.read_bytes())
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def check(test):
    if not test:raise ValueError('Unexpected historical evidence')
def stock(d):
    def amount(prefix, names):
        return sum(d[prefix+'.'+field+'.mass'] for field in names)
    supply=['raw','pump','header','bypass','suction']
    line=['mix1','mix2','reactor','receiver','buffer','waste']
    pump=['recirculation','circulation','equalizer','waterFeed','stockFeed','toReactor','toBuffer','toReceiver',
          'suction','toWaste','fillA','fillB']
    m=sum(v for k,v in d.items() if k.endswith('.mass'))
    t=sum(v for k,v in d.items() if k.endswith('.tracerMass'))
    result=dict(time_s=d['time'],process_kg=m,marker_kg=t,water_raw_kg=d['water.raw.mass'],stock_raw_kg=d['stock.raw.mass'],
                water_supply_kg=amount('water',supply),stock_supply_kg=amount('stock',supply),
                utility_water_kg=[d['hot.waterMass'],d['cold.waterMass']])
    for i in ('line[1]','line[2]'):
        result[i]=dict(tanks_kg=amount(i,line),retained_kg=amount(i,pump),meters={
            k:d[i+'.'+k+'.transferredMass'] for k in ('waterFeed','stockFeed','toWaste','fillA','fillB')},
            waste_kg=d[i+'.waste.mass'],receiver_kg=d[i+'.receiver.mass'],buffer_kg=d[i+'.buffer.mass'],
            head_kg=[d[i+'.fillA.mass'],d[i+'.fillB.mass']])
    check(abs(m-result['stock_supply_kg']-result['water_supply_kg']-
             sum(result[i]['tanks_kg']+result[i]['retained_kg'] for i in ('line[1]','line[2]')))<1e-8)
    return result
def main():
    plan=read(P/'plan.json')
    check(all(sha(P/'frozen_source'/name)==h for name,h in plan['source_hashes'].items()))
    check(sha(P/'ProcessNet.fmu')==plan['fmu_sha256'])
    legacy=P/'compiled_source/CPSProcess.mo'
    check(sha(legacy)==plan['source_hashes']['models/processnet/CPSProcess.mo'])
    def block(path):
        s=path.read_text()
        return s[s.index('  model VacuumConcentration'):s.index('  end ConcentratingNetwork;')+len('  end ConcentratingNetwork;')]
    check(block(legacy)==block(V/'CPSProcess.mo') and sha(F)==sha(V/'CPSProcess.mo'))
    builds={}
    for f in sorted(V.glob('*.mo')):
        same,=(ROOT/'models').rglob(f.name)
        check(sha(f)==sha(same))
        builds[same.relative_to(ROOT).as_posix()]=sha(f)
    phase=read(P/'active/result.json')['summary']['final_physical']
    columns=['phaseProductM','phaseProductTracer','phaseProductE','phaseM','phaseE','phaseTracer','phaseLiquidM',
             'phaseCondensateM','phaseCondM','phaseVapourM','phasePumpWork','phaseSteamM','phaseSteamE',
             'waterCumOutM[3]','waterCumOutE[3]','hotCumHeat[3]','coldCumHeat[3]']
    initial=read(P/'active/manifest.json')['phase_parameters']
    residual_m=phase['phaseM']+phase['phaseProductM']-initial['initial_total_mass_kg']-phase['waterCumOutM[3]']
    residual_e=phase['phaseE']+phase['phaseProductE']-initial['initial_energy_j']-phase['waterCumOutE[3]']-phase['hotCumHeat[3]']-phase['coldCumHeat[3]']-phase['phasePumpWork']
    check(abs(residual_m)<5e-5 and abs(residual_e)<100)
    sketch=dict(opening=initial,final={k:phase[k] for k in columns},residual_kg=residual_m,residual_j=residual_e,
                hypothetical_1ppm_input_mg=phase['waterCumOutM[3]'],
                hypothetical_1ppm_shortfall_against_export_mg=phase['phaseProductTracer']*1e6-phase['waterCumOutM[3]'])
    trace=A/'native_line/line_res.csv'
    samples=[]
    flows=['line[1].stockFeed.massFlow','line[2].stockFeed.massFlow',
           'line[1].toWaste.massFlow','line[2].toWaste.massFlow']
    periods={k:[] for k in flows}
    with trace.open('rb') as stream:
        raw_header=stream.readline()
        dig=hashlib.sha256(raw_header)
        header=raw_header.decode('ascii').strip().split(',')
        indices=[(k,header.index(k)) for k in flows]
        check(len(header)==388 and header[0]=='time')
        for n,line in enumerate(stream):
            dig.update(line)
            fields=line.rstrip().split(b',')
            check(len(fields)==len(header) and abs(float(fields[0])-n*.1)<1e-6)
            for name,i in indices:
                if float(fields[i])>1e-5:
                    active=periods[name]
                    if active and active[-1][-1]==n-1:
                        active[-1][-1]=n
                    else:active.append([n,n])
            if n in (0,29318,119014):
                samples.append(stock({k:float(v) for k,v in zip(header,fields) if v not in (b'True',b'False')}))
    check(n+1==119015)
    check(read(Y)['admitted'] is False)
    attempt=read(A.parent/'series.json')['attempts'][0]
    elapsed=(datetime.datetime.fromisoformat(attempt['finished_utc'])-datetime.datetime.fromisoformat(attempt['started_utc'])).total_seconds()
    active={k:[[l/10,h/10] for l,h in intervals] for k,intervals in periods.items()}
    dc=read(D)['recipe_outcome']
    result=dict(source_sha256={p.relative_to(ROOT).as_posix():sha(p) for p in
                [D,Y,A/'manifest.json',A.parent/'series.json',P/'plan.json',P/'active/result.json',P/'active/manifest.json',
                 P/'audit_v2.json',legacy,F,V/'manifest.json']},model_sources=builds,phase=sketch,
                project_phase_block_normalized_text_matches_legacy=True,phase_fmu_sha256=plan['fmu_sha256'],
                historical=dict(line_res_sha256=dig.hexdigest(),rows=n+1,columns=len(header),snapshots=samples,
                inclusive_active_intervals_s_over_1e_5_kg_s=active,wall_s=elapsed,admitted=False),
                separate_dc1_waste_kg=[d['steps'][1]['drained_to_waste_kg'] for d in dc.values()])
    with (HERE/'readback.json').open('x') as f:json.dump(result,f,indent=2,allow_nan=False)
    print(sha(HERE/'readback.json'))
if __name__=='__main__':
    main()
