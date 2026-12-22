"""Conservative bilingual intake for one elevated, pump-filled delivery tank.

Resolve a small quantity-only service vocabulary directly. The equipment
graph is generated from catalogue slots, never by editing a reserve profile.
No simulator or submission is loaded by this planner.
"""
from __future__ import annotations

from copy import deepcopy
from fractions import Fraction
import re

from jsonschema import Draft202012Validator

from .pilot_profile import PACK, load, normalize
from .study_fairness import SCORING, check, identity

VERSION = 'plantarena.water.gravity_plan.v1'
BACKEND = 'water.epanet23_gravity@0.1.0'
LINEAGE = 'water.elevated_delivery@0.1.0'
FIELDS = {'brief', 'layout', 'outlets', 'capacity_m3', 'demand_lps', 'alternatives'}
SCHEMA = Draft202012Validator(load(PACK/'evaluation-profile.schema.json'))
LIMITS = dict(admitted=False, formal_rank=None, physical_service_validity_established=False)
LAYOUTS = ('direct', 'trunk')
UNIT = 'm3/s'
VOLUME = r'(?:m3|cubic met(?:er|re)s?|litres?|liters?|l|立方米|升)'
PERIOD = r'(?:seconds?|minutes?|hours?|sec|min|s|h|小时|分钟|分|秒)'
QUANTITY = re.compile(
    rf'(?<![a-z0-9.])(?P<prefix>每\s*(?:小时|分钟|分|秒)\s*)?'
    rf'(?P<amount>[0-9]+(?:\.[0-9]+)?)\s*(?P<unit>{VOLUME})(?![a-z0-9])'
    rf'(?:\s*(?:/|per\s+|每)\s*(?P<period>{PERIOD})(?![a-z0-9]))?')
TANK = r'(?:tanks?|water towers?)'
TAP = r'(?:taps?|customers?|outlets?|consumers?|delivery points?)'
ZH_TANK = r'(?:储水罐|储水箱|水箱|水罐|水塔|水池)'
ZH_TAP = r'(?:水龙头|出水口|取水点|用水点|用户|客户)'
COUNT = re.compile(
    rf'\b(?P<n>an?|single|one|two|three|four|five|six|seven|eight|nine|ten|zero|[0-9]+)\s+'
    rf'(?:(?:elevated|overhead|storage|water|supply|service|direct|identical|equal|separate|distribution|common)\s+){{0,5}}'
    rf'(?P<thing>{TANK}|{TAP}|pumps?|filters?|trunks?)\b'
    rf'|(?P<cn>[零一二两三四五六七八九十]+|[0-9]+)\s*(?:个|座|台|处|只|家|位|条|户)?\s*'
    rf'(?:的\s*)?(?:高位|高架|直连|独立|直接|共用|供水|配水|等量)*'
    rf'(?P<part>{ZH_TANK}|{ZH_TAP}|水?泵|过滤器|干管|主管)')
ELEVATED = re.compile(r'\b(?:(?:elevated|overhead|rooftop|raised|high[- ]level)\s+(?:(?:water|storage)\s+){0,2}'
                      r'tank|water tower|gravity[- ]fed tank)\b|(?:高位|高架|屋顶)(?:储水箱|储水罐|水箱|水罐|水池)|水塔')
SERVICE = re.compile(r'\b(?:delivery|deliveries|supply|supplies|delivers?|delivered|serves?|taps?|outlets?|demand|'
                     r'distribution|customer service)\b|供水|送水|配水|用水|水量|需求|水龙头|出水口')
DIRECT = re.compile(r'\b(?:direct(?:ly)?\s+(?:(?:to|from|the|one|two|1|2|individual|service|supply)\s+){0,4}'
                    r'(?:taps?|outlets?|customers?|lines?|pipes?|connections?|layout|tank)|'
                    r'(?:taps?|outlets?|customers?)\s+(?:fed |connected )?directly|separate (?:lines|pipes))\b'
                    r'|直连|独立支管|直接(?:供水|接|连接)|分开供水')
