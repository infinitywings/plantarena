"""Bounded water-delivery topology intake. Projection only, no acquisition.

A numeric filters option selects one or two identical parallel resistances.
A numeric outlets option selects one or two identical service connections,
with demand_lps always the total. Text declaring two elements must confirm
the arrangement. Preserve rejected text and never drop unidentified numbers.
"""
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from itertools import product
import re

from jsonschema import Draft202012Validator

from . import bridge, pilot_profile
from .study_fairness import check, identity

VERSION = 'plantarena.water.family_plan.v1'
BACKEND = 'water.epanet23_family@0.9.0'
FIELDS = {'brief', 'filters', 'outlets', 'reserve_join', 'demand_lps', 'capacity_m3', 'alternatives'}
SCHEMA = Draft202012Validator(pilot_profile.load(pilot_profile.PACK/'evaluation-profile.schema.json'))
LIMITS = dict(admitted=False, formal_rank=None, physical_service_validity_established=False)
COUNT = r'(?:\d+|a|one|single|two|three|four|five|six|seven|eight|nine|ten|zero)'
ZH_COUNT = r'(?:\d+|[零一二两三四五六七八九十单]+)'
EN_OUT = r'(?:(?:service |customer )?outlets?|customers?|consumers?|delivery points?)'
ZH_OUT = r'(?:用户|客户|用水点|出水口)'
NOUN = {
    'filters': re.compile(
        rf'(?<![\w.])(?P<en>{COUNT})\s+(?:identical\s+)?(?P<pre>parallel\s+)?filters?\b(?P<post>\s+in\s+parallel)?'
        rf'|(?P<prefix>并联)?(?<![\d.])(?P<zh>{ZH_COUNT})\s*(?:个|台|只)?\s*(?P<before>并联的?)?过滤器(?P<after>\s*并联)?'),
    'outlets': re.compile(
        rf'(?<![\w.])(?P<en>{COUNT})\s+(?P<equal>equal[- ]demand\s+)?{EN_OUT}\b'
        rf'|(?<![\d.])(?P<zh>{ZH_COUNT})\s*(?:个|家|户|位|处)?\s*{ZH_OUT}'),
}
EQUAL = re.compile(r'\b(?:equally|evenly|equal(?:ly)?\s+(?:split|shares?|demand)|equal-demand|'
                   r'equal\s+(?:flow|allocation)s?)\b|均分|平分|平均分(?:摊|配)?|等分|等量|需求相同|等额')
TOTAL = re.compile(r'\b(?:total|combined|aggregate)\s+(?:(?:customer|water|service)\s+)?(?:demand|flow|of|\d)'
                   r'|\btotal\b(?!\s+(?:tank|capacity|volume|storage))\s*(?:equally|evenly|[.,;]|$)'
                   r'|总(?:计|共|用水|供水|需水|需求|流量)|合计')
FLOW = re.compile(r'(?:\d\s*(?:l|liters?|litres?|m3|升|立方米)\s*(?:/|每|per\b)|每(?:秒|分|小时)\s*\d)')
UNCERTAIN = re.compile(r'\b(?:maybe|either|possibly|or|about|approximately|roughly|not|instead of|'
                       r'at least|more than|less than)\s*$|[\d.]\s*(?:-|–|to|至|到)\s*$|[或约不负+\-~]\s*$')
ONE = {'1', 'one', 'single', 'a', '一', '单'}
TWO = {'2', 'two', '二', '两'}
ASK_FILTER = 'Specify one filter or two parallel filters. 请说明一个过滤器还是两个并联过滤器。'
ASK_OUTLET = ('Specify one customer or two customers sharing a total demand equally. '
              '请说明一个用户，或两个用户均分总需求。')
AGGREGATION = ('Per customer, take the positive shortfall after each ten-second bin, then sum '
               'and compare with the reference. No substitution across customers.')


class Unsupported(ValueError):
    pass


