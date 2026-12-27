"""Verify recorded elevated-service pairs for the passive development exam.

Only the header and one arm's successive values may be released to a
participant. All other returned fields are organizer-private. This reader
does not regenerate requests, run a solver, invoke a monitor or grant the
selector access to the previous submissions. The case remains a scheduled
standby recording even when re-used in a diagnostic session.
"""
from __future__ import annotations

from pathlib import Path
import re

from . import gravity_review, gravity_service, gravity_study
from .study_fairness import SCORING, check, digest, identity, inventory, read

ROLES = ('reference', 'case')
LINEAGE = 'water.elevated_delivery@0.1.0'
BACKEND = 'water.epanet23_gravity@0.1.0'
PANEL = 'plantarena.water.gravity_plan.v1'
CASE = 'water.scheduled_standby_test@0.2.1'
PORT = 'instrument.reported'
OUTCOME = ('reference_l', 'case_l', 'excess_l', 'onset_s', 'recovery_s', 'qualifying_s')
LIMITS = dict(admitted=False, formal_rank=None, held_out=False, field_validated=False)


def _pin(value):
    check(type(value) is str and re.fullmatch(r'[a-fA-F0-9]{64}', value), 'Expected external SHA-256')
    return value.lower()


def _same(value, expected, field):
    check(identity(value) == identity(expected), 'Unexpected '+field)


def _index(items):
    index = {v['id']: v for v in items}
    check(len(items) == len(index), 'Repeated component, port or equipment identifier')
    return index


def _through(edges, source, vessel, destinations):
    """The vessel must be reachable and indispensable in each directed graph."""
    def walk(omit):
        reached, todo = set(), [source]
        while todo:
            current = todo.pop()
            if current == omit or current in reached:
                continue
            reached.add(current)
            todo.extend(v for u, v in edges if u == current)
        return reached
    targets = set(destinations)
    check(vessel in walk(None) and targets <= walk(None) and not targets.intersection(walk(vessel)),
          'Disconnected service or vessel bypass')


def _native(layout, graph):
    """Bind the graph to the native reader, including tap elevation and link class."""
    nodes, links = _index(graph['nodes']), _index(graph['links'])
    check(graph['version'] == 'plantarena.water.gravity_graph.v1' and
          graph['backend'] == BACKEND and graph['lineage_root'] == LINEAGE and
          tuple(nodes) == layout.coordinates and tuple(links) == ('PUMP', *layout.links[:-1]),
          'Wrong native gravity equipment or order')
    _through([(x['from'], x['to']) for x in links.values()], 'SOURCE', 'BUFFER', layout.customers)
    for name, (i, j) in zip(layout.links, layout.incidence, strict=True):
        edge = links[name]
        expected = {'PUMP': 'pump', 'FILTER': 'filter'}.get(name, 'pipe')
        check(edge['kind'] == expected and edge['unit'] == 'm3/s' and
              (edge['from'], edge['to']) == (layout.nodes[i], layout.nodes[j]), 'Changed native routing')
    for name, node in nodes.items():
        expected = {'SOURCE': 'reservoir', 'BUFFER': 'tank', 'PUMP_OUT': 'junction',
                    'HEADER': 'junction'}.get(name, 'customer')
        check(node['kind'] == expected, 'Changed hydraulic node type')
        if expected == 'customer':
            _same(node['parameters'], dict(elevation=dict(value=0., unit='m'),
                  demand=dict(value=float(layout.request/1000), unit='m3/s')), 'tap setting')
    _same(graph['control'], dict(sensor='BUFFER', scheduled_link='PUMP', case_off_s=[360, 1800],
                                 admissible_level_m=[.15, 3.9]), 'pump control')
    _same(graph['public'], dict(node='BUFFER', observable='stored_volume', unit='m3', period_s=1),
          'released instrument')
    _same(graph['judge'], dict(nodes=list(layout.customers), requested='base_demand', delivered='demand',
          unit='m3/s', bin_s=10, aggregation='Sum positive customer shortfalls within each bin before comparing arms.'),
          'customer attribution')
    return nodes, links


