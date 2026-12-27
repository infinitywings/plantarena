"""Read-only point/band prefix comparison. Run with -I -B -S, 900 | 1156 | 1500 and a new output name."""
from pathlib import Path
import sys, json, gzip, traceback, math, hashlib, datetime
from itertools import islice
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path[:0]=[str(ROOT/'setup'),str(ROOT/'tests'),str(ROOT)]
import compare_coupled_rail as r
import review_band_force as band
import audit_capping as cap
check,read,sha=r.check,r.read,r.sha
P=[ROOT/f'outputs/plantarena_plc_20261221/plant0{i}/short/run01/attempt_1' for i in (2,3)]
PINS=[r.PINS['point'],'c5f20e8539bd237e91e58875a99c798ffed6bdfef52d13c35833e6422f1d2318']
READERS={**r.READERS,'setup/audit_capping.py':'05d1c79b0561885d143248ebe08caebac59f5564563b59cf78de4cb027684a6b',
         'setup/compare_coupled_rail.py':'8214a2c1858d09f70c1cdd82793daeb12e2edbb2b27028c2dce9859897b07789',
         'setup/review_band_force.py':'5bb7e3018a2101f11780659499f2d60694826f8dd4e89abb948c4c652197e1d3'}

def controls():
    for name,pin in READERS.items():
        check(sha(ROOT/name)==pin,name)
    for p,pin in zip(P,PINS):
        check(sha(p/'manifest.json')==sha(p.parents[1]/'preflight/manifest.json')==pin,'manifest')
        check(all(sha(p/'source'/k)==v for k,v in read(p/'manifest.json')['source_sha256'].items()),'snapshot')
    a,b=[read(p/'manifest.json') for p in P]
    band.scope(b)
    check(dict(a,s1_collector=dict(a['s1_collector'],rail=b['s1_collector']['rail']),source_sha256=b['source_sha256'])==b,'unmatched')
    check(r.hardware(P[0])==r.hardware(P[1]),'robot')
    for name in ('mechanisms.json','native_line/join.json','wet_initial.json','q502_hardware.json'):
        check(sha(P[0]/name)==sha(P[1]/name),name)

def deltas(n):
    keys=('force_N','free_N','target','y','vy','mass_kg')
    changes={k:dict(first=None,last=None,count=0,max_abs=0.) for k in keys}
    with (P[0]/'collector_forces.jsonl').open() as a,(P[1]/'collector_forces.jsonl').open() as b:
        for i in range(1,n*12+1):
            x,y=[json.loads(next(g)) for g in (a,b)]
            check(x['frame']==y['frame']==i,'force timeline')
            for row in (x,y):
                row.update(y=row['p'][1],vy=row['v'][1])
            for k in keys:
                if x[k]!=y[k]:
                    z=changes[k]
                    z.update(first=z['first'] or i,last=i,count=z['count']+1,max_abs=max(z['max_abs'],abs(x[k]-y[k])))
    return changes

def closures(p,m,n):
    s=m['capper_plan']
    states={k:dict(streak=0,first_pair=None,seat=None,armed=None,formed=None,retained=0) for k in 'AB'}
    digest=hashlib.sha256()
    with gzip.open(p/'capper_physics_witnesses.jsonl.gz','rb') as g:
        for i in range(1,n*12+1):
            for k,state in states.items():
                line=next(g)
                digest.update(line)
                t=json.loads(line)
                check(t['frame']==i and t['lane']==k and abs(t['sim_s']-i/120)<1e-6,'capper clock')
                body=k+'000'
                lid='L'+body
                pair=t['pairs'].get(body+':'+lid)
                joint=t['retainers'].get(lid)
                if pair:
                    state['first_pair']=state['first_pair'] or i
                    b,l=pair['body'],pair['lid']
                    seated=cap.seated(b,l,m['package'],s)
                    normal=sum(v*u[2] for v,u in zip(pair['normal_force_N'],cap.matrix(b['q'])))
                    speed=math.dist(b['v'],l['v'])
                    geo=pair['geometry']
                    check(seated==geo['seated'] and abs(normal-geo['compression_N'])<1e-8
                          and abs(speed-geo['relative_speed_m_s'])<1e-8,'seat geometry')
                    if seated:
                        state['seat']=state['seat'] or i
                        if not state['armed']:
                            state['streak']=state['streak']+1 if normal>=s['fastener_compression_N'] else 0
                            if state['streak']/120>=s['fastener_compression_s']-1e-10:
                                state['armed']=i
                        if state['armed'] and normal<=s['fastener_unload_N'] and speed<.02:
                            state['formed']=state['formed'] or i
                    else:
                        check(not state['formed'],'unseated')
                        state.update(streak=0,armed=None)
                elif not state['formed']:
                    state.update(streak=0,armed=None)
                if state['formed']:
                    check(pair and joint and joint['formed_frame']==state['formed'] and joint['body_id']==body
                          and joint['broken'] is False,'missing physical closure')
                    state['retained']+=1
                else:
                    check(not joint,'premature closure')
    return dict(first_body_per_lane=states,rows=24*n,raw_sha256=digest.hexdigest(),weak=m['weak_body'])