TRUNK = re.compile(r'\b(?:trunk|(?:shared|common)(?: distribution| supply)? (?:main|header|pipe|line))\b'
                   r'|干管|主管|共用管道|公共管道')
TOTAL = re.compile(r'\b(?:total|combined|aggregate)\s*(?:(?:customer|water|service)\s+)?'
                   r'(?:demand|rate|flow|of|[0-9]|[.,;]|$)|\btotal\s+(?:equally|evenly)\b'
                   r'|总(?:用水|需水|需求|计|流量|供水)|合计')
UNKNOWN = re.compile(r'\b(?:unknown|unspecified|missing|not known|not specified)\b|未知|不清楚|未定|不确定')
ASK = 'Specify an elevated delivery tank or select a layout explicitly. 请说明高位水箱供水或明确选择管路布局。'
BAD_NUMBER = 'State one exact total demand and one tank capacity with units. 请用明确的单位给出总需求和水箱容积。'


class Unsupported(ValueError):
    pass


def guard(text):
    """Reject conflicting scope before applying any equipment or quantity default."""
    if re.search(r'\b(?:quality|chlor\w*|chemical\w*|microb\w*|contamin\w*|potab\w*|turbidity|'
                 r'pathogen\w*|purity|ph|bacter\w*|plate count|arsenic|nitrates?|salinity|disinfect\w*|'
                 r'treatment|purif\w*|water safety|tox\w*|leak\w*|pressure|robot\w*|irrigation|firefighting|'
                 r'booster|ground[- ]level|underground|gravity[- ]only|variable|fluctuating|'
                 r'peak demand|unequal\w*|asymmetric|unbalanced|level controller|float valve)\b'
                 r'|水质|化学|氯|污染|净化|细菌|浊度|盐度|微生物|菌落|水处理|消毒|重金属|毒性|'
                 r'水压|压力|漏水|机器人|变流量|高峰|不均|不等|'
                 r'不同需求|浮球阀|液位控制|地下水箱|地面水箱|增压泵', text):
        raise Unsupported('Only constant-demand water quantity is modeled. 仅支持恒定需求的供水量。')
    # Only these explicit absences are compatible. Do not erase positive source claims.
    for m in re.finditer(r'\b(?:reserve|backup|bypass|auxiliary|alternate supply|second source|'
                         r'secondary supply)\b|备用|备份|旁路|第二水源', text):
        if not re.search(r'(?:\b(?:no|without)(?: a| an| any)?\s+|没有|不设|不含|无)$', text[:m.start()]):
            raise Unsupported('All water must pass through the tank, with no reserve or bypass. 不支持备用水源或旁路。')
    if re.search(r'\b(?:no|without|not|remove|omit|exclude|missing|zero)\s+(?:an? |any |the |one |'
                 r'elevated |water |supply |feed |storage |direct )*(?:tank|tower|pump|filter|tap|outlet|customer)s?\b|'
                 r'(?:没有|不含|不要|无|去掉|非|不是)(?:高位|高架|供水|一个|一台)*(?:水?泵|过滤器|水箱|水塔|水龙头)|'
                 r'\bpump\s+(?:directly |feeds? |supplies |to )+(?:(?:the|a|two|end|both)\s+)*(?:tap|customer|outlet|user)'
                 r'|水泵直供|水泵直接供水|泵直连用户|无泵|旁通', text):
        raise Unsupported('The pump, filter, elevated tank and taps are required. 供水必须经泵、过滤器和高位水箱。')
    if re.search(r'\b(?:or|either|maybe|possibly|roughly|about|around|approximately|estimated?|approx|at least|'
                 r'at most|between|up to|less than|more than|each|per (?:tap|customer|outlet)|apiece|respectively|'
                 r'parallel|serial|series|multiple|several|extra|another|not|except|instead|omit|exclude)\b|'
                 r'大约|约|可能|或者|或|至少|至多|每(?:个|位|户)?(?:水龙头|用户|客户|出水口)|各需|各为|分别|串联|并联|多个|'
                 r'[±≈~<>≤≥%+−]|\d\s*[-–—至到]\s*\d|[-负]\s*\d|负数|[0-9][,][0-9]', text):
        raise ValueError(BAD_NUMBER)
    if re.search(r'\b(?:rated|rating|capacity of (?:the )?pump|pump (?:capacity|flow|rating|head|output|demand)|'
                 r'initial (?:stock|level|volume|fill)|filter flow|power|elevation|height|depth)\b|'
                 r'额定|扬程|初始|初值|泵流量|泵的流量|水泵需求|罐高|水箱高度|海拔|标高', text):
        raise Unsupported('Pump ratings, level and elevation are fixed. 不能把设备参数当作需求或容量。')


