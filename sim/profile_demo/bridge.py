"""Plan a local hydraulic or robot study and test which assumptions change its conclusions."""
from decimal import Decimal
from fractions import Fraction
import json
import math
from pathlib import Path
import re
import unicodedata

from . import checked_study as base, completion_report, flow_brief, reserve_study
from .pilot_profile import put, normalize
from .study_fairness import check, identity, inventory, read, digest


VERSION = 'plantarena.bridge.v1.1'
JOINS = ('downstream', 'upstream')
LIMITS = dict(admitted=False, formal_rank=None)
TAG = re.compile(r'\b(?:reserve|backup|auxiliary|secondary supply|alternate supply|bypass|tee|'
                 r'upstream|downstream|junction|manifold|parallel)\b|备用|上游|下游|旁路|支路|汇流')
CONNECTION = re.compile(
    r'\b(?:the )?(?:reserve|backup)(?: supply| source| water supply)? (?:joins|connects|enters) '
    r'(?P<en>upstream of|downstream of|before|after) (?:the )?filter\b|'
    r'备用(?:水源|供水|支路)(?:接在|接入|位于|在)过滤器(?:的)?(?P<zh>上游|下游|前|后)')
INDEFINITE = re.compile(r'\b(?:possibly|perhaps|might|maybe|or|uncertain|unsure|not|either|never|instead)\b|'
                        r'不确定|不在|不接|可能|或者|还是|并非|未必|不是')
ESTIMATE = re.compile(r'\b(?:approximate(?:ly)?|approx|estimated?|estimation|rough(?:ly)?|around|'
                      r'tentative(?:ly)?|presumed|guess(?:ing)?|possibly|probably|maybe|'
                      r'(?:i|we)\s+(?:think|believe|suspect))\b|大致|大概|估计|预计|约莫|差不多|可能')


def sources():
    names = ('bridge', 'flow_brief', 'completion_report', 'reserve_study', 'reserve_review', 'water_structure')
    return {**base.sources(), **{'sim/profile_demo/'+n+'.py': digest(base.HERE/(n+'.py')) for n in names}}


def placement(text, option, alternatives):
    check(option in (*JOINS, 'both', None), 'Unknown reserve placement')
    normalized = normalize(text)
    claims = list(CONNECTION.finditer(normalized))
    if claims:
        remainder = CONNECTION.sub('', normalized)
        if (len(claims) != 1 or TAG.search(remainder) or INDEFINITE.search(normalized) or
                re.search(r'\b(?:before|after)\b|(?:以及|且|并|和|或)(?:在|过滤器)?[前后]', remainder)):
            return None
        after = (claims[0]['en'] or claims[0]['zh']) in ('after', 'downstream of', '后', '下游')
        value = JOINS[0 if after else 1]
        if option is not None and option != value:
            return None
        return [value], 'brief and option' if option else 'brief'
    if TAG.search(normalized):
        return None
    if option:
        return list(JOINS) if option == 'both' else [option], 'option'
    if alternatives:
        return list(JOINS), 'compare two unspecified reserve placements'
    return ['downstream'], 'default reserve connected after filter'


def check_conversions(edit, cells):
    """Reconstruct the rate directly from author text using SI scale factors."""
    original = edit['original']
    if not edit['rewrites']:
        check(original == edit['normalized'], 'Unexpected unrecorded rewrite')
        return
    item, = edit['rewrites']
    a, b = item['start'], item['end']
    text = original[a:b]
    check(0 <= a < b <= len(original) and text == item['original'] and
          edit['normalized'] == original[:a]+item['replacement']+original[b:], 'Source span')
    compact = ''.join(unicodedata.normalize('NFKC', text).lower().split())
    zh = re.fullmatch(r'每(分钟|小时|秒|分)(\d+(?:\.\d+)?)(l|m3|升|立方米)', compact)
    en = re.fullmatch(r'(\d+(?:\.\d+)?)(litres?|liters?|l|m3|cubicmet(?:re|er)s?)per(second|minute|hour)', compact)
    if zh:
        period, amount, volume = zh.groups()
    else:
        check(en, 'Unknown conversion grammar')
        amount, volume, period = en.groups()
    hours = {'分钟': 60, '分': 60, 'minute': 60, 'hour': 1, '小时': 1, '秒': 3600, 'second': 3600}
    litres = Fraction(amount)*(1000 if volume.startswith(('m3', 'cubic', '立方米')) else 1)
    rate = litres*hours[period]/3600
    proof = item['proof']
    check(item['replacement'] == proof['decimal_lps']+' L/s' and
          Fraction(proof['decimal_lps']) == rate and Fraction(proof['decimal_m3_s'])*1000 == rate,
          'Conversion or unit disagreement')
    for cell in cells:
        check(rate == Fraction(cell['flow']['lps']) == Fraction(cell['flow']['m3_s'])*1000,
              'Changed customer demand')


