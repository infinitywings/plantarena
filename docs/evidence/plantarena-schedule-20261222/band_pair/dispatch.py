"""Bounded recheck of buffered commands. Also check owner, support, robot and Q502 macro observations."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from verify import HERE, PINS, READERS, P, check, controls, read, sha, r
import datetime, gzip, hashlib, json, math, traceback
from itertools import islice
from collections import Counter

def movements(folder,n):
    tracked={u:dict(active_owners=[],minimum_support_N=math.inf,unsupported=[],peak_delta_m=0.,travel_m=0.)
             for u in ('A000','B000')}
    counts={k:Counter() for k in ('arm_token','motion','gripper','handling','proof')}
    tool_drift=0.
    for j,row in enumerate(islice(r.plant.packages(folder,False),n),1):
        check(row['tick']==60*j,'macro clock')
        robot=row['robot']
        tool=robot['tool']['carrier']['p']
        if j==1:
            start=tool
        tool_drift=max(tool_drift,math.dist(start,tool))
        for k,value in zip(counts,[robot['motion_token'],row['handling_command']['motion'],robot['mode'],
                                   row['handling']['state'],row['q502_proof']['state']]):
            counts[k][str(value)]+=1
        for u,d in tracked.items():
            item=row['items'][u]
            pos=item['position_world_m']
            owner=row['physical_owners'].get(u)
            if not d['active_owners'] or owner!=d['active_owners'][-1][1]:
                d['active_owners'].append([j,owner])
            normal=sum(v[2] for v in item['support_forces_N'].values())
            d['minimum_support_N']=min(d['minimum_support_N'],normal)
            if normal<=0:
                d['unsupported'].append(j)
            if j==1:
                d['start']=pos
            else:
                step=math.dist(pos,d['end'])
                d['travel_m']+=step
                d['peak_delta_m']=max(step,d['peak_delta_m'])
            d.update(end=pos,controller=row['controller_locations'][u],support=list(item['support_forces_N']),
                     contents_kg_kg_J=row['contents']['items'][u])
    check(j==n,'incomplete macro observations')
    return dict(observations=j,bodies=tracked,tool_max_from_first_observed_m=tool_drift,
                action_counts=counts,weigh_claims=row['weigh_claims'],pick_proofs=row['pick_proofs'])

def check_commands(n,path,result):
    old=read(path)
    check(old['intervals']==n and old['read_complete'] and old['manifests']==PINS and
          old['script']==sha(HERE/'verify.py') and old['readers']==READERS,'unbound prior cut')
    controls()
    for i,k in enumerate(('point','band')):
        clock=r.guard(P[i],n*12,closed=False)
        clock.pop('macro_targets')
        prior=old[k]['clock']
        check(all(v==prior[key] for key,v in clock.items() if key not in ('unconfirmed_command_rows','command_rows_checked'))
              and clock['command_rows_checked']>=prior['command_rows_checked'],'changed clock prefix')
        raw=hashlib.sha256()
        with gzip.open(P[i]/'ros2_control_trace.jsonl.gz','rb') as src:
            for j in range(1,1+clock['command_rows_checked']):
                line=next(src)
                check(json.loads(line)['frame']==j and line.endswith(b'\n'),'missing command')
                raw.update(line)
        result[k]=dict(clock=clock,confirmed_sha256=raw.hexdigest(),prior_pending=prior['unconfirmed_command_rows'],
                       states=movements(P[i],n))
    a,b=result['point'],result['band']
    complete=all(x['clock']['command_rows_checked']==n*12 for x in [a,b])
    result.update(commands_complete=complete,exact_command_match=complete and a['confirmed_sha256']==b['confirmed_sha256'],
                  exact_state_match=a['states']==b['states'],prior_process_match=old['matched_observed_process'])

if __name__=='__main__':
    n=int(sys.argv[1])
    first,label=sys.argv[2:]
    check(n in (900,1156,1500) and first.isalnum() and label.isalnum(),'cut or label')
    path=HERE/f'cut_{n}_{first}.json'
    z=dict(source=sha(path),script=sha(Path(__file__)),production_eligible=False,customer_release=False,
           scope='Bounded transport and support at 10 Hz only. Robot commands at 120 Hz. No full-run claim.',
           start=datetime.datetime.now().isoformat())
    with (HERE/f'dispatch_{n}_{label}.json').open('x',encoding='utf8') as f:
        try:
            check_commands(n,path,z)
        except Exception:
            z['error']=traceback.format_exc()
            raise
        finally:
            z['end']=datetime.datetime.now().isoformat()
            json.dump(z,f,indent=2,allow_nan=False)
    print(n,z['commands_complete'],z['exact_command_match'],z['exact_state_match'])