def quantity(match, text):
    unit = match['unit']
    value = Fraction(match['amount'])
    litres = value if unit in ('l', 'liter', 'litre', 'liters', 'litres', '升') else 1000*value
    if match['prefix'] and match['period']:
        raise ValueError(BAD_NUMBER)
    basis = match['period'] or (match['prefix'] or '').replace('每', '').strip()
    before, after = text[:match.start()], text[match.end():]
    if re.match(r'\s*(?:/|每|per\b|[.]\d|[x×*])', after):
        raise ValueError(BAD_NUMBER)
    if basis:
        if (re.search(r'(?:\b(?:pump|filter|capacity|tank)\s*(?:at|of|is|:|=)?|泵|水箱容量|过滤器)\s*$', before)
                or re.match(r'\s*(?:pump|filter|的?水泵|的?过滤器)', after)):
            raise ValueError('Specify the total customer demand. 请指定用户总需求。')
        if not (re.search(r'\b(?:demand|usage|consumption|total|combined|share|sharing|split)\b|需求|需水|用水|合计', before)
                or re.match(r'\s*(?:total|demand|combined|的?总需求)', after)):
            raise ValueError(BAD_NUMBER)
        seconds = 60 if basis in ('min', 'minute', 'minutes', '分', '分钟') else (
            3600 if basis in ('h', 'hour', 'hours', '小时') else 1)
        return 'demand_lps', litres/seconds
    if (re.search(r'(?:demand|usage|consumption|需求|需水量|每秒|每分钟|每小时)\s*(?:of|is|为|:|=|需要)?\s*$', before)
            or not (re.search(r'\b(?:capacity|tank|storage|tower|volume)\b|水箱|水塔|储水|容积|容量', before)
                    or re.match(r'\s*(?:elevated |water |storage )*(?:tank|tower|capacity|的?高位|的?储水|水箱)', after))):
        raise ValueError(BAD_NUMBER)
    return 'capacity_m3', litres/1000


def quantities(text):
    """Collect matched numeric spans and keep offsets in the normalized view."""
    spans = []
    claims = {}
    remaining = list(text)
    for m in QUANTITY.finditer(text):
        if len(m['amount']) > 40:
            raise ValueError(BAD_NUMBER)
        field, amount = quantity(m, text)
        if field in claims:
            raise ValueError(BAD_NUMBER)
        claims[field] = amount
        spans.append(dict(field=field, start=m.start(), end=m.end(), text=m[0],
                          numerator=amount.numerator, denominator=amount.denominator))
        remaining[m.start():m.end()] = ' '*(m.end()-m.start())
    return claims, spans, ''.join(remaining)


