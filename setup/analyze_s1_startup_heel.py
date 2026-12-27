"""Offline first-lot mass/tracer attribution for the 21 December S1 QA rehearsal.

Read fixed native archives only. There are no simulator/controller calls and no
recipe, release or grade changes. A successful audit can identify a bad unit.
"""
import argparse
from collections import defaultdict
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHORT = ROOT / 'outputs/s1_release_20261221/trial01/short'
CASE = SHORT / 'run01/attempt_1'
OLD = ROOT / 'outputs/s1_speed_20261213/optimized/short/run01/attempt_1'
EARLIER = ROOT / 'outputs/s1_speed_20261213/optimized/campaign/run02/attempt_1'
BUILD = ROOT / 'outputs/rq_hfix_20261204/dual_build_v2'
WET_ONLY = ROOT / 'docs/evidence/s1-w3b-20261204'
DEST = ROOT / 'outputs/plantarena_diag_20261221/heel'
K = 2e-6  # synthetic stock marker mass fraction
RECIPES = {'A': ('R1', .30, 20.), 'B': ('R2', .60, 18.)}
HEADS = {'A': (1, 50, 66, 25, 68), 'B': (2, 74, 91, 42, 93)}
MIX = ('mix1','mix2','recirculation','circulation','equalizer','suction')
UNITS = ('A000','A001','B000','B001')
TOL = (1e-8, 1e-12, .01)
HISTORY = {
    'dev_wet_trial_summary.json':'0d77475562ebb1891b87eaf74462b0a94ea5482c71064d8a4ef06d1798ca5baf',
    'wet_v1_summary.json':'f807fa51af70e33d242bdca416456739dde245065d8aada282bc069cb76c6a1d',
}
PINS = {
    SHORT/'qa01.json':'93e31138b0ac0d59fbd9d222c11d288fc6d540eb998cafa5a547020e742237de',
    SHORT/'v2.json':'244ba6881b534c11c9fb5c7ddc9dd688ffe31baefed122005d9076009f86fe73',
    SHORT/'readers01/products.json':'2172183ce29b86a453fda65f34679ac472f31590ea2b8ab3b6f7d110d6257e56',
    SHORT/'build/plant_gc/PlantControl.st':'9f6511b6bb9a935f3dec9c1c6a092af9f17e4ec922138ed746ae6b14b43312c3',
    BUILD/'manifest.json':'f7f86e2d63591464638d5136c82430d5556af38b0fc3af0b7e0199d91fce73ce',
    CASE/'filler_events.json':'9bc0bdd601c265bf80bd03d6b20c7197764aaa92ef26e5b23a75fb01becaf3bf',
    EARLIER/'native_line/line_res.csv':'0b122c0511f94cd4f9eff26c38a3e592ec73f4f59d929a444f8c0253379af946',
    EARLIER/'liquid_transfer_events.json':'10198d380706e4f06239f82c864c83cc7a86e1e7712caa8d091bee9d89168fa5',
    EARLIER.parent.parent/'readers02/verdict.json':'0edbf2af9bd269931c3b603d15b9e68d5950a3118c06acefd3e4cc5e127bfd0a',
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def near(a,b,epsilon,what):
    require(all(math.isfinite(x) and math.isfinite(y) and abs(x-y)<=e
                for x,y,e in zip(a,b,epsilon,strict=True)),what)


def add(*parts):
    return tuple(map(math.fsum,zip(*parts,strict=True)))


def diff(a,b):
    return tuple(x-y for x,y in zip(a,b,strict=True))


def share(triple):
    require(triple[0]>0 and all(math.isfinite(x) for x in triple),'invalid inventory or dose')
    return triple[1]/(K*triple[0])


def stock(row,line,name):
    return tuple(float(row[f'line[{line}].{name}.{k}']) for k in ('mass','tracerMass','energy'))


def meter(row,line,name):
    return tuple(float(row[f'line[{line}].{name}.{k}'])
                 for k in ('transferredMass','transferredTracer','transferredEnthalpy'))


def provenance():
    qa=read(SHORT/'qa01.json')
    manifest=read(CASE/'manifest.json')
    build=read(BUILD/'manifest.json')
    checks=dict(PINS)
    for key in ('manifest.json','result.json','native_line/join.json','native_line/result.json',
                'native_line/line_res.csv','native_line/wet_plc_trace.jsonl','dry_plc_trace.jsonl.gz',
                'quality_events.jsonl','quality_summary.json','liquid_transfer_events.json'):
        checks[CASE/key]=qa['input_sha256'][key]
    for package in ('CPSWetHFix.mo','CPSWetThermalSLM.mo','CPSWetThermal.mo','CPSWetSmoothCheck.mo',
                    'CPSWetProduction.mo','CPSNativeLine.mo'):
        checks[BUILD/package]=build['extra_source_sha256'][package]
    for source in ('recipe_plc.py','native_line_worker.py','quality_release.py','filling.py'):
        key='sim/materialflow/'+source
        checks[CASE/'source'/key]=manifest['source_sha256'][key]
    for name,expected in checks.items():
        require(sha(name)==expected,'archived bytes changed: '+str(name))
    require(build['model']=='CPSWetHFix.DualFillingLineInputSLT' and build['passed'],'wrong native build')
    native=manifest['plan']['native_line']
    require(native['lane_heads']=={'A':[1,'A'],'B':[2,'B']} and native['join_rule']=='first_batch' and
            native['build']==BUILD.relative_to(ROOT).as_posix(),'unrelated native source or head mapping')
    require([x['program'] for x in native['lines']]==['R1,CIP,R2','R2,CIP,R1'],'recipe sequence')
    require(manifest['s1_quality_release']['assay']=='none' and qa['passed'] and not qa['customer_released']
            and not qa['assay_performed'] and not qa['grade_certified'],'assay or release scope')
    result=read(CASE/'result.json')
    require(result['component_expectation_met'] and not result['whole_testbed_qualified'] and
            not (CASE/'failure.json').exists() and not (CASE/'result_partial.json').exists(),'incomplete case')
    return {p.relative_to(ROOT).as_posix():h for p,h in checks.items()}


def dry_feed(folder,count):
    feed={0:[None,None]}
    with gzip.open(folder/'dry_plc_trace.jsonl.gz','rb') as f:
        for ordinal,line in enumerate(f,1):
            r=json.loads(line)
            require(r['seq']==ordinal and not r['mismatch'] and r['rebuilt_ok'],'dry PLC trace invalid')
            if r['block']!='S':
                continue
            tick=r['tick']
            require(tick==60*len(feed) and r['frame']*5==tick,'dry clock gap')
            q=r['qw']
            entry=[None,None]
            for j,lane in enumerate('AB'):
                if q[173+j]&16:
                    code=q[171+j]
                    index=code-(j+1)*1000-1
                    require(q[169+j]==4 and q[173+j]&7==7 and code==r['written'][510+j] and
                            0<=index<30,'unbound feeder')
                    entry[j]=f'{lane}{index:03d}'
            feed[tick]=entry
    require(len(feed)==count+1 and not any(feed[60*count]),'incomplete dry trace')
    return feed


def grant_log(join,count,charge):
    feed=dry_feed(CASE,count)
    lots={}
    active={}
    opened=defaultdict(int)
    words={}
    with (CASE/'native_line/wet_plc_trace.jsonl').open('rb') as f:
        for n,line in enumerate(f,1):
            e=json.loads(line)
            w=e['qw']
            require(n==e['tick']==e['ql'][0]==e['seq']==w[0] and not e['diff'],'wet PLC clock or command mismatch')
            for j,(lane,(_,release,state,command,done)) in enumerate(HEADS.items()):
                if n==charge[lane]:
                    x=1+5*j
                    words[lane]=[v/(2**40) for v in e['ql'][x:x+4]]
                uid=feed[(n-join)*60][j] if n>=join else None
                require(e['req'][j]==int(uid is not None) and e['dose'][j]==w[state] and
                        w[command]==1000*int(w[state]==2),'wet/dry demand or grant mismatch')
                if w[state]==2:
                    require(uid and w[release]==1,'unlabelled dose or unexpected batch')
                    if lane not in active:
                        require(uid not in lots,'repeated grant')
                        active[lane]=uid
                        lots[uid]=dict(lane=lane,recipe=RECIPES[lane][0],batch=1,first=opened[lane]==0,
                                       wet_tick=n,tick=(n-join+1)*60)
                        opened[lane]+=1
                    require(uid==active[lane],'unit changed while dosing')
                else:
                    active.pop(lane,None)
    require(n==join+count-1 and not active and all(w[cols[-1]]==opened[lane] for lane,cols in HEADS.items()),
            'wet horizon or completed count')
    return lots,words


def check_lots(lots,events,summary):
    grants=[dict(e) for e in events if e['event']=='grant']
    require(len(grants)==len(lots) and {e['item_id'] for e in grants}==set(lots)
            and lots==summary['lots'],'grant count or lot mismatch')
    for e in grants:
        uid=e.pop('item_id')
        e.pop('event')
        require(e==lots[uid] and e['recipe']==RECIPES[uid[0]][0] and e['first']==(uid in ('A000','B000')),
                'recipe or first-unit label mismatch')
    require(not summary['customer_released'] and not summary['failed'] and not summary['pending'] and
            not summary['waiting'] and summary['qa_slots']=={'1':'B000'},'QA is pending or unauthorized')
    for uid,route,destination in [('A000','REJECT','REJECT'),('B000','GOOD','QA')]:
        rec=summary['receipts'][uid]
        require(rec['route']==route and rec['destination']==destination and
                rec['removed_tick']-rec['requested_tick']==(6000 if uid=='B000' else 0) and
                rec['received_tick']==rec['removed_tick']+30,'wrong QA disposition or timing')


def check_packet(event,lane,tick,increment):
    require(event['tick']==tick and event['packet_id']==f'{tick}:{lane}','wrong packet identity or clock')
    near(event['outlet_packet'],increment,(1e-10,1e-14,1e-7),'native meter mismatch')
    parts=[event[k] for k in ('body_received','tray_received','floor_received')]
    require(all(len(part)==3 and min(part)>=0 for part in parts),'negative received dose')
    if min(increment)<0:
        require(event['classification']=='numerical_roundoff' and not any(map(any,parts)),'bad signed packet')
        near(increment,(0.,0.,0.),(1e-9,1e-14,1e-5),'unbounded numerical account')
        near(event['numerical_received'],increment,(1e-10,1e-14,1e-7),'roundoff mismatch')
    else:
        require(event['classification']=='physical','missing physical classification')
        near(add(*parts),increment,(1e-10,1e-14,1e-7),'packet conservation failure')
    if parts[0][0]>0:
        require(event['actual_receiver'] and event['actual_receiver'][0]==lane,'cross-lane misdelivery')


def snapshots(folder,join,needed,events,count):
    """Reconcile each dry packet with adjacent samples of its own physical outlet."""
    kept={}
    before=None
    with (folder/'native_line/line_res.csv').open(newline='') as f:
        raw=csv.reader(f)
        header=next(raw)
        require(len(set(header))==len(header),'duplicate CSV fields')
        for k,values in enumerate(raw):
            require(len(values)==len(header) and abs(float(values[0])-k/10)<1e-6,'wet CSV gap')
            if k<join and k not in needed:
                continue
            row=dict(zip(header,values))
            if k in needed:
                kept[k]=row
            if k>=join:
                heads=[meter(row,i,'fill'+lane) for i,lane in enumerate('AB',1)]
                if k>join:
                    tick=(k-join)*60
                    for ix,lane in enumerate('AB'):
                        event=events[2*(k-join-1)+ix]
                        check_packet(event,lane,tick,diff(heads[ix],before[ix]))
                before=heads
    require(k==join+count and len(events)==count*2 and set(kept)==needed,'partial evidence')
    return kept


def upstream(line,start,release,pre,command,charge):
    """Partition the stock-share departure with fixed control-volume boundaries.

    Tracer mass divided by K is a stock-equivalent mass, not the mass of a new
    physical stream. Additive terms are algebraic contributions. They cannot
    identify the intervention response of coupled feedback loops.
    """
    lane='AB'[line-1]
    _,s,nominal=RECIPES[lane]
    header=f'line[{line}].'
    d=sum(float(start[header+k]) for k in ('measuredBufferMass','measuredReceiverMass'))
    heel=float(start[header+'measuredReactorMass'])
    batch=nominal+heel-1.8-1.
    planned=s+s*d/batch
    target=planned*(nominal+heel)
    require(charge['heel_basis']=='measured' and charge['assumed_downstream_share']==0,'not initial water heels')
    near(command,[planned,d,batch,target],[2e-10]*4,'charge command differs from measured inventory')
    near([charge[k] for k in ('planned_batch_share','downstream_heel_kg','delivered_batch_kg')],
         [planned,d,batch],[2e-10]*3,'charge log disagrees with PLC words')
    mix=lambda row:add(*(stock(row,line,key) for key in MIX))
    transferred=lambda name:diff(meter(release,line,name),meter(start,line,name))
    retained=lambda name:diff(stock(pre,line,name),stock(start,line,name))
    initial_mix,final_mix=mix(start),mix(release)
    reactor=stock(release,line,'reactor')
    reactor_share=share(reactor)
    water,concentrate,to_reactor=map(transferred,('waterFeed','stockFeed','toReactor'))
    pipe=diff(stock(release,line,'toReactor'),stock(start,line,'toReactor'))
    require(abs(initial_mix[1])+abs(stock(start,line,'reactor')[1])<1e-12,'unmodelled initial marker')
    mix_residual=diff(add(water,concentrate),add(diff(final_mix,initial_mix),pipe,to_reactor))
    reactor_residual=diff(diff(reactor,stock(start,line,'reactor')),to_reactor)
    # Only mass and marker close here. The jacket and pump exchange energy before release.
    near(mix_residual[:2],(0,0),TOL[:2],'mix balance')
    near(reactor_residual[:2],(0,0),TOL[:2],'reactor balance')
    # For the first batch, target=P*(batch+1.8+1). Normalize by actual reactor inventory.
    r_terms=dict(stock_feed_mass=concentrate[0]-target,
                 stock_feed_composition=concentrate[1]/K-concentrate[0],
                 water_marker=water[1]/K,remaining_mix=planned*1.8-final_mix[1]/K,
                 to_reactor_holdup=-pipe[1]/K,reactor_mass=-planned*(reactor[0]-batch-1))
    r_pp={k:100*v/reactor[0] for k,v in r_terms.items()}
    r_error=reactor_share-planned-math.fsum(r_pp.values())/100
    require(abs(r_error)<1e-8,'reactor decomposition does not close')
    to_buffer=diff(meter(pre,line,'toBuffer'),meter(start,line,'toBuffer'))
    to_receiver=diff(meter(pre,line,'toReceiver'),meter(start,line,'toReceiver'))
    receiver=stock(pre,line,'receiver')
    buffer=stock(pre,line,'buffer')
    bu=retained('toBuffer')
    tr=retained('toReceiver')
    out=add(to_buffer,bu)
    buf_residual=diff(to_buffer,add(retained('buffer'),tr,to_receiver))
    rec_residual=diff(retained('receiver'),to_receiver)
    near(buf_residual[:2],(0,0),TOL[:2],'buffer balance')
    near(rec_residual[:2],(0,0),TOL[:2],'receiver charge balance')
    near([stock(start,line,k)[0] for k in ('buffer','receiver')],[1,1],[1e-8]*2,'unexpected starting heel')
    near([stock(start,line,k)[1] for k in ('buffer','receiver')],[0,0],[1e-12]*2,'unexpected initial marker')
    # With the planned relation (P-s)*batch = s*d, s is the ideal receiver target.
    # Signed equivalent-mass differences accumulated into the final receiver.
    terms=dict(reactor_composition=(reactor_share-planned)*out[0],
               delivered_mass=(planned-s)*(out[0]-batch),
               residual_buffer=s*buffer[0]-buffer[1]/K,
               to_buffer_pipe=s*bu[0]-bu[1]/K,to_receiver_pipe=s*tr[0]-tr[1]/K,
               release_vs_reactor=out[1]/K-reactor_share*out[0])
    pp={k:100*v/receiver[0] for k,v in terms.items()}
    error=share(receiver)-s-math.fsum(pp.values())/100
    require(abs(error)<1e-8,'receiver decomposition does not close')
    return dict(recipe_share=s,planned_delivery_kg=batch,initial_downstream_kg=d,
                planned_reactor_share=planned,stock_target_kg=target,water_feed_kg=water[0],
                delivered_stock_feed_kg=concentrate[0],stock_feed_equivalent_kg=concentrate[1]/K,
                initial_mixing_kg=initial_mix[0],remaining_mixing_kg=final_mix[0],
                remaining_mixing_share=share(final_mix),reactor_kg=reactor[0],reactor_share=reactor_share,
                delivered_from_reactor_kg=out[0],buffer_remaining_kg=buffer[0],receiver_kg=receiver[0],
                receiver_share=share(receiver),reactor_vs_plan_pp=r_pp,receiver_vs_recipe_pp=pp,
                share_closure_residuals=[r_error,error],balance_residuals_kg_kg={
                    'mix':mix_residual[:2],'reactor':reactor_residual[:2],
                    'buffer':buf_residual[:2],'receiver':rec_residual[:2]})


def contrast(goal,receiver,packed,initial_hose):
    """Conditional limiting cases holding dose, source and washout behavior fixed."""
    dose=packed[0]
    s=share(receiver)
    grade=share(packed)
    low=goal-.03
    h=initial_hose[0]
    require(0<h<dose and abs(share(initial_hose))<1e-9 and s>low,'contrast requires a tracer-free startup heel')
    return dict(target=goal,minimum=low,received_share=grade,
                receiver_minus_target_pp=100*(s-goal),package_minus_receiver_pp=100*(grade-s),
                net_minus_target_pp=100*(grade-goal),margin_above_minimum_pp=100*(grade-low),
                at_target_with_same_heel=goal*(1-h/dose),at_actual_source_without_initial_water=s,
                full_displacement_at_measured_source=s*(1-h/dose),
                maximum_initial_water_kg=dose*(1-low/s),minimum_feed_share=low/(1-h/dose),
                required_dose_kg_with_same_water=h/(1-low/s),
                maximum_water_at_low_mass_kg=.98*(1-low/s))


def package_balance(line,head,start,end,packed):
    """Receiver + both fill heads. Include pipe work and the uncommanded head in the balance."""
    other='fill'+('B' if head=='fillA' else 'A')
    nozzle=diff(meter(end,line,head),meter(start,line,head))
    near(nozzle,packed,TOL,'dose versus accumulator')
    quiet=diff(meter(end,line,other),meter(start,line,other))
    delivery=diff(meter(end,line,'toReceiver'),meter(start,line,'toReceiver'))
    near(quiet,(0,0,0),TOL,'inactive head delivered liquid')
    initial=stock(start,line,head)
    final=stock(end,line,head)
    receiver=stock(start,line,'receiver')
    drain=diff(receiver,stock(end,line,'receiver'))
    fill=add(nozzle,diff(final,initial))
    whole=add(fill,quiet,diff(stock(end,line,other),stock(start,line,other)))
    cv=diff(whole,add(drain,delivery))
    work=math.fsum(float(end[f'line[{line}].{name}.mechanicalExchange'])-
                   float(start[f'line[{line}].{name}.mechanicalExchange']) for name in ('receiver',head,other))
    residual=[cv[0],cv[1],cv[2]-work]
    near(residual,(0,0,0),TOL,'receiver and head control volume')
    check_source=share(fill)
    measured=share(receiver)
    predicted=(fill[0]*measured+(initial[1]-final[1])/K)/nozzle[0]
    require(abs(check_source-measured)<1e-8 and abs(predicted-share(packed))<1e-8,
            'upstream source does not explain the measured outlet')
    return dict(package_kg_tracer_J=packed,meter_kg_tracer_J=nozzle,meter_minus_package=diff(nozzle,packed),
                receiver_kg=receiver[0],receiver_share=measured,receiver_drop_kg=drain[0],
                initial_hose_kg=initial[0],initial_hose_share=share(initial),final_hose_kg=final[0],
                final_hose_share=share(final),change_hose_tracer_kg=final[1]-initial[1],
                inferred_head_feed_kg=fill[0],inferred_head_feed_share=check_source,stock_share=share(packed),
                predicted_share=predicted,prediction_error=predicted-share(packed),
                receiver_and_both_heads_residual_kg_kg_J=residual,mechanical_exchange_J=work)


def washout(rows,source):
    """Instantaneous proxy is each finite packet's average share. Preserve tail and all packets."""
    out=[]
    cumulative=0.
    thresholds=iter((.035,.07,.1,.15,.2,.25))
    next_mass=next(thresholds,None)
    for event in rows:
        packet=event['body_received']
        cumulative+=packet[0]
        if packet[0]<=1e-8:
            continue
        if not out or next_mass is not None and cumulative>=next_mass:
            out.append(dict(coupled_s=event['tick']/600,cumulative_kg=cumulative,packet_share=share(packet),
                            fraction_of_receiver=share(packet)/source))
            if next_mass and cumulative>=next_mass:
                next_mass=next(thresholds,None)
    require(next_mass is None,'dose too short to trace washout')
    return out


def history():
    summary={}
    for file,pin in HISTORY.items():
        record=read(WET_ONLY/file)
        received=record.pop('summary_sha256')
        actual=hashlib.sha256((json.dumps(record,indent=2,allow_nan=False)+'\n').encode()).hexdigest()
        require(pin==received==actual and record['build']==BUILD.relative_to(ROOT).as_posix()
                and record['python_grant'] is True and record['join']['tick']==29318,'wet-only evidence changed')
        samples={key:[e for e in record['packages'] if e['lane']==key][:2] for key in 'AB'}
        summary[file]=dict(hash=actual,original_passed=record['passed'],consumer=record['consumer'],
                           observations=samples,scope='prior Tier B summary only, synthetic receiver')
    return summary


def archive_comparison(events,last):
    raw_equivalent={}
    for k in ('native_line/line_res.csv','native_line/join.json','liquid_transfer_events.json','filler_events.json'):
        raw_equivalent[k]=sha(CASE/k)==sha(OLD/k)
    require(all(raw_equivalent.values()),'reference short and QA process evidence differ')
    with (CASE/'native_line/line_res.csv').open('rb') as qa,(EARLIER/'native_line/line_res.csv').open('rb') as old:
        for _ in range(last+2):  # header and indices 0 through last, inclusive
            u=qa.readline()
            require(u and u==old.readline(),'historical startup physics differ')
    prior=read(EARLIER/'liquid_transfer_events.json')
    for uid in UNITS:
        require([p for p in prior if p['actual_receiver']==uid]==[p for p in events if p['actual_receiver']==uid],
                'historical recipient or tail changed')
    require(not read(EARLIER.parent.parent/'readers02/verdict.json')['passed'],'historical verdict changed')
    return dict(original_short_identical=raw_equivalent,prior_campaign_identical_wet_through_tick=last,
                four_recipient_ledgers_identical=True,prior_campaign_passed=False,
                scope='Shared startup evidence only. Different horizons, controls and QA disposition. No independent replicate.')


def analyze():
    sources=provenance()
    native=read(CASE/'native_line/result.json')
    result=read(CASE/'result.json')
    join=read(CASE/'native_line/join.json')['join_tick']
    samples=result['samples']
    require(join==29318 and native['last_tick']==join+samples and native['native_process_exit_code']==0,
            'wrong wet horizon')
    charges={}
    times={}
    for line,lane in enumerate('AB',1):
        actions=[e for e in native['controller_log'] if e['line']==line and e['step']==0]
        charges[lane]=next(e for e in actions if e.get('event')=='charge_plan')
        release=next(e for e in actions if e.get('to')=='release')
        require(release['program_step']==RECIPES[lane][0],'wrong release recipe')
        times[lane]=[round(e['time_s']*10) for e in (charges[lane],release)]
    lots,commands=grant_log(join,samples,{k:v[0] for k,v in times.items()})
    qa_events=[json.loads(row) for row in (CASE/'quality_events.jsonl').read_bytes().splitlines()]
    summary=read(CASE/'quality_summary.json')
    check_lots(lots,qa_events,summary)
    require(summary==result['quality_release'],'conflicting QA result')
    packets=read(CASE/'liquid_transfer_events.json')
    roster=defaultdict(list)
    for event in packets:
        if event['body_received'][0]>0:
            roster[event['actual_receiver']].append(event)
    require(set(roster)==set(lots),'missing or extra receiving identity')
    bounds={}
    needed={0,join}
    for pair in times.values():
        needed.update(pair)
    for uid,rows in roster.items():
        first=next(e for e in rows if e['body_received'][0]>1e-8)
        last=next(e for e in reversed(rows) if e['body_received'][0]>1e-10)
        lower,upper=join+first['tick']//60-1,join+last['tick']//60
        require(first['tick']==lots[uid]['tick'] and lower==lots[uid]['wet_tick'] and upper>lower,
                'first significant receipt does not follow actual grant')
        if uid in UNITS:
            bounds[uid]=(lower,upper)
            needed.update([lower,upper])
    readings=snapshots(CASE,join,needed,packets,samples)
    product_rows=read(SHORT/'readers01/products.json')['products']
    products={e['uid']:e for e in product_rows}
    require(len(product_rows)==len(lots) and set(products)==set(lots),'product count mismatch')
    grades={}
    for uid,rows in sorted(roster.items()):
        packed=add(*(e['body_received'] for e in rows))
        near(packed,result['contents']['items'][uid],TOL,'package stock disagrees')
        product=products[uid]
        recipe,goal,_=RECIPES[uid[0]]
        grade=share(packed)
        ok=abs(grade-goal)<=.03 and abs(packed[0]-1.)<=.02
        require(product['recipe']==recipe and product['batch']==1 and
                ok==(product['composition_ok'] and product['weight_ok']),'grade or lot mismatch')
        near([packed[0],grade],[product['mass_kg'],product['stock_share']],[1e-9,1e-10],'released data differ')
        grades[uid]=dict(kg=packed[0],share=grade,inside_candidate_limits=ok,mechanical_route=product['route'])
    require([uid for uid,g in grades.items() if not g['inside_candidate_limits']]==['B000'],
            'original regression changed')
    fills=read(CASE/'filler_events.json')
    units={}
    for uid,(low,high) in bounds.items():
        lane=uid[0]
        line=HEADS[lane][0]
        rows=roster[uid]
        packed=add(*(e['body_received'] for e in rows))
        events={e['to']:e['tick'] for e in fills[lane] if e.get('item_id')==uid}
        require(events['FILL']==lots[uid]['tick']-60 and events['FILL']<events['TAIL']<events['DONE'],
                'filler receipt mismatch')
        part=package_balance(line,'fill'+lane,readings[low],readings[high],packed)
        tail=add(*(e['body_received'] for e in rows if e['tick']>events['TAIL']))
        require(0<tail[0]<packed[0],'missing settled tail')
        units[uid]=dict(lot=lots[uid],native_begin_s=low/10,native_end_s=high/10,
                        last_significant_endpoint_s=(high-join)/10,close_s=events['TAIL']/600,
                        completion_s=events['DONE']/600,tail_after_close_kg_tracer_J=tail,
                        washout=washout(rows,part['receiver_share']),**part)
    lines={}
    for lane,(start,release) in times.items():
        uid=lane+'000'
        line=HEADS[lane][0]
        before=readings[bounds[uid][0]]
        src=stock(before,line,'receiver')
        head=stock(before,line,'fill'+lane)
        packed=units[uid]['package_kg_tracer_J']
        for t in (0,join):
            near(stock(readings[t],line,'fill'+lane),head,TOL,'initial hose changed before first grant')
        lines[lane]=dict(charge_s=start/10,release_s=release/10,join_receiver_share=share(stock(readings[join],line,'receiver')),
                         supply=upstream(line,readings[start],readings[release],before,commands[lane],charges[lane]),
                         contrast=contrast(RECIPES[lane][1],src,packed,head))
    earlier=archive_comparison(packets,max(needed))
    return dict(version='S1.startup.heel.v1',verified=True,
                scope='Offline synthetic marker balance and historical comparison. No grade certification or release.',
                whole_testbed_qualified=False,assay_performed=False,customer_released=[],
                reader_sha256=sha(Path(__file__)),source_sha256=sources,join_tick=join,
                wet_ticks=native['last_tick'],physical_grants=len(lots),packets=len(packets),
                dispositions=summary['receipts'],grades=grades,lines=lines,units=units,
                previous=earlier,wet_only=history())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=DEST/'attribution.json')
    args=parser.parse_args()
    path=args.output.resolve()
    require(path.is_relative_to(DEST.resolve()),'use a fresh output within '+str(DEST))
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8') as f:
        try:
            report=analyze()
        except Exception as exc:
            json.dump(dict(verified=False,error=repr(exc),whole_testbed_qualified=False),f,indent=2)
            raise
        json.dump(report,f,indent=2,allow_nan=False)
    print('verified',report['verified'],'grants',report['physical_grants'],'packets',report['packets'])
    for uid,row in report['units'].items():
        print(uid,row['stock_share'],row['prediction_error'],row['receiver_and_both_heads_residual_kg_kg_J'])


if __name__=='__main__':
    main()
