"""Read-only diagnosis of a one-tick upstream reserve reversal. Standard library only."""
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import sys

HOME=Path(__file__).resolve().parent
ROOT=HOME.parents[2]
STUDY=HOME.parent/'comparison01/translated'
PLANT=ROOT/'outputs/plantarena_plc_20261221'
TARGET='upstream/capacity_m3_8/pair/case'
RECEIPT='3364771fb203d1a2bea93db191504d05bee7537105166aefea3bcee50b96082d'
BINARY='3f795308e3b0b0d738eba8779ad674ca6d3939c2ba8c0dc5e09bdb6ff4b8d55b'
ENGINE='2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
PRIOR='4ac4a46f423ef34b1113d9ccca2aa59ae33380c038841c10fbc3bdd92b7d6ba9'
PREVIOUS='c3d97a43ada6d60c10ed16ee24c7fb1d4297e9aead2f87d6ee02f55fe31e6587'
CODE={
    'input1.c':'5bc0c914069a3b0c9f88159e8bca5564d02f5f222a9646f19dc7658874cb7a97',
    'types.h':'6b4b1c0c82bd0692e3a27757aac8d5af93bbe952d67fb46827719f6977ee7a8f',
    'hydstatus.c':'0bb5faeb4a30e53d40992a8807e10773bc43e4da05fdd1aa4bd36bb9f1111a2f',
    'hydsolver.c':'5dd94bfc3e755629f2511adc53011285316691adf5daf0d3c9fcaec8a4273950',
    'output.c':'4ae3955b3d194f786ac6a5ca39cd8302deec8375ca28f84aa9e97cf454742ca5',
}
NODES=('PUMP_OUT','MANIFOLD','CUSTOMER','ENTRY','SOURCE','RESERVE','BUFFER')
LINKS=('FILTER','OUTLET','RESERVE_PIPE','RETURN','BUFFER_PIPE','CV_IN','PUMP')
GUARDED=(2,3,5,6)
TOL=1e-8
ROW=struct.Struct('<84f')


def require(ok,why):
    if not ok:
        raise ValueError(why)


def sha(p):
    with p.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def load(p):
    return json.loads(p.read_bytes())


def baseline():
    pin=STUDY/'receipt.json'
    require(sha(pin)==RECEIPT,'Receipt drift')
    entries=load(pin)
    files={p.relative_to(STUDY).as_posix():sha(p) for p in STUDY.rglob('*') if p.is_file() and p!=pin}
    require(files==entries and len(entries)==140,'Study changed')
    report=load(STUDY/'results.json')
    require(report['status']=='withheld' and report['completed']==5 and report['scheduled']==6 and
            not report['comparison_available'] and not report['admitted'] and report['formal_rank'] is None,
            'Verdict changed')
    result,=[c for c in report['cells'] if c['status']=='withheld']
    require(result['join']=='upstream' and result['key']=='capacity_m3_8' and
            result['reasons']['case']=={'producer':[],'reader':['BACKFLOW']} and result['decisions']==0,
            'Different incident')
    source=STUDY/TARGET
    metadata=load(source.parent/'backend.json')['case']
    require(metadata['engine_sha256']==ENGINE==sha(PLANT/'limit01/original_23.dll') and
            metadata['files']['hydraulic.bin']==BINARY==sha(source/'hydraulic.bin') and
            metadata['admissible_for_scoring'] and metadata['standby'] and metadata['demand_lps']=='4.137' and
            metadata['capacity_m3']==8 and not (source/'scores.json').exists(),'Wrong calculation')
    inp=(source/'hydraulic.inp').read_text(encoding='ascii')
    lines=[' '.join(s.split(';')[0].upper().split()) for s in inp.splitlines()]
    require('RESERVE_PIPE RESERVE PUMP_OUT 80 80 120 0 CV' in lines and 'UNITS LPS' in lines and
            'PUMP PUMP CLOSED AT TIME 0.1' in lines and 'PUMP PUMP OPEN AT TIME 0.5' in lines and
            not any(x.startswith(('HTOL','QTOL')) for x in lines),'CV, timing or tolerance override')
    return result['numerical']['case'],metadata