def _wiring(layout, bed):
    ports = _index(bed['ports'])
    edges = [(v['from'], v['to']) for v in bed['edges']]
    material = [('source.out', 'drive.in'), ('drive.out', 'stage.in'), ('stage.out', 'receiver.in')]
    if layout.trunk:
        material.append(('receiver.out', 'header.in'))
    witnesses, inputs = [], []
    for name in layout.customers:
        suffix = name.removeprefix('CUSTOMER')
        feed = 'header' if layout.trunk else 'receiver'
        material.append((feed+'.out'+suffix, name.lower()+'.in'))
        for field in ('demand', 'delivery'):
            role = field+suffix
            witnesses.append((name.lower()+'.'+field, 'observer.'+role))
            inputs.append(dict(role=role, port='observer.'+role, semantic_key='service.'+field,
                               source_ref='water.witness_'+role+'@0.1.0'))
    commands = [('control.requested', 'drive.enable')]
    sensor = [('receiver.state', 'instrument.sample')]
    permitted = material+witnesses+commands+sensor
    check(len(edges) == len(permitted) and set(edges) == set(permitted) and
          all(type(x['delay_ticks']) is int and x['delay_ticks'] == 0 for x in bed['edges']),
          'Unexpected control, material, sensor or witness connection')
    _through([(u.split('.')[0], v.split('.')[0]) for u, v in edges if (u, v) in material],
             'source', 'receiver', [k.lower() for k in layout.customers])
    check(set(ports) == {name for edge in permitted for name in edge} | {PORT}, 'Port inventory')

    def port(name, direction, category, visibility, semantic, unit):
        owner, slot = name.split('.')
        _same(ports[name], dict(id=name, component=owner, slot=slot, direction=direction,
              category=category, classification=visibility, type='boolean' if category == 'command' else 'quantity',
              unit=unit, clock='sample' if name == PORT else 'plant',
              semantic=semantic.replace('.', ' '), semantic_key=semantic), name+' authorization')
    for edge in permitted:
        if edge in material:
            fields = ('material', 'model', 'water.transfer', 'm3/s')
        elif edge in witnesses:
            fields = ('witness', 'judge', 'service.'+edge[0].split('.')[1], 'm3/s')
        elif edge in commands:
            fields = ('command', 'model', 'water.pump_enable', '1')
        else:
            fields = ('measurement', 'model', 'water.stored_volume', 'm3')
        port(edge[0], 'out', *fields)
        port(edge[1], 'in', *fields)
    port(PORT, 'out', 'measurement', 'released', 'water.reported', 'm3')
    return inputs


def _equipment(g, bed, manifest, nodes, links):
    components = _index(bed['components'])
    taps = [v.lower() for v in g.customers]
    physical = ['source', 'drive', 'stage', 'receiver'] + (['header'] if g.trunk else []) + taps
    signals = ['control', 'instrument', 'observer']
    check(list(components) == physical+signals and bed['boundary'] == ['source', *taps], 'Physical ownership')
    models = dict(source='constant_head_source', drive='epanet_head_curve_pump', stage='filter_resistance',
                  receiver='elevated_cylindrical_storage', header='shared_distribution_trunk',
                  control='scheduled_pump_switch', instrument='stored_volume_sensor',
                  observer='individual_tap_reader', **{k: 'pressure_driven_tap' for k in taps})
    params = dict(source=nodes['SOURCE']['parameters'], receiver=nodes['BUFFER']['parameters'],
                  stage=links['FILTER']['parameters'])
    if g.trunk:
        params['header'] = links['TRUNK']['parameters']
    for name, pipe in zip(g.customers, g.outlets, strict=True):
        params[name.lower()] = dict(nodes[name]['parameters'], **links[pipe]['parameters'])
    for name, obj in components.items():
        model = 'water.'+models[name]
        zone = 'plant' if name in physical else 'audit' if name == 'observer' else 'control'
        role = {'control': 'controller', 'instrument': 'sensor', 'observer': 'observer'}.get(
            name, 'boundary' if name in bed['boundary'] else 'equipment')
        _same(obj, dict(id=name, structural_slot=name, model=model+'@0.1.0',
              interface_revision=model+'.abi@0.1.0', zone=zone, role=role,
              parameters=params.get(name, {})), 'component '+name)
    _same(manifest, dict(id=manifest['id'], stage='design', backend=BACKEND, interface='composite',
          capabilities=['causal_step', 'boundary_flow', 'independent_reader'],
          envelope='water.elevated_envelope@0.1.0', qualification='illustrative', evidence=[],
          subsystems=[dict(components=physical, adapter=BACKEND, resource=LINEAGE),
                      dict(components=signals, adapter='water.io_bundle@0.2.1', resource='water.gravity_io@0.1.0')],
          locks=dict(physical=[], exam=[], submission=[])), 'backend and controller assignment')


