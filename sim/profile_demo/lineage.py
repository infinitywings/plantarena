"""Measure cross-process delivery using existing CIPPlant and Isaac/ROS2 archives.

All integer times in an arm ledger use the 60 Hz ROS/physics clock. Native
0.1 s queue events are converted with the recorded per-arm clock offset.
"""
from collections import deque
from pathlib import Path
from .native_handoff import HandoffSettings
from .pilot_profile import load, put, sha, validate
from .schedule_metrics import HZ, FROZEN_DWELL, read_rows, read_arm, tick, alarms, backlog, require
from .detector_gateway import evaluate
import argparse
import json
import math


def source(folder,arm):
    root=folder/arm
    if (root/'failed.json').exists() and (folder/(arm+'_retry')/'completed.json').exists():
        return folder/(arm+'_retry')
    return root


def elapsed(t):
    return None if t is None else round(t/HZ,6)


def trajectory(root, profile, settings, delayed):
    end=settings.end_tick*HZ
    config={'seed':settings.seed,'jobs':settings.jobs,'generation':settings.delay_generation,'hold_s':settings.hold_s}
    t=read_arm(root,config,end,delayed)
    released=t.release(t.times,t.supported)
    occ=t.observe(range(0,end,HZ))[0]
    require(occ==load(root/'observations.json'),'Occupancy differs from acquisition')
    require(released[-1]<end and released==sorted(released),'Censored or nonserial delivery')
    witness=load(root/'robot-witness.json')
    require([tick(r['physical_time_s']) for r in witness['receipts']]==released,'Support reader disagrees')
    require(profile['objects']['defense']['input_ports']==['instrument.reported'],'Unexpected detector inputs')
    return t,released,occ


