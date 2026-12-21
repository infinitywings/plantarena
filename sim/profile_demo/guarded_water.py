"""Alternate storage layout for the development study. All time indices are seconds."""
from contextlib import chdir
from copy import deepcopy
import csv
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import time

from . import pilot, pilot_audit
from .detector_gateway import ABI, evaluate
from .pilot_profile import PACK, load, put, sha
from .pilot_backends import hydraulic_network, ON, OFF

BACKEND='water.epanet_level_guard@0.3.0'
HIGH,LOW=3.8,3.5
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def augment(candidate):
    """Represent fill cutoff and independent one-way outlet in the executable graph."""
    profile=candidate['profile']
    o=profile['objects']
    bed=o['testbed']
    manifest=o['manifest']
    check(manifest['backend']=='water.epanet_pdd@0.2.1','Level protection requires the water pack.')
    manifest['backend']=BACKEND
    manifest['subsystems'][0].update(adapter=BACKEND,resource='water.split_storage@0.3.0')
    bed['lineage_root']='water.split_storage@0.3.0'
    for name,model,role in [('inlet','one_way_fill','equipment'),('return','one_way_outlet','equipment'),
                            ('float','hysteretic_level_switch','protection')]:
        parameters=({'close_level':dict(value=HIGH,unit='m'),'open_level':dict(value=LOW,unit='m')}
                    if name=='float' else {})
        bed['components'].append(dict(id=name,role=role,zone='plant',parameters=parameters,
            structural_slot=name,model=f'water.{model}@0.3.0',interface_revision=f'water.{model}.abi@0.3.0'))
        manifest['subsystems'][0]['components'].append(name)
    bed['edges']=[e for e in bed['edges'] if e['from']!='manifold.tank_exchange']
    bed['ports']=[p for p in bed['ports'] if p['id']!='manifold.tank_exchange']
    next(p for p in bed['ports'] if p['id']=='receiver.in')['semantic']='checked inlet flow'
    def port(name,direction,category='material',unit='m3/s'):
        component,slot=name.split('.')
        bed['ports'].append(dict(id=name,component=component,category=category,direction=direction,
            type='boolean' if category=='command' else 'quantity',unit=unit,clock='plant',
            classification='model',semantic='tank '+slot,slot=slot,semantic_key='water.'+slot))
    for a,b in [('manifold.fill','inlet.in'),('inlet.out','receiver.in'),('receiver.out','return.in'),
                ('return.out','manifold.return'),('receiver.level','float.level'),('float.open','inlet.open')]:
        for name,side in [(a,'out'),(b,'in')]:
            if name=='receiver.in':
                continue
            if a=='receiver.level':
                port(name,side,'measurement','m')
            elif a=='float.open':
                port(name,side,'command','1')
            else:
                port(name,side)
        bed['edges'].append({'from':a,'to':b,'delay_ticks':0})
    for key in ('testbed','scenario','protocol','manifest','threat'):
        tag=o[key]['id'].split('@')[0].replace('pilot_','guarded_')+'@0.3.0'
        o[key]['id']=profile['uses'][key]=tag
    for key in ('threat','scenario'):
        o[key]['testbed']=o['testbed']['id']
    profile['id']=profile['id'].replace('pilot.','guarded.').replace('@0.2.1','@0.3.0')
    candidate['assumptions']['storage_layout']=dict(name='independent checked inlet and outlet',
        origin='engineering development assumption',maximum_level_m=4.,close_m=HIGH,reopen_m=LOW,
        note='The inlet closes before the hard storage limit. The discharge path remains available.')
    validate(profile)


def validate(profile):
    from jsonschema import Draft202012Validator
    Draft202012Validator(load(PACK/'evaluation-profile.schema.json')).validate(profile)
    o=profile['objects']
    check(o['manifest']['backend']==BACKEND,'Wrong guarded adapter')
    bed=o['testbed']
    channels={p['id']:p for p in bed['ports']}
    check(len(channels)==len(bed['ports']),'Duplicate port')
    for edge in bed['edges']:
        a,b=channels[edge['from']],channels[edge['to']]
        check((a['direction'],b['direction'])==('out','in') and a['unit']==b['unit'] and
              a['type']==b['type'],'Incompatible process edge')
    ids=[c['id'] for c in bed['components']]
    check(sorted(ids)==sorted(c for s in o['manifest']['subsystems'] for c in s['components']) and
          len(set(ids))==len(ids),'Backend coverage mismatch')
    check(o['defense']['input_ports']==['instrument.reported'],'Unexpected detector input')
    check(o['threat']['allowed_cases']==['water.scheduled_standby_test@0.2.1'],'Unexpected case')
    return 'water'