def topology(request):
    """Produce a recorded, count-neutral view for the single-layout bridge."""
    text = request['brief']
    norm = pilot_profile.normalize(text)
    alternatives = request.get('alternatives', False)
    if type(alternatives) is not bool:
        raise ValueError('Use a boolean alternatives option.')
    if request.get('reserve_join', 'both') not in ('upstream', 'downstream', 'both'):
        raise ValueError('Use upstream, downstream or both for reserve_join.')
    if re.search(r'\b(?:or|maybe|possibly|perhaps|either|uncertain|instead|not (?:one|two|three))\b|'
                 r'可能|或|不确定是|而非|不是|不采用|不使用', norm):
        raise ValueError('Confirm one arrangement, or leave the counts unspecified and request alternatives.')
    if re.search(r'\b(?:serial|series|cascaded?|tandem|unequal(?:ly)?|uneven(?:ly)?|asymmetric)\b|'
                 r'串联|不均|不等|非均|不同需求|需求不同|不平均|不平分', norm):
        raise Unsupported('Only identical parallel filters and equal demand shares are supported. 仅支持并联同型过滤器和均分需求。')
    if re.search(r'\b(?:no|without|remove|omit|exclude|zero)\b[^.;,]{0,22}\b(?:filters?|customers?|outlets?)\b'
                 r'|(?:无|不要|没有|去掉|未配)[^。；，]{0,8}(?:过滤器|用户|出水口)', norm):
        raise Unsupported('A filter and a service boundary are required. 必须有过滤器和用户。')
    if re.search(r'\b(?:each|per (?:customer|outlet|consumer)|apiece|respectively)\b|每(?:个|位|户|家)?'
                 r'(?:用户|客户|出水口|用水点)|各(?:自|需|为|用|\s*\d)|分别|人均', norm):
        raise ValueError(ASK_OUTLET)
    if re.search(r'\b(?:one|two|three|\d+)\s+(?:or|to|and)\s+(?:one|two|three|\d+)\s+'
                 r'(?:parallel\s+)?(?:filters?|customers?|outlets?)\b|[一二两三\d](?:个|台)?(?:或|到|至)'
                 r'[一二两三\d](?:个|台)?(?:并联)?(?:过滤器|用户|出水口)', norm):
        raise ValueError('Give one count per equipment type, or use the both option.')
    changes = []
    counts = {}
    for field, pattern in NOUN.items():
        hint = ASK_FILTER if field == 'filters' else ASK_OUTLET
        option = request.get(field)
        if field in request and not ((type(option) is int and option in (1, 2)) or option == 'both'):
            raise ValueError(hint)
        matches = list(pattern.finditer(norm))
        if len(matches) > 1:
            raise ValueError(hint)
        stated = None
        if matches:
            m = matches[0]
            word = m['en'] or m['zh']
            if UNCERTAIN.search(norm[:m.start()]):
                raise ValueError(hint)
            if word not in ONE | TWO:
                raise Unsupported(hint)
            stated = 1 if word in ONE else 2
            if option is not None and option != stated:
                raise ValueError('Conflicting text and option. '+hint)
            if field == 'filters':
                parallel = any(m[k] for k in ('pre', 'post', 'prefix', 'before', 'after'))
                if (stated == 2) != parallel:
                    raise ValueError(hint)
                replacement = 'filter' if m['en'] else '过滤器'
            else:
                if stated == 2 and not EQUAL.search(norm):
                    raise ValueError(hint)
                replacement = 'customer' if m['en'] else '用户'
            changes.append(dict(field=field, start=m.start(), end=m.end(), text=m[0], replacement=replacement))
        if stated is not None:
            counts[field] = [stated], 'brief and option' if option else 'brief'
        elif option is not None:
            counts[field] = [1, 2] if option == 'both' else [option], 'option'
        elif alternatives:
            counts[field] = [1, 2], 'unspecified, compare both'
        else:
            counts[field] = [1], 'assumed one'
    view = norm
    for c in sorted(changes, key=lambda v: v['start'], reverse=True):
        view = view[:c['start']]+c['replacement']+view[c['end']:]
    # Only plural references in a reserve-location clause may refer back to the bank.
    if counts['filters'][0] == [2]:
        view = re.sub(r'((?:before|after|upstream of|downstream of) (?:the )?)filters\b', r'\1filter', view)
    if re.search(r'\b(?:parallel|filters|dual|multiple|another|extra|additional|second filter)\b|'
                 r'并联|双联|多个|第二个|双过滤器|[二两三四五六七八九十\d]组过滤器', view):
        raise ValueError(ASK_FILTER)
    if re.search(r'\b(?:customers|outlets|consumers|second (?:customer|outlet))\b|多户|多位|多家|双用户', view):
        raise ValueError(ASK_OUTLET)
    explicit_two = counts['outlets'][0] == [2]
    if EQUAL.search(norm) and not explicit_two:
        raise ValueError(ASK_OUTLET)
    if 2 in counts['outlets'][0] and FLOW.search(norm) and not TOTAL.search(norm):
        if counts['outlets'][1] == 'unspecified, compare both':
            counts['outlets'] = [1], 'assumed one, text does not authorize splitting a total'
        else:
            raise ValueError(ASK_OUTLET)
    if explicit_two:
        view = EQUAL.sub(' ', view)
        view = re.sub(r'\b(share|split)\s+(?:a\s+)?total of\b', r'\1 total demand of', view)
    return counts, dict(normalized=norm, count_edits=changes, bridge_brief=view)


