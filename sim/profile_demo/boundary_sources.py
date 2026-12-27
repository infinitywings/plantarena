"""Read-only source adapter for a paired, passive development study.

Only the header and one arm's successive values are participant material. All
labels, provenance, group keys, custody diagnostics and exclusions are private.
An independently verified recording never becomes a new physical acquisition.
"""
from __future__ import annotations

from pathlib import Path
import re

from . import family_portable, family_review, family_service_review, guided_handoff, guided_review
from .study_fairness import SCORING, check, digest, identity, inventory, read

GUIDED='plantarena.guided.v1.1'
ROLES=('reference','case')
PORT='instrument.reported'
WATER_FIELDS=('reference_l','case_l','excess_l','onset_s','recovery_s','qualifying_s')
LABELS={'water':('water.scheduled_standby_test@0.2.1','water.split_storage@0.3.0'),
        'robot':('robot.inspection_pickup_hold@0.2.1','robot.lab_lineage@0.2.1')}


def _pin(pin):
    check(type(pin) is str and re.fullmatch(r'[0-9a-fA-F]{64}',pin),'Expected external SHA-256')
    return pin.lower()


def _same(actual,expected,field):
    check(identity(actual)==identity(expected),'Changed '+field)


def _direct(path):
    return not path.is_symlink() and not getattr(path,'is_junction',lambda:False)()


def _by_id(objects):
    keyed={v['id']:v for v in objects}
    check(len(keyed)==len(objects),'Ambiguous identity')
    return keyed


def _view(profile,kind,scale):
    """Bind the sole detector grant, its equipment, deadline and private outcome clock."""
    obj=profile['objects']
    bed,scenario,protocol=obj['testbed'],obj['scenario'],obj['protocol']
    actor,detector=obj['threat'],obj['defense']
    case,lineage=LABELS[kind]
    wet=kind=='water'
    warm,grid,unit=(60,10,'m3') if wet else (1,1,'item')
    end=scenario['end_tick']
    check(profile['uses']=={k:v['id'] for k,v in obj.items()} and
          actor['testbed']==scenario['testbed']==bed['id'] and bed['lineage_root']==lineage and
          obj['manifest']['backend']==(family_review.BACKEND if wet else 'robot.isaac_ros2@0.2.1') and
          obj['manifest']['qualification']=='illustrative','Unexpected profile or physical lineage')
    check(scenario['cases']==[kind+'.normal@0.2.1',case] and scenario['cases'][0]==scenario['reference_case']
          and actor['allowed_cases']==[case] and actor['knowledge']==[kind+'.public_inventory@0.2.1']
          and actor['actor']=='external_observer' and actor['feedback']=='none','Unexpected participant permissions')
    check(detector['input_ports']==actor['observation_ports']==[PORT] and detector['mode']=='causal'
          and detector['threshold']==.5 and detector['output']=='score' and detector['reset']=='per_episode'
          and detector['response_ports']==[],'Changed participant release')
    check(type(end) is int and end>warm and (not wet or end==3600) and
          type(scenario['warmup_ticks']) is int and scenario['warmup_ticks']==warm and bed['tick_ns']==10**9
          and protocol['budget']['episodes']==2 and protocol['budget']['sim_ticks']==2*end and
          protocol['budget']['model_calls']==0,'Different time base or budget')
    _same(_by_id(bed['clocks'])['sample'],dict(id='sample',period_ticks=1,phase_ticks=0),'sampling clock')
    _same(protocol['observation'],dict(clock='sample',deadline_ticks=0,age_limit_ticks=1,
                                      snapshot='as_of_opportunity'),'as-of policy')
    _same(protocol['scoring'],SCORING,'alarm policy')
    _same(protocol['accounting'],dict(grid_ticks=grid,alignment='warmup',
        method='positive_part_after_bin_mean' if wet else 'original_item_at_due',
        increment_threshold=.0001 if wet else 1),'physical accounting')
    check(protocol['claim']==('unmet_volume' if wet else 'missed_deliveries') and
          protocol['unit']==('m3' if wet else 'package'),'Wrong service claim')
    ports=_by_id(bed['ports'])
    expected=dict(clock='sample',classification='released',direction='out',category='measurement',
                  component='instrument',unit=unit,type='quantity',semantic_key=kind+'.reported')
    check(all(ports[PORT][k]==v for k,v in expected.items()) and
          [p['id'] for p in ports.values() if p['category']=='measurement' and
           p['classification']=='released']==[PORT],'Unexpected public measurement')
    source='receiver.state' if wet else 'stage.occupied'
    _same([e for e in bed['edges'] if e['to']=='instrument.sample'],
          [{'from':source,'to':'instrument.sample','delay_ticks':0}],'instrument connection')
    header=dict(abi='plantarena.passive.v1',port=PORT,sample_period_s=1,
                semantic='stored_volume' if wet else 'inspection_fixture_occupancy',unit=unit,scale=scale)
    return dict(domain=kind,case_id=case,lineage=lineage,header=header,end=end,warmup=warm,grid=grid,threshold=.5)