def plan(request):
    check(type(request) is dict and type(request.get('brief')) is str, 'Provide a text brief')
    check(set(request) <= (set(base.intake.FIELDS)-{'layout'}) | {'reserve_join'}, 'Unexpected options')
    text = request['brief']
    clauses = re.split(r'[。！？!?;\n；]|\.(?!\d)', normalize(text))
    if any(ESTIMATE.search(part) and re.search(r'\d', part) for part in clauses):
        return dict(status='needs_input', author_text=text, question=(
            'Confirm the quantity or mark it unknown. An estimate cannot bind a fixed operating point.'), **LIMITS)
    edit = flow_brief.resolve(text)
    if edit['status'] != 'ready':
        return dict(edit, **LIMITS)
    opts = {k: v for k, v in request.items() if k != 'reserve_join'}
    parent = base.plan(dict(opts, brief=edit['normalized']))
    if parent['status'] != 'ready':
        return dict(parent, author_text=text, conversion=edit)
    domain = parent['domain']
    raw = parent['intake']
    branches = {}
    if domain == 'water':
        choice = placement(text, request.get('reserve_join'), request.get('alternatives', False))
        if not choice:
            return dict(status='needs_input', author_text=text, question=(
                'State one placement, for example “The reserve joins before the filter.” '
                'Remove conflicting options. For unknown placement omit the connection and use --alternatives.'), **LIMITS)
        joins, origin = choice
        check_conversions(edit, raw['candidates'])
        for join in joins:
            branches[join] = {}
            for cell in raw['candidates']:
                profile, typed = reserve_study.projection(cell, join)
                branches[join][cell['key']] = dict(profile=profile, typed_graph=typed)
        budget = dict(episodes_per_pair=2, observations_per_arm=3600, decisions_per_pair=7080,
                      seconds_per_sample=1, watchdog_s=base.WATCHDOG)
    else:
        if request.get('reserve_join') or edit['rewrites']:
            return dict(status='unsupported', question='Water supply options cannot bind a handoff.', **LIMITS)
        joins, origin = ['handoff'], 'robot service'
        branches['handoff'] = {k: dict(profile=p) for k, p in parent['profiles'].items()}
        budget = raw['plan']['candidates'][0]['budget']
    # Only the selected branches are executable. The legacy plan is an intake and lineage record.
    canonical = {k: raw['request'][k] for k in opts}
    canonical['brief'] = text
    if 'reserve_join' in request:
        canonical['reserve_join'] = request['reserve_join']
    record = dict(version=VERSION, status='ready', domain=domain, request=canonical, conversion=edit,
                  joins=joins, placement_origin=origin, scheduled=sum(map(len, branches.values())),
                  per_pair_budget=budget, parent=parent, executable=branches, **LIMITS)
    return dict(record, plan_id=identity(record))


def approve(record):
    check(record['status'] == 'ready' and record['version'] == VERSION, 'Expected a bridge plan')
    expected = plan(record['request'])
    base.same(expected, record, 'Approved plan, conversion or graph')
    return expected


def read_plan(file, expected):
    check(digest(file) == base.pin(expected), 'Plan SHA-256 mismatch')
    current = approve(read(file))
    canonical = json.loads(json.dumps(current), parse_float=Decimal, parse_int=Decimal)
    check(base.exact.json_numbers(file) == canonical and digest(file) == base.pin(expected),
          'Changed decimal quantity or bytes')
    return current