def binary(path,upstream=True):
    raw=path.read_bytes()
    require(len(raw)==1556+3601*ROW.size+28 and
            struct.unpack_from('<15i',raw)==(516114521,20012,7,3,7,1,0,0,0,5,2,0,0,1,3600) and
            struct.unpack_from('<3i',raw,len(raw)-12)==(3601,0,516114521),'ABI or solver warning')
    identifiers=tuple(raw[i:i+32].rstrip(b'\0').decode('ascii') for i in range(884,1332,32))
    require(identifiers==NODES+LINKS and struct.unpack_from('<24i',raw,1332)==
            (1,2,6,7,2,4,5, 2,3,1 if upstream else 2,2,4,7,1, 1,1,0,0,1,0,2, 5,6,7),'Wrong topology')
    rows=list(ROW.iter_unpack(memoryview(raw)[1556:-28]))
    require(all(all(map(math.isfinite,r)) for r in rows),'Invalid native value')
    return rows


def provenance():
    src=PLANT/'limit01/diagnostic/src'
    texts={name:(src/name).read_text(encoding='utf8') for name in CODE}
    for name,pin in CODE.items():
        require(sha(src/name)==pin,'Changed source '+name)
        if name!='hydsolver.c':
            require(sha(PLANT/'epanet_sources/v2.3/src'/name)==pin,'Control source drift')
    def constant(name,file):
        return float(re.search(r'#define\s+'+name+r'\s+(\S+)',texts[file])[1])
    htol=constant('HTOL','input1.c')*.3048
    qtol=constant('QTOL','input1.c')*constant('LPSperCFS','types.h')
    require('hyd->Htol = HTOL;' in texts['input1.c'] and 'hyd->Qtol = QTOL;' in texts['input1.c']
            and 'if (ABS(dh) > hyd->Htol)' in texts['hydstatus.c'] and
            texts['hydstatus.c'].count('q < -hyd->Qtol')>=2 and
            'if (fabs(q - hyd->DemandFlow[i]) > 1.0e-5)' in texts['hydsolver.c'],'CV or demand predicate drift')
    local={'sim/profile_demo/reserve_review.py':'2ed42d3e1717d5b1ec3d663870e93c4d2fc6eaab165a976c606fba0d9dd52cda',
           'sim/profile_demo/reserve_study.py':'b0e4d881910868e5af230ce5544dba0cb89f47ab9ed1503f763e20a6cc4f405b'}
    require(all(sha(ROOT/f)==pin for f,pin in local.items()),'Changed grade source')
    return dict(root=src.relative_to(ROOT).as_posix(),sha256=CODE,producer_and_reader_sha256=local,
                lines={'head_and_flow_defaults':'input1.c:27-28,112-113','LPS_per_cfs':'types.h:75',
                       'cv_update':'hydstatus.c:124-142,175-200','status_before_exit':'hydsolver.c:164-185',
                       'local_demand_only':'hydsolver.c:705,734,738',
                       'closed_flow_and_output':'output.c:205-212,500-503,545-548',
                       'producer':'reserve_study.py:82-110','reader':'reserve_review.py:229,279'},
                head_band_m=htol,flow_closure_threshold_L_s=qtol,project_reverse_limit_m3_s=TOL)


