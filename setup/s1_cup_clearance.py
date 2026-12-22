"""Offline, 100 ms S1 clearance screen. Never launches Isaac or edits a USD layer on disk.

The logged cell has no cup. Check an envelope against original measured poses,
and check the original rendered architecture separately from physical colliders.
Only the proposed beam extension changes the area assessed along the old beam.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import json
import math
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.materialflow import s1_delta

ARCHIVE = ROOT/'outputs/s1_release_20261221/trial01/short/run01/attempt_1'
DEST = ROOT/'outputs/plantarena_diag_20261221/clearance'
# Pin the specific guarded short archive and the USD before using the local USD reader.
EXPECTED = {
    'manifest.json':'91a3b651a3c5a3f0398b6cc65e78015d9b94603c8a00e87c4b480103feb75dc0',
    'mechanisms.json':'44cb2fd54f1a609a0ece1331dbf571230b6f4660f738b57f9d97dd09266a0ad0',
    'packaging.usda':'b67944d79f929690c50f96b88a23c8b1e033df939395b3d9b4eb07293c50e71c',
    'result.json':'c1a692a074c63d74f54cae918011e2358f80ea9a4cb7ebbb90a9d850429fc3b5',
    'filler_events.json':'9bc0bdd601c265bf80bd03d6b20c7197764aaa92ef26e5b23a75fb01becaf3bf',
    'wet_initial.json':'5f43450d7fae9d8541bf85f3459d9159e7e511425da9bedf6b9a8a9db1e34b0a',
    'trace.delta.jsonl.gz':'e1b7ee372ca7e0c36edb43d82c7114bb5de849bc5ea9aed39ac1b6440e962e55',
    'trace.delta.jsonl.sha256.json':'49045312e3babeb75a1e55da0d6184259fa12c88ebd1a258fbb7264a590b6efe',
}
MARGIN = .002  # combined relative per-axis stress
STARTUP = 230  # inclusive, 100 ms scans
LANES = 'AB'
BODIES = tuple(f'{lane}{i:03}' for lane in LANES for i in range(30))
BODY_SIZE = (.16,.12,.08)
LID_SIZE = (.167,.127,.003)
NOZZLE_SIZE = (.008,.008,.04)
ROLLER_SIZE = (.08,.02,.02)
CUP_SIZE = (.092,.112,.050)
WALL = .002
PARK_Y, DOSE_Y = -1.020,-.750
OLD = '/World/WetLine/Pipework/part_'
UPRIGHT, FOOT, BEAM = (OLD+str(i) for i in (763,764,767))
NEW = {
    'post': ((3.124,-1.206,0.),(3.176,-1.154,1.520)),
    'foot': ((3.070,-1.250,0.),(3.230,-1.110,.106)),
    'beam_extension': ((3.118,-1.210,1.503),(3.182,-1.040,1.567)),
    'bracket': ((3.150,-1.154,.904),(3.247,-1.110,.936)),
    'rail': ((3.223,-1.110,.910),(3.247,-.660,.930)),
}
JOIN = {('post','foot'),('post','beam_extension'),('post','bracket'),
        ('bracket','rail'),('rail','plate'),('cup','plate')}
GROUPS = ('body_A','body_B','lid_A','lid_B','capper','tool','nozzle_A',
          'roller_A','nozzle_B','roller_minus_B','roller_plus_B','stem')
CAP_AXES = {'BodyStop','SourceStop','ShuttleY','ShuttleZ','FingerMinus',
            'GuideMinus','FingerPlus','GuidePlus','Head'}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(2**20), b''):
            h.update(block)
    return h.hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def vector(v, n=3):
    check(len(v)==n and all(type(x) in (int,float) and math.isfinite(x) for x in v), 'invalid vector')
    return tuple(v)


def box(p, size, q=(1.,0.,0.,0.)):
    """World AABB reconstructed from center and absolute rotation rows."""
    px,py,pz = vector(p)
    w,x,y,z = vector(q,4)
    nn = w*w+x*x+y*y+z*z
    check(abs(nn-1)<1e-5, 'non-unit pose')
    s = 2/nn
    a,b,c = size
    dx = (abs(1-s*(y*y+z*z))*a+s*abs(x*y-w*z)*b+s*abs(x*z+w*y)*c)/2
    dy = (s*abs(x*y+w*z)*a+abs(1-s*(x*x+z*z))*b+s*abs(y*z-w*x)*c)/2
    dz = (s*abs(x*z-w*y)*a+s*abs(y*z+w*x)*b+abs(1-s*(x*x+y*y))*c)/2
    return ((px-dx,py-dy,pz-dz),(px+dx,py+dy,pz+dz))


def axes(a,b):
    """Positive means separation, negative means overlap on this axis."""
    return tuple(max(x-v,u-y) for u,v,x,y in zip(*a,*b))


def gap(a,b):
    return max(axes(a,b))


def phase(scan):
    return 'swept' if 0 <= scan <= STARTUP else 'parked'


def assembly(mode):
    check(mode in ('swept','parked'), 'invalid carriage phase')
    y = DOSE_Y if mode=='swept' else PARK_Y
    return {**NEW,'cup':((3.104,PARK_Y-.056,.895),(3.196,y+.056,.945)),
            'plate':((3.196,PARK_Y-.030,.904),(3.223,y+.030,.936))}


def shell(y):
    """Solid floor and four walls, needed to prove a real clash inside a hollow cup."""
    parts = {'floor':((3.104,y-.056,.895),(3.196,y+.056,.897))}
    for name,x in [('X-',3.104),('X+',3.194)]:
        parts[name] = ((x,y-.056,.897),(x+WALL,y+.056,.945))
    for name,yy in [('Y-',y-.056),('Y+',y+.054)]:
        parts[name] = ((3.106,yy,.897),(3.194,yy+WALL,.945))
    return parts


def opening(p):
    """Clearance of the full square outlet at the under-nozzle position."""
    x,y,z = vector(p)
    return (.044-.004-abs(x-3.15),.054-.004-abs(y-DOSE_Y),z-.020-.945)


def registered(p):
    gx,gy,gz = opening(p)
    return min(gx,gy,gz)>MARGIN and gz+MARGIN<.150


def separation_record(name, dist, sample=None):
    return dict(obstacle=name, gap_mm=dist*1000, stressed_mm=(dist-MARGIN)*1000,
                **({} if sample is None else {'time_s':sample/10}))


def near(a,b,tol=1e-6):
    return all(abs(u-v)<tol for u,v in zip(a,b,strict=True))


def mount_geometry(layout):
    result = {}
    for (k,a),(n,b) in itertools.combinations(layout.items(),2):
        d = gap(a,b)
        joint = (k,n) in JOIN or (n,k) in JOIN
        if joint:
            check(d<1e-9, f'disconnected mount {k}/{n}')
            check(k=='post' and n in ('foot','beam_extension') or d>=-1e-9,
                  f'unintended interference at {k}/{n}')
            check(sum(x< -1e-6 for x in axes(a,b))>=2, f'insufficient interface {k}/{n}')
        else:
            check(d>MARGIN, f'unintended contact {k}/{n}')
        result[k+'/'+n] = dict(intended=joint, nominal_mm=1000*d)
    return result


def source_inputs(folder):
    for key,sha in EXPECTED.items():
        check(digest(folder/key)==sha, f'unrecognized archive input {key}')
    manifest = read(folder/'manifest.json')
    files = ['sim/materialflow/'+key+'.py' for key in
             ('native_robot_cycle','native_capping','wet_display','frame_fastpath',
              'native_body_gripper','native_q502','s1_delta','boundary_supply')]
    files += ['configs/design/'+key+'.json' for key in
              ('material_chain_v2','reference_package_v3','capping_commissioning_v3',
               'body_gripper_v4','boundary_supply_s1_v1')]
    sources = {k:manifest['source_sha256'][k] for k in files}
    for key,sha in sources.items():
        check(digest(folder/'source'/key)==sha, f'changed geometry source {key}')
    check(digest(Path(s1_delta.__file__))==sources['sim/materialflow/s1_delta.py'],'codec changed')
    check(manifest['s1_clock_guard']['frequency_hz']==120 and manifest['s1_quality_release']
          and manifest['s1_speed_mode']=='optimized','wrong run')
    p = manifest['plan']
    check((p['clock_ticks_per_second'],p['coupling_period_s'],p['control_period_s'],
           p['roller_length_m'],p['roller_radius_m'])==(600,.1,.1,.08,.01),'plan mismatch')
    check(tuple(manifest['body_size_m'])==BODY_SIZE and tuple(manifest['package']['lid_size_m'])==LID_SIZE,
          'package size')
    check(read(folder/'wet_initial.json')['native_time_s']==2931.8,'wet clock origin')
    return manifest,sources


def scene_boxes(path,mechanisms):
    """Load only pinned local geometry. Exclude the external UR10 reference before composition."""
    from pxr import Sdf, Usd, UsdGeom, UsdPhysics
    check(digest(path)==EXPECTED['packaging.usda'],'wrong stage')
    layer = Sdf.Layer.OpenAsAnonymous(str(path))
    remote = layer.GetExternalReferences()
    check(len(remote)==1 and remote[0].endswith('/ur10.usd'),'unknown external assets')
    layer.GetPrimAtPath('/World/RobotMount/UR10').referenceList.ClearEdits()
    check(not layer.GetExternalReferences() and not layer.subLayerPaths,'external stage dependency')
    stage = Usd.Stage.Open(layer,load=Usd.Stage.LoadNone)
    check(UsdGeom.GetStageMetersPerUnit(stage)==1 and UsdGeom.GetStageUpAxis(stage)=='Z','stage frame')
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(),['default','render','proxy','guide'],False,True)
    colliders,visual = {},{}
    for prim in stage.Traverse():
        if not prim.IsA(UsdGeom.Boundable):
            continue
        name = str(prim.GetPath())
        physical = prim.HasAPI(UsdPhysics.CollisionAPI)
        if not physical and not name.startswith('/World/WetLine/'):
            check(name.endswith('/LiquidVisual'),'unclassified shape '+name)
            continue
        bounds = cache.ComputeWorldBound(prim).ComputeAlignedRange()
        lo,hi = vector(bounds.GetMin()),vector(bounds.GetMax())
        check(all(a<b for a,b in zip(lo,hi)), 'empty USD bound '+name)
        (colliders if physical else visual)[name] = (lo,hi)
    check(len(colliders)==751 and len(visual)==819, 'geometry count')
    for key,m in mechanisms.items():
        joint = stage.GetPrimAtPath('/World/Joints/'+key)
        axis = 'Y' if m['sign'] else 'Z'
        check(joint.GetAttribute('physics:axis').Get()==axis and
              near(joint.GetAttribute('physics:localPos0').Get(),m['reference_m']), 'axis or datum '+key)
        prim = stage.GetPrimAtPath(m['contact_path'])
        if m['sign']:
            bearing = stage.GetPrimAtPath('/World/Joints/'+key.replace('_','Bearing_'))
            check(prim.GetAttribute('axis').Get()=='X' and
                  near([prim.GetAttribute(k).Get() for k in ('height','radius')],[.08,.01]) and
                  bearing.GetAttribute('physics:axis').Get()=='X', 'roller geometry')
            for i,keyname in enumerate(('path','contact_path')):
                check(tuple(bearing.GetAttribute('physics:localPos'+str(i)).Get())==(0,0,0) and
                      [str(x) for x in bearing.GetRelationship('physics:body'+str(i)).GetTargets()]==[m[keyname]],
                      'bearing anchor')
        else:
            check(prim.GetAttribute('size').Get()==1 and
                  near(prim.GetAttribute('xformOp:scale').Get(),NOZZLE_SIZE),'nozzle size')
    # Only the remote proof clamps move in X. Expand each shape by a full stroke
    # in both directions and project to the entire YZ plane for the proof cell.
    for q in stage.GetPrimAtPath('/World/Q502Proof/Joints').GetChildren():
        if q.GetAttribute('physics:axis').Get()=='X':
            check(q.GetName().startswith('Clamp') and
                  q.GetAttribute('physics:upperLimit').Get()-q.GetAttribute('physics:lowerLimit').Get()<.037,
                  'remote X travel')
    return colliders,visual,Usd.GetVersion()

def stage_screen(colliders,visual):
    layout = assembly('swept')
    moving = ('/World/Bodies/','/World/Mechanisms/','/World/BodyGripper/') + tuple(
        '/World/Capper_'+lane+'/'+part for lane in LANES for part in ('Lids/','Mechanisms/','GuideRoller'))
    obstacles = {k:v for k,v in colliders.items() if not k.startswith(moving)}
    for name,(low,high) in obstacles.items():
        if name.startswith('/World/Q502Proof/Axes/'):
            obstacles[name] = ((low[0]-.037,-100.,-100.),(high[0]+.037,100.,100.))
    # Remove liquids and moving stems from the static structure. The stems
    # are moved independently below, per the wet display's nozzle datum.
    for k,v in visual.items():
        if not k.startswith('/World/WetLine/Outlets/') and k not in (UPRIGHT,FOOT,BEAM):
            obstacles[k] = v
    orig = visual[UPRIGHT]
    check(near(orig[0],(3.124,-1.036,0)) and near(orig[1],(3.176,-.984,1.52)),
          'unexpected upright')
    parked = shell(PARK_Y)
    check(gap(orig,parked['floor'])<0,'missing parked interference')
    overlap = [1000*(min(b,d)-max(a,c)) for a,b,c,d in zip(*orig,*parked['floor'])]
    check(min(overlap)>0, 'no solid overlap')
    # From the indexed endpoint, the leading (-Y) edge first meets the post's
    # +Y face. Quantify solid overlap separately from enclosing boxes.
    first_y = orig[1][1]+CUP_SIZE[1]/2
    check(DOSE_Y>first_y>PARK_Y and abs(gap(orig,shell(first_y)['Y-']))<1e-8,
          'unexpected first contact geometry')
    original = dict(physical_collider=UPRIGHT in colliders, upright=UPRIGHT,
                    parked_solid_overlaps=[k for k,v in parked.items() if gap(orig,v)<0],
                    parked_floor_intersection_xyz_mm=overlap,
                    first_contact_center_y_m_from_dose=first_y,
                    cup_and_rendered_gantry_compatible=False)
    check(near(visual[FOOT][0],(3.07,-1.08,0)) and near(visual[BEAM][0],(3.118,-1.04,1.503)),
          'existing foot or beam')
    # The old A-side portion of the beam stays in place. Record pre-existing
    # interfaces separately. Never count them as clear secondary geometry.
    interfaces = [k for k,v in obstacles.items() if gap(visual[BEAM],v)<=MARGIN]
    closest = {}
    for k,b in layout.items():
        pool = [(gap(b,v),name) for name,v in obstacles.items()
                if not (k in ('post','foot') and name=='/World/Floor')]
        if k!='beam_extension':
            pool.append((gap(b,visual[BEAM]),BEAM))
        d,name = min(pool)
        check(d>MARGIN, 'local USD conflict '+k+' '+name)
        closest[k] = separation_record(name,d)
    check(gap(layout['beam_extension'],visual[BEAM])<1e-6,'short extension')
    return dict(original=original, static_minimum=closest,
                local_colliders=len(colliders),wet_visual_shapes=len(visual),
                fixed_obstacles_and_proof_projections=len(obstacles),
                retained_beam_interfaces=sorted(interfaces),
                beam_final_center_m=(3.15,-.630,1.535),beam_final_size_m=(.064,1.160,.064),
                assembly_joins_and_gaps=mount_geometry(layout))


def validate_clock(row,i):
    check(row['tick']==60*i and abs(row['sim_s']-i/10)<1e-7 and
          abs(row['wet']['time']-i/10)<1e-7 and
          abs(row['wet']['native_time_s']-(2931.8+i/10))<1e-7,
          f'clock mismatch {i}')
    check(row['robot']['frame']==12*i and all(row['capper'][k]['frame']==12*i for k in LANES),
          f'frame mismatch {i}')


def body_box(uid,v):
    check(v['body_path']=='/World/Bodies/'+uid, 'body identity '+uid)
    b = box(v['position_world_m'],BODY_SIZE,v['orientation_wxyz'])
    check(near(b[0],vector(v['aabb_min_world_m'])) and near(b[1],vector(v['aabb_max_world_m'])),
          'mismatched bounds '+uid)
    return b


def mechanisms_at(positions):
    for lane in LANES:
        for kind in ('JawMinus','JawPlus','Nozzle'):
            key = kind+'_'+lane
            p = vector(positions[key])
            if kind=='Nozzle':
                yield 'nozzle_'+lane,key,box(p,NOZZLE_SIZE)
                hz = 1.49 if lane=='A' else 1.30
                check(.89<p[2]<1.02,'nozzle travel')
                yield 'stem','stem_'+lane,box((p[0],p[1],(hz+p[2]+.02)/2),(.032,.032,hz-p[2]-.02))
            else:
                group = 'roller_A' if lane=='A' else 'roller_'+kind[3:].lower()+'_B'
                yield group,key,box(p,ROLLER_SIZE)


def moving_boxes(row):
    check(set(row['items'])==set(BODIES),'body inventory')
    for uid,v in row['items'].items():
        yield 'body_'+uid[0],uid,body_box(uid,v)
    for lane in LANES:
        cp = row['capper'][lane]
        check(set(cp['lids'])=={'L'+k for k in BODIES if k[0]==lane},'lid inventory')
        for uid,v in cp['lids'].items():
            yield 'lid_'+lane,uid,box(v['p'],LID_SIZE,v['q'])
        check(set(cp['mechanisms'])==CAP_AXES,'capper inventory')
        for key,v in cp['mechanisms'].items():
            # Each head spans ±83 mm in x and ±63 mm in y. The other tools
            # and nominal guide rollers fit inside this same larger box.
            yield 'capper',key+'_'+lane,box(v['p'],(.18,.18,.10),v['q'])
    tool = row['robot']['tool']
    check(len(tool['jaws'])==2,'jaw inventory')
    for key,v in zip(('carrier','jaw_minus','jaw_plus'),[tool['carrier'],*tool['jaws']]):
        # A 200 mm radius in every direction bounds the bridge, post and
        # offset ledges of body_gripper_v4 in every orientation.
        yield 'tool',key,box(v['p'],(.4,.4,.4))
    yield from mechanisms_at(row['mechanism_positions_m'])


def design_zero(m,mechanisms):
    """Design datums only. No dry sample exists at t=0 after warmup."""
    z = {v['id']:v for v in m['zones']}
    supply = m['boundary_supply']
    rack = supply['plan']['container_ingress']['pool_rack']
    cap = m['capper_plan']
    for uid in BODIES:
        lane = uid[0]
        if uid in m['initial_locations']:
            v = z[m['initial_locations'][uid]]
            x,y = v['stop_x'],v['y']
        else:
            i = supply['body_pool_ids'][lane].index(uid)
            x = rack['first_x_cell_m']+rack['spacing_m']*i
            y = z[supply['entry_zones'][lane]]['y']
        yield 'body_'+lane,uid,box((x,y,.840),BODY_SIZE)
        j = int(uid[1:])
        lr = supply['plan']['lid_refill']['pool_rack']
        s = (cap['source_first_s_m']+j*cap['source_pitch_m'] if j<cap['lids_per_lane'] else
             cap['source_outer_s_m']+lr['first_s_beyond_outer_m']+(j-cap['lids_per_lane'])*lr['pitch_m'])
        nest = z['CAP_'+lane]
        yield 'lid_'+lane,'L'+uid,box((nest['stop_x'],nest['y']+(s if lane=='A' else -s),
                                      cap['source_top_z_m']+.0015),LID_SIZE)
    yield from mechanisms_at({k:v['reference_m'] for k,v in mechanisms.items()})


def minimums(layout,objects):
    """Return nearest obstacle per group and part under the L-infinity box metric."""
    groups,names,bounds = zip(*objects)
    targets = np.asarray(list(layout.values()))
    other = np.asarray(bounds)
    check(np.isfinite(other).all() and (other[:,0]<other[:,1]).all(),'invalid object bounds')
    dist = np.maximum(other[None,:,0]-targets[:,None,1], targets[:,None,0]-other[None,:,1]).max(axis=2)
    result = {}
    labels = np.asarray(groups)
    for group in sorted(set(groups)):
        ids = np.flatnonzero(labels==group)
        nearest = ids[np.argmin(dist[:,ids],axis=1)]
        for i,part in enumerate(layout):
            j = nearest[i]
            result[part,group] = (float(dist[i,j]),names[j])
    return result


def windows(events,result):
    doses = {}
    for lane in LANES:
        values = events[lane]
        done = {e['item_id']:e['tick'] for e in values if e['to']=='DONE'}
        check(done=={uid:e['tick'] for uid,e in result['fillers'][lane]['completed'].items()}
              and {lane+'000',lane+'001'}<=done.keys(),'incomplete first two fills')
        for uid,t in done.items():
            seq = [e for e in values if e['item_id']==uid]
            check([e['to'] for e in seq]==['CLAMP','LOWER','FILL','TAIL','RAISE','UNCLAMP','DONE'],
                  'event sequence '+uid)
            ticks = [e['tick'] for e in seq]
            check(all(k%60==0 for k in ticks) and ticks==sorted(set(ticks)), 'event time '+uid)
            doses[uid] = dict(start=seq[2]['tick']//60, stop=seq[3]['tick']//60, done=t//60)
    return doses


def fill_readback(row,i,doses):
    for lane in LANES:
        v = row['station_images'][lane]
        cmd = row['station_commands'][lane]
        current = [uid for uid,e in doses.items() if uid[0]==lane and e['start']<=i<e['stop']]
        check(len(current)<=1 and cmd['valve']==float(bool(current)), 'valve schedule '+str(i))
        if current:
            check(current==[v['item_id']] and v['nozzle_down'] and cmd['nozzle_lower'],
                  'fill indication '+str(i))
            n = row['mechanism_positions_m']['Nozzle_'+lane]
            b = row['items'][current[0]]
            lo,hi = b['aabb_min_world_m'],b['aabb_max_world_m']
            check(lo[0]<n[0]<hi[0] and lo[1]<n[1]<hi[1] and .0<n[2]-.02-hi[2]<.04,
                  'nozzle outside dose envelope '+str(i))
    if i<=STARTUP:
        v = row['station_images']['B']
        check(v['nozzle_up'] and v['clamp_open'] and not row['station_commands']['B']['nozzle_lower']
              and not row['station_commands']['B']['clamp_close'], 'busy station in startup interval')
        check(registered(row['mechanism_positions_m']['Nozzle_B']), 'outlet clearance or alignment')

def analyze(folder,writer):
    m,sources = source_inputs(folder)
    mechanisms = read(folder/'mechanisms.json')
    result = read(folder/'result.json')
    doses = windows(read(folder/'filler_events.json'),result)
    colliders,visual,version = scene_boxes(folder/'packaging.usda',mechanisms)
    usd = stage_screen(colliders,visual)
    layouts = {mode:assembly(mode) for mode in ('swept','parked')}
    initial = minimums(layouts['swept'],design_zero(m,mechanisms))
    check(min(initial.values())[0]>MARGIN,'design t0')
    closest = {}
    startup = []
    counterfactual = {}
    scans = 0
    writer.writerow(['scan','t_s','mode','cup_nozzle_B_mm','cup_roller_minus_B_mm',
                     'cup_roller_plus_B_mm','cup_body_B_mm','nearest_B','plate_body_B_mm',
                     'rail_body_B_mm','tip_z_m','tip_x_offset_mm','tip_y_offset_mm'])
    for scans,row in enumerate(s1_delta.records(folder/'trace.jsonl.gz'),1):
        validate_clock(row,scans)
        fill_readback(row,scans,doses)
        mode = phase(scans)
        minima = minimums(layouts[mode],moving_boxes(row))
        check(len(minima)==len(GROUPS)*len(layouts[mode]),'missing moving group')
        for (part,group),(d,name) in minima.items():
            k = (mode,part,group)
            if k not in closest or d<closest[k][0]:
                closest[k] = (d,name,scans)
        p = row['mechanism_positions_m']['Nozzle_B']
        if mode=='swept':
            startup.append(opening(p))
        else:
            # Negative control for failed return. A lowered nozzle can fit
            # inside the open cavity, but a subsequent Y stroke hits a wall.
            if 'first_B000_x_overlap_s' not in counterfactual:
                body = row['items']['B000']
                if body['aabb_min_world_m'][0]<=3.196:
                    counterfactual['first_B000_x_overlap_s'] = scans/10
            if 'sidewall_contact_s' not in counterfactual and gap(
                    box(p,NOZZLE_SIZE),shell(DOSE_Y-.054)['Y+'])<0:
                counterfactual['sidewall_contact_s'] = scans/10
                counterfactual['contact_center_y_m'] = DOSE_Y-.054
        writer.writerow([scans,scans/10,mode,*(minima['cup',key][0]*1000 for key in
                         ('nozzle_B','roller_minus_B','roller_plus_B','body_B')),
                         minima['cup','body_B'][1],minima['plate','body_B'][0]*1000,
                         minima['rail','body_B'][0]*1000,p[2]-.020,(p[0]-3.15)*1000,(p[1]+.750)*1000])
    check(scans==result['samples'] and scans/10==result['final_sim_s'] and
          max(e['done'] for e in doses.values())<=scans and len(startup)==STARTUP,'coverage')
    check('sidewall_contact_s' in counterfactual and 'first_B000_x_overlap_s' in counterfactual,
          'missing failed-return control')
    low = dict(zip(('x','y','z'),[min(v)*1000 for v in zip(*startup)]))
    details = {}
    for (mode,part,group),(d,name,i) in sorted(closest.items()):
        details.setdefault(mode,{}).setdefault(part,{})[group] = separation_record(name,d,i)
    issues = [dict(mode=k[0],part=k[1],group=k[2],**separation_record(name,d,i))
              for k,(d,name,i) in closest.items() if d<=MARGIN]
    return dict(verified=True, scope='offline geometric screen of a proposed dry-cell retrofit',
                original_compatible=False, candidate_screen_passed=not issues, issues=issues,
                whole_testbed_qualified=False, native_cup_present=False, sample_count=scans,
                archive=str(folder.relative_to(ROOT)), fingerprints=EXPECTED, sources=sources,
                reader_sha256=digest(Path(__file__)), usd_version=version,
                stage=usd, envelope_m=layouts, cup_outer_m=CUP_SIZE, wall_and_floor_m=WALL,
                inner_volume_L=.088*.108*.048*1000, margin_mm=MARGIN*1000,
                clock=dict(rate_hz=10,first_raw_s=.1,end_s=scans/10,wet_origin_s=2931.8,
                           sweep_inclusive_s=23.,parked_first_raw_s=23.1),
                design_t0_minimum_mm=min(initial.values())[0]*1000,
                bodies_per_scan=60,lids_per_scan=60,dose_scans=doses,
                swept_alignment=dict(at_dose_position_minimum_mm=low,
                    stressed_minimum_mm={k:v-MARGIN*1000 for k,v in low.items()}),
                delayed_retraction_control=counterfactual, sampled_minima=details,
                interpretation=[
                    'World coordinates in m. Each positive gap is the strongest separating axis, a conservative lower bound on Euclidean distance. Stress deducts 2 mm of relative displacement per axis.',
                    'Time zero uses design body, lid and filler datums before settling. No post-warmup raw pose exists there. All samples 0.1 to 23.0 use the entire Y travel. Later samples assume the carriage stays parked.',
                    'An outlet aligned over the inner opening needs positive X and Y edge margins and a raised tip above the rim. This condition is tested at the indexed endpoint only.',
                    'The current visual B post penetrates the parked solid floor. The candidate replaces its post and foot, and extends the existing beam at the B end. The old A beam interfaces are unchanged.',
                    'First B000 X overlap denotes entry into the horizontal footprint only. The sidewall check instead uses actual wall material against a later lowered nozzle pose during a hypothetical retraction.',
                    'Intended fixed joints, carriage sliding face, floor mounts and a continuous beam are excluded from free-space margins. Roller centers follow ideal coaxial bearings on measured holders. Neither actual bearing drift nor mount stiffness was measured.',
                    'Bodies use independently rotated bounds checked against native AABBs. Lids, capper mechanisms and tool use enclosing boxes. The remote proof station uses projected X bounds. External UR10 link assets were not loaded. Liquid flow visuals are not solid obstacles.',
                    'No sub-scan collision guarantee, dynamic load test, liquid capture, jet tracking, slosh, spill, PLC interlock or production qualification follows. The actual cell trace has no carriage. Require a measured park permit before lowering the nozzle and block carriage travel while lowered.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--name',default='screen01')
    args = parser.parse_args()
    check(args.name.isalnum(),'unsafe output name')
    out = DEST/args.name
    out.mkdir(parents=True,exist_ok=False)
    try:
        with (out/'clearance.csv').open('x',encoding='utf8',newline='') as stream:
            summary = analyze(ARCHIVE,csv.writer(stream))
        summary['clearance_csv_sha256'] = digest(out/'clearance.csv')
    except Exception as e:
        summary = dict(verified=False,candidate_screen_passed=False,error=repr(e),whole_testbed_qualified=False)
    with (out/'report.json').open('x',encoding='utf8') as stream:
        json.dump(summary,stream,indent=2,allow_nan=False)
    print(out,summary.get('error',summary['candidate_screen_passed']))
    return 0 if summary['candidate_screen_passed'] else 1


if __name__=='__main__':
    raise SystemExit(main())