def structural_comparison(left, right):
    check(left['key'] == right['key'], 'Unmatched structural comparison')
    out = dict(key=left['key'], available=False, statuses=[left['status'], right['status']])
    if any(r['status'] != 'verified' or not r['comparison_available'] for r in (left, right)):
        return out
    for k in ('detector_sha256', 'threshold', 'capacity_m3', 'flow', 'watchdog_s', 'standby',
              'score_rows', 'decisions', 'demand_m3_s'):
        base.same(left[k], right[k], 'Different pairing criterion '+k)
    a, b = left['identities'], right['identities']
    check(all(a[k] != b[k] for k in ('family', 'physical', 'cohort', 'pair', 'run')) and
          all(a[k] == b[k] for k in ('observation', 'defense')), 'Structural or participant identity')
    x, y = left['service'], right['service']
    def delta(name):
        return y[name]-x[name]
    return dict(out, available=True, direction='upstream minus downstream',
                source_draw_L=[left['reserve_L'], right['reserve_L']],
                reference_unmet_delta_L=delta('reference_unmet_L'),
                extra_unmet_delta_L=delta('signed_excess_L'),
                qualifying_delta_s=delta('qualifying_s'), silent_delta_s=delta('silent_s'),
                onset_s=[x['first_incremental_bin_s'], y['first_incremental_bin_s']],
                recovery=[x['recovery_state'], y['recovery_state']],
                eligibility=[left['eligible'], right['eligible']],
                warning_class=[x['warning']['classification'], y['warning']['classification']])


def compare_inputs(root, contrast):
    """Compare the real arms. Keep last-digit differences and any failed controls visible."""
    if not contrast['available']:
        return contrast
    traces = {}
    for arm in base.study.ARMS:
        x, y = [root/j/contrast['key']/'pair'/arm for j in JOINS]
        def tokens(folder):
            lines = (folder/'hydraulic.inp').read_text(encoding='ascii').splitlines()
            return [row for line in lines if (row := line.split(';')[0].split())]
        diff = [(a, b) for a, b in zip(tokens(x), tokens(y), strict=True) if a != b]
        check(len(diff) == 1 and diff[0][0][:3] == ['RESERVE_PIPE', 'RESERVE', 'MANIFOLD']
              and diff[0][1][:3] == ['RESERVE_PIPE', 'RESERVE', 'PUMP_OUT']
              and diff[0][0][3:] == diff[0][1][3:], 'Uncontrolled difference in native inputs')
        left, right = (read(folder/'observations.json') for folder in (x, y))
        a, b = (read(folder/'scores.json') for folder in (x, y))
        prefix = next((i for i, (v, w) in enumerate(zip(left, right, strict=True)) if v != w), len(left))
        mismatch = [i for i in range(prefix) if a[i][2] != b[i][2]]
        rows = [read(folder.parent/'judge-input.json')['flows'] for folder in (x, y)]
        col = 3 if arm == 'reference' else 4
        gap = max(abs(v[col]-w[col]) for v, w in zip(*rows, strict=True))
        stocks = max(abs(v-w) for v, w in zip(left, right, strict=True))
        traces[arm] = dict(identical_prefix_s=prefix, prefix_disagreements=mismatch,
                           peak_stock_difference_m3=stocks, peak_delivery_difference_m3_s=gap,
                           changed_decisions=sum((v[2] > contrast['threshold']) != (w[2] > contrast['threshold'])
                                                 for v, w in zip(a[60:], b[60:], strict=True)))
        if mismatch:
            contrast['available'] = False
    null = all(v == 0 for v in contrast['source_draw_L'])
    case = traces['case']
    within = (case['peak_stock_difference_m3'] <= 2e-5 and case['peak_delivery_difference_m3_s'] <= 1e-6)
    if null and not within:
        contrast['available'] = False
    return dict(contrast, native_controls=traces, inactive_reserve=null,
                inactive_case_within_tolerance=within if null else None,
                inactive_case_decision_change=bool(case['changed_decisions']) if null else None)