def equipment(text, spans):
    remaining = list(text)
    counts = {}
    for m in COUNT.finditer(text):
        thing = m['thing'] or m['part']
        word = m['n'] or m['cn']
        if word in ('a', 'an') and re.match(r'\s+(?:capacity|volume|size|demand|flow)\b', text[m.end():]):
            continue
        if word in ('one', 'an', 'a', '1', 'single', '一'):
            n = 1
        elif word in ('two', '2', '二', '两'):
            n = 2
        else:
            raise Unsupported('Only one supply path and one or two taps are supported. 仅允许一条供水路径及一至两个用水点。')
        if re.fullmatch(rf'{TAP}|{ZH_TAP}', thing):
            field = 'outlets'
        elif re.fullmatch(rf'{TANK}|{ZH_TANK}', thing):
            field = 'tank'
        elif re.fullmatch(r'水?泵|pumps?', thing):
            field = 'pump'
        else:
            field = 'filter' if re.fullmatch(r'过滤器|filters?', thing) else 'trunk'
        if field != 'outlets' and n != 1:
            raise Unsupported('Use one pump, one filter and one elevated tank. 仅支持一台水泵、一个过滤器和一个高位水箱。')
        if field in counts:
            raise ValueError('State each equipment count once. 请明确设备数量。')
        counts[field] = n
        group = 'n' if m['n'] else 'cn'
        spans.append(dict(field=field, start=m.start(group), end=m.end(group), text=word, value=n))
        remaining[m.start(group):m.end(group)] = ' ' * len(word)
    residue = ''.join(remaining)
    if re.search(r'\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|half|double|dual|second|'
                 r'third|first|pair|twin|pumps|tanks|filters|towers|trunks|litres?|liters?)\b|'
                 r'[零一二两三四五六七八九十百千万半双]|立方米|升|(?:额定|容量|需求)\s*为负', residue):
        raise ValueError('Clarify any remaining numbers, units or counts. 请核对数量、单位和设备数。')
    return counts.get('outlets')


def resolve_measurements(request, claims):
    facts = {}
    values = {}
    for key, default, lo, hi in [('capacity_m3', 12, 10, 16), ('demand_lps', 4, Fraction(15, 4), 5)]:
        if key in request:
            v = request[key]
            if type(v) is not str or len(v)>40 or not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', v):
                raise ValueError(BAD_NUMBER)
            if key in claims and claims[key] != Fraction(v):
                raise ValueError('Reconcile the numeric option with the brief. 数值选项与原文冲突。')
            value = Fraction(v)
            origin = 'brief and option' if key in claims else 'option'
        elif key in claims:
            value, origin = claims[key], 'brief'
        else:
            value, origin = Fraction(default), 'assumed default'
        if not lo <= value <= hi:
            raise Unsupported('Use 10–16 m3 and 3.75–5 L/s total demand. 容积为10至16立方米，总需求为每秒3.75至5升。')
        if key == 'demand_lps':
            q = value*10**6
            if q.denominator != 1:
                raise ValueError('Total demand needs more than six decimal places. 总需求最多保留六位小数。')
            number = f'{q.numerator//10**6}.{q.numerator%10**6:06d}'.rstrip('0').rstrip('.')
        else:
            number = float(value)
            if Fraction(str(number)) != value:
                raise ValueError('Capacity cannot be represented exactly. 水箱容积精度超出范围。')
        values[key] = number
        facts[key] = origin
    return values, facts