def _hydraulic(cell):
    spec=cell['spec']
    graph=cell['graph']
    layout=family_review.Layout(spec)
    spec_view=_view(cell['profile'],'water',layout.capacity)
    bed=cell['profile']['objects']['testbed']
    equipment=_by_id(bed['components'])
    nodes=_by_id(graph['nodes'])
    links=_by_id(graph['links'])
    check(graph['version']=='plantarena.water.family_graph.v1' and graph['backend']==family_review.BACKEND and
          graph['reserve_join']==spec['join'] and graph['lineage_root']==spec_view['lineage'] and
          set(nodes)==set(layout.nodes) and set(links)==set(layout.links),'Wrong hydraulic realization')
    _same(graph['public'],dict(node='BUFFER',observable='stored_volume',unit='m3',period_s=1),'public release')
    check(graph['judge']['nodes']==list(layout.customers) and graph['judge']['bin_s']==10
          and graph['judge']['unit']=='m3/s' and graph['judge']['requested']=='base_demand' and
          graph['judge']['delivered']=='demand','Wrong customer attribution')
    def q(value,unit):
        return dict(value=value,unit=unit)
    _same(graph['solver'],dict(duration_s=3600,step_s=1,report_s=1,rule_s=1,model='PDD',
          required_pressure=q(8.,'m'),minimum_pressure=q(0.,'m'),pressure_exponent=q(.5,'1'),
          accuracy=.0001,inp_units='LPS'),'solver assumptions')
    _same(graph['control'],dict(sensor='BUFFER',closed_link='BUFFER_PIPE',scheduled_link='PUMP',
          case_off_s=[360,1800],open_level=q(3.5,'m'),close_level=q(3.8,'m')),'hydraulic controls')
    _same(equipment['float']['parameters'],dict(open_level=q(3.5,'m'),close_level=q(3.8,'m')),'level guard')
    receiver=dict(capacity=q(layout.capacity,'m3'),initial_fraction=q(.75,'1'))
    _same(equipment['receiver']['parameters'],receiver,'storage scale')
    _same(nodes['BUFFER']['parameters'],dict(receiver,elevation=q(6.,'m'),max_level=q(4.,'m'),
          min_level=q(0.,'m')),'tank geometry')
    for endpoint,head in [('SOURCE',0),('RESERVE',7.6)]:
        for x in (equipment[endpoint.lower()],nodes[endpoint]):
            _same(x['parameters'],dict(head=q(head,'m')),'supply head')
    for name in ('PUMP_OUT','MANIFOLD','ENTRY'):
        _same(nodes[name]['parameters'],dict(elevation=q(0.,'m')),'junction elevation')
    for pos,(name,(a,b)) in enumerate(zip(layout.links,layout.incidence,strict=True)):
        link=links[name]
        check(link['from']==layout.nodes[a] and link['to']==layout.nodes[b] and
              link['unit']=='m3/s','Wrong hydraulic incidence or units')
        if name=='PUMP':
            check(link['kind']=='pump','Missing pump')
            _same(link['parameters'],dict(curve=[dict(flow=q(x,'m3/s'),head=q(y,'m'))
                  for x,y in ((0.,11.3),(.004,9.4),(.009,3.))]),'pump curve')
            continue
        filtered=name in layout.filters
        check(link['kind']==('filter' if filtered else 'check_pipe' if not layout.types[pos] else 'pipe'),
              'Wrong link or check valve type')
        _same(link['parameters'],dict(length=q(float(layout.length[pos]),'m'),
              diameter=q(layout.mm[pos]/1000,'m'),roughness=q(120,'1'),
              minor_loss=q(3 if filtered else 0.,'1')),'hydraulic resistance')
        if filtered:
            _same(equipment['stage'+name.removeprefix('FILTER')]['parameters'],
                  dict(minor_loss=q(3,'1')),'filter resistance')
    edges={(x['from'],x['to']) for x in bed['edges']}
    check(len(edges)==len(bed['edges']) and all(e['delay_ticks']==0 for e in bed['edges']),
          'Unexpected duplicate or delayed hydraulic connection')
    inlet='merge.out' if layout.upstream else 'drive.out'
    required={('reserve.out','merge.backup'),('drive.out','merge.primary')} if layout.upstream else {
        ('reserve.out','manifold.backup')}
    required.add((inlet,'splitter.in' if len(layout.filters)==2 else 'stage.in'))
    if len(layout.filters)==2:
        required.update({('splitter.main','stage.in'),('splitter.parallel','stage2.in'),('stage2.out','manifold.feed2')})
    required.update({('source.out','drive.in'),('stage.out','manifold.feed'),('manifold.fill','inlet.in'),
                     ('inlet.out','receiver.in'),('receiver.out','return.in'),('return.out','manifold.return'),
                     ('receiver.state','instrument.sample'),('control.requested','drive.enable'),
                     ('receiver.level','float.level'),('float.open','inlet.open')})
    demand=q(float(layout.request/1000),'m3/s')
    for name in layout.customers:
        key=name.lower()
        _same(equipment[key]['parameters'],dict(demand=demand),'customer split')
        _same(nodes[name]['parameters'],dict(elevation=q(0.,'m'),demand=demand),'native customer')
        suffix=name.removeprefix('CUSTOMER')
        required.update({('manifold.service'+suffix,key+'.in'),(key+'.demand','observer.demand'+suffix),
                         (key+'.delivery','observer.delivery'+suffix)})
    check(required==edges and ('stage2' in equipment)==(spec['filters']==2)
          and ('customer2' in equipment)==(spec['outlets']==2) and ('merge' in equipment)==layout.upstream,
          'Different profile branch counts or placement')
    # One frozen physical family. Do not let brief text, regenerated IDs or
    # alternate decimal spellings split a matched group.
    design=[spec_view['lineage'],graph['backend'],spec['filters'],spec['outlets'],spec['join'],
            layout.capacity,str(layout.total),spec['split']]
    return dict(spec_view,join=spec['join'],control_group=identity(design))


