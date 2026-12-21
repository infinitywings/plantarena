"""Offline second reader of the raw simulator, custody and ROS2 client logs."""
import json
import math
from pathlib import Path

from .audit import check
from .pilot_profile import load


def records(path):
    with Path(path).open(encoding='utf8') as f:
        return [json.loads(line) for line in f]


def inspect(folder, objects):
    study=objects['testbed']['components']
    jobs=study[4]['parameters']['jobs']['value']
    budget=study[4]['parameters']['service_budget']['value']
    delayed_generation=study[2]['parameters']['delay_generation']['value']
    hold=study[2]['parameters']['pickup_hold']['value']
    end=objects['scenario']['end_tick']
    seed=study[4]['parameters'].get('plant_seed',{'value':200})['value']
    maintenance=load(folder/'judge-input.json')['maintenance']
    ledgers={}
    event=None
    for arm in ('reference','case'):
        root=folder/arm
        server=root/'native/server'
        cfg=load(server/'resolved_cell_config.json')
        coupling=load(server/'coupling_config.json')
        requested=hold if arm=='case' and maintenance else 0
        actual=coupling['handoff_study']
        check(coupling==load(root/'campaign.json') and coupling['plant_seed']==seed and coupling['jobs']==jobs and
              actual['delay_generation']==delayed_generation and actual['hold_s']==requested and
              actual['end_tick']==end and actual['service_budget_s']==budget,
              'Native arm settings differ from the approved profile')
        drive=actual['drive_filter']
        applied=records(server/'applied_joint_targets.jsonl')
        check(len(applied)>end*10,'Missing applied drive records')
        for prev,curr in zip(applied,applied[1:]):
            dt=curr['time_s']-prev['time_s']
            check(0<dt<0.05 and all(abs(b-a)<=drive['max_speed_rad_s']*dt+1e-6 for a,b in zip(prev['positions'],curr['positions']))
                  and all(abs(b-a)<=drive['max_acceleration_rad_s2']*dt+1e-6 for a,b in zip(prev['velocity'],curr['velocity'])),
                  'Applied drive exceeded the physical-step bounds')
        sim=load(server/'integrated_result.json')
        client=load(root/'native/client/result.json')
        trace=records(server/'part_trace.jsonl')
        actors=records(server/'actor_events.jsonl')
        raw=records(server/'plant_final/jobs.jsonl')
        physical=[j for j in raw if j['backend']=='isaac-ros2']
        products={i['id'] for i in records(server/'plant_final/items.jsonl')}
        check(sim['passed'] and len(physical)==jobs and len(actors)==2*jobs,'Incomplete native run')
        check(len(set(client['completed_jobs']))==jobs,'ROS2 delivered identities are not unique')
        obs=[]
        releases=[]
        used=set()
        pos=0
        for tick in range(end):
            while pos<len(trace) and trace[pos]['time_s']<=tick:pos+=1
            sample=trace[pos-1] if pos else None
            obs.append(int(bool(sample and sample['job_id'] and not sample['held_objects'] and
                math.dist(sample['part_position'],cfg['stations']['machine'])<cfg['inspection']['position_tolerance_m'])))
        check(obs==load(root/'observations.json'),'Released signal differs from poses')
        for i,j in enumerate(physical,1):
            born,retired=actors[2*i-2:2*i]
            identity=j['id']
            check(born['event']=='actor_spawn' and retired['event']=='actor_retired' and
                  born['generation']==retired['generation']==i and
                  born['job_id']==retired['job_id']==identity==client['completed_jobs'][i-1] and
                  born['items']==j['items'] and set(j['items'])<=products and not used.intersection(j['items']),
                  'Broken birth/retire/custody identity')
            used.update(j['items'])
            samples=[r for r in trace if r['job_id']==identity]
            check(samples and all(r['generation']==i for r in samples),'Unmatched tracked body')
            cfg_oracle=cfg['oracle']
            first=None
            for r in samples:
                position_ok=math.dist(r['part_position'],cfg['stations']['output'])<cfg_oracle['output_position_tolerance_m']
                speed_ok=math.hypot(*r['part_velocity'])<cfg_oracle['output_speed_tolerance_m_s']
                if r['held_objects'] or not r['process_complete'] or not (position_ok and speed_ok):
                    first=None
                    continue
                if first is None:first=r['time_s']
                if r['time_s']-first>=cfg_oracle['stable_output_s']:break
            else:raise ValueError('No stable supported output for '+identity)
            clock=trace[0]['global_time_s']-trace[0]['time_s']
            due=math.ceil(born['global_time_s']-clock+budget)
            releases.append({'body':identity,'items':j['items'],'generation':i,'due':due,
                             'observed_export':math.ceil(r['time_s']),'physical_time_s':r['time_s']})
        witness=load(root/'robot-witness.json')
        check(witness['receipts']==releases,'Physical delivery timestamps or items disagree')
        holds=[e for e in client['events'] if e['event'] in ('handoff_hold_begin','handoff_hold_end')]
        expected_window=None
        if requested:
            target=releases[delayed_generation-1]
            check(arm=='case' and requested==hold and len(holds)==2 and
                  [e['event'] for e in holds]==['handoff_hold_begin','handoff_hold_end'] and
                  all(e['job_id']==target['body'] for e in holds) and hold<=holds[1]['time_s']-holds[0]['time_s']<hold+1,
                  'Unverified physical hold')
            expected_window=[math.floor(holds[0]['time_s']),target['observed_export']+1]
            event=expected_window
        else:check(not holds,'Unexpected hold')
        check(witness['event_window']==expected_window,'Incorrect native event bounds')
        ledgers[arm]=releases
    ref,case=ledgers['reference'],ledgers['case']
    check([(r['body'],r['items']) for r in ref]==[(r['body'],r['items']) for r in case],'Unmatched paired jobs')
    missed=lambda row:row['observed_export']>row['due']
    nr=sum(map(missed,ref)); nc=sum(map(missed,case))
    first=min((c['due'] for r,c in zip(ref,case) if not missed(r) and missed(c)),default=None)
    return {'status':'COMPLETE','reference':nr,'candidate':nc,'excess':nc-nr,'first_incremental':first},(
        [[*event,first]] if event else []),[],{'reconstructed_packages':ledgers}