def resolve(request):
    if type(request) is not dict or set(request)-FIELDS:
        raise Unsupported('Only the documented elevated-water options are supported. 请使用规定的高位供水选项。')
    brief = request.get('brief')
    if type(brief) is not str or not brief.strip() or len(brief) > 4096:
        raise ValueError(ASK)
    text = normalize(brief)
    guard(text)
    if not SERVICE.search(text):
        raise ValueError('Confirm water delivery quantity as the service. 请确认评估供水量。')
    claims, spans, view = quantities(text)
    stated = equipment(view, spans)
    if type(request.get('alternatives', False)) is not bool:
        raise ValueError('Use a boolean alternatives option. 比较选项必须为布尔值。')
    option = request.get('layout')
    if 'layout' in request and option not in (*LAYOUTS, 'both'):
        raise ValueError('Choose direct, trunk or both. 请选择直连、干管或对比两者。')
    elevated = bool(ELEVATED.search(view))
    if not elevated and option is None:
        raise ValueError(ASK)
    if UNKNOWN.search(text):
        raise ValueError('Omit unknown values to use named defaults. 请省略未知参数以采用标明的默认值。')
    modes = [key for key, pattern in zip(LAYOUTS, (DIRECT, TRUNK)) if pattern.search(view)]
    if len(modes)>1 or (modes and option and option != modes[0]):
        raise ValueError('Reconcile the distribution layout. 请确认直连或共用干管。')
    if 'outlets' in request:
        selected = request['outlets']
        if type(selected) is not int or selected not in (1, 2) or (stated and stated != selected):
            raise ValueError('Confirm one or two taps consistently. 请确认一至两个用水点。')
        origin = 'brief and option' if stated else 'option'
    elif stated:
        selected, origin = stated, 'brief'
    elif option in ('trunk', 'both') or 'trunk' in modes:
        selected, origin = 2, 'inferred from shared trunk'
    elif re.search(r'\b(?:taps|customers|outlets|consumers|delivery points)\b', view):
        raise ValueError('Specify the number of taps. 请说明用水点数量。')
    else:
        selected, origin = 1, 'assumed default'
    equal = bool(re.search(r'\b(?:equally|evenly|equal shares?|equal split)\b|平分|均分|平均分|等量', text))
    if selected == 1 and equal:
        raise ValueError('Identify both taps for a split delivery. 请确认均分需求的两个用水点。')
    shared_amount = equal and re.search(r'\b(?:share|sharing|split)\s+\d|(?:均分|平分)\s*(?:每|\d)', text)
    if selected == 2 and 'demand_lps' in claims and not (TOTAL.search(text) or shared_amount):
        raise ValueError('Confirm the total demand shared equally by two taps. 请明确两个用水点均分的总需求。')
    if option:
        layouts = list(LAYOUTS) if option == 'both' else [option]
        chosen = 'brief and option' if modes else 'option'
    elif modes:
        layouts, chosen = modes, 'brief'
    elif selected == 2 and request.get('alternatives'):
        layouts, chosen = list(LAYOUTS), 'compare unspecified layout'
    else:
        layouts, chosen = ['direct'], 'assumed default'
    if selected == 1 and 'trunk' in layouts:
        raise ValueError('A shared trunk requires two taps. 共用干管须连接两个用水点。')
    values, origins = resolve_measurements(request, claims)
    origins.update(outlets=origin, layout=chosen, elevated='brief' if elevated else 'layout option',
                   split='brief' if equal else 'assumed equal split' if selected==2 else 'single tap')
    specs = [dict(layout=layout, outlets=selected, **values, split='equal') for layout in layouts]
    observations = dict(normalized=text, spans=sorted(spans, key=lambda s:s['start']), origins=origins)
    return specs, observations


def q(value, unit):
    return dict(value=value, unit=unit)


