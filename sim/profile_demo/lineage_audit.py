"""Independent reconstruction of the cross-process ledgers. Standard library only.

No simulator, producer, detector or campaign scoring code is imported. Timestamps
are expressed as ticks on the simulation lattice. Saved pose samples are sparser.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

def need(condition,label):
    if not condition:
        raise ValueError(label)

def get(p):
    return json.loads(p.read_bytes())

def stream(p):
    with p.open(encoding='utf-8') as f:
        for line in f:
            yield json.loads(line)

def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def ticks(x):
    n=round(x*60)
    need(abs(n-x*60)<1e-5,'Non-grid time')
    return n


def check_stocks(s,items):
    state=get(s/'plant_final/final_physical_state.json')
    book=get(s/'plant_final/summary.json')['balance']
    need(state['active_job'] is None,'Unretired job')
    cip=state['cip']
    terms=[cip['waste'],*cip['films'].values()]
    for line in state['lines'].values():
        terms.extend(line['inventory'])
    terms.extend([items[k]['packet'] for k in state['queue_ids']])
    terms.append([state['water_kg']+state['hot_mass_kg']+state['cold_mass_kg'],
                  cip['hot_tracer_kg']+cip['cold_tracer_kg'],
                  state['hot_energy_j']+state['cold_energy_j']+state['water_c']*state['water_kg']*state['cp']])
    residual=[]
    for i in range(3):
        inventory=math.fsum(v[i] for v in terms)
        energy=(book['heater_j']+book['chiller_electric_j']-book['rejected_heat_j']+book['ambient_j']) if i==2 else 0.
        need(abs(book['inventory'][i]-inventory)<(1e-5 if i==2 else 1e-8),'Inventory changed')
        residual.append(inventory-book['initial'][i]-book['incoming'][i]+book['outgoing'][i]-energy)
        need(abs(residual[-1])<(1. if i==2 else 1e-6),'Balance')
    return residual


def independent_arm(group,folder,arm,spec):
    src=group/arm
    if (src/'failed.json').exists():src=group/(arm+'_retry')
    native=src/'native'
    s=native/'server'
    p=s/'plant_final'
    client=get(native/'client/result.json')
    enrollment=get(src/'completed.json')
    need(enrollment['protocol_sha256']==digest(group.parent/'protocol.json') and
         enrollment['profile_sha256']==digest(group/'profile.json'),'Protocol changed')
    need(client['task_success'] and get(native/'result.json')['passed'] and get(s/'integrated_result.json')['passed'],'Native failure')
    need(get(native/'manifest.json')['controller']=='external_topics','Controller')
    for name,h in get(native/'manifest.json')['source_hashes'].items():
        need(digest(native/'source'/name)==h,'Missing or altered native source '+name)
    config=get(s/'coupling_config.json')
    study=config['handoff_study']
    count=spec['n']
    end=count*75+13+70
    need(config==get(src/'campaign.json') and config['plant_seed']==spec['seed'] and
         config['jobs']==count and study['end_tick']==end and study['delay_generation']==1 and
         study['hold_s']==(13 if arm=='case' else 0),'Study config')
    need(get(s/'plant_final/summary.json')['seed']==spec['seed'],'Wrong physical seed')
    epoch=ticks(get(s/'warmup_boundary.json')['plant_time_s'])
    catalog=get(native/'source/configs/scenarios/plantwide_runtime_v1.json')
    need(catalog['downstream']['queue_slots']==12 and catalog['downstream']['items_per_job']==2,'Source capacity')
    geo=get(s/'resolved_cell_config.json')
    need(geo['oracle']['stable_output_s']==.5,'Dwell')
    # Collect deliveries and 1 Hz detector inputs by walking the raw poses once.
    work=None
    entered=None
    outputs={}
    observations=[]
    last=-1
    offset=None
    prev_state=0
    for row in stream(s/'part_trace.jsonl'):
        time=ticks(row['time_s'])
        origin=ticks(row['global_time_s'])-time
        if offset is None:
            offset=origin
            need(0<=time<60,'Initial pose')
        else:need(0<time-last<=4,'Pose sampling')
        need(origin==offset and -1e-7<=row['global_time_s']-row['plant_integrated_time_s']<=.100001,'Clock alignment')
        while len(observations)<end and len(observations)*60<time:
            observations.append(prev_state)
        job=row['job_id']
        clear=job is not None and not row['held_objects']
        def near(kind,tol):
            return sum((x-y)**2 for x,y in zip(row['part_position'],geo['stations'][kind]))<tol*tol
        prev_state=int(clear and near('machine',geo['inspection']['position_tolerance_m']))
        seated=clear and row['process_complete'] and near('output',geo['oracle']['output_position_tolerance_m']) and (
            sum(x*x for x in row['part_velocity'])<geo['oracle']['output_speed_tolerance_m_s']**2)
        if not seated:
            work=entered=None
        elif job!=work:
            work=job
            entered=time
        elif time-entered>=30:
            outputs.setdefault(job,time)
        last=time
    need(last>=end*60 and len(outputs)==count and len(observations)==end,'Censored physical trace')
    need(observations==get(src/'observations.json'),'Observation differs')
    # Reconstruct the 25-sample threshold and a one-second merge without the plug-in.
    scores=get(folder/(arm+'_scores.json'))
    need(len(scores)==end,'Incomplete monitor evidence')
    starts=[]
    last_on=-10
    positive=set()
    for t,score in enumerate(scores):
        on=0
        while on<=t and observations[t-on]:
            on+=1
        need(score==[t,t,on/48],'Altered score')
        if t and on>=25:
            if t-last_on>2:starts.append(t)
            last_on=t
            positive.add(t)
    log=get(folder/(arm+'.json'))
    need(log['epoch']==epoch and log['offset']==offset and log['end']==60*end,'Clock readout')
    hold=[ticks(v['time_s']) for v in client['events'] if v['event'].startswith('handoff_hold_')]
    need(hold==log['hold'] and len(hold)==(2 if arm=='case' else 0),'Wrong hold')
    need(log['sim_sources']==get(native/'manifest.json')['source_hashes'] and
         log['warm_sha256']==digest(s/'plant_warmup/items.jsonl'),'Source identity')
    if hold:need(780<=hold[1]-hold[0]<840,'Hold duration')
    held=set(range(hold[0]//60,math.ceil(outputs[client['completed_jobs'][0]]/60)+1)) if hold else set()
    healthy=set(range(1,end))-held
    alarm=log['monitor']
    need([60*t for t in starts]==alarm['starts'] and alarm['false_starts']==len(set(starts)&healthy)
         and len(healthy)*60==alarm['clean_ticks'] and len(healthy&positive)*60==alarm['clean_positive_ticks'],'Alarm disagreement')
    want=next((t*60 for t in starts if t in held and t<min(held)+60),None)
    need(alarm['match']==want,'Warning attribution')
    # An independent queue reconstruction uses ordered item admissions and job
    # records, starting with the warm-up inventory rather than replaying all claims.
    warm=get(s/'plant_warmup/final_physical_state.json')
    ready=warm['active_job']['items']+warm['queue_ids']
    need(len(ready)==12 and len(set(ready))==12,'Bad initial queue')
    extra=[]
    freed=[]
    for event in stream(p/'events.jsonl'):
        at=ticks(event['time_s'])-offset
        if at<0 or at>=end*60:continue
        if event['event']=='cip_started':
            extra.append(dict(at=at,event='cip_started',identity=event['cycle_id']))
        if event['event']=='state_change' and not event['value']:
            if event['signal']=='queue_full':freed.append(at)
            if event['signal'] in ('A_buffer_wait','B_buffer_wait'):
                extra.append(dict(at=at,event='buffer_wait_cleared',identity=event['signal']))
    need(extra==log['exploratory'],'Exploratory phase mismatch')
    products=list(stream(p/'items.jsonl'))
    items={i['id']:i for i in products}
    need(len(items)==len(products),'Duplicate products')
    admitted=[i for i in products if ticks(i['queued_at'])>epoch]
    ordered=ready+[i['id'] for i in admitted]
    need(all(a['queued_at']<=b['queued_at'] for a,b in zip(admitted,admitted[1:])),'Admission order')
    need(ordered[2*count:]==get(p/'final_physical_state.json')['queue_ids'],'Queue tail')
    physical=[j for j in stream(p/'jobs.jsonl') if j['backend']=='isaac-ros2']
    need(len(physical)==len(log['jobs'])==count and list(outputs)==client['completed_jobs'],'Job count or order')
    received=list(stream(s/'actor_events.jsonl'))
    need(len(received)==2*count,'Missing body events')
    ack=[x for x in client['events'] if x['event']=='physical_job_committed']
    good=[]
    for j,record in enumerate(physical):
        key=record['id']
        result=log['jobs'][j]
        ids=ordered[2*j:2*j+2]
        a,b=received[2*j:2*j+2]
        need(record['items']==ids==a['items']==[x['item'] for x in result['members']],'Wrong physical members')
        need(record['delivered'] and key==client['completed_jobs'][j]==a['job_id']==b['job_id']==result['job']==ack[j]['job_id'],'Job ID')
        need(ack[j]['response']['accepted'] and ack[j]['response']['committed_job']==key and
             ticks(ack[j]['time_s'])==result['client_observed'],'Missing acknowledgement')
        need(ticks(record['started_at'])==ticks(a['global_time_s'])==result['born']+offset and
             ticks(record['completed_at'])==ticks(b['global_time_s'])==result['acknowledged']+offset and
             result['born']<=outputs[key]==result['output']<=result['acknowledged']<end*60,'Wrong endpoints')
        kg=0.
        ok=True
        for ident,w in zip(ids,result['members']):
            item=items[ident]
            need(item['line']==w['line'] and item['recipe']==w['recipe'] and
                 ticks(item['time_s'])==ticks(item['queued_at'])==w['enqueued']+offset and
                 ticks(item['due_s'])==w['line_due']+offset,'Product provenance')
            need(item['packet'][0]==w['kg'] and item['batch_lineage_kg']==w['lineage_kg'] and
                 abs(math.fsum(w['lineage_kg'].values())-item['packet'][0])<1e-7,'Batch lineage')
            need(abs(item['packet'][1]-w['share']*w['kg'])<1e-8 and item['good']==w['good'] and
                 item['custody']==('shipped' if item['good'] else 'rejected'),'Product quality')
            kg+=item['packet'][0]
            ok &= item['good']
        need(abs(kg+a['tare_kg']-a['measured_mass_kg'])<1e-5 and abs(kg-record['contents_kg'])<1e-8 and
             abs(kg-result['contents_kg'])<1e-8 and ok==result['good'],'Job mass or quality')
        good.append(ok)
    need(abs(sum(i['good_kg'] for i in items.values() if i['custody']=='shipped')-
             get(p/'summary.json')['shipped_kg'])<1e-6,'Shipped mass')
    residual=check_stocks(s,items)
    return dict(outputs=list(outputs.values()),arrivals=[(ticks(x['queued_at'])-offset,x['id']) for x in admitted],free=freed,
                claims=[ticks(x['started_at'])-offset for x in physical],good=good,offset=offset,
                acknowledged=[ticks(x['completed_at'])-offset for x in physical],residual=residual,
                warning=want,hold=hold,positive=len(healthy&positive),false=len(healthy&set(starts)),healthy=len(healthy),
                seconds=end,verified_items=count*2,raw_alarms=starts,recorded_sample_ticks=last)


def verify_pair(p,ref,other,hold):
    x=ref['outputs']
    y=other['outputs']
    n=len(x)
    ticks_end=ref['seconds']*60
    deadline=[4500+4347*k for k in range(n)]
    marks=[j+1 for j in range(n) if x[j]<=deadline[j]<y[j]]
    need(marks==p['incremental_misses'],'Incremental deadline mismatch')
    for j,r in enumerate(p['jobs']):
        need(r['due']==deadline[j] and r['output_shift']==y[j]-x[j] and
             r['ref_late']==(x[j]>deadline[j]) and r['case_late']==(y[j]>deadline[j])
             and r['ack_shift']==other['acknowledged'][j]-ref['acknowledged'][j]
             and r['claim_shift']==other['claims'][j]-ref['claims'][j],'Stage times')
    need(p['alarm_tick']==other['warning'] and p['false_starts']==ref['false']+other['false']
         and p['clean_ticks']==60*(ref['healthy']+other['healthy']) and
         p['clean_positive_ticks']==60*(ref['positive']+other['positive']),'Clean budget')
    harm=deadline[marks[0]-1] if marks else None
    need(p['first_incremental_due']==harm and p['alarm_lead_to_first_miss']==(
         harm-other['warning'] if harm is not None and other['warning'] is not None else None),'Alarm lead')
    # Verify the queue-full interval from the first claim and the two later
    # admissions. PLC queue_full transitions are sampled every 100 ms.
    for i,a in enumerate((ref,other)):
        need(len([u for u,k in a['arrivals'] if u<hold])==2 and a['claims'][0]<hold<a['claims'][1],
             'Different queue condition at hold')
        need(0<=p['queue_free_ticks'][i]-a['claims'][1]<=6,'Free slot outside plant sampling bound')
        need(p['queue_free_ticks'][i]==next(x for x in a['free'] if x>=hold),'Queue sensor timestamp')
        full=0
        admitted=claimed=0
        for t in range(hold,ticks_end):
            while admitted<len(a['arrivals']) and a['arrivals'][admitted][0]<=t:admitted+=1
            while claimed<len(a['claims']) and a['claims'][claimed]<=t:claimed+=1
            full+=int(admitted==2*claimed)
        need(full==p['queue_full_ticks_since_hold'][i],'Full queue exposure')
        need([k for u,k in a['arrivals'][2:4]]==p['first_group'],'First two admissions')
    need(p['first_group_generation']==8 and p['first_group']==p['jobs'][7]['members'] and
         p['first_group_enqueue_shifts']==[b[0]-a[0] for a,b in zip(ref['arrivals'][2:4],other['arrivals'][2:4])]
         and p['first_group_output_shift']==y[7]-x[7],'First affected job')
    for i,(arm,key) in enumerate(((ref,'reference'),(other,'candidate'))):
        measured=p['first_group_stages'][key]
        path=[p['queue_free_ticks'][i],arm['arrivals'][3][0],arm['claims'][7],arm['outputs'][7],arm['acknowledged'][7]]
        need(path==sorted(path) and [measured[n] for n in ('slot_available','admission_after_slot','queue_wait','handling','confirmation')]==
             [b-a for a,b in zip([0]+path,path)],'Timing decomposition')
    stages=p['first_group_stages']
    need(all(stages['candidate'][k]-v==stages['difference'][k] for k,v in stages['reference'].items()),'Stage differences')
    # Independent integral from dense per-tick counts, including zero-deficit tails.
    for name,required,observed in [('gap',x,y),('reference_backlog',deadline,x),('candidate_backlog',deadline,y)]:
        a=b=area=peak=0
        for now in range(hold if name=='gap' else 0,ticks_end):
            while a<n and required[a]<=now:a+=1
            while b<n and observed[b]<=now:b+=1
            area+=max(a-b,0)
            peak=max(peak,a-b)
        need(p[name]['area_package_ticks']==area and p[name]['peak_packages']==peak,'Output integral')
    for name,cutoff in [('good_counts_at_plan',deadline[-1]),('good_counts_at_cutoff',ticks_end)]:
        need(p[name]==[sum(t<=cutoff and good for t,good in zip(a['outputs'],a['good'])) for a in (ref,other)],'Good output')
    state='no_positive_excursion'
    consecutive=0
    confirmation=None
    for j,delta in enumerate(b-a for a,b in zip(x,y)):
        if state=='no_positive_excursion':
            if delta>60:state='unresolved_at_cutoff'
        elif state=='unresolved_at_cutoff':
            consecutive=consecutive+1 if abs(delta)<=60 else 0
            if consecutive==2:
                state='observed_recovery'
                confirmation=j+1
        elif abs(delta)>60:state='relapsed'
    need(p['recovery']==dict(status=state,confirmation_job=confirmation),'Recovery classification')


def run(group,output):
    protocol=get(group.parent/'protocol.json')
    spec=next(v for v in protocol['runs'] if group.name==f"s{v['seed']}_n{v['n']}")
    need(digest(group.parent/'inspection_dwell.py')=='4d648fe033280e7cd3445186fd5de265e0d4ac0be127ee023508e9ee8cf41d97','Detector digest')
    arms={name:independent_arm(group,output,name,spec) for name in spec['arms']}
    results=get(output/'lineage.json')
    for name in set(arms)-{'reference'}:
        verify_pair(results[name],arms['reference'],arms[name],arms['case']['hold'][0])
    return {'passed':True,'arms':arms,'verified_pairs':len(arms)-1}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('group',type=Path)
    parser.add_argument('results',type=Path)
    args=parser.parse_args()
    receipt=run(args.group,args.results)
    with (args.results/'audit.json').open('x') as f:
        json.dump(receipt,f,indent=2,allow_nan=False)
    print(args.group.name,'audited',receipt['verified_pairs'])