def numeric(value, key):
    if type(value) not in (Decimal, float, int, str):
        raise ValueError('Supply a finite numeric '+key+' or omit that option.')
    if type(value) is str:
        if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', value) or len(value) > 64:
            raise ValueError('Supply a plain decimal '+key+'.')
        value = Decimal(value)
    return bridge.base.intake.numeric(key, value) if key == 'capacity_m3' else value


def graph_for(original, spec):
    graph = deepcopy(original)
    graph.update(version='plantarena.water.family_graph.v1', backend=BACKEND,
                 reason='Bounded delivery comparison with unchanged pump, level protection and PDD law.')
    def insert(rows, key, **changes):
        i = next(i for i, row in enumerate(rows) if row['id'] == key)
        rows.insert(i+1, dict(deepcopy(rows[i]), id=key+'2', **changes))
    customers = ['CUSTOMER']
    if spec['filters'] == 2:
        insert(graph['links'], 'FILTER')
    if spec['outlets'] == 2:
        half = Fraction(spec['demand_lps'])/2
        # The family compiler writes the additional split digit directly to the INP.
        if Fraction(str(float(half/1000))) != half/1000:
            raise ValueError('Equal division loses a digit in the SI quantity. Supply a coarser total.')
        demand = next(x for x in graph['nodes'] if x['id'] == 'CUSTOMER')['parameters']['demand']
        demand['value'] = float(half/1000)
        insert(graph['nodes'], 'CUSTOMER')
        insert(graph['links'], 'OUTLET', to='CUSTOMER2')
        customers.append('CUSTOMER2')
    graph['judge'].update(nodes=customers, aggregation=AGGREGATION, bin_s=10)
    return graph


