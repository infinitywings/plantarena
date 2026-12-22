"""Independent Q502 first-article readback using poses, contact forces and raw observations."""
import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from audit_capping import local, world
from review_plant_handoff import MANIFEST, POINT, check


def geometry(body, lid, package):
    a,b,c = (v/2 for v in package['body_size_m'])
    r = local(lid['p'],body)
    underside = package['lid_size_m'][2]/2-package['lid_membrane_m']
    heights = [local(world([x,y,c],body),lid)[2] for x in (-a,a) for y in (-b,b)]
    return r[2],max(abs(v-underside) for v in heights)


def resolve(row, package, uid):
    b = row['body']
    raw = row['raw']
    lids = raw['lid_states']
    img = row['image']
    name = 'L'+uid
    check(b['body_path']=='/World/Bodies/'+uid and img['body_tag']==uid and
          img['lid_tag']==name and img['body_position_m']==b['position_world_m'], 'Body or lid changed')
    part = dict(p=b['position_world_m'],q=b['orientation_wxyz'])
    z,gap = geometry(part,lids[name],package)
    check(abs(z-img['lid_relative_z_m'])<1e-8 and abs(gap-img['lid_gap_m'])<1e-8,
          'Lid geometry does not match the public observation')
    force = b['handling_contact_forces_N'].get('Q502',[0.]*3)[2]
    check(force>0 and abs(force/9.81-img['deck_load_kg'])<1e-6,'Missing deck support')
    normal,friction = raw['hook_normal_forces_N'],raw['hook_friction_forces_N']
    check(len(normal)==len(friction)==2 and all(len(x)>=len(lids) for x in normal+friction),
          'Hook filters missing')
    pulls = [-math.fsum(normal[j][i][2]+friction[j][i][2] for j in range(2))
             for i in range(len(lids))]
    pull = math.fsum(pulls)
    check(abs(pull-img['lid_pull_N'])<1e-6 and abs(pull-raw['lid_pull_N'])<1e-6 and
          all(abs(x)<1e-6 for k,x in zip(lids,pulls) if k!=name), 'Ambiguous pull')
    return dict(frame=row['frame'],lid_z_m=z,gap_m=gap,contact_pull_N=pull,support_N=force,
                body=part['p'])


def assess(folder, uid, stop, *, pin=MANIFEST):
    raw_manifest = (folder/'manifest.json').read_bytes()
    m = json.loads(raw_manifest)
    check(pin in (MANIFEST,POINT) and hashlib.sha256(raw_manifest).hexdigest()==pin and
          m['q502_proof_plan']['control_period_s']==.05,'Wrong variant or period')
    policy = m['q502_proof_plan']
    limit = policy['maximum_relative_displacement_m']
    records = []
    baseline = last = None
    qualified = None
    digest = hashlib.sha256()
    with gzip.open(folder/'q502_physics_witnesses.jsonl.gz') as f:
        for i in range(1,stop+1):
            line = f.readline()
            digest.update(line)
            row = json.loads(line)
            check(i==row['frame']==row['raw']['frame'] and row['tick']==5*i and
                  abs(row['sim_s']-i/120)<1e-6,'Missing physics interval')
            if i%6:
                continue
            control = row['control']
            state = control['state']
            if control['item_id']==uid:
                if last=='CLAMP' and state=='DOCK':
                    baseline = resolve(row,m['package'],uid)
                    check(not records, 'Repeated clamp baseline')
                if last=='PROOF':
                    check(baseline and control['lid_id']=='L'+uid, 'No matching proof baseline')
                    current = resolve(row,m['package'],uid)
                    dz = abs(current['lid_z_m']-baseline['lid_z_m'])
                    movement = math.dist(current['body'],baseline['body'])
                    img = row['image']
                    check(movement<=policy['maximum_body_displacement_m'] and
                          current['support_N']/9.81>policy['minimum_deck_weight_fraction']*policy['minimum_gross_kg'],
                          'Body moved or lacks support')
                    exceeded = dz>limit or current['gap_m']>limit
                    held = (abs(current['contact_pull_N'] - policy['proof_force_N'])<=policy['proof_force_tolerance_N']
                            and abs(img['fine_velocity_m_s'])<=.001
                            and img['body_speed_m_s']<=policy['maximum_body_speed_m_s'])
                    if held:
                        qualified = qualified or i
                    else:
                        qualified = None
                    current.update(displacement_m=dz,body_shift_m=movement,exceeded=exceeded,force_hold=held)
                    records.append(current)
                    conclusion = 'REJECT' if exceeded else 'PASS' if (
                        qualified is not None and i-qualified>=round(120*policy['proof_hold_s'])) else None
                    check(control['verdict']==conclusion, 'Derived result differs from reported inspection')
                    if conclusion:
                        check(i==stop or pin==POINT,'Earlier verdict in requested interval')
                        if conclusion=='REJECT':
                            check(control['reason']=='lid_relative_separation','Different rejection reason')
                        return dict(verified=True, scope='First article proof only', item=uid, lid='L'+uid,
                            frames=i, manifest_sha256=pin, control_period_s=.05, threshold_m=limit,
                            raw_prefix_sha256=digest.hexdigest(), baseline=baseline, observations=records,
                            result=conclusion, reason=control['reason'], reader=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                            whole_testbed_qualified=False,customer_release=False)
            last = state
    raise ValueError('No completed proof')


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder', type=Path)
    p.add_argument('--item',choices=['A000','B000'], required=True)
    p.add_argument('--frames',type=int,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    with a.output.open('x',encoding='utf8',newline='\n') as out:
        try:
            report = assess(a.folder,a.item,a.frames)
        except Exception as exc:
            json.dump(dict(verified=False,reason=repr(exc)),out)
            raise
        json.dump(report,out,indent=2,allow_nan=False)
        out.write('\n')
    print(report['item'],report['result'],report['observations'][-1]['displacement_m'])