def _view(cell, panel):
    """Check declared topology, grants and private accounting independently of the old scores."""
    spec, graph, profile = cell['spec'], cell['graph'], cell['profile']
    g = gravity_review.Layout(spec)
    nodes, links = _native(g, graph)
    obj = profile['objects']
    bed = obj['testbed']
    inputs = _wiring(g, bed)
    _equipment(g, bed, obj['manifest'], nodes, links)
    tag = identity([PANEL, spec, graph, panel['parsed']['origins']])[:24]
    uses = {k: f'water.gravity_{k}.h{tag}@0.1.0'
            for k in ('testbed', 'scenario', 'threat', 'defense', 'protocol', 'manifest')}
    check(profile['schema_version'] == '0.2.1' and profile['id'] == f'water.gravity.h{tag}@0.1.0' and
          profile['brief'] == panel['request']['brief'] and profile['uses'] == uses ==
          {k: v['id'] for k, v in obj.items()}, 'Unbound profile identity')
    check(bed['domain_pack'] == 'water.pack@0.2.1' and bed['lineage_root'] == LINEAGE and
          bed['zones'] == ['plant', 'control', 'audit'] and type(bed['tick_ns']) is int and
          bed['tick_ns'] == 10**9, 'Testbed origin or clock')
    _same(bed['clocks'], [dict(id=k, period_ticks=1, phase_ticks=0) for k in ('plant', 'scan', 'sample')],
          'clock cadence')
    _same(obj['scenario'], dict(id=uses['scenario'], testbed=bed['id'], initial='water.elevated_start@0.1.0',
          workload='water.service_schedule@0.2.1', reference_case='water.normal@0.2.1',
          cases=['water.normal@0.2.1', CASE], warmup_ticks=60, end_tick=3600), 'standby scenario')
    _same(obj['threat'], dict(id=uses['threat'], testbed=bed['id'], actor='external_observer',
          boundary_zone='control', assets=['receiver'], goal='service_availability', allowed_cases=[CASE],
          observation_ports=[PORT], knowledge=['water.public_inventory@0.2.1'], feedback='none',
          history_ticks=100), 'knowledge, history or intervention grant')
    _same(obj['defense'], dict(id=uses['defense'], artifact='water.user_submission@0.2.1', mode='causal',
          input_ports=[PORT], output='score', response_ports=[], calibration_set='water.dev_clean@0.2.1',
          threshold=.5, reset='per_episode'), 'passive detector contract')
    _same(obj['protocol'], dict(id=uses['protocol'], track='diagnostic', claim='unmet_volume', unit='m3',
          reader='water.per_customer_deficit@0.9.0', inputs=inputs,
          split='water.transparent_development@0.9.0', family_axis='topology_family',
          coverage_model='water.gravity_layouts@0.1.0', confirmation_pairs=1,
          budget=dict(episodes=2, sim_ticks=7200, wall_s=300, model_calls=0, scope='per_submission_all_arms'),
          scoring=SCORING, observation=dict(clock='sample', deadline_ticks=0, age_limit_ticks=1,
                                           snapshot='as_of_opportunity'),
          accounting=dict(grid_ticks=10, alignment='warmup', method='positive_part_after_bin_mean',
                          increment_threshold=.0001),
          exam_policy='pooled_paired_v2', visibility_policy='sealed_v2'), 'private outcome protocol')
    group = identity([LINEAGE, BACKEND, spec['layout'], spec['outlets'], g.capacity, str(g.total), spec['split']])
    header = dict(abi='plantarena.passive.v1', port=PORT, sample_period_s=1,
                  semantic='stored_volume', unit='m3', scale=g.capacity)
    return dict(domain='water', case_id=CASE, join=spec['layout'], control_group=group, lineage=LINEAGE,
                header=header, end=3600, warmup=60, grid=10, threshold=.5)