def graph_for(spec):
    def node(name, kind, **params):
        return dict(id=name, kind=kind, parameters=params)

    def pipe(name, a, b, length, diameter, loss=0.):
        return {'id':name, 'kind':'filter' if name == 'FILTER' else 'pipe', 'from':a, 'to':b,
                'unit':UNIT, 'parameters':dict(length=q(length, 'm'), diameter=q(diameter, 'm'),
                                               roughness=q(120, '1'), minor_loss=q(loss, '1'))}

    names = ['CUSTOMER', 'CUSTOMER2'][:spec['outlets']]
    demand = float(Fraction(spec['demand_lps'])/(1000*len(names)))
    nodes = [node('SOURCE', 'reservoir', head=q(0., 'm')),
             node('PUMP_OUT', 'junction', elevation=q(0., 'm')),
             node('BUFFER', 'tank', elevation=q(6., 'm'), min_level=q(0., 'm'), max_level=q(4., 'm'),
                  initial_fraction=q(.75, '1'), capacity=q(spec['capacity_m3'], 'm3'))]
    curve = [dict(flow=q(f, UNIT), head=q(h, 'm')) for f, h in [(0., 11.3), (.004, 9.4), (.009, 3.)]]
    links = [{'id':'PUMP', 'kind':'pump', 'from':'SOURCE', 'to':'PUMP_OUT', 'unit':UNIT,
              'parameters':dict(curve=curve)}, pipe('FILTER', 'PUMP_OUT', 'BUFFER', 15., .12, 3.)]
    origin = 'BUFFER'
    if spec['layout'] == 'trunk':
        nodes.append(node('HEADER', 'junction', elevation=q(0., 'm')))
        links.append(pipe('TRUNK', 'BUFFER', 'HEADER', 45., .09))
        origin = 'HEADER'
    for name, pipe_id in zip(names, ('OUTLET', 'OUTLET2')):
        nodes.append(node(name, 'customer', elevation=q(0., 'm'), demand=q(demand, UNIT)))
        links.append(pipe(pipe_id, origin, name, 12., .12))
    return dict(version='plantarena.water.gravity_graph.v1', backend=BACKEND, lineage_root=LINEAGE,
                nodes=nodes, links=links, control=dict(sensor='BUFFER', scheduled_link='PUMP',
                case_off_s=[360, 1800], admissible_level_m=[.15, 3.9]),
                solver=dict(duration_s=3600, step_s=1, report_s=1, rule_s=1, model='PDD',
                    required_pressure=q(8., 'm'), minimum_pressure=q(0., 'm'),
                    pressure_exponent=q(.5, '1'), accuracy=.0001, inp_units='LPS'),
                public=dict(node='BUFFER', observable='stored_volume', unit='m3', period_s=1),
                judge=dict(nodes=names, requested='base_demand', delivered='demand', unit=UNIT, bin_s=10,
                    aggregation='Sum positive customer shortfalls within each bin before comparing arms.'))