def older(head_band):
    archive=ROOT/'docs/evidence/plantarena-controller-20261221/equilibrium01/standby01.json'
    report=PLANT/'versions01/report.json'
    require(sha(archive)==PRIOR and sha(report)==PREVIOUS==load(archive)['versions_sha256'],'Earlier panel changed')
    records={(x['variant'],x['setting'],x['cell']):x for x in load(report)['results']}
    cases=[]
    for test in load(archive)['runs']:
        if test['reserve_flow_presence_difference_s']!=[1279]:
            continue
        key=tuple(test[k] for k in ('variant','setting','cell'))
        require(key[0] in ('original_23','min_two_22') and key[2] in ('litres_upstream','litres_downstream')
                and test['within_cv_head_band_s']==[1279] and test['ideal_reserve_start_s']==1279,'Prior scope')
        file=(PLANT/'versions01').joinpath(*key,'case','hydraulic.bin')
        require(sha(file)==records[key]['case']['binary'],'Prior native file changed')
        upstream=key[2].endswith('upstream')
        rows=binary(file,upstream)
        r=rows[1279]
        delta=r[12]-r[7 if upstream else 8]
        require(0<delta<head_band and r[30]==0 and r[58]==2 and rows[1280][30]>0 and rows[1280][58]==3,
                'Earlier opening pattern changed')
        cases.append((delta,rows[1280][30]))
    require(len(cases)==8,'Expected eight opening controls')
    return dict(checked_binaries=len(cases),prior_equilibrium_sha256=PRIOR,versions_sha256=PREVIOUS,
                controls='3.97 L/s, two layouts, two settings, original 2.3 and minimum-two 2.2',
                retained_closed_s=1279,opened_s=1280,opening_head_range_m=[min(x[0] for x in cases),max(x[0] for x in cases)],
                measured_when_closed_L_s=0.,opening_flow_range_L_s=[min(x[1] for x in cases),max(x[1] for x in cases)],
                caveat='Prior ideal-opening bound covers a closed branch. It cannot bound this held-open reversal.')