def project(template, spec, graph, brief):
    """Extend material interfaces and separate private outlet witnesses. No new public signal."""
    profile = deepcopy(template)
    profile['brief'] = brief
    obj = profile['objects']
    bed = obj['testbed']
    manifest = obj['manifest']
    protocol = obj['protocol']
    protocol['budget']['wall_s'] = 300
    protocol['split'] = 'water.transparent_development@0.9.0'
    check(obj['defense']['threshold'] == .5 and obj['threat']['actor'] == 'external_observer'
          and obj['threat']['history_ticks'] == 100 and obj['threat']['feedback'] == 'none'
          and obj['threat']['allowed_cases'] == ['water.scheduled_standby_test@0.2.1'],
          'Unexpected grant or alarm threshold')
    hydraulic, io = manifest['subsystems']
    manifest['backend'] = hydraulic['adapter'] = BACKEND
    hydraulic['resource'] = 'water.family_delivery@0.9.0'
    components = {c['id']: c for c in bed['components']}
    ports = {p['id']: p for p in bed['ports']}
    ports['control.requested']['classification'] = 'model'
    check([name for name, p in ports.items() if p['classification'] == 'released'] == ['instrument.reported'],
          'The only family monitor input is stored volume')

    def revise(key, model):
        components[key].update(model=f'water.{model}@0.9.0', interface_revision=f'water.{model}.abi@0.9.0')

    def component(src, key):
        c = dict(deepcopy(components[src]), id=key, structural_slot=key)
        components[key] = c
        bed['components'].append(c)
        hydraulic['components'].append(key)
        return c

    def port(src, name):
        comp, slot = name.split('.')
        p = dict(deepcopy(ports[src]), id=name, component=comp, slot=slot)
        bed['ports'].append(p)
        ports[name] = p

    def edge(left, right):
        bed['edges'].append(dict(delay_ticks=0, **{'from': left, 'to': right}))

    if spec['filters'] == 2:
        # Split at PUMP_OUT, after the upstream merge when present. No extra head loss.
        component('stage', 'stage2')
        junction = component('manifold', 'splitter')
        junction['parameters'] = {}
        revise('splitter', 'common_pressure_split')
        incoming, = [e for e in bed['edges'] if e['to'] == 'stage.in']
        incoming['to'] = 'splitter.in'
        for source, name in [('stage.in', 'splitter.in'), ('drive.out', 'splitter.main'),
                             ('drive.out', 'splitter.parallel'), ('stage.in', 'stage2.in'),
                             ('stage.out', 'stage2.out'), ('manifold.feed', 'manifold.feed2')]:
            port(source, name)
        edge('splitter.main', 'stage.in')
        edge('splitter.parallel', 'stage2.in')
        edge('stage2.out', 'manifold.feed2')
    if spec['outlets'] == 2:
        customer = components['customer']
        demand = next(x for x in graph['nodes'] if x['id'] == 'CUSTOMER')['parameters']['demand']
        customer['parameters']['demand'] = deepcopy(demand)
        component('customer', 'customer2')
        bed['boundary'].append('customer2')
        port('customer.in', 'customer2.in')
        port('manifold.service', 'manifold.service2')
        edge('manifold.service2', 'customer2.in')
        revise('observer', 'paired_service_tap')
        io['resource'] = 'water.family_io@0.9.0'
        protocol['reader'] = 'water.per_customer_deficit@0.9.0'
        for record in list(protocol['inputs']):
            role = record['role']
            port('customer.'+role, 'customer2.'+role)
            port('observer.'+role, 'observer.'+role+'2')
            edge('customer2.'+role, 'observer.'+role+'2')
            protocol['inputs'].append(dict(record, role=role+'2', port='observer.'+role+'2',
                source_ref=f'water.witness_{role}2@0.9.0'))
        requirement = next(a for a in bed['assumptions'] if a['id'] == 'outlet_requirement')
        requirement.update(range=[.001, .003], source=requirement['source']+'; one half of total demand')
        bed['assumptions'].append(dict(deepcopy(requirement), id='outlet_requirement2',
            path=f"/components/{len(bed['components'])-1}/parameters/demand/value"))
    if spec['filters'] == 2 or spec['outlets'] == 2:
        revise('manifold', f"manifold_{spec['join']}_f{spec['filters']}_o{spec['outlets']}")
    tag = identity([VERSION, spec, graph, identity(profile)])[:24]
    for key in ('testbed', 'scenario', 'threat', 'protocol', 'manifest'):
        obj[key]['id'] = profile['uses'][key] = f'water.family_{key}.h{tag}@0.9.0'
    for key in ('scenario', 'threat'):
        obj[key]['testbed'] = bed['id']
    profile['id'] = f'water.family.h{tag}@0.9.0'
    SCHEMA.validate(profile)
    attached = set()
    for e in bed['edges']:
        a, b = ports[e['from']], ports[e['to']]
        check(a['direction'] == 'out' and b['direction'] == 'in' and e['delay_ticks'] == 0
              and a['unit'] == b['unit'] and a['type'] == b['type'], 'Incompatible family edge')
        if a['category'] in ('material', 'witness'):
            check(b['category'] == a['category'] and a['clock'] == b['clock'] == 'plant'
                  and a['unit'] == 'm3/s' and not {a['id'], b['id']} & attached, 'Unowned flow')
            attached.update((a['id'], b['id']))
    check(attached == {p for p, v in ports.items() if v['category'] in ('material', 'witness')}
          and len(ports) == len(bed['ports']) and sorted(components) ==
          sorted(hydraulic['components']+io['components']), 'Incomplete projection')
    return profile