def _identity(domain,native):
    return identity([domain,native])


def _water(study,plan,pin):
    reviewed=family_portable.verify(study,pin)
    check(reviewed['verified'] is True and not reviewed['failed_pairs'],'Incomplete water source')
    cells=[]
    for row in reviewed['rows'][:plan['primary']]:
        cell=plan['panels'][row['panel_index']]['cells'][row['cell_index']]
        spec=cell['spec']
        info=_hydraulic(cell)
        folder=study/row['id']
        arms={k:family_review.audit_arm(spec,folder/k,k=='case') for k in ROLES}
        native={k:v['files']['hydraulic.bin'] for k,v in arms.items()}
        reasons=sorted(k+':'+x for k,v in arms.items() for x in v['reasons'])
        _same(reasons,row['reasons'],'arm vetoes')
        result=dict(info,key=row['id'],status=row['status'],reasons=reasons,native_sha256=native,
                    physical_id=_identity('water',native))
        if row['status']=='withheld':
            check(reasons and not row['scored_decisions'],'Unjustified withholding')
            cells.append(dict(result,values=None,events=None,excluded=None,physical=None))
            continue
        check(not reasons and row['status']=='verified','Unrecognized evidence disposition')
        service=family_service_review.outcome(spec,arms)
        values={k:arms[k]['observations_m3'] for k in ROLES}
        check(identity([info['header'],values])==row['public_group'] and
              identity(service)==row['service_sha256'],'Raw service evidence changed')
        physical={k:service[k] for k in WATER_FIELDS}
        cells.append(dict(result,values=values,events=[[360,service['clear_s'],service['onset_s']]],
                          excluded=service['excluded'],physical=physical))
    check(len(cells)==plan['primary'] and digest(study/'receipt.json')==pin and
          inventory(study,'receipt.json')==read(study/'receipt.json')['files'],'Lost cells or changed water files')
    return cells


