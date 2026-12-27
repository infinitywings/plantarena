"""Independent, offline v1 S1 two-order quarantine audit.

Reads frozen PLC register images, metered transfers, physical scans, closure
geometry and receiving events. Only external boundary custody is claimed. An
intact mechanical route never constitutes an assay or a customer release.
"""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from setup.audit_capping import seated, world

POLICY = dict(revision=1, slot_count=4, dwell_ticks=6000, scan_ticks=30,
              mode='first_per_released_batch', assay='none',
              recipes={'A': ['R1', 'R2'], 'B': ['R2', 'R1']})
ROUTES = ('GOOD', 'REJECT')
TARGETS = {'A000': 'REJECT', 'B000': 'GOOD'}
# Frozen W4/W5 image. These offsets are independent of the running PLC and twin.
# Lane, line release count, head state, head open command, head done count.
HEADS = (('A', 50, 66, 25, 68), ('B', 74, 91, 42, 93))
SCAN = 30
REST = 36000
UID = {'A000': 1001, 'B000': 2001}
WEIGHT_FRACTION = .8
ZERO = (0., 0., 0.)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'duplicate JSON key '+key)
        result[key] = value
    return result


def decode(data):
    return json.loads(data, object_pairs_hook=unique,
                      parse_constant=lambda value: require(False, 'nonfinite number '+value))


def read(path):
    return decode(path.read_bytes())


def records(stream):
    for line in stream:
        require(line.endswith(b'\n'), 'truncated record')
        yield decode(line)


def same(a, b, why):
    def encode(x):
        return json.dumps(x, sort_keys=True, allow_nan=False)
    require(encode(a) == encode(b), why)


def norm(vector, n=3):
    require(len(vector)==n and all(type(v) in (float,int) and math.isfinite(v) for v in vector), 'invalid vector')
    return math.hypot(*vector)


def near(actual, expected, tol, label):
    norm(actual, len(expected))
    require(max(abs(a-b) for a,b in zip(actual,expected))<=tol, label)


def body_name(code, lane):
    number=code-(1001 if lane=='A' else 2001)
    require(type(code) is int and 0<=number<30,'unknown wet/dry identity')
    return f'{lane}{number:03d}'


