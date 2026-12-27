"""Reproduce the two-ID conflict on archived poses without Isaac or PLC I/O."""
import ast
from pathlib import Path
from types import SimpleNamespace
import itertools
import json
import hashlib
import time
import math
import sys
import numpy as np
from pxr import Gf
root=Path(__file__).resolve().parents[1]
base=root/'outputs/s1_closed_loop_20261212/speed01'
if not __debug__:raise RuntimeError('Regression assertions are required')
sys.path.insert(0,str(root))
from sim.materialflow import dry_plc,dry_io,cell_plc,zone_visibility
from sim.materialflow.dry_chain import ZoneReading
from sim.materialflow.receiving import topology,EntryReading

case=base.parent/'trial02/campaign/run01/attempt_1'
read=lambda p:json.loads(p.read_bytes())
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
assert digest(case/'manifest.json')=='c0ef4129b12e8919e310825870b756350526923a84367ce870d7c9037fd6716a'
assert digest(case/'result_partial.json')=='7b208fc5bf7f452aeece2780609d8cf3f67de799b441a33bc0cce4b2790f4cd7'
assert digest(base/'capper_physics_witnesses.json')=='6f70ff4278d8ebf6ed857c8cfea42aa6ba1d9dfc33045a9741286171842b8701'
assert digest(base/'outbound_physics_witnesses.json')=='2aedfba4aa572c000df345f1992423d351358013e7e381e0790dd943e73e1d12'
m=read(case/'manifest.json')
data=read(case/'result_partial.json')
plan=m['outbound_plan']
zones,paths=topology(plan)
scene=SimpleNamespace(plan=plan,zones=zones,paths=paths,drives={z.id:SimpleNamespace(encoder=0.,speed=0.) for z in zones})
zone_order=read(case.parent.parent/'build/plant_gc/plan_constants.json')['zone_order']['outbound']
ids=dry_plc.SlotTable()
now=time.perf_counter()
lineage=[]
for e in read(case/'boundary_supply_events.json'):
    if e['event']=='body_supplied':lineage.append((e['tick'],'bind',e['item_id']))
for e in data['outbound']['boundary_collection']['shipped']:
    lineage.append((e['shipped_tick'],'free',e['item_id']))
bindings=[]
for t,operation,uid in sorted(lineage):
    code=cell_plc.item_code(uid)
    if operation=='free':ids.free(ids.slot_of(code))
    else:
        slot=ids.bind(1 if uid[0]=='A' else 2,code)
        if slot>32:bindings.append([t/600,uid,slot])
assert {ids.item_of(s) for s in range(33,65) if ids.is_bound(s)}=={'A017','B016'}
assert (ids.binds,ids.frees)==(42,33)
with (case/'dry_plc_journal.jsonl').open('rb') as f:
    f.seek(-70000,2)
    rows=[json.loads(line) for line in f.read().splitlines()[1:]]
previous=next(row for row in reversed(rows) if row['block']=='C')
assert previous['frame']==643038
start=dry_io.IN['OHi'][2]
old_words=previous['written'][start:start+16]
assert old_words[:7]==[4129]*7
assert old_words[7]==6945
assert data['fault']['frame']==643044 and 'zone_image_unrepresentable' in data['fault']['error']

def reader(path):
    tree=ast.parse(path.read_text())
    method=next(item for cl in tree.body if isinstance(cl,ast.ClassDef) and cl.name=='OutboundScene'
                for item in cl.body if isinstance(item,ast.FunctionDef) and item.name=='instruments')
    space=dict(math=math,np=np,EntryReading=EntryReading,ZoneReading=ZoneReading,overlaps_zone=zone_visibility.overlaps_zone)
    exec(compile(ast.Module(body=[method],type_ignores=[]),str(path),'exec'),space)
    return space['instruments']

name='sim/materialflow/native_receiving.py'
path=case/'source'/name
assert hashlib.sha256(path.read_bytes()).hexdigest()==m['source_sha256'][name]
before=reader(path)
after=reader(root/name)
physical=read(base/'capper_physics_witnesses.json')
outbound=read(base/'outbound_physics_witnesses.json')
corners=np.array(list(itertools.product(*[(-s/2,s/2) for s in m['body_size_m']])))
def bounds(frame):
    items={}
    for rec in physical:
        if rec['frame']!=frame:continue
        for k,b in rec['poses'].items():
            p=b['p']
            q=b['q']
            rot=np.array(Gf.Matrix3d(Gf.Quatd(q[0],Gf.Vec3d(*q[1:]))))
            arr=corners@rot+p
            items[k.split(':')[0]]=dict(aabb_min_world_m=arr.min(axis=0).tolist(),aabb_max_world_m=arr.max(axis=0).tolist(),
              velocity=b['v']+b['w'],position_world_m=p,handling_contact_forces_N={},friction_forces_N={})
    return items