class Reader(r.Cut):
    def macros(self,source):
        for row in super().macros(source):
            self.registers['claims'].append(r.save_digest(row['capper_claims']))
            self.registers['bodies'].append(r.save_digest([row[k] for k in ('items','body_masses_kg','body_com_m','contents')]))
            self.registers['robot'].append(r.save_digest([row[k] for k in ('handling','handling_command','handling_image','robot')]))
            yield row

    def interval(self,t,tx,signal,delta,lo,hi):
        self.registers['sensor'].append(r.save_digest(signal))
        self.registers['wet_packets'].append(r.save_digest(delta))
        super().interval(t,tx,signal,delta,lo,hi)

def arm(i,n,out):
    p=P[i]
    m=read(p/'manifest.json')
    out['force']=(r.force,band)[i].audit(p,n*12)
    out['closures']=closures(p,m,n)
    out['twin']=r.twin.replay(p,n)
    out['clock']=clock=r.guard(p,n*12,closed=False)
    reader=Reader(p,m,False,clock.pop('macro_targets'))
    reader.registers.update(sensor=[],wet_packets=[],bodies=[],claims=[],robot=[])
    out['native']=r.plant.native(p,r.JOIN+n,False,reader)
    out['physical']=physical=reader.finished(False)
    out['by_item_partial_kg_kg_J']=reader.by_item
    out['claims']=reader.macro['capper_claims']
    out['grants']=[]
    with (p/'quality_events.jsonl').open() as f:
        for edge in physical['grants']:
            uid,j=edge['item'],edge['interval']
            row=json.loads(next(f))
            check(row==dict(event='grant',tick=j*60,item_id=uid,lane=uid[0],batch=edge['batch'],first=uid.endswith('000'),
                           wet_tick=r.JOIN+j-1,recipe={'A':'R1','B':'R2'}[uid[0]]),'QA grant')
            out['grants'].append(row)
    check(physical['steps']==n*12 and physical['motion'] and physical['permit'],'missing travel')
    return reader.registers

def run(n,z):
    controls()
    z['prestep']=deltas(n)
    streams=[]
    for i,k in enumerate(('point','band')):
        z[k]={}
        streams.append(arm(i,n,z[k]))
    z['differences']={}
    for k in streams[0]:
        dry=k.startswith('dry_')
        frames=k=='rail_target'
        x=r.differences(streams[0][k],streams[1][k],dry=dry,frames=frames)
        x['point_excess']=x.pop('joint_only')
        x['band_excess']=x.pop('point_only')
        check(x['shared']==n*(5 if dry else 12 if frames else 1) and not x['point_excess'] and not x['band_excess'],k)
        z['differences'][k]=x
    a,b=z['point'],z['band']
    z['changed']=[k for k in ('claims','grants','closures','native','by_item_partial_kg_kg_J') if a[k]!=b[k]]
    z['process_changes']=[k for k in ('grants','feed_contacts','products','volume_ledgers','dispatch','returning','permit',
        'first_b','strokes','first','dry_sha256','wet_sha256') if a['physical'][k]!=b['physical'][k]]
    z['same_robot_targets']=a['clock']['dispatch_sha256']==b['clock']['dispatch_sha256']
    z['commands_complete']=not any(u['clock']['unconfirmed_command_rows'] for u in [a,b])
    z['matched_observed_process']=bool(z['same_robot_targets'] and not z['process_changes'] and not z['changed']
        and not any(x['different'] for x in z['differences'].values()))
    z['read_complete']=True

if __name__=='__main__':
    n=int(sys.argv[1])
    name=sys.argv[2]
    check(n in (900,1156,1500) and name.isalnum(),'cut or label')
    z=dict(intervals=n,sim_s=n/10,manifests=PINS,readers=READERS,script=sha(Path(__file__)),
           read_complete=False,production_eligible=False,customer_release=False,
           scope='Fixed prefix. Grant events required from the ledger, no suffix absence claim. No Q502 proof or grade certification.',
           start=datetime.datetime.now().isoformat())
    with (HERE/f'cut_{n}_{name}.json').open('x',encoding='utf8') as f:
        try:
            run(n,z)
        except Exception:
            z['error']=traceback.format_exc()
            raise
        finally:
            z['end']=datetime.datetime.now().isoformat()
            json.dump(z,f,indent=2,allow_nan=False)
    print(n,z['matched_observed_process'],z['commands_complete'],z['changed'],z['process_changes'])