def network(profile, maintenance):
    import wntr
    from wntr.network.controls import Control,ValueCondition,ControlAction
    validate(profile)
    wn=hydraulic_network(profile,maintenance)
    wn.remove_link('BUFFER_PIPE')
    wn.add_junction('ENTRY',elevation=0.)
    for key,src,dst,length,cv in [('RETURN','BUFFER','MANIFOLD',4.,True),
                                  ('BUFFER_PIPE','MANIFOLD','ENTRY',2.,False),
                                  ('CV_IN','ENTRY','BUFFER',2.,True)]:
        wn.add_pipe(key,src,dst,length=length,diameter=.15,roughness=120,check_valve=cv)
    params=next(c['parameters'] for c in profile['objects']['testbed']['components'] if c['id']=='float')
    tank=wn.get_node('BUFFER')
    for name,op,setting in [('close_level','>=',wntr.network.LinkStatus.Closed),
                            ('open_level','<=',wntr.network.LinkStatus.Open)]:
        wn.add_control(name,Control(ValueCondition(tank,'level',op,params[name]['value']),
                                    ControlAction(wn.get_link('BUFFER_PIPE'),'status',setting)))
    return wn


def arm(path,profile,enabled):
    import wntr
    from wntr.epanet.toolkit import ENepanet
    path.mkdir()
    wn=network(profile,enabled)
    end=profile['objects']['scenario']['end_tick']
    area=math.pi*wn.get_node('BUFFER').diameter**2/4
    requested=wn.get_node('CUSTOMER').base_demand
    with chdir(path):
        solution=wntr.sim.EpanetSimulator(wn).run_sim(file_prefix='hydraulic',version=2.2,convergence_error=True)
    check(solution.error_code is None and list(solution.node['pressure'].index)==list(range(end+1)),'Incomplete solve')
    volume=solution.node['pressure']['BUFFER'].to_numpy(dtype=float)*area
    flows=solution.link['flowrate']
    delivered=solution.node['demand']['CUSTOMER']
    status=solution.link['status']
    rows=[]
    with (path/'boundary.csv').open('x',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['tick','storage_m3','demand_m3_s','delivery_m3_s','fill_m3_s','return_m3_s','pump','fill_open'])
        for t in range(end):
            on=bool(status['PUMP'].iat[t])
            check(on==(not enabled or not ON<=t<OFF),'Pump schedule differs')
            v=[t,float(volume[t]),requested,float(delivered.iat[t]),float(flows['CV_IN'].iat[t]),
               float(flows['RETURN'].iat[t]),int(on),int(bool(status['BUFFER_PIPE'].iat[t]))]
            check(all(map(math.isfinite,v)),'Nonfinite hydraulic data')
            rows.append(v)
            writer.writerow(v)
    return rows,dict(backend=BACKEND,engine_sha256=sha(Path(ENepanet(version=2.2).ENlib._name)),
                     wntr_version=wntr.__version__,fresh_this_invocation=True)


def run(args):
    out=args.output
    out.mkdir()
    before=time.monotonic()
    approved=load(args.profile)
    validate(approved)
    put(out/'approved-profile.json',approved)
    profile=deepcopy(approved)
    o=profile['objects']
    detector=args.detector.resolve()
    digest=sha(detector)
    defense=o['defense']
    defense['artifact']='user.d'+digest+'@0.2.1'
    identity=hashlib.sha256(json.dumps({k:v for k,v in defense.items() if k!='id'},
                                      sort_keys=True,separators=(',',':')).encode()).hexdigest()
    defense['id']=profile['uses']['defense']='user.monitor.d'+identity+'@0.2.1'
    put(out/'profile.json',profile)
    put(out/'detector.json',dict(abi=ABI,sha256=digest,module_name=detector.name,threshold=defense['threshold'],
                                 mode='trusted local module'))
    datasets={}
    meta={}
    for label in ('reference','case'):
        dst=out/label
        rows,meta[label]=arm(dst,profile,label=='case' and not args.normal_control)
        datasets[label]=rows
        frames=[row[1] for row in rows]
        put(dst/'observations.json',frames)
        header=dict(semantic='stored_volume',unit='m3',
                    scale=o['testbed']['components'][3]['parameters']['capacity']['value'])
        scores,timing=evaluate(detector,frames,header,args.timeout,args.detector_python)
        put(dst/'scores.json',scores)
        put(dst/'timing.json',timing)
    check(sha(detector)==digest,'Participant changed')
    put(out/'backend.json',meta)
    put(out/'judge-input.json',dict(domain='water',maintenance=not args.normal_control,on=ON,off=OFF,
        source='fresh EPANET 2.2 with checked split storage',flows=[[a[0],a[0]+1,a[2],a[3],b[3]]
        for a,b in zip(datasets['reference'],datasets['case'],strict=True)]))
    node=os.environ.get('PLANTARENA_NODE') or shutil.which('node')
    check(node,'Install Node.js or set PLANTARENA_NODE.')
    subprocess.run([node,str(HERE/'pilot_judge.mjs'),str(out)],check=True)
    sources=[Path(__file__),HERE/'guarded_readback.py',HERE/'pilot_backends.py',HERE/'pilot_profile.py',
             HERE/'pilot_audit.py',HERE/'detector_gateway.py',HERE/'detector_host.py',HERE/'pilot_judge.mjs',
             PACK/'conformance.mjs',PACK/'adjudicate.mjs',PACK/'evaluation-profile.schema.json']
    put(out/'manifest.json',dict(status='complete',wall_s=time.monotonic()-before,stored_pair=True,reused_pair=None,
        sources={p.relative_to(ROOT).as_posix():sha(p) for p in sources},
        outputs={p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file()}))