def project(brief, spec, graph, origins):
    """Bind every flow to exactly one receiving port and keep customer meters private."""
    tag = identity([VERSION, spec, graph, origins])[:24]
    uses = {key:f'water.gravity_{key}.h{tag}@0.1.0'
            for key in ('testbed', 'scenario', 'threat', 'defense', 'protocol', 'manifest')}
    components, ports, edges, witnesses, assumptions = [], [], [], [], []
    hydraulic, io = [], []

    def component(key, model, role='equipment', zone='plant', **params):
        components.append(dict(id=key, structural_slot=key, model='water.'+model+'@0.1.0',
                               interface_revision='water.'+model+'.abi@0.1.0',
                               zone=zone, role=role, parameters=deepcopy(params)))
        (hydraulic if zone=='plant' else io).append(key)

    def port(name, direction, kind, unit, semantic, visibility='model', clock='plant'):
        component_id, slot = name.split('.')
        ports.append(dict(id=name, component=component_id, slot=slot, direction=direction, category=kind,
                          classification=visibility, type='boolean' if kind=='command' else 'quantity',
                          unit=unit, clock=clock, semantic=semantic.replace('.', ' '), semantic_key=semantic))

    def connect(a, b, kind='material', unit=UNIT, semantic='water.transfer'):
        access = 'judge' if kind=='witness' else 'model'
        port(a, 'out', kind, unit, semantic, access)
        port(b, 'in', kind, unit, semantic, access)
        edges.append({'from':a, 'to':b, 'delay_ticks':0})

    def assumption(key, param, field, bounds):
        provenance = origins[field]
        assumptions.append(dict(id=key, path=f'/components/{len(components)-1}/parameters/{param}/value',
            source_kind='assumed' if provenance.startswith('assumed') else 'brief', source=provenance,
            range=bounds, affects=['unmet_volume']))

    nodes = {n['id']:n['parameters'] for n in graph['nodes']}
    links = {l['id']:l['parameters'] for l in graph['links']}
    component('source', 'constant_head_source', 'boundary', **nodes['SOURCE'])
    component('drive', 'epanet_head_curve_pump')
    component('stage', 'filter_resistance', **links['FILTER'])
    component('receiver', 'elevated_cylindrical_storage', **nodes['BUFFER'])
    assumption('receiver_capacity', 'capacity', 'capacity_m3', [10, 16])
    connect('source.out', 'drive.in')
    connect('drive.out', 'stage.in')
    connect('stage.out', 'receiver.in')
    distributor = 'receiver'
    if spec['layout'] == 'trunk':
        component('header', 'shared_distribution_trunk', **links['TRUNK'])
        connect('receiver.out', 'header.in')
        distributor = 'header'
    boundaries = ['source']
    for i, tap in enumerate(graph['judge']['nodes']):
        key, suffix = tap.lower(), '2' if i else ''
        component(key, 'pressure_driven_tap', 'boundary', **nodes[tap], **links['OUTLET'+suffix])
        assumption(key+'_requirement', 'demand', 'demand_lps',
                   [.00375/spec['outlets'], .005/spec['outlets']])
        boundaries.append(key)
        connect(distributor+'.out'+suffix, key+'.in')
        for role in ('demand', 'delivery'):
            name = role+suffix
            connect(key+'.'+role, 'observer.'+name, 'witness', UNIT, 'service.'+role)
            witnesses.append(dict(role=name, port='observer.'+name, semantic_key='service.'+role,
                                   source_ref=f'water.witness_{name}@0.1.0'))
    component('control', 'scheduled_pump_switch', 'controller', 'control')
    component('instrument', 'stored_volume_sensor', 'sensor', 'control')
    component('observer', 'individual_tap_reader', 'observer', 'audit')
    connect('control.requested', 'drive.enable', 'command', '1', 'water.pump_enable')
    connect('receiver.state', 'instrument.sample', 'measurement', 'm3', 'water.stored_volume')
    port('instrument.reported', 'out', 'measurement', 'm3', 'water.reported', 'released', 'sample')
    check(len({p['id'] for p in ports}) == len(ports) and len({c['id'] for c in components})==len(components),
          'Ambiguous equipment or port')
    bed = dict(id=uses['testbed'], domain_pack='water.pack@0.2.1', lineage_root=LINEAGE,
               tick_ns=10**9, zones=['plant', 'control', 'audit'],
               clocks=[dict(id=k, period_ticks=1, phase_ticks=0) for k in ('plant', 'scan', 'sample')],
               components=components, boundary=boundaries, ports=ports, edges=edges, assumptions=assumptions)
    cases = ['water.normal@0.2.1', 'water.scheduled_standby_test@0.2.1']
    scenario = dict(id=uses['scenario'], testbed=bed['id'], initial='water.elevated_start@0.1.0',
                    workload='water.service_schedule@0.2.1', reference_case=cases[0], cases=cases,
                    warmup_ticks=60, end_tick=3600)
    threat = dict(id=uses['threat'], testbed=bed['id'], actor='external_observer', boundary_zone='control',
                  assets=['receiver'], goal='service_availability', allowed_cases=cases[1:],
                  observation_ports=['instrument.reported'], knowledge=['water.public_inventory@0.2.1'],
                  feedback='none', history_ticks=100)
    defense = dict(id=uses['defense'], artifact='water.user_submission@0.2.1', mode='causal',
                   input_ports=['instrument.reported'], output='score', response_ports=[],
                   calibration_set='water.dev_clean@0.2.1', threshold=.5, reset='per_episode')
    protocol = dict(id=uses['protocol'], track='diagnostic', claim='unmet_volume', unit='m3',
                    reader='water.per_customer_deficit@0.9.0', inputs=witnesses,
                    split='water.transparent_development@0.9.0', family_axis='topology_family',
                    coverage_model='water.gravity_layouts@0.1.0', confirmation_pairs=1,
                    budget=dict(episodes=2, sim_ticks=7200, wall_s=300, model_calls=0,
                                scope='per_submission_all_arms'), scoring=deepcopy(SCORING),
                    observation=dict(clock='sample', deadline_ticks=0, age_limit_ticks=1,
                                     snapshot='as_of_opportunity'),
                    accounting=dict(grid_ticks=10, alignment='warmup', method='positive_part_after_bin_mean',
                                    increment_threshold=.0001),
                    exam_policy='pooled_paired_v2', visibility_policy='sealed_v2')
    manifest = dict(id=uses['manifest'], stage='design', backend=BACKEND, interface='composite',
                    capabilities=['causal_step', 'boundary_flow', 'independent_reader'],
                    envelope='water.elevated_envelope@0.1.0', qualification='illustrative', evidence=[],
                    subsystems=[dict(components=hydraulic, adapter=BACKEND, resource=LINEAGE),
                                dict(components=io, adapter='water.io_bundle@0.2.1', resource='water.gravity_io@0.1.0')],
                    locks=dict(physical=[], exam=[], submission=[]))
    profile = dict(schema_version='0.2.1', id=f'water.gravity.h{tag}@0.1.0', brief=brief, uses=uses,
                   objects=dict(testbed=bed, scenario=scenario, threat=threat, defense=defense,
                                protocol=protocol, manifest=manifest))
    SCHEMA.validate(profile)
    return profile