def physical(folder, arm, protocol, output):
    root=source(folder,arm)
    profile=load(folder/'profile.json')
    validate(profile)
    settings=HandoffSettings.from_objects(profile['objects'])
    d=arm=='case'
    done=load(root/'completed.json')
    require(done['arm']==arm and done['tag']==folder.name and done['profile_sha256']==sha(folder/'profile.json')
            and done['protocol_sha256']==sha(folder.parent/'protocol.json'),'Acquisition provenance mismatch')
    require(settings.campaign(d)==load(root/'campaign.json'),'Campaign mismatch')
    n=root/'native'
    s=n/'server'
    plant=s/'plant_final'
    require(done['trace_sha256']==sha(s/'part_trace.jsonl') and done['manifest_sha256']==sha(n/'manifest.json'),
            'Native files changed')
    require(load(s/'integrated_result.json')['passed'],'Failed integration')
    t,delivered,occ=trajectory(root,profile,settings,d)
    epoch=tick(load(s/'warmup_boundary.json')['plant_time_s'])
    offset=tick(load(root/'robot-witness.json')['clock_offset'])
    end=settings.end_tick*HZ
    events=read_rows(plant/'events.jsonl')
    items={i['id']:i for i in read_rows(plant/'items.jsonl')}
    actors=read_rows(s/'actor_events.jsonl')
    client=load(n/'client/result.json')
    acks=[q for q in client['events'] if q['event']=='physical_job_committed']
    require(len(acks)==settings.jobs,'Missing client receipts')
    queue=deque()
    changes=[]
    free=[]
    admitted=[]
    for ev in events:
        at=tick(ev['time_s'])-offset
        op=ev['event']
        if op=='item_enqueued':
            item=items[ev['item_id']]
            require(tick(item['queued_at'])==at+offset and item['line']==ev['line'] and
                    abs(item['mass_kg']-ev['mass_kg'])<1e-8,'Bad plant admission')
            queue.append(item['id'])
            if at>=0:admitted.append((at,item['id']))
        elif op=='job_claimed':
            require(len(ev['items'])==protocol['group_size'] and len(queue)>=len(ev['items']),'Invalid group size')
            for ident in ev['items']:
                require(queue.popleft()==ident,'FIFO mismatch')
        elif op=='state_change' and ev['signal']=='queue_full' and not ev['value'] and at>=0:
            free.append(at)
        if op in ('item_enqueued','job_claimed'):
            require(len(queue)<=protocol['queue_items'],'Queue overflow')
            changes.append((at,len(queue)))
    require(list(queue)==load(plant/'final_physical_state.json')['queue_ids'],'Final queue mismatch')
    jobs=[]
    for index,((ident,ids),release,ack) in enumerate(zip(t.identities,delivered,acks,strict=True)):
        birth,retire=actors[2*index:2*index+2]
        committed=tick(retire['global_time_s'])-offset
        require(ack['job_id']==ident==ack['response']['committed_job'] and ack['response']['accepted'],'Wrong acknowledgement')
        require(t.births[index]<=release<=committed,'Delivery outside job lifetime')
        cargo=[]
        for uid in ids:
            item=items[uid]
            require(abs(sum(item['batch_lineage_kg'].values())-item['mass_kg'])<1e-7,'Member lineage mismatch')
            require(tick(item['queued_at'])<=tick(birth['global_time_s']),'Claim before production')
            cargo.append(dict(item=uid,line=item['line'],recipe=item['recipe'],line_due=tick(item['due_s'])-offset,
                    enqueued=tick(item['queued_at'])-offset,good=item['good'],kg=item['mass_kg'],
                    share=item['b_fraction'],lineage_kg=item['batch_lineage_kg']))
        kg=sum(x['kg'] for x in cargo)
        require(abs(birth['measured_mass_kg']-kg-birth['tare_kg'])<1e-5,'Payload mismatch')
        jobs.append(dict(job=ident,generation=index+1,members=cargo,born=t.births[index],output=release,
                    acknowledged=committed,client_observed=tick(ack['time_s']),contents_kg=kg,
                    good=all(it['good'] for it in cargo),good_kg=sum(it['kg'] for it in cargo if it['good'])))
    detector=folder.parent/protocol['detector']
    require(sha(detector)==protocol['detector_sha256']==FROZEN_DWELL,'Detector bytes changed')
    header=dict(semantic='inspection_fixture_occupancy',unit='item',scale=1)
    scores,_=evaluate(detector,occ,header,2.)
    put(output/(arm+'_scores.json'),scores)
    win=[t.hold[0]//HZ*HZ,math.ceil(delivered[settings.delay_generation-1]/HZ)*HZ+HZ] if t.hold else []
    mon=alarms(range(0,end,HZ),[x[-1] for x in scores],HZ,HZ,end,win,HZ,min(win[1],win[0]+60*HZ) if win else 0)
    sampled=0
    cleaning=0
    extra=[]
    for ev in events:
        at=tick(ev['time_s'])-offset
        if not 0<=at<end:continue
        if ev['event']=='cip_started':
            extra.append(dict(at=at,event='cip_started',identity=ev['cycle_id']))
        if ev['event']=='state_change' and ev['signal'].endswith('_buffer_wait') and not ev['value']:
            extra.append(dict(at=at,event='buffer_wait_cleared',identity=ev['signal']))
    with (plant/'trace.jsonl').open() as f:
        for l in f:
            z=json.loads(l)
            if epoch<=tick(z['time_s'])<end+offset:
                sampled+=1
                cleaning+=int(z['cip']['phase']!='IDLE')
    return dict(arm=arm,seed=settings.seed,jobs=jobs,offset=offset,epoch=epoch,end=end,hold=t.hold,
                queue_changes=[a for a in changes if 0<=a[0]<=end],free=free,admissions=admitted,window=win,
                monitor=mon,live_plant_samples=sampled,active_cip_samples=cleaning,exploratory=extra,
                warm_sha256=sha(s/'plant_warmup/items.jsonl'),sim_sources=load(n/'manifest.json')['source_hashes'])


def match_members(a,b):
    return a['job']==b['job'] and all(
        (m['item'],m['line'],m['recipe'],m['line_due'])==(q['item'],q['line'],q['recipe'],q['line_due'])
        for m,q in zip(a['members'],b['members'],strict=True))


def recovery(shifts,tol):
    excursion=next((i for i,v in enumerate(shifts) if v>tol),None)
    if excursion is None:return {'status':'no_positive_excursion','confirmation_job':None}
    hit=next((i for i in range(excursion+2,len(shifts)) if max(abs(shifts[i]),abs(shifts[i-1]))<=tol),None)
    if hit is None:return {'status':'unresolved_at_cutoff','confirmation_job':None}
    relapse=any(abs(q)>tol for q in shifts[hit+1:])
    return {'status':'relapsed' if relapse else 'observed_recovery','confirmation_job':hit+1}


def compare(ref,case,protocol,anchor):
    require(ref['seed']==case['seed'] and ref['end']==case['end'] and ref['epoch']==case['epoch'] and
            ref['warm_sha256']==case['warm_sha256'] and ref['sim_sources']==case['sim_sources'],'Unmatched simulation conditions')
    policy=protocol['service']
    first=tick(policy['first_s'])
    cadence=tick(policy['cadence_s'])
    # Overlay the delayed arm's hold instant on the matched normal arms.
    cut=anchor['hold'][0]
    end=ref['end']
    def queue_path(a):
        prior=[n for t,n in a['queue_changes'] if t<cut]
        require(prior and prior[-1]==protocol['queue_items'],'Different queue exposure')
        free=next((u for u in a['free'] if cut<=u<end),None)
        require(free is not None,'No later free slot, censored')
        new=[(u,i) for u,i in a['admissions'] if free<=u<end][:protocol['group_size']]
        require(len(new)==protocol['group_size'],'No complete post-hold group')
        return free,new
    t0,m0=queue_path(ref)
    t1,m1=queue_path(case)
    wanted=[i for _,i in m1]
    require(wanted==[i for _,i in m0],'First post-hold membership differs')
    rows=[]
    for j,(a,b) in enumerate(zip(ref['jobs'],case['jobs'],strict=True)):
        require(match_members(a,b),'Nonmatching job or line membership')
        due=first+j*cadence
        rows.append(dict(job=a['job'],generation=j+1,members=[m['item'] for m in a['members']],due=due,
                    claim_shift=b['born']-a['born'],output_shift=b['output']-a['output'],ack_shift=b['acknowledged']-a['acknowledged'],
                    ref_late=a['output']>due,case_late=b['output']>due,incremental=a['output']<=due<b['output'],
                    mass_change_kg=b['contents_kg']-a['contents_kg'],good_change_kg=b['good_kg']-a['good_kg'],
                    enqueued_shift=[y['enqueued']-x['enqueued'] for x,y in zip(a['members'],b['members'])]))
    hit=next((r for r in rows if r['members']==wanted),None)
    require(hit is not None,'Censored before new items reached stable output')
    # Report where the difference accumulated. A full queue decouples
    # plant availability from the robot's next opportunity to claim a job.
    index=hit['generation']-1
    def stages(a,m,free):
        job=a['jobs'][index]
        complete=m[-1][0]
        return dict(slot_available=free,admission_after_slot=complete-free,
                    queue_wait=job['born']-complete,handling=job['output']-job['born'],
                    confirmation=job['acknowledged']-job['output'])
    s0,s1=stages(ref,m0,t0),stages(case,m1,t1)
    difference={k:s1[k]-s0[k] for k in s0}
    require(sum(difference.values())==hit['ack_shift'],'Stage decomposition')
    # The entire queue can fill again after the first two admissions. Report
    # both that first episode and total time full over a common window.
    def full_area(a):
        state=protocol['queue_items']
        prior=cut
        total=0
        for at,size in a['queue_changes']:
            if at<cut:continue
            if state==protocol['queue_items']:total+=at-prior
            state,prior=size,at
        if state==protocol['queue_items']:total+=end-prior
        return total
    due=[r['due'] for r in rows]
    out0,out1=([j['output'] for j in a['jobs']] for a in (ref,case))
    incremental=[r['generation'] for r in rows if r['incremental']]
    harm=due[incremental[0]-1] if incremental else None
    monitor=case['monitor']
    alarm=monitor['match']
    clean=ref['monitor']['clean_ticks']+monitor['clean_ticks']
    false=ref['monitor']['false_starts']+monitor['false_starts']
    positive=ref['monitor']['clean_positive_ticks']+monitor['clean_positive_ticks']
    def counts(arm,t):
        return sum(1 for j in arm['jobs'] if j['good'] and j['output']<=t)
    gap=backlog([max(cut,v) for v in out0],[max(cut,v) for v in out1],end)
    return dict(contrast=case['arm'],jobs=rows,queue_free_ticks=[t0,t1],first_group=wanted,
        queue_full_ticks_since_hold=[full_area(a) for a in (ref,case)],
        first_group_generation=hit['generation'],first_group_enqueue_shifts=[b-a for (a,_),(b,_) in zip(m0,m1)],
        first_group_stages={'reference':s0,'candidate':s1,'difference':difference},
        first_group_output_shift=hit['output_shift'],first_group_ack_shift=hit['ack_shift'],
        first_group_late=hit['case_late'],first_group_incremental=hit['incremental'],
        incremental_misses=incremental,first_incremental_due=harm,alarm_tick=alarm,
        alarm_lead_to_first_miss=harm-alarm if harm is not None and alarm is not None else None,
        alarm_lead_to_reference_free=t0-alarm if alarm is not None else None,
        false_starts=false,clean_ticks=clean,clean_positive_ticks=positive,clean_pass=(false*3600*HZ<=clean and positive*50<=clean),
        gap=gap,reference_backlog=backlog(due,out0,end),candidate_backlog=backlog(due,out1,end),
        good_counts_at_plan=[counts(a,due[-1]) for a in (ref,case)],
        good_counts_at_cutoff=[counts(a,end) for a in (ref,case)],
        recovery=recovery([r['output_shift'] for r in rows],tick(policy['tolerance_s'])))


def run(folder,output):
    output.mkdir(exist_ok=False,parents=True)
    protocol=load(folder.parent/'protocol.json')
    entry=next(v for v in protocol['runs'] if folder.name==f"s{v['seed']}_n{v['n']}")
    arms={}
    for a in entry['arms']:
        arms[a]=physical(folder,a,protocol,output)
        put(output/(a+'.json'),arms[a])
    comparison={a:compare(arms['reference'],arms[a],protocol,arms['case']) for a in arms if a!='reference'}
    put(output/'lineage.json',comparison)
    print(folder.name,'verified members',comparison['case']['first_group'],'job',comparison['case']['first_group_generation'])


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args()
    try:
        run(a.folder,a.output)
    except Exception as e:
        if a.output.exists() and not isinstance(e,FileExistsError):
            put(a.output/'inconclusive.json',{'status':'inconclusive','reason':repr(e)})
        raise