def diagnose():
    metrics,meta=baseline()
    code=provenance()
    prior=older(code['head_band_m'])
    negatives=[]
    panels=sorted(STUDY.glob('*/*/pair/*/hydraulic.bin'))
    for file in panels:
        key=file.parent.relative_to(STUDY).as_posix()
        current=binary(file,key.startswith('upstream/'))
        negatives.extend((key,t,LINKS[i],r[28+i]) for t,r in enumerate(current) for i in GUARDED if r[28+i]<0)
        if key==TARGET:
            rows=current
    require(len(panels)==12 and len(negatives)==1,'Negative endpoint count changed')
    key,t,link,q=negatives[0]
    require((key,t,link)==(TARGET,2106,'RESERVE_PIPE') and -q*.001>TOL and
            -q*.001==metrics['reverse_m3_s'],'Wrong violation or changed verdict')
    with (STUDY/TARGET/'observed.csv').open(newline='') as stream:
        observed=list(csv.DictReader(stream))
    require(len(observed)==3601 and all(int(v['tick'])==i for i,v in enumerate(observed)),'Direct clock')
    changes=[[i,int(r[58])] for i,r in enumerate(rows) if i and r[58]!=rows[i-1][58]]
    require(changes==[[1059,3],[2107,2]],'Valve transition drift')
    local=[]
    for tick in range(t-2,t+3):
        r=rows[tick]
        require(r[62]==3. and r[60]==r[61]==3. and r[59]==2. and r[28]>0 and r[34]>0,'Unexpected adjacent control')
        require(abs(float(observed[tick]['pressure_m'])-r[16])<=2e-6 and
                abs(float(observed[tick]['delivery_lps'])-r[2])<=2e-6,'Customer witness mismatch')
        local.append(dict(t=tick,cv='OPEN' if r[58]==3. else 'CLOSED',reserve_L_s=r[30],
                          source_head_m=r[12],pump_out_head_m=r[7],driving_head_m=r[12]-r[7],
                          pump_L_s=r[34],filter_L_s=r[28],merge_residual_L_s=r[34]+r[30]-r[28],
                          manifold_head_m=r[8],customer_pressure_m=r[16],customer_L_s=r[2],
                          tank_volume_L=r[20]*2000,checked_fill_L_s=r[33],iterations=int(observed[tick]['iterations'])))
    require(local[1]['cv']==local[2]['cv']=='OPEN' and local[3]['cv']=='CLOSED' and local[3]['reserve_L_s']==0 and
            0<local[1]['driving_head_m']<code['head_band_m'] and local[2]['driving_head_m']==0 and
            local[3]['driving_head_m']<-code['head_band_m'] and
            -q<code['flow_closure_threshold_L_s'],'Closure is not within the expected transition band')
    reserve=math.fsum(r[30] for r in rows[:-1])
    require(reserve==metrics['reserve_L'],'Reserve integral mismatch')
    # Absolute half-width of both binary32 rounding bins combined near 7.6 m.
    rounded=math.ldexp(1.,math.frexp(rows[t][7])[1]-24)
    require(rounded<code['head_band_m'],'Rounded head ambiguity is material')
    return dict(version='plantarena.backflow.diagnostic.v1',diagnostic_sha256=sha(Path(__file__)),
                original_study=STUDY.relative_to(ROOT).as_posix(),receipt_sha256=RECEIPT,case=TARGET,
                native_sha256=BINARY,engine_sha256=ENGINE,source=code,
                scope=dict(arms=len(panels),guarded_links=[LINKS[i] for i in GUARDED],
                           endpoints_per_arm=3601,negative_guarded_endpoints=len(negatives),
                           standby_half_open_s=[360,1800],interval_s=1.,capacity_m3=8,demand_L_s=4.137),
                incident=dict(link=link,direction='RESERVE to PUMP_OUT is positive',tick=t,restart_elapsed_s=t-1800,
                     flow_L_s=q,flow_m3_s=q*.001,over_limit_factor=-q*.001/TOL,
                     magnitude_fraction_of_cv_closure_limit=-q/code['flow_closure_threshold_L_s'],
                     reverse_volume_mL=-q*1000,net_reserve_L=reserve,reverse_fraction_of_net_reserve=-q/reserve,
                     reverse_fraction_of_100mL_scoring_threshold=-q/.1,head_difference_rounding_bound_m=rounded,
                     cv_status_changes=changes,controls='Pump and fill path open, tank return closed at all five snapshots',
                     samples=local),
                check=dict(producer=meta['status'],producer_reasons=meta['reasons'],producer_checks=meta['hydraulic_checks'],
                           reader='withheld',reader_reasons=['BACKFLOW'],reader_max_power_W=metrics['power_W'],
                           direct_max_pda_L_s=metrics['direct_peak_lps'],reported_max_pda_L_s=metrics['binary_peak_lps'],
                           comparison_available=False,decisions=0),
                prior_opening=prior,
                interpretation='The reported CV remained open at a single negative-flow sample inside both local status tolerances. The next endpoint crossed the negative head limit and the CV was closed. The code is consistent with short-lived numerical state retention. Only customer flow and pressure were logged in double precision, so the internal branch transition is inferred.',
                consequence='The reverse volume is a one-second left-endpoint integral. It does not bound a counterfactual change in customer service or show real leakage. Nominal material balance alone does not constrain direction.',
                follow_up='Keep withheld. Add a producer sign check over all guarded links and a separate matched diagnostic with direct per-iteration CV state, branch flow and both endpoint heads through opening and closure. Use frozen tolerances and healthy controls. Do not repair archived samples.',
                new_simulations=0,changed_grade=False,admitted=False,formal_rank=None)


if __name__=='__main__':
    result=diagnose()
    data=(json.dumps(result,indent=2,allow_nan=False)+'\n').encode()
    if sys.argv[1:]==['--check']:
        require((HOME/'diagnostic.json').read_bytes()==data,'Receipt drift')
    elif sys.argv[1:]:
        raise SystemExit('Use --check to compare with the local receipt or no arguments to print it.')
    else:
        sys.stdout.buffer.write(data)