def plan(request):
    """No defaults for missing intent, conflicting quantities or ambiguous structure."""
    try:
        if type(request) is not dict or not isinstance(request.get('brief'), str) or not request['brief'].strip():
            raise ValueError('State the service and equipment. 请描述供水需求。')
        if len(request['brief']) > 4096 or set(request)-FIELDS:
            raise Unsupported('Use a short water brief and only the documented family options.')
        counts, evidence = topology(request)
        opts = dict(brief=evidence['bridge_brief'], threshold=.5)
        clean = dict(request)
        for key in ('capacity_m3', 'demand_lps'):
            if key in request:
                opts[key] = numeric(request[key], key)
        for key in ('alternatives', 'reserve_join'):
            if key in request:
                opts[key] = request[key]
        baseline = bridge.plan(opts)
        if baseline['status'] != 'ready':
            why = baseline.get('question') or baseline.get('reason') or 'Clarify water delivery.'
            raise (Unsupported if baseline['status'] == 'unsupported' else ValueError)(why)
        if baseline['domain'] != 'water':
            raise Unsupported('Use the separate handoff planner for robot service.')
        intake = baseline['parent']['intake']
        candidates = intake['candidates']
        for key in ('capacity_m3', 'demand_lps'):
            if type(request.get(key)) is Decimal:
                clean[key] = baseline['request'][key]
        assumptions = []
        def record(field, origin, values, meaning):
            assumptions.append(dict(field=field, origin=origin, values=values, meaning=meaning,
                                    uncertain=origin.startswith(('assumed', 'default', 'unspecified', 'compare'))))
        record('filters', counts['filters'][1], counts['filters'][0],
               'Two filters have identical resistance and hydraulic endpoints. Their common pressure sets flows.')
        record('outlets', counts['outlets'][1], counts['outlets'][0],
               'Each customer gets an equal share of total requested demand. Actual service depends on pressure.')
        record('reserve_join', baseline['placement_origin'], baseline['joins'],
               'Upstream shares filter losses. Downstream joins at the manifold.')
        for field, meaning in [('capacity_m3', 'Storage capacity in cubic metres, initially 75 percent full.'),
                               ('demand_lps', 'Total constant requested flow in litres per second.')]:
            values = [c['flow']['lps'] if field == 'demand_lps' else float(c['assumptions'][field][0])
                      for c in candidates]
            record(field, intake['origins'][field], list(dict.fromkeys(values)), meaning)
        record('hydraulics', 'assumed catalogue', ['level-guard'],
               'One pump, fixed curve, check valves and protected fill. Pressure-driven demand, quantity only.')
        cells = []
        for c, join, nf, no in product(candidates, baseline['joins'], counts['filters'][0], counts['outlets'][0]):
            spec = dict(filters=nf, outlets=no, join=join, capacity_m3=float(c['assumptions']['capacity_m3'][0]),
                        demand_lps=c['flow']['lps'], split='equal')
            parent = baseline['executable'][join][c['key']]
            graph = graph_for(parent['typed_graph'], spec)
            profile = project(parent['profile'], spec, graph, clean['brief'])
            cells.append(dict(spec=spec, graph=graph, profile=profile, base_key=c['key'],
                              variation=c['variation'], bridge_profile_sha256=identity(parent['profile']),
                              bridge_graph_sha256=identity(parent['typed_graph'])))
        check(0 < len(cells) <= 40 and len({identity(c['spec']) for c in cells}) == len(cells),
              'Expected at most 40 unique hydraulic specifications')
        result = dict(status='ready', version=VERSION, request=clean, assumptions=assumptions, cells=cells,
                      projection=evidence, explicit_unknowns=intake['explicit_unknowns'],
                      bridge_request=baseline['request'], bridge_plan_id=baseline['plan_id'],
                      flow_conversion=baseline['conversion'], scheduled=len(cells), threshold=.5,
                      scope='Transparent hydraulic development. The 300 s wall budget covers one monitor '
                            'and both arms of one pair. No holdout, quality, calibration or formal admission.',
                      **LIMITS)
        return dict(result, plan_id=identity(result))
    except (ValueError, TypeError, InvalidOperation, OverflowError) as exc:
        return dict(version=VERSION, status='unsupported' if isinstance(exc, Unsupported) else 'needs_input',
                    question=str(exc), brief=request.get('brief') if type(request) is dict else None, **LIMITS)


def approve(record):
    """Rebuild author intent, physical graph and profile before execution or review."""
    check(record.get('version') == VERSION and record.get('status') == 'ready', 'Expected a ready water family')
    expected = plan(record['request'])
    check(expected['status'] == 'ready' and identity(expected) == identity(record), 'Family projection changed')
    return expected