def within_placement(join, rows, declared):
    """Keep contrasts within a placement and distinguish effect from structural exposure."""
    ref = rows[0]
    differences = []
    for row, spec in zip(rows[1:], declared[1:], strict=True):
        factor, = spec['variation']
        check(all(ref_spec == spec['assumptions'][k] for k, ref_spec in declared[0]['assumptions'].items()
                  if k != factor), 'Confounded completion')
        available = ref['comparison_available'] and row['comparison_available']
        item = dict(key=row['key'], factor=factor, value=spec['variation'][factor], available=available)
        if available:
            a, b = ref['service'], row['service']
            item.update(extra_unmet_delta_L=b['signed_excess_L']-a['signed_excess_L'],
                        qualifying_delta_s=b['qualifying_s']-a['qualifying_s'],
                        onset_s=[a['first_incremental_bin_s'], b['first_incremental_bin_s']],
                        silent_delta_s=b['silent_s']-a['silent_s'],
                        recovery=[a['recovery_state'], b['recovery_state']],
                        eligibility=[ref['eligible'], row['eligible']])
        differences.append(item)
    return dict(join=join, baseline=ref['key'], contrasts=differences)


def draw(folder, profile, join, standby):
    reader = base.native if join == 'downstream' else reserve_study.reserve_review
    capacity, _ = reader.parameters(profile)
    rows, _, _ = reader.decode((folder/'hydraulic.bin').read_bytes(), capacity, standby)
    supply = [row[30] for row in rows[:-1]]
    return dict(total_L=math.fsum(supply), after_restart_L=math.fsum(supply[1800:]) if standby else None,
                active_seconds=sum(q > .001 for q in supply))


def upstream_rows(root, record, execution):
    rows = []
    for cell in record['parent']['intake']['candidates']:
        key = cell['key']
        path = root/'upstream'/key
        spec = record['executable']['upstream'][key]
        if (path/'failure.json').exists():
            error = read(path/'failure.json')
            check(error['status'] == 'incomplete', 'Unexpected failure status')
            rows.append(dict(key=key, status='incomplete', eligible=False, comparison_available=False,
                             decisions=0, error=error))
        else:
            rows.append(reserve_study.verify_cell(path, cell, spec['profile'], spec['typed_graph'], execution))
    return rows