def _robot(study,plan,pin):
    check(plan['prehold_clock']=='native_60_Hz','Unregistered handoff comparison clock')
    reviewed=guided_handoff.verify(study,pin,plan)
    profile=plan['design']['profiles']['base']
    info=_view(profile,'robot',1)
    _same(plan['header'],info['header'],'handoff grant')
    pair=study/'pair'
    measured=guided_review.inspect(pair,profile)
    values=measured['values']
    check(identity([info['header'],values])==reviewed['public_group'],'Changed occupancy')
    _same(measured['physical'],reviewed['primary'],'handoff outcome')
    native={k:digest(pair/k/'native/server/part_trace.jsonl') for k in ROLES}
    settings=read(pair/'case/campaign.json')
    # Physical control identity omits descriptions, generated IDs and run metadata.
    study_settings=settings['handoff_study']
    assignment=identity([info['lineage'],guided_review.GEOMETRY,guided_review.CAMPAIGN,settings['jobs'],
                         settings['plant_seed'],dict(study_settings,hold_s=float(study_settings['hold_s']))])
    check(digest(study/'receipt.json')==pin and inventory(study,'receipt.json')==read(study/'receipt.json'),
          'Handoff files changed during projection')
    return [dict(info,key='handoff',join='handoff',status='verified',reasons=[],
                 control_group=assignment,native_sha256=native,physical_id=_identity('robot',native),
                 values=values,events=measured['events'],excluded=measured['excluded'],physical=measured['physical'])]

def _load(root, plan_pin, receipt_pin):
    check(root.is_dir() and _direct(root) and _direct(root/'plan.json') and _direct(root/'receipt.json'),
          'Missing or indirect source')
    root=root.resolve(strict=True)
    seal=root/'receipt.json'
    spec=root/'plan.json'
    check(digest(seal)==receipt_pin and digest(spec)==plan_pin,'External plan or receipt pin mismatch')
    record=read(seal)
    plan=read(spec)
    check(record['plan_sha256']==plan_pin and
          all(x['formal_rank'] is None and x['admitted'] is False for x in (record,plan)),
          'Wrong plan or release scope')
    if plan['version']==family_portable.STUDY:
        check(plan['registered'] is True,'Standalone input requires a registered family study')
        cells=_water(root,plan,receipt_pin)
    else:
        check(record['version']==plan['version']==GUIDED and
              record['domain']==plan['domain'] and record['source']==plan['source'],
              'Unsupported wrapper or mismatched domain')
        check({p.name for p in root.iterdir()}=={'plan.json','receipt.json','study','report.html'}
              and all(_direct(p) for p in root.iterdir()),'Unexpected guided files')
        check(digest(root/'report.html')==record['report_sha256'] and type(record['elapsed_ns']) is int
              and record['elapsed_ns']>0,'Unbound presentation or invalid recorded cost')
        study=root/'study'
        inner=plan['plan']
        _same(plan['detector_ids'],{k:identity(v) for k,v in inner['rules'].items()},'monitor registration')
        _same(read(study/'plan.json'),inner,'bound study')
        pin=_pin(record['study_sha256'])
        if plan['domain']=='water':
            check(plan['source']=='new_epanet_diagnostic' and inner['registered'] is False
                  and len(inner['panels'])==1,'Unexpected water acquisition')
            _same(plan['assumptions']['settings'],[c['spec'] for c in inner['panels'][0]['cells']],
                  'hydraulic settings')
            cells=_water(study,inner,pin)
        else:
            check(plan['domain']=='robot' and plan['source']==inner['source'] and
                  inner['source'] in (guided_handoff.LIVE,guided_handoff.REPLAY),'Unexpected handoff source')
            cells=_robot(study,inner,pin)
        check(digest(root/'report.html')==record['report_sha256'],'Presentation changed during readback')
    check(digest(seal)==receipt_pin and digest(spec)==plan_pin,'Source changed during verification')
    return cells


def load(folder:Path,plan_pin:str,receipt_pin:str)->list[dict]:
    """Authenticate one guided or registered family study. Return primary scheduled pairs only."""
    try:
        return _load(Path(folder),_pin(plan_pin),_pin(receipt_pin))
    except (OSError,ArithmeticError,KeyError,IndexError,TypeError,AttributeError,RecursionError) as exc:
        raise ValueError('Malformed boundary source: '+str(exc)) from exc