def exercise(fn,items,clear=False):
    box={'arm':{'min_m':[8,8,8],'max_m':[9,9,9]}} if clear else {}
    im,_=fn(scene,items,box,{'jaws_open':clear,'grip_load_kg':0. if clear else 1.})
    values=dry_plc.zone_fields('O',im,zone_order,ids)
    fault=None
    try:dry_plc.DryTwin._gate(SimpleNamespace(ids=ids),values,'O',len(zones),())
    except dry_plc.IdentityFault as exc:fault=[exc.code,exc.value]
    return dict(high_words=values['OHi'],present={k:list(v.present) for k,v in im.items() if v.present},
                stopped={k:list(v.stopped) for k,v in im.items() if v.stopped},fault=fault)

common=bounds(643043)
for item,row in common.items():
    other=outbound[-1]['poses'][item]
    for k in ('aabb_min_world_m','aabb_max_world_m','velocity','position_world_m'):
        assert np.allclose(row[k],other[k],rtol=0,atol=1e-7)
assert exercise(before,outbound[0]['poses'])['high_words']==old_words
items=bounds(643044)
cases=[]
for force,clear in itertools.product((0.,11.),(True,False)):
    for u,zone in [('A017','GOOD_00'),('B016','GOOD_07')]:
        items[u]['handling_contact_forces_N']={'OUTBOUND:'+zone:[0.,0.,force]}
    old=exercise(before,items,clear)
    new=exercise(after,items,clear)
    assert old['fault']==[4,1] and new['fault'] is None
    assert old['present']==new['present']=={'GOOD_00':['A017'],'GOOD_07':['B016']}
    assert new['stopped']=={'GOOD_07':['B016']}
    cases.append(dict(hypothetical_support_N=force,clear=clear,archived_code=old,revised_code=new))
# A true conflict with two distinct high IDs in the same zone must still fail.
test={u:items['B016'] for u in items}
assert exercise(after,test)['fault']==[4,8]
report=dict(frame=643044,sim_s=data['fault']['sim_s'],previous_frame=previous['frame'],original_fault=data['fault'],
    previous_words=old_words,high_bindings=bindings,bindings=ids.binds,frees=ids.frees,
    positions={k:dict(y=r['position_world_m'][1],z_min=r['aabb_min_world_m'][2],speed=math.hypot(*r['velocity'][:3])) for k,r in items.items()},
    common_frame_geometry_verified=True,controls=cases,true_same_zone_still_refused=True,
    execution_s=time.perf_counter()-now,scope='Pose-only reconstruction of slot overflow. Final C image was not written. Unknown loads and clearance are varied. No claim of continued production.')
# A GOOD closure route does not certify the liquid. Recompute from individual packets.
report['products']={}
for folder,route in [('trial01','GOOD'),('trial02','REJECT')]:
    old=base.parent/folder/'short/run01/attempt_1'
    ledger=read(old/'liquid_transfer_events.json')
    mass,tracer,_=map(math.fsum,zip(*(p['body_received'] for p in ledger if p['actual_receiver']=='B000')))
    share=tracer/(mass*2e-6)
    routes={e['item_id']:e['route'] for e in read(old/'result.json')['outbound']['boundary_collection']['shipped']}
    assert routes=={'A000':route,'B000':'GOOD'}
    assert abs(mass-1.0056797143251133)<1e-12 and abs(share-0.568746456)<1e-8 and share<.57
    report['products'][folder]=dict(routes=routes,B000_kg=mass,R2_share=share,minimum=.57,
                                  ledger=digest(old/'liquid_transfer_events.json'),result=digest(old/'result.json'))
report.update(passed=True,source_sha256={n:digest(root/n) for n in (name,'sim/materialflow/zone_visibility.py',
    'sim/materialflow/dry_plc.py','sim/materialflow/native_robot_cycle.py','setup/s1_speed_regression.py')})
if len(sys.argv)!=2:raise ValueError('Expected one fresh report path')
with Path(sys.argv[1]).open('x') as out:json.dump(report,out,indent=2,allow_nan=False)
print('passed',report['frame'],report['products']['trial02']['R2_share'])