def dry_records(folder, end):
    """K,C,K,C,S order; validate the two initial slots until confirmed departure."""
    feed={0:(None,None)}
    requests={k:[] for k in TARGETS}
    confirmed={}
    rest={k:[] for k in TARGETS}
    proofs={}
    completed=[]
    count=0
    transitions=[]
    previous=0
    with gzip.open(folder/'dry_plc_trace.jsonl.gz','rb') as f, (folder/'dry_plc_journal.jsonl').open('rb') as journal:
        for n,line in enumerate(f,1):
            require(line==journal.readline() and line.endswith(b'\n'),'journal disagreement')
            row=decode(line)
            q,w=row['qw'],row['written']
            k=(n-1)%5
            tick=(n-1)//5*60+(30 if k<2 else 60)
            word=(2,1,2,1,3)[k]
            require(row['seq']==q[0]==(n-1)%65535+1 and row['block']==('K','C','K','C','S')[k]
                    and row['frame']*5==row['tick']==row['ql'][0]==tick and q[1]==w[1]==word
                    and len(q)==372 and len(w)==1104 and not any(q[2:4]+q[313:315])
                    and not row['mismatch'] and row['rebuilt_ok'] is True,'invalid dry clock or image')
            count=n
            if word==3:
                for i in (0,1):
                    if q[173+i] & 16:
                        require(q[169+i]==4 and q[171+i]==w[510+i] and q[173+i]&7==7,'unbound fill command')
                feed[tick]=tuple(body_name(q[171+i],lane) if q[173+i]&16 else None for i,lane in enumerate('AB'))
                continue
            if word!=1:
                continue
            state=q[366]
            if previous!=state:
                transitions.append((tick,state))
                previous=state
            expected=0 if tick<240000 else 2 if state==3 or len(transitions)>=3 else 1
            require(w[574:576]==[expected]*2 and q[367]==expected and not q[368],'stop handshake')
            require(not w[523] and not q[309], 'unexpected manual exit or global pause')
            if q[55]:
                require(q[53] in UID.values() and q[55] in (1,2),'unexpected closure verdict')
                pair=(q[54],q[55])
                require(proofs.setdefault(q[53],pair)==pair,'changed closure reading')
            if q[40]!=len(completed):
                require(q[40]==len(completed)+1<=2, 'invalid mechanical completion')
                completed.append(q[40+q[40]])
            require(q[41:41+len(completed)]==completed,'completed identity changed')
            for i,uid in enumerate(('B000','A000')):
                code=UID[uid]
                request=q[304+i]
                dwelling=q[306+i]
                require(request in (0,code) and dwelling in (0,code),'wrong terminal route or identity')
                slot=10 if uid=='B000' else 1
                bit=1<<(slot-1)
                zone=7+8*i
                if dwelling:
                    rest[uid].append(tick)
                if request:
                    require(uid not in confirmed and request==dwelling,'request after removal or without occupancy')
                    for low in (16,48,144):
                        offset=low+2*zone
                        require((w[offset] | w[offset+1]<<16)==bit,'missing/foreign terminal slot')
                    require(w[524+zone]==0,'second high-slot occupant')
                    requests[uid].append(tick)
                elif requests[uid] and uid not in confirmed:
                    require(not dwelling and all(not (w[16+2*j]&bit) for j in range(16)),
                            'physical absence not reported to PLC')
                    confirmed[uid]=tick
            require(q[308]==q[316]==len(confirmed),'unexpected PLC shipment or slot release')
        require(not journal.read(1) and count==end//60*5,'incomplete dry record')
    require(completed==[1001,2001] and set(confirmed)==set(TARGETS),'mechanical throughput')
    require(proofs.get(1001,(None,None))[1]==2 and proofs.get(2001,(None,None))[1]==1,'closure evidence')
    require([state for _,state in transitions]==[1,2,3,0] and transitions[0][0]==240000 and
            transitions[2][0]-transitions[1][0]==6000,'stop sequence')
    return dict(feed=feed,requests=requests,confirmed=confirmed,rest=rest,proofs=proofs,count=count,
                transitions=transitions)


def grant_edges(rows, feed, join, end):
    lots={}
    active={}
    heads=Counter()
    batches=[0,0]
    n=0
    for n,rec in enumerate(rows,1):
        qw=rec['qw']
        require(rec['tick']==rec['ql'][0]==n and rec['seq']==qw[0]==(n-1)%65535+1
                and len(qw)==122 and qw[1:4]==[0,1,0] and not rec['diff'],'wet image or clock')
        dry_tick=(n-join)*60
        ids=feed[dry_tick] if n>=join else (None,None)
        public=dict(wet_tick=n)
        for i,(lane,release,state,cmd,done) in enumerate(HEADS):
            uid=ids[i]
            batch=qw[release]
            on=qw[state]==2
            require(rec['req'][i]==int(uid is not None) and qw[cmd]==1000*int(on)
                    and rec['dose'][i]==qw[state] and qw[state] in (1,2,3,4),'command/grant mismatch')
            require(type(batch) is int and batches[i]<=batch<=min(batches[i]+1,2),'release counter gap')
            batches[i]=batch
            if on:
                require(uid and batch>0 and uid.startswith(lane),'untagged granted flow')
                if lane not in active:
                    require(uid not in lots,'duplicate dose identity')
                    active[lane]=(uid,batch)
                    key=(lane,batch)
                    lots[uid]=dict(lane=lane,batch=batch,recipe=POLICY['recipes'][lane][batch-1],
                                   first=heads[key]==0,wet_tick=n,tick=dry_tick+60)
                    heads[key]+=1
                require(active[lane]==(uid,batch),'identity or lot switched in open dose')
            else:
                active.pop(lane,None)
            public[lane]=dict(batch=batch,granted=on)
        if n>=join:
            yield dry_tick+60,public,lots
    require(n==join+end//60-1 and not active and not any(feed[end]),'truncated wet grants')
    require(all(qw[done]==sum(1 for v in lots.values() if v['lane']==lane) for lane,_,_,_,done in HEADS),
            'wet dose count disagreement')


def wet_records(folder,dry,end):
    join=read(folder/'native_line/join.json')['join_tick']
    wet_result=read(folder/'native_line/result.json')
    require(wet_result['last_tick']==join+end//60 and wet_result['native_process_exit_code']==0,'wet endpoint')
    restart=read(folder/'planned_stop_restart.json')
    expected_cycle=restart['tick']//60
    require(restart['tick']==restart['frame']*5==expected_cycle*60 and restart['state_before']==2 and
            dry['transitions'][1][0]<=restart['tick']<dry['transitions'][2][0],'restart outside held production')
    restored=restart['restored']['redrive']
    require(restored['frame']==restart['frame'] and restored['mismatches']==0 and
            restored['re_driven']=={'dry':expected_cycle*5,'wet':join+expected_cycle-1},'restart replay mismatch')
    require(restart['before']==dict(connected=False,tick=join+expected_cycle,seq=(join+expected_cycle-2)%65535+1)
            and restart['after']==dict(restart['before'],connected=True),'restart sequence discontinuity')
    with (folder/'native_line/wet_plc_trace.jsonl').open('rb') as w,(folder/'wet_transactions.jsonl').open('rb') as journal:
        events=grant_edges(records(w),dry['feed'],join,end)
        steps=0
        lifecycle=[]
        for seq,response in enumerate(records(journal),1):
            req,rsp=response['request'],response['response']
            require(req['sequence']==rsp['sequence']==seq and rsp['ok'] is True,'wet bridge receipt')
            if req['operation']!='step':
                lifecycle.append(req['operation'])
                if req['operation'] in ('plc_disconnect','plc_reconnect'):
                    side='before' if req['operation']=='plc_disconnect' else 'after'
                    require(steps==expected_cycle and rsp['result']==restart[side] and
                            abs(rsp['snapshot']['time']-steps/10)<1e-6,'restart observation mismatch')
                continue
            steps+=1
            tick,public,lots=next(events)
            require(tick==steps*60 and abs(rsp['snapshot']['time']-steps/10)<1e-6 and
                    abs(rsp['snapshot']['native_time_s']-(join+steps)/10)<1e-6,'wet output tick')
            same(rsp['result'],public,'unexpected grant channel or oracle field')
            require(req['payload']['commands']=={k:float(v is not None) for k,v in zip('AB',dry['feed'][tick-60])},
                    'wet bridge demand')
        require(steps==end//60 and next(events,None) is None and lifecycle==['initialize','plc_disconnect','plc_reconnect','close'],
                'bridge lifetime')
    require({k for k,v in lots.items() if v['first']}==set(TARGETS),'unexpected commissioning lot set')
    for lane,line in [('A',1),('B',2)]:
        sequence=[e['program_step'] for e in wet_result['controller_log']
                  if e['line']==line and e.get('to')=='release']
        require(sequence and sequence==POLICY['recipes'][lane][:len(sequence)],'wet recipe release order')
    return lots,join


def physical_fill(folder, lots, join, result):
    """Reconcile public grants with metered liquid and record a separate evaluator-only composition."""
    ledger=read(folder/'liquid_transfer_events.json')
    require(len(ledger)==result['samples']*2,'incomplete liquid ledger')
    tally=defaultdict(list)
    starts={lane:{lot["tick"]:uid for uid,lot in lots.items() if lot["lane"]==lane} for lane in "AB"}
    with (folder/'native_line/line_res.csv').open(newline='') as f:
        rows=csv.reader(f)
        header=next(rows)
        fields=[[header.index(f'line[{i}].fill{lane}.transferred'+k) for k in ('Mass','Tracer','Enthalpy')]
                for i,lane in enumerate('AB',1)]
        for i,row in enumerate(rows):
            if i<join:
                continue
            require(abs(float(row[0])-i/10)<1e-6,'misaligned metered stock')
            current=[tuple(float(row[k]) for k in indices) for indices in fields]
            if i>join:
                tick=(i-join)*60
                for k,lane in enumerate('AB'):
                    event=ledger[2*(i-join-1)+k]
                    require(event['tick']==tick and event['packet_id']==f'{tick}:{lane}','packet identity')
                    change=[x-y for x,y in zip(current[k],previous[k])]
                    near(event['outlet_packet'],change,1e-7,'outlet packet differs from meter')
                    require(abs(event['outlet_packet'][0]-change[0])<1e-10 and
                            abs(event['outlet_packet'][1]-change[1])<1e-14,'meter disagreement')
                    values=event['body_received']
                    if values[0]>0:
                        uid=event['actual_receiver']
                        require(uid and uid[0]==lane and min(values)>=0,'wrong dose recipient')
                        tally[uid].append((tick,values))
                    if tick in starts[lane]:
                        require(event['actual_receiver']==starts[lane][tick] and values[0]>1e-8,'no metered onset')
            previous=current
    require(i==join+result['samples'],'meter cutoff')
    completed={k for f in result['fillers'].values() for k in f['completed']}
    require(completed==set(lots) and {k for k,v in tally.items() if any(x[0]>1e-8 for _,x in v)}==completed,
            'unmatched filled units')
    observations={}
    for uid,lot in lots.items():
        packets=tally[uid]
        first=next(t for t,v in packets if v[0]>1e-8)
        require(first==lot['tick'],'incorrect first grant or recipient')
        totals=[math.fsum(v[k] for _,v in packets) for k in range(3)]
        require(all(abs(x-y)<=tol for x,y,tol in zip(totals,result['contents']['items'][uid],(1e-8,1e-12,.01))),
                'package ledger disagreement')
        share=totals[1]/(totals[0]*2e-6)
        observations[uid]=dict(kg=totals[0],share=share,
            inside_candidate_limits=abs(share-{'R1':.30,'R2':.60}[lot['recipe']])<=.03 and abs(totals[0]-1)<=.02)
    return observations


def reconcile(dry,lots,summary,events,end,join):
    """Derive all obligations before inspecting the producer's event log."""
    expected=[]
    for uid,lot in lots.items():
        expected.append(dict(event='grant',item_id=uid,**lot))
    receipts={}
    slots={}
    for uid,route in TARGETS.items():
        req=dry['requests'][uid]
        require(req and uid in lots and lots[uid]['first'] is True,'missing first-article collection')
        at=req[0]
        destination='REJECT' if route=='REJECT' else 'QA'
        due=at+(POLICY['dwell_ticks'] if destination=='QA' else 0)
        require(req==list(range(at,due+1,SCAN)) and dry['confirmed'][uid]==due+SCAN,'hold duration or missing collection')
        require(dry['rest'][uid]==list(range(at-REST,due+1,SCAN)), 'truncated physical rest')
        fields=dict(item_id=uid,route=route,requested_tick=at,destination=destination,slot=None)
        if destination=='QA':
            expected.append(dict(event='hold_begin',tick=at,**fields))
            fields['slot']=1
            slots['1']=uid
        expected.extend(dict(event=event,tick=tick,**fields) for event,tick in
                        [('reserved',due),('received',due+SCAN)])
        receipts[uid]=dict(removed_tick=due,received_tick=due+SCAN,**{k:v for k,v in fields.items() if k!='item_id'})
    # Block C precedes the corresponding wet advance, then grants in lane order.
    priority={'received':0,'hold_begin':1,'reserved':2,'grant':3}
    expected.sort(key=lambda r:(r['tick'],priority[r['event']],r['item_id']))
    actual=[]
    previous=-1
    for e in events:
        require(type(e['tick']) is int and previous<=e['tick']<=end,'event out of order')
        previous=e['tick']
        if e['event']=='checkpoint':
            require(not set(e).intersection({'customer_released','destination','slot','item_id','route'}),
                    'checkpoint has disposition authority')
            continue
        actual.append(e)
    same(actual,expected,'dose/collection timeline mismatch')
    same(summary['lots'],lots,'lot binding differs')
    same(summary['receipts'],receipts,'invalid QA or reject receipt')
    same(summary['qa_slots'],slots,'wrong final QA stock')
    require(summary['pending']==summary['waiting']=={} and summary['customer_released']==[]
            and summary['whole_testbed_qualified'] is False and summary['failed'] is False,'open or unauthorized customer receipt')
    for key in ('customer_count','released_count','customer_deliveries','customer_releases'):
        require(key not in summary or summary[key] in (0,[],{}),'unexpected secondary release credit')
    require(summary['last_dry_tick']==end and summary['last_wet_tick']==join+end//60-1,'incomplete quality clock')
    return receipts


def check_history(folder,result,receipts,dry):
    removed=read(folder/'boundary_removals.json')
    require(set(removed)==set(result['supported_exports'])==set(result['inspection_records'])==set(TARGETS),
            'incomplete terminal inventory')
    same(removed,result['boundary_removals'],'inconsistent removal record')
    require(result['handling']['completed_receiving_orders']==list(TARGETS) and
            result['handling']['requested_orders']==2,'mechanical order identity')
    physical=read(folder/'physical_events.json')
    exits=[e for e in physical if e['event']=='boundary_exit']
    records=read(folder/'outbound_control_events.json')
    expected=[]
    history=[]
    expected_exits=[]
    for uid,route in TARGETS.items():
        rec=receipts[uid]
        zone=route+'_07'
        at=rec['requested_tick']
        removal=removed[uid]
        proof=result['inspection_records'][uid]
        lid='L'+uid
        expected_verdict='REJECT' if route=='REJECT' else 'PASS'
        require(dry['proofs'][UID[uid]]==(UID[uid],2 if route=='REJECT' else 1)
                and proof['item_id']==uid and proof['lid_id']==lid and proof['verdict']==expected_verdict,
                'PLC proof and mechanical route disagree')
        request=dict(item_id=uid,route=route,zone=zone,rest_start_tick=at-REST,requested_tick=at)
        same(request,removal['request'],'request ledger changed')
        require(removal['tick']==rec['removed_tick'] and removal['zone']==zone==removal['custody_owner_before']
                and removal['item_id']==uid and removal['route']==route and removal['fully_inside'] is True
                and removal['simulation_disabled'] is True and removal['destination']==rec['destination']
                and type(removal['qa_slot']) is type(rec['slot']) and removal['qa_slot']==rec['slot'],'wrong removal')
        require((route=='GOOD' and removal['lid']['lid_id']==lid) or
                (route=='REJECT' and removal['lid'] is None),'lid at boundary')
        require(abs(removal['dock_end_y_m']-5.55)<1e-6 and removal['position_after_m'][1]>6.45,'invalid custody sink')
        if route=='GOOD':
            shift=[a-b for a,b in zip(removal['position_after_m'],removal['position_before_m'])]
            near(removal['lid']['position_after_m'],
                 [a+b for a,b in zip(removal['lid']['position_before_m'],shift)],1e-6,'displaced lid')
        expected.append(dict(tick=at,operation='boundary_collection_requested',item_id=uid,
                             route=route,zone=zone,rested_ticks=REST))
        expected.append(dict(tick=rec['received_tick'],operation='boundary_shipped',item_id=uid,route=route,zone=zone))
        history.append(dict(**request,shipped_tick=rec['received_tick'],kind='boundary_shipped_after_physical_absence'))
        expected_exits.append(dict(event='boundary_exit',tick=rec['removed_tick'],item_id=uid,
                                   zone=zone,body_path='/World/Bodies/'+uid))
        x=result['supported_exports'][uid]
        require(x['item_id']==uid and x['body_path']=='/World/Bodies/'+uid and x['route']==route
                and x['receiver']==route+'_03' and x['tick']<at-REST and x['body_trailing_edge_y_m']>2.55,
                'missing upstream support evidence')
    same(exits,sorted(expected_exits,key=lambda e:e['tick']),'unexpected or duplicate exit')
    same([e for e in records if e['operation'] in ('boundary_collection_requested','boundary_shipped')],
         sorted(expected,key=lambda e:e['tick']),'mechanical collection history')
    sink=result['outbound']['boundary_collection']
    same(sorted(history,key=lambda r:r['shipped_tick']),sink['shipped'],'mechanical shipment mismatch')
    require(not sink['requests'] and sink['enabled'] is True,'unresolved mechanical shipment')
    return removed,sink['shipped']


def support(body,uid,route,weight,package):
    """Compute oriented extents and vertical reaction, apart from the zone sensor."""
    require(body['body_path']=='/World/Bodies/'+uid,'wrong rigid body')
    pose=dict(p=body['position_world_m'],q=body['orientation_wxyz'])
    norm(pose['p'])
    require(abs(norm(pose['q'],4)-1)<1e-5 and norm(body['velocity'][:3])<=.01,'moved or invalid body')
    sx,sy,sz=package['body_size_m']
    pts=[world([a*sx/2,b*sy/2,c*sz/2],pose) for a in (-1,1) for b in (-1,1) for c in (-1,1)]
    lo,hi=list(map(min,zip(*pts))),list(map(max,zip(*pts)))
    near(body['aabb_min_world_m'],lo,1e-6,'min extent')
    near(body['aabb_max_world_m'],hi,1e-6,'max extent')
    center=-.45 if route=='GOOD' else .05
    require(center-.12<=lo[0] and hi[0]<=center+.12 and 4.95+.015<lo[1] and hi[1]<5.55-.015
            and abs(lo[2]-.8)<.005,'body not inside terminal')
    key='OUTBOUND:'+route+'_07'
    force=0.
    for group in ('support_forces_N','mechanism_contact_forces_N','handling_contact_forces_N','friction_forces_N'):
        for name,v in body[group].items():
            magnitude=norm(v)
            if name==key and group in ('handling_contact_forces_N','friction_forces_N'):
                force+=v[2]
            else:
                require(magnitude<=1e-5,'foreign support on dock')
    require(weight>0 and force>=WEIGHT_FRACTION*weight,'insufficient measured support')
    return force


def compare_lid(capper,body,uid,m,final,removed=False):
    lid='L'+uid
    record=capper['retainers'][lid]
    require(record==final and not record['broken'] and record['body_id']==uid,'changed retainer or lid')
    pair=capper['pairs'][uid+':'+lid]
    verify_lid=pair['lid']
    require(verify_lid==capper['lid_states'][lid] and abs(norm(verify_lid['q'],4)-1)<1e-5,'lid identity or orientation')
    norm(verify_lid['p'])
    require(seated(pair['body'],verify_lid,m['package'],m['capper_plan']),'failed independent seated geometry')
    if removed:
        near(pair['body']['p'],body['position_after_m'],1e-6,'parked body')
        near(verify_lid['p'],body['lid']['position_after_m'],1e-6,'parked lid')
    else:
        near(pair['body']['p'],body['position_world_m'],1e-6,'pose disagreement')
        near(pair['body']['q'],body['orientation_wxyz'],1e-6,'orientation disagreement')
    return verify_lid['p']


def validate_wait(row,uid,zone):
    im=row['images'][zone]
    require(all(im[field]==[uid] for field in ('present','fully_inside','stopped')) and
            abs(im['belt_speed_m_s'])<=.01 and row['commands'][zone]==0.,'terminal not stopped or not alone')
    require(not any(uid in img['present'] for name,img in row['images'].items() if name!=zone),'duplicate observed body')
    positioned=row['control']['transport']['positioners'][zone]
    require(positioned['item_id']==uid and positioned['parked'] is True and positioned['released'] is False,
            'unparked collection')


def audit_physics(folder,m,result,receipts,removed,history,observations):
    begin={uid:rec['requested_tick']-REST for uid,rec in receipts.items()}
    scans=Counter()
    frames=Counter()
    minimum={}
    phase={}
    rows=result['samples']*12
    package=m['package']
    retention=result['physical_retainers']['B']['LB000']
    all_ids=list(m['initial_locations'])+[uid for lane in 'AB' for uid in m['boundary_supply']['body_pool_ids'][lane]]
    masses={u:observations[u]['kg']+package['body_tare_kg'] for u in TARGETS}
    for uid in TARGETS:
        require(abs(masses[uid]-result['actual_body_masses_kg'][all_ids.index(uid)])<=1e-6,'wrong actual body mass')
    with gzip.open(folder/'outbound_physics_witnesses.jsonl.gz','rb') as out, gzip.open(folder/'capper_physics_witnesses.jsonl.gz','rb') as cap:
        for frame in range(1,rows+1):
            tick=frame*5
            # Every C scan, plus every physical step from each rest start through the absence confirmation.
            selected=[u for u in TARGETS if begin[u]<=tick<=receipts[u]['received_tick']]
            raw=out.readline()
            aa=cap.readline()
            bb=cap.readline()
            require(all(s.endswith(b'\n') for s in (raw,aa,bb)),'truncated physical stream')
            if tick%SCAN and not selected:
                continue
            row=decode(raw)
            require(row['tick']==tick and row['frame']==frame and abs(row['sim_s']-tick/600)<1e-7
                    and row['body_ids']==all_ids,'physical time or ID census')
            if tick%SCAN==0:
                boundary=row['control']['boundary_collection']
                same(boundary['shipped'],[h for h in history if h['shipped_tick']<=tick],'premature shipment')
                same(boundary['requests'],[removed[u]['request'] for u in ('B000','A000')
                     if receipts[u]['requested_tick']<=tick<=receipts[u]['removed_tick']],'lost request')
                for uid,rec in receipts.items():
                    if tick>=rec['received_tick']:
                        require(uid not in row['items'] and not any(uid in im['present'] for im in row['images'].values())
                                and row['physical_items'][uid]==result['physical_items'][uid],'absent body reappeared')
            for uid in selected:
                rec=receipts[uid]
                zone=rec['route']+'_07'
                gone=removed[uid]
                tag=row['physical_items'][uid]
                require(tag['body_path']=='/World/Bodies/'+uid and tag['in_transit'] is None,'custody discontinuity')
                if tick>=rec['removed_tick']:
                    require(uid not in row['items'] and tag['owner']=='BOUNDARY_SINK' and
                            tag==result['physical_items'][uid],'missing exit custody')
                else:
                    require(tag['owner']==zone and uid in row['items'],'premature removal')
                if uid=='B000':
                    capper=decode(bb)
                    require(capper['lane']=='B' and capper['frame']==frame and abs(capper['sim_s']-tick/600)<1e-7,
                            'capper chronology')
                    if tick>rec['removed_tick']:
                        compare_lid(capper,gone,uid,m,retention,removed=True)
                if tick>rec['removed_tick']:
                    continue
                if tick%SCAN==0:
                    validate_wait(row,uid,zone)
                body=gone['pre_removal_body'] if tick==rec['removed_tick'] else row['items'][uid]
                expected_weight=masses[uid]*9.81
                measured=support(body,uid,rec['route'],expected_weight,package)
                if uid=='B000':
                    pos=compare_lid(capper,body,uid,m,retention)
                    if tick==rec['removed_tick']:
                        near(pos,gone['lid']['position_before_m'],1e-6,'lid on removal')
                if tick>=rec['requested_tick']:
                    minimum[uid]=min(minimum.get(uid,math.inf),measured/expected_weight)
                    scans[uid]+=int(tick%SCAN==0)
                    frames[uid]+=1
                if tick==rec['removed_tick']:
                    exit=tag['exit']
                    require(exit['tick']==tick and exit['zone']==zone and exit['kind']=='boundary_exit'
                            and all(exit['checks'].values()),'bad exit witness')
                    metrics=exit['metrics']
                    near(gone['position_before_m'],body['position_world_m'],1e-6,'departure pose')
                    for k in ('position_world_m','aabb_min_world_m','aabb_max_world_m'):
                        near(metrics[k],body[k],1e-6,'exit geometry')
                    for record in (metrics,gone):
                        require(abs(record['receiving_support_N']-measured)<1e-5 and
                                abs(record['actual_body_weight_N']-expected_weight)<1e-5,'departure load')
                    phase[uid]=dict(start_tick=begin[uid],removal_tick=tick,receipt_tick=rec['received_tick'])
        require(not out.read(1) and not cap.read(1),'trailing body or lid records')
    require(dict(scans)=={'A000':1,'B000':201} and dict(frames)=={'A000':1,'B000':1201},'hold coverage')
    return dict(mechanical=phase,support_minimum_fraction=minimum,hold_scan_endpoints=dict(scans),
                hold_frame_endpoints=dict(frames),physics_frames=rows)


INPUTS=('manifest.json','result.json','native_line/join.json','native_line/result.json','native_line/line_res.csv',
        'dry_plc_trace.jsonl.gz','dry_plc_journal.jsonl','native_line/wet_plc_trace.jsonl','wet_transactions.jsonl',
        'boundary_removals.json','outbound_control_events.json','physical_events.json','closure_formation.json',
        'liquid_transfer_events.json','outbound_physics_witnesses.jsonl.gz','capper_physics_witnesses.jsonl.gz',
        'quality_summary.json','quality_events.jsonl','planned_stop_restart.json')


def auditable(folder):
    require(not any((folder/f).exists() for f in ('failure.json','result_partial.json','identity_refusal.json')),
            'failed or incomplete attempt')
    m=read(folder/'manifest.json')
    result=read(folder/'result.json')
    same(m['s1_quality_release'],POLICY,'not the declared first-article policy')
    native=m['plan']['native_line']
    require(native['lane_heads']=={'A':[1,'A'],'B':[2,'B']} and
            [v['program'] for v in native['lines']]==['R1,CIP,R2','R2,CIP,R1'],'wrong lane or recipe schedule')
    require(m['order_count']==2 and m['weak_body']=='A000' and m['case']=='weak_closure'
            and m['s1_clock_guard']['frequency_hz']==120 and m['plan']['physics_dt_s']==1/120
            and result['whole_testbed_qualified'] is False and m['development_unadmitted'] is True and
            all(result[key] is True for key in ('component_endpoint','component_expectation_met',
                 'actual_ROS2_control','actual_PLC_dose_coupling','actual_PLC_dry_control','actual_PLC_wet_control')),
            'wrong commissioning scope')
    require(list(m['initial_locations'])==[f'{lane}{n:03d}' for lane in 'AB' for n in range(9)],'unexpected initial IDs')
    for path,key in [('configs/design/s1_quality_release_v1.json','s1_quality_release'),
                     ('configs/design/outbound_receiving_v4.json','outbound_plan'),
                     ('configs/design/capping_commissioning_v3.json','capper_plan'),
                     ('configs/design/reference_package_v3.json','package')]:
        src=folder/'source'/path
        require(digest(src)==m['source_sha256'][path] and read(src)==m[key]==read(ROOT/path),'profile mismatch '+path)
    require(m['outbound_plan']['boundary_collection']['rest_s']==60.0 and
            m['outbound_plan']['minimum_stationary_speed_m_s']==.01,'terminal criteria')
    require(type(result['samples']) is int and 0<result['samples']<=9000 and
            abs(result['samples']/10-result['final_sim_s'])<1e-7,'short simulation horizon')
    require(result['planned_stop']['restart']==read(folder/'planned_stop_restart.json'),'restart report differs')
    for key in ('customer_released','customer_deliveries','customer_releases','customer_count'):
        require(key not in result or result[key] in (0,[],{}),'unexpected customer credit')
    return m,result


def run(folder):
    m,result=auditable(folder)
    end=result['samples']*60
    dry=dry_records(folder,end)
    lots,join=wet_records(folder,dry,end)
    measurements=physical_fill(folder,lots,join,result)
    summary=read(folder/'quality_summary.json')
    same(summary,result['quality_release'],'report and summary disagree')
    with (folder/'quality_events.jsonl').open('rb') as file:
        receipts=reconcile(dry,lots,summary,records(file),end,join)
    removed,history=check_history(folder,result,receipts,dry)
    forms=read(folder/'closure_formation.json')
    for uid,route in TARGETS.items():
        lids=[e for e in forms if e['body']==uid or e['lid']=='L'+uid]
        require(len(lids)==1 and lids[0]['body']==uid and lids[0]['lid']=='L'+uid,'closure binding')
        record=result['physical_retainers'][uid[0]]['L'+uid]
        require(record['body_id']==uid and record['formed_frame']==lids[0]['frame'] and
                record['joint_path']==lids[0]['path'] and record['broken'] is (route=='REJECT'),
                'retainer mismatch')
    physics=audit_physics(folder,m,result,receipts,removed,history,measurements)
    require(not measurements['B000']['inside_candidate_limits'] and
            abs(measurements['B000']['share']-.5687464562087451)<1e-10,'missing expected B000 regression')
    return dict(passed=True,scope='Two-order commissioning only. External QA slot is a custody record. '
                'Physical evidence ends at the terminal. No assay, release, replenishment or purity qualification.',
                dry_transactions=dry['count'],wet_join_tick=join,physical_grants=len(lots),stop_ticks=dry['transitions'],
                first_per_batch=[uid for uid,v in lots.items() if v['first']],receipts=receipts,
                mechanical_exits=len(removed),quarantine_stock=summary['qa_slots'],reject_stock=['A000'],
                customer_released=[],assay_performed=False,grade_certified=False,physical=physics,
                evaluator_only_packet_grades={uid:measurements[uid] for uid in TARGETS})


def audit(folder):
    folder=Path(folder)
    try:
        report=run(folder)
    except Exception as exc:
        report=dict(passed=False,error=type(exc).__name__+': '+str(exc),grade_certified=False)
    report.update(whole_testbed_qualified=False,formal_rank=None,
                  reader_sha256=digest(Path(__file__)),geometry_reader_sha256=digest(ROOT/'setup/audit_capping.py'),
                  input_sha256={name:digest(folder/name) for name in INPUTS if (folder/name).is_file()})
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    with args.output.open('x',encoding='utf-8') as f:
        result=audit(args.folder)
        json.dump(result,f,indent=2,allow_nan=False)
    print(json.dumps({k:v for k,v in result.items() if k!='input_sha256'},allow_nan=False))
    sys.exit(0 if result['passed'] else 1)