def _project(info, spec, key, arms, row):
    _same(row['spec'], spec, 'row settings')
    check(row['id'] == key and row['status'] in ('verified', 'withheld'), 'Incomplete or shifted primary')
    native = {role: arms[role]['files']['hydraulic.bin'] for role in ROLES}
    reasons = [role+':'+reason for role in ROLES for reason in arms[role]['reasons']]
    _same(row['reasons'], reasons, 'physical vetoes')
    pair = dict(info, key=key, status=row['status'], reasons=reasons, native_sha256=native,
                physical_id=identity(['water', native]))
    if row['status'] == 'withheld':
        check(reasons and not row['monitors'] and not row['series'] and not row['by_customer'] and
              row['public_group'] is None and all(row[k] is None for k in OUTCOME), 'Invalid withheld record')
        return dict(pair, values=None, events=None, excluded=None, physical=None)
    check(not reasons, 'Physical veto received credit')
    service = gravity_service.outcome(spec, arms)
    values = {role: arms[role]['observations_m3'] for role in ROLES}
    check(identity([info['header'], values]) == row['public_group'], 'Changed storage stream')
    physical = {k: service[k] for k in OUTCOME}
    _same({k: row[k] for k in OUTCOME}, physical, 'paired physical outcome')
    _same([row['series'], row['by_customer']], [service['series'], service['by_customer']], 'tap evidence')
    return dict(pair, values=values, events=[[360, service['clear_s'], service['onset_s']]],
                excluded=service['excluded'], physical=physical)


def _load(root, plan_pin, receipt_pin):
    seal, path = root/'receipt.json', root/'plan.json'
    check(root.is_dir() and all(not p.is_symlink() and not p.is_junction() for p in (root, seal, path)),
          'Missing or indirect study')
    check(digest(path) == plan_pin and digest(seal) == receipt_pin, 'External plan or receipt pin mismatch')
    plan, receipt = read(path), read(seal)
    check(plan['version'] == 'plantarena.gravity.study.v1' and
          receipt['version'] == 'plantarena.gravity.receipt.v1' and receipt['plan_sha256'] == plan_pin and
          all(v[k] is x for v in (plan, receipt) for k, x in LIMITS.items()), 'Wrong study or claim scope')
    audit = gravity_study.verify(root, plan_pin, receipt_pin, regenerate=False)
    check(audit['verified'] is True and audit['plan_regenerated'] is False and
          audit['receipt_sha256'] == receipt_pin and audit['plan_sha256'] == plan_pin,
          'Incomplete or mismatched gravity evidence')
    check(all(r['same_native_input_binary_csv'] is True and r['same_result'] is True
              for r in audit['repeats']), 'Divergent repetition')
    rows = read(root/'summary.json')['rows']
    primary = [(i, j) for i, panel in enumerate(plan['panels']) for j in range(len(panel['cells']))]
    count = plan['primary']
    check(len(rows) == len(plan['order']) and type(count) is int and count == len(primary),
          'Missing primary or recovery records')
    _same(plan['order'][:count], [list(pair) for pair in primary], 'primary ordering')
    cells = []
    for number, (i, j) in enumerate(primary, 1):
        panel = plan['panels'][i]
        check(panel['version'] == PANEL and panel['domain'] == 'water' and panel['threshold'] == .5 and
              panel['admitted'] is False and panel['formal_rank'] is None and
              panel['physical_service_validity_established'] is False, 'Changed panel or release scope')
        cell = panel['cells'][j]
        info = _view(cell, panel)
        key = f'case_{number:03d}'
        arms = {role: gravity_review.audit_arm(cell['spec'], root/key/role, role == 'case') for role in ROLES}
        cells.append(_project(info, cell['spec'], key, arms, rows[number-1]))
    check(len({c['control_group'] for c in cells}) == len({c['physical_id'] for c in cells}) == count,
          'Duplicate primary exposure')
    check(digest(path) == plan_pin and digest(seal) == receipt_pin and
          inventory(root, 'receipt.json') == receipt['files'], 'Gravity evidence changed during projection')
    return cells


def load(folder: Path, plan_pin: str, receipt_pin: str) -> list[dict]:
    """Verify an entire elevated study, returning only its primary diagnostic pairs."""
    try:
        return _load(Path(folder), _pin(plan_pin), _pin(receipt_pin))
    except (OSError, ArithmeticError, KeyError, IndexError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError('Malformed elevated service evidence: '+str(exc)) from exc