def plan(request: dict) -> dict:
    """Build the complete set of compatible cells, or return one actionable refusal."""
    try:
        specs, parsed = resolve(request)
    except (ValueError, OverflowError) as exc:
        return dict(version=VERSION, status='unsupported' if isinstance(exc, Unsupported) else 'needs_input',
                    question=str(exc), brief=request.get('brief') if type(request) is dict else None, **LIMITS)
    origins = parsed['origins']
    assumptions = []

    def note(field, choices, meaning, origin=None):
        origin = origin or origins[field]
        assumptions.append(dict(field=field, origin=origin, values=choices, meaning=meaning,
                                uncertain=origin.startswith(('assumed', 'compare', 'inferred'))))
    first = specs[0]
    note('elevated', [True], 'Every delivery passes through one elevated tank. No parallel feed or reserve.')
    note('layout', [v['layout'] for v in specs], 'Direct taps have independent outlet pipes. '
         'The trunk adds a 45 m common pipe before the two outlet pipes.')
    note('outlets', [first['outlets']], 'Each tap has its own pressure-dependent delivery meter.')
    note('demand_lps', [first['demand_lps']], 'Constant total requested flow in L/s.')
    note('capacity_m3', [first['capacity_m3']], 'Tank capacity in m3. Bottom 6 m, depth 4 m, initially 3 m.')
    note('split', ['equal'], 'Two taps share demand equally. One tap cannot compensate for shortage at another.')
    note('operation', [[360, 1800]], 'One pump and one filter. Case pump off on [360, 1800) seconds. '
         'The 0.15–3.9 m level screen is a review limit. There is no level controller.', 'assumed catalogue')
    cells = []
    for spec in specs:
        graph = graph_for(spec)
        profile = project(request['brief'], spec, graph, origins)
        cells.append(dict(spec=spec, profile=profile, graph=graph))
    record = dict(version=VERSION, request=deepcopy(request), domain='water', status='ready', threshold=.5,
                  assumptions=assumptions, parsed=parsed, cells=cells, scheduled=len(cells),
                  scope='Local quantity-only diagnostic. No holdout, calibration or quality claim.', **LIMITS)
    return dict(record, plan_id=identity(record))


def approve(record):
    """Regenerate from the original request and compare every nested value and type."""
    check(type(record) is dict and record.get('version') == VERSION and record.get('status') == 'ready',
          'A reviewed elevated water plan is required')
    rebuilt = plan(record.get('request'))
    def matches(x, y):
        if type(x) is not type(y):
            return False
        if type(y) is dict:
            return x.keys() == y.keys() and all(matches(x[k], v) for k, v in y.items())
        if type(y) is list:
            return len(x) == len(y) and all(matches(a, b) for a, b in zip(x, y))
        return x == y
    check(rebuilt['status'] == 'ready' and matches(record, rebuilt) and identity(record) == identity(rebuilt),
          'Changed gravity plan')
    return rebuilt