def report(root, record, execution):
    check(digest(root/'plan.json') == execution['plan_sha256'] and
          execution['sources'] == sources() and type(execution['normal_control']) is bool and
          execution['timeout_s'] == base.WATCHDOG, 'Source, plan or execution changed')
    parent = record['parent']
    robot = record['domain'] == 'robot'
    archive = execution['recorded_manifest_sha256']
    expected_source = (base.REPLAY if archive else base.LIVE) if robot else base.WATER
    check(execution['source'] == expected_source and (robot or archive is None), 'Wrong evidence source')
    base.pin(execution['detector_sha256'])
    output = []
    sensitivity = None
    factors = []
    for join in record['joins']:
        if join == 'upstream':
            rows = upstream_rows(root, record, execution)
        else:
            sub = root/join
            if (sub/'failure.json').exists():
                err = read(sub/'failure.json')
                check(err['status'] == 'incomplete', 'Invalid preflight failure')
                rows = [dict(key=k, status='incomplete', error=err, eligible=False, comparison_available=False,
                             decisions=0) for k in parent['profiles']]
            else:
                base.same(read(sub/'plan.json'), parent, 'Nested plan')
                stored = read(sub/'execution.json')
                for field in ('detector_sha256', 'detector_name', 'normal_control', 'source', 'timeout_s',
                              'recorded_manifest_sha256', 'node'):
                    base.same(stored[field], execution[field], 'Nested protocol '+field)
                result = base.verify(sub, digest(sub/'receipt.json'))
                sensitivity = completion_report.summarize(parent, result)
                rows = result['cells']
        base.same([row['key'] for row in rows], list(parent['profiles']), 'Lost, extra or reordered candidates')
        if not robot:
            factors.append(within_placement(join, rows, parent['intake']['candidates']))
        for row in rows:
            cell = dict(row, join=join)
            if not robot and row['status'] == 'verified':
                check(row['detector_sha256'] == execution['detector_sha256'], 'Submission mismatch')
                pair = root/join/row['key']/'pair'
                profile = record['executable'][join][row['key']]['profile']
                cell['reserve_draw'] = {arm: draw(pair/arm, profile, join, arm == 'case' and row['standby'])
                                        for arm in base.study.ARMS}
                cell['reserve_L'] = cell['reserve_draw']['case']['total_L']
                if join == 'upstream':
                    check(cell['reserve_L'] == row['numerical']['case']['reserve_L'], 'Reserve meter mismatch')
            if robot and row['status'] == 'verified':
                cell['reasons'] = read(root/join/'robot/study'/row['key']/'pair/evaluation.json')['development']['reasons']
            output.append(cell)
    check(len(output) == record['scheduled'], 'Scheduled denominator changed')
    contrasts = []
    if set(record['joins']) == set(JOINS):
        for key in parent['profiles']:
            left, right = (x for x in output if x['key'] == key)
            item = structural_comparison(left, right)
            if item['available']:
                item['threshold'] = left['threshold']
                item = compare_inputs(root, item)
                if not item['available']:
                    reason = ('inactive reserve control failed' if item['inactive_case_within_tolerance'] is False
                              else 'different scores on identical inputs')
                    item = dict(key=key, available=False, reason=reason,
                                native_controls=item['native_controls'])
            contrasts.append(item)
    complete = all(x['status'] == 'verified' for x in output)
    state = 'incomplete' if any(x['status'] == 'incomplete' for x in output) else (
        'verified' if complete else 'withheld')
    return dict(version=VERSION, status=state, domain=record['domain'], verified=complete,
                source=expected_source, normal_control=execution['normal_control'], plan_id=record['plan_id'],
                scheduled=len(output), completed=sum(r['status'] == 'verified' for r in output),
                detector_sha256=execution['detector_sha256'], joins=record['joins'], cells=output,
                sensitivity=sensitivity, sensitivity_scope='handoff' if robot else (
                    'downstream' if sensitivity is not None else None),
                structural_contrasts=contrasts, parameter_contrasts=factors, comparison_available=complete and
                all(r['comparison_available'] for r in output) and all(v['available'] for v in contrasts),
                all_eligible=complete and all(r['eligible'] for r in output), **LIMITS)


def verify(root, receipt_sha256):
    root = Path(root).resolve(strict=True)
    pin = base.pin(receipt_sha256)
    check(digest(root/'receipt.json') == pin, 'External receipt mismatch')
    files = read(root/'receipt.json')
    base.same(inventory(root, 'receipt.json'), files, 'Study inventory')
    record = read_plan(root/'plan.json', files['plan.json'])
    execution = read(root/'execution.json')
    result = report(root, record, execution)
    base.same(result, read(root/'results.json'), 'Recomputed study')
    check(digest(root/'receipt.json') == pin, 'Receipt changed during verification')
    return dict(result, receipt_sha256=pin)


def evaluate(record, detector, output, *, normal=False, recorded=None, recorded_sha256=None,
             live_robot=False, portable=False):
    record = approve(record)
    robot = record['domain'] == 'robot'
    check(type(normal) is bool and type(live_robot) is bool, 'Invalid study flags')
    detector = Path(detector).resolve(strict=True)
    check(detector.suffix == '.py' and detector.is_file(), 'Select a trusted local Python detector')
    check((recorded is None) == (recorded_sha256 is None), 'A recording requires its external pin')
    check(robot == ((recorded is not None) or live_robot) and not (recorded and live_robot),
          'For robot handoff select one recorded pair or explicitly opt in to a live robot')
    check(not (live_robot and portable), 'Native launch unavailable in the portable source kit')
    root = Path(output).resolve()
    if recorded is not None:
        recorded = Path(recorded).resolve(strict=True)
        recorded_sha256 = base.pin(recorded_sha256)
        check(not root.is_relative_to(recorded), 'Keep results outside the recording directory')
        check(digest(recorded/'manifest.json') == recorded_sha256, 'Recording SHA-256 mismatch')
        for cell in record['parent']['intake']['plan']['candidates']:
            check(base.study.archive_identity(recorded, cell, normal) == recorded_sha256,
                  'Unexpected recording content')
    root.mkdir(parents=True, exist_ok=False)
    put(root/'plan.json', record)
    try:
        node, runtime = base.node_runtime()
        ex = dict(version=VERSION, source=(base.REPLAY if recorded else base.LIVE) if robot else base.WATER,
                  recorded_manifest_sha256=recorded_sha256, normal_control=normal, node=runtime,
                  detector_name=detector.name, detector_sha256=digest(detector), timeout_s=base.WATCHDOG,
                  sources=sources(), plan_sha256=digest(root/'plan.json'))
        put(root/'execution.json', ex)
        for join in record['joins']:
            sub = root/join
            if join == 'upstream':
                sub.mkdir()
                for cell in record['parent']['intake']['candidates']:
                    path = sub/cell['key']
                    path.mkdir()
                    spec = record['executable'][join][cell['key']]
                    try:
                        reserve_study.acquire(path, cell, spec['profile'], spec['typed_graph'], ex, detector, node)
                    except Exception as exc:
                        put(path/'failure.json', base.failure(exc))
            else:
                base.evaluate(record['parent'], detector, sub, normal=normal, recorded=recorded,
                              recorded_sha256=recorded_sha256, live_robot=live_robot, portable=portable)
        check(digest(detector) == ex['detector_sha256'] and digest(Path(node)) == runtime['sha256'],
              'Detector or runtime changed')
        result = report(root, record, ex)
        put(root/'results.json', result)
        put(root/'receipt.json', inventory(root, 'receipt.json'))
        return dict(result, receipt_sha256=digest(root/'receipt.json'))
    except Exception as exc:
        error = base.failure(exc)
        put(root/'failure.json', error)
        return error


def command(argv, portable):
    parser = base.parser(portable)
    parser.description = __doc__
    for name in ('plan', 'evaluate'):
        parser._subparsers._group_actions[0].choices[name].add_argument(
            '--reserve-join', choices=[*JOINS, 'both'], help='Water reserve connection relative to the filter')
    args = parser.parse_args(argv)
    if args.cmd in ('example', 'doctor'):
        result = base.command(args, portable)
        if args.cmd == 'doctor':
            result.update(version=VERSION, source_files=len(sources()), reserve_choices=list(JOINS))
        return result
    if args.cmd == 'verify':
        return verify(args.study, args.receipt_sha256)
    opts = {k: v for k, v in vars(args).items() if k in (*base.intake.FIELDS, 'reserve_join') and v is not None}
    if getattr(args, 'plan', None) is not None:
        check(not opts and args.plan_sha256, 'A reviewed plan requires its pin and forbids overrides')
        record = read_plan(args.plan, args.plan_sha256)
    else:
        check(getattr(args, 'plan_sha256', None) is None, 'Missing --plan')
        if args.brief_file is not None:
            opts['brief'] = args.brief_file.read_text(encoding='utf-8-sig')
        record = plan(opts)
    if args.cmd == 'plan':
        put(args.output, record)
        if record['status'] == 'ready':
            return dict(status='ready', domain=record['domain'], plan_id=record['plan_id'],
                        plan_sha256=digest(args.output), joins=record['joins'], scheduled=record['scheduled'],
                        origin=record['placement_origin'], rewrites=record['conversion']['rewrites'], **LIMITS)
    if record['status'] != 'ready':
        return record
    return evaluate(record, args.detector, args.output, normal=args.normal_control,
                    recorded=args.recorded_pair, recorded_sha256=args.recorded_sha256,
                    live_robot=getattr(args, 'live_robot', False), portable=portable)


def main(argv=None, *, portable=False):
    try:
        result = command(argv, portable)
        code = {'needs_input': 3, 'unsupported': 4, 'incomplete': 5, 'withheld': 5}.get(result.get('status'), 0)
    except Exception as exc:
        result = dict(status='invalid', error=type(exc).__name__, detail=str(exc), **LIMITS)
        code = 2
    print(json.dumps(result, allow_nan=False))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
