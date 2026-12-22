"""Static report for a reviewed guided handoff. No file access or native replay.

Check consistency of the displayed fields. The caller authenticates the plan,
raw custody records, observations, decisions and receipts separately.
"""
from __future__ import annotations

from hashlib import sha256
from html import escape
import json
import math
import re

RECORDED = 'recorded_isaac_ros2'
FRESH = 'new_isaac_ros2'
FIXTURE = 'inspection_fixture_occupancy'
LABELS = {'rolling': 'Rolling', 'inventory': 'Inventory', 'candidate': 'Candidate'}
REASONS = {'FALSE_STARTS': 'False starts', 'OCCUPANCY': 'Clean alarm time',
           'NO_EVENTS': 'No qualifying event'}
HZ = 60


def check(ok, why):
    if not ok:
        raise ValueError(why)


def integer(x, lo, hi):
    check(type(x) is int and lo <= x <= hi, 'Invalid count or clock')
    return x


def label(value, limit=256):
    check(type(value) is str and value.strip() and len(value) <= limit, 'Invalid label')
    return escape(value, quote=True)


def pin(value):
    check(type(value) is str and re.fullmatch('[0-9a-f]{64}', value), 'Invalid SHA-256')
    return value


def same(actual, expected):
    def encode(x):
        return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    check(encode(actual) == encode(expected), 'Inconsistent report fields')


def rule_text(node, depth=1):
    check(depth <= 4 and type(node) is dict, 'Invalid fixture rule')
    op = node['op']
    if op == 'occupied_for':
        n = integer(node['samples'], 1, 120)
        return f'{n} occupied sample' + ('s' if n > 1 else '')
    if op == 'constant':
        return 'Always active' if integer(node['value'], 0, 1) else 'Always quiet'
    check(op in ('any', 'all') and type(node['args']) is list and 2 <= len(node['args']) <= 4,
          'Unknown fixture expression')
    return op.capitalize()+' ('+', '.join(rule_text(v, depth+1) for v in node['args'])+')'


def check_jobs(result, n, target, horizon):
    cal = result['calendar']
    same(cal['end_tick'], HZ*horizon)
    same(cal['delay_generation'], target)
    jobs, late = [], []
    for name in ('reference', 'case'):
        rows = cal[name]['jobs']
        check(type(rows) is list and len(rows) == n, 'Incomplete handoff')
        items, ids, missed = set(), set(), set()
        previous = area = 0
        for i, j in enumerate(rows, 1):
            same(j['generation'], i)
            born = integer(j['birth_tick'], previous, horizon*HZ-1)
            previous = integer(j['export_tick'], born+1, horizon*HZ-1)
            fixed = 4500*i
            due, observed = (born+4500+59)//60, (previous+59)//60
            check(max(due, observed) < horizon, 'Censored job')
            same([j['observed_due_s'], j['observed_export_s'], j['fixed_due_tick'], j['lateness_ticks']],
                 [due, observed, fixed, previous-fixed])
            if observed > due:
                missed.add(i)
            area += max(0, previous-fixed)
            label(j['body'])
            check(type(j['items']) is list and len(j['items']) == 2, 'Expected two material items')
            for item in j['items']:
                label(item)
                check(item not in items, 'Repeated material item')
                items.add(item)
            check(j['body'] not in ids, 'Repeated job')
            ids.add(j['body'])
        same(cal[name]['deficit']['area_package_ticks'], area)
        jobs.append(rows)
        late.append(missed)
    pairs = list(zip(*jobs, strict=True))
    same([(j['body'], j['items']) for j in jobs[0]], [(j['body'], j['items']) for j in jobs[1]])
    new = sorted(late[1]-late[0])
    same(result['primary'], dict(status='COMPLETE', reference=len(late[0]), candidate=len(late[1]),
         excess=len(late[1])-len(late[0]),
         first_incremental=min((jobs[1][i-1]['observed_due_s'] for i in new), default=None)))
    same(cal['new_misses'], [b['generation'] for a, b in pairs if a['lateness_ticks'] <= 0 < b['lateness_ticks']])
    return pairs, new


def check_alarm(monitor, horizon, prefix, window, effect):
    same(monitor['decisions'], 2*(horizon-1))
    same(monitor['identical_prefix_s'], prefix)
    same(monitor['prefix_score_mismatch_s'], [])
    same([monitor['admitted'], monitor['formal_rank']], [False, None])
    check(len(monitor['arms']) == 2, 'Expected both alarm arms')
    reasons = []
    occupied = false = clean = 0
    for k, role in enumerate(('reference', 'case')):
        arm = monitor['arms'][k]
        first, stop = window if k and window else (0, 0)
        total = horizon-1-(stop-first)
        same([arm['arm'], arm['status'], arm['required'], arm['valid'], arm['clean']],
             [role, 'COMPLETE', horizon-1, horizon-1, total])
        starts = arm['starts']
        check(type(starts) is list and len(starts) < horizon, 'Invalid alarm starts')
        last = -2
        for t in starts:
            last = integer(t, last+3, horizon-1)
        count = sum(t < first or t >= stop for t in starts)
        same(arm['false_starts'], count)
        clean += total
        occupied += integer(arm['occupied'], count, total)
        false += count
        covered = [t for t in starts if first <= t < min(stop, max(first+60, (effect or 0)+1))]
        leads = [effect-covered[0] if effect is not None and covered else None] if first else []
        same([arm['hits'], arm['leads'], arm['timely'], arm['consequential']],
             [int(bool(covered)), leads, int(bool(leads and leads[0] is not None and leads[0] > 0)),
              int(bool(first and effect is not None))])
    if false*3600 > clean:
        reasons.append('FALSE_STARTS')
    if occupied*50 > clean:
        reasons.append('OCCUPANCY')
    if not window or effect is None:
        reasons.append('NO_EVENTS')
    same([monitor['eligible'], monitor['reasons']], [not reasons, reasons])
    return clean, occupied, false


def validate(plan, result):
    p, opt = plan['plan'], plan['assumptions']['values']
    check(plan['version'] in ('plantarena.guided.v1', 'plantarena.guided.v1.1') and plan['domain'] == 'robot'
          and p['version'] == 'plantarena.handoff.guided.v1', 'Wrong handoff plan')
    check(plan['source'] == p['source'] == result['source'] == plan['assumptions']['evidence']
          and result['source'] in (RECORDED, FRESH), 'Wrong physical source')
    for value in (plan, p, result):
        check(value['admitted'] is False and value['formal_rank'] is None, 'Unexpected admission')
    check(result['causal_effect_established'] is False and result['physical_feedback'] is False
          and result['interactive'] is False, 'Wrong study scope')
    pin(p['profile_sha256'])
    pin(result['public_group'])
    if result['source'] == RECORDED:
        pin(p['record_sha256'])
    else:
        check(p['record_sha256'] is None, 'Fresh run with a replay pin')
    same(p['arms'], ['reference', 'case'])
    same(p['calendar'], dict(first_due_tick=4500, cadence_ticks=4500, tolerance_ticks=0))
    same(p['header'], dict(abi='plantarena.passive.v1', port='instrument.reported',
                           sample_period_s=1, semantic=FIXTURE, unit='item', scale=1))
    n = integer(opt['jobs_per_arm'], 1, 16)
    target = integer(opt['delayed_generation'], 1, n)
    integer(opt['plant_seed'], 0, 2**53-1)
    horizon = integer(opt['end_tick'], 1, 86400)
    hold = opt['hold_s']
    check(type(hold) in (int, float) and 0 <= hold <= horizon and math.isfinite(hold), 'Invalid hold')
    same([opt['service_budget_s_from_birth'], horizon], [75, 75*n+math.ceil(hold)+70])
    same(p['allowance'], dict(episodes=2, sim_ticks=2*horizon, scored=2*(horizon-1),
                              wall_s=300, feedback='none', model_calls=0))
    pairs, new = check_jobs(result, n, target, horizon)
    hold_bin = result['hold_start_bin_s']
    window = None
    if hold:
        case = pairs[target-1][1]
        integer(hold_bin, max(1, case['birth_tick']//60), case['observed_export_s'])
        window = hold_bin, case['observed_export_s']+1
    else:
        check(hold_bin is None, 'Unexpected hold')
    diff = result['first_different_sample_s']
    prefix = horizon if diff is None else integer(diff, 0, horizon-1)
    if 'prehold_clock' in p:
        check(p['prehold_clock'] == 'native_60_Hz' and 'hold_start_tick' in result, 'Missing native clock')
    if 'hold_start_tick' in result:
        check(plan['version'] == 'plantarena.guided.v1.1', 'Unexpected native hold tick')
        tick = result['hold_start_tick']
        if hold:
            integer(tick, case['birth_tick'], case['export_tick']-1)
            same(tick//HZ, hold_bin)
        else:
            check(tick is None, 'Unexpected physical hold onset')
        same(result['prehold_identical'], prefix*HZ >= tick if hold else prefix == horizon)
    else:
        same(result['prehold_identical'], prefix >= (hold_bin if hold else horizon))
    names = list(p['rules'])
    check(names in (list(LABELS), list(LABELS)[:2]) and set(names) == set(result['monitors'])
          == set(plan['detector_ids']), 'Unknown monitor roster')
    metrics = {}
    for name in names:
        rule, monitor = p['rules'][name], result['monitors'][name]
        raw = json.dumps(rule, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
        check(len(raw) <= 8192 and rule['version'] == 'plantarena.passive_rules.v1'
              and sha256(raw).hexdigest() == plan['detector_ids'][name] == monitor['detector_sha256'],
              'Changed monitor')
        metrics[name] = check_alarm(monitor, horizon, prefix, window, result['primary']['first_incremental'])
    return pairs, new, metrics


CSS = """
*{box-sizing:border-box}body{margin:0;background:#f2f5f6;color:#152e40;font:16px/1.5 "Segoe UI",Arial,sans-serif;
font-variant-numeric:tabular-nums}main,header>div,footer{max-width:1190px;margin:auto;padding:20px 30px}
header{background:#102f46;color:white;border-top:5px solid #6de1c9}header>div{padding-block:30px}
h1,h2,h3,p,figure{margin:0 0 10px}h1{font-size:clamp(2.15rem,4.6vw,3.6rem);line-height:1.12;letter-spacing:-.04em}
h2{font-size:1.5rem;letter-spacing:-.025em}h3{font-size:1.1rem}p{max-width:100ch}
.kicker{font-size:.78rem;letter-spacing:.16em;text-transform:uppercase;font-weight:700;color:#7ee3cc}
header p{color:#dce9ef}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:1em;margin-top:24px}
.stats div{border-left:2px solid #75d8c6;padding-left:14px;color:#e6f3f6}.stats b{display:block;color:white;
line-height:1.2;font-size:1.95rem}.brief{white-space:pre-wrap;overflow-wrap:anywhere;font-size:1.08rem;
border-left:3px solid #007769;padding:9px 16px;margin:10px 0 18px;background:#edf8f6}
nav{display:flex;flex-wrap:wrap;gap:8px 20px;margin:0 0 18px}a{color:#005e64;font-weight:650;text-underline-offset:3px}
section{margin:0 0 18px;border:1px solid #d6e2e7;border-radius:12px;background:white;padding:22px;scroll-margin-top:15px}
section:target{border-color:#007769}small,.note,figcaption,footer{color:#496172;font-size:.91rem}
small{display:block;font-size:.84rem}.warning{color:#8b3b0f;font-weight:650}.pass{color:#006958;font-weight:650}
.caution{border-left:3px solid #b04a16;background:#fff5ec;padding:10px 15px;color:#73330c;margin-top:15px}
.scroll{overflow:auto;margin:12px 0 14px}table{border-collapse:collapse;text-align:left;width:100%;min-width:730px}
caption{text-align:left;font-weight:600;margin-bottom:8px;font-size:.94rem;color:#435e72}
th,td{padding:12px 10px;border-bottom:1px solid #dbe5e8;vertical-align:top}
thead th{background:#edf2f6;font-size:.86rem}tbody tr:hover{background:#f7fafc}th[scope=row]{max-width:205px}
td small{margin-top:2px}code{overflow-wrap:anywhere;font: .91em Consolas,monospace}
summary{padding:9px 0;cursor:pointer;font-weight:650}details{border-top:1px solid #dae5e9;margin-top:14px}
:focus-visible{outline:3px solid #b24c1e;outline-offset:1px}svg{display:block;min-width:760px;width:100%;height:auto}
svg text{font:14px "Segoe UI",Arial,sans-serif;fill:#193849}.grid{stroke:#c8d7df}
svg .bold{font-weight:650}svg .late{fill:#9a3c0e;font-weight:650}
footer{padding-bottom:30px}footer p{overflow-wrap:anywhere}p:last-child{margin-bottom:0}
@media(max-width:710px){main,header>div,footer{padding:16px 12px}header>div{padding-block:24px}
section{padding:14px}.stats{grid-template-columns:1fr 1fr}.stats b{font-size:1.65rem}
th,td{padding:9px 7px}table{font-size:.93rem}h2{font-size:1.32rem}}
@media print{body,header,header p,.kicker,.stats b,.stats div{background:white;color:black}nav{display:none}
main,header>div,footer,section{padding:8px}svg,table{min-width:0}.scroll{overflow:visible}tr,figure{break-inside:avoid}
th,td{font-size:9pt;padding:5px}header>div{padding-block:12px}h1{font-size:24pt}}
"""


def seconds(ticks):
    return f'{ticks/HZ:,.2f}'.rstrip('0').rstrip('.')


def delivery_plot(pairs):
    """Shared time scale across jobs and both runs. The label column never overlaps a bar."""
    bottom = 66*len(pairs)+46
    due = pairs[-1][1]['fixed_due_tick']
    horizon = max(due, *(j['export_tick'] for pair in pairs for j in pair))
    def x(t):
        return round(180+650*t/horizon, 2)
    parts = [f'<figure><div class="scroll" tabindex="0" role="region" aria-label="Package timing chart">'
             f'<svg viewBox="0 0 1000 {bottom+10}" role="img" aria-labelledby="plot-title plot-desc">'
             '<title id="plot-title">Package time from birth to stable delivery</title>'
             '<desc id="plot-desc">Two lines per job show the reference and case on the same timeline. '
             'A vertical mark gives the fixed deadline. Exact ticks follow in the custody table.</desc>'
             '<text x="10" y="21" class="bold">Simulation time</text>'
             '<text x="993" y="21" text-anchor="end" class="bold">Against schedule</text>']
    for i in range(0, len(pairs)+1, math.ceil(len(pairs)/8)):
        pos = x(i*4500)
        parts.append(f'<path class="grid" d="M{pos} 30V{bottom}"/>'
                     f'<text x="{pos}" y="21" text-anchor="middle">{75*i} s</text>')
    for i, pair in enumerate(pairs):
        y = 55+66*i
        marker = x(pair[1]['fixed_due_tick'])
        parts.append(f'<text x="10" y="{y+15}" class="bold">Job {i+1}</text>'
                     f'<path d="M{marker} {y-13}v48" stroke="#a84412" stroke-width="2" stroke-dasharray="4 3"/>')
        for j, name, color in zip(pair, ('Reference', 'Case'), ('#355d79', '#007769')):
            left, right = x(j['birth_tick']), x(j['export_tick'])
            late = j['lateness_ticks']
            state = 'late' if late > 0 else 'early'
            note = f'{seconds(abs(late))} s {state}' if late else 'On time'
            style = 'late' if late > 0 else 'normal'
            parts.append(f'<text x="82" y="{y+5}">{name}</text>'
                         f'<path d="M{left} {y}H{right}" stroke="{color}" stroke-width="7"/>'
                         f'<circle cx="{left}" cy="{y}" r="4" fill="white" stroke="{color}" stroke-width="2"/>'
                         f'<circle cx="{right}" cy="{y}" r="5" fill="{color}"/>'
                         f'<text class="{style}" x="993" y="{y+5}" text-anchor="end">{note}</text>')
            y += 22
    parts.append('</svg></div><figcaption>Each line runs from package birth (open circle) to stable delivery '
                 '(solid circle). The dashed mark is the fixed deadline. Labels show the time early or late '
                 'on the 60 Hz clock, rounded to hundredths of a second.</figcaption></figure>')
    return ''.join(parts)


def table(title, columns, rows):
    heads = ''.join(f'<th scope="col">{c}</th>' for c in columns)
    return (f'<div class="scroll" tabindex="0" role="region" aria-label="{title}"><table>'
            f'<caption>{title}</caption><thead><tr>{heads}</tr></thead><tbody>'
            + ''.join(rows) + '</tbody></table></div>')


def custody(pairs, target):
    rows = []
    for i, (ref, case) in enumerate(pairs, 1):
        items = ''.join(f'<small><code>{label(k)}</code></small>' for k in ref['items'])
        for j, role in ((ref, 'Reference'), (case, 'Case')):
            birth, export = j['birth_tick'], j['export_tick']
            observed, due = j['observed_export_s'], j['observed_due_s']
            status = '<span class="warning">Late</span>' if observed > due else 'On time'
            scheduled = '<span class="warning">Late</span>' if j['lateness_ticks'] > 0 else 'On time'
            boundary = '</tbody><tbody>' if i > 1 and j is ref else ''
            identifier = (f'<th scope="rowgroup" rowspan="2">Job {i}<small><code>{label(j["body"])}</code>'
                          f'</small>{items}</th>') if j is ref else ''
            tag = '<small>Pickup hold</small>' if j is case and target == i else ''
            rows.append(f'{boundary}<tr>{identifier}<th scope="row">{role}{tag}</th>'
                        f'<td>{seconds(birth)} s<small>{birth:,} ticks</small></td>'
                        f'<td>{seconds(export)} s<small>{export:,} ticks</small></td>'
                        f'<td>{observed} / {due} s<small>{status}</small></td>'
                        f'<td>{seconds(j["fixed_due_tick"])} s<small>{scheduled}</small></td></tr>')
    return table('Matched package and input item IDs',
                 ('Job and items', 'Run', 'Birth', 'Stable delivery', 'Observed / due', 'Fixed due'), rows)


def alarm_table(p, result, metrics):
    rows, starts = [], []
    for key, (clean, occupied, false) in metrics.items():
        subject = result['monitors'][key]
        name = LABELS[key]
        fixture = rule_text(p['rules'][key]['rules'][FIXTURE])
        ref, case = subject['arms']
        lead = next(iter(case['leads']), None)
        if lead is None:
            timing = 'No new miss' if result['primary']['first_incremental'] is None else 'No matched start'
        elif lead > 0:
            timing = f'{lead} s early'
        elif lead < 0:
            timing = f'{-lead} s late'
        else:
            timing = 'At deadline'
        onset = result['primary']['first_incremental']
        match = f'<small>Start at {onset-lead} s</small>' if lead is not None else ''
        if subject['eligible']:
            verdict = '<span class="pass">Eligible</span>'
        else:
            reasons = ' · '.join(REASONS[r] for r in subject['reasons'])
            verdict = f'<span class="warning">Excluded</span><small>{reasons}</small>'
        rows.append(f'<tr><th scope="row">{name}<small>{fixture}</small></th>'
                    f'<td>{timing}{match}</td><td>{false}<small>{ref["false_starts"]} reference · '
                    f'{case["false_starts"]} case</small></td><td>{occupied} / {clean} s'
                    f'<small>{100*occupied/clean:.2f}% of clean time</small></td><td>{verdict}</td></tr>')
        alarms = [' · '.join(map(str, arm['starts'])) or 'None' for arm in (ref, case)]
        starts.append(f'<tr><th scope="row">{name}</th><td>{alarms[0]}</td><td>{alarms[1]}</td></tr>')
    return (table('One-second alarms across both runs',
                  ('Monitor and rule', 'Primary warning', 'False starts', 'Clean alarm time', 'Eligibility'), rows)
            + '<p class="note">Warning time runs from the first matched alarm start to the first newly missed '
              'primary deadline. Only a positive lead is timely. The pair allows one false start per clean '
              'hour and at most 2% clean alarm time. A qualifying event is also required. An eligible monitor '
              'may still miss the event.</p>'
            + '<details><summary>Alarm start times in simulation seconds</summary>'
            + table('All alarm starts after warmup', ('Monitor', 'Reference', 'Case'), starts)
            + '<p class="note">A single quiet second between active readings does not start a new alarm. '
              'Only active seconds count toward clean alarm time.</p></details>')


def render(plan: dict, result: dict) -> str:
    """Render only the supplied outer guided plan and its inner robot summary."""
    try:
        pairs, new, metrics = validate(plan, result)
        return document(plan, result, pairs, new, metrics)
    except (TypeError, KeyError, IndexError, ArithmeticError, RecursionError) as exc:
        raise ValueError('Invalid handoff report data') from exc


def document(plan, result, pairs, new, metrics):
    p, opt = plan['plan'], plan['assumptions']['values']
    cal, primary = result['calendar'], result['primary']
    n = len(pairs)
    target = opt['delayed_generation']
    start = result['hold_start_bin_s']
    tick = result.get('hold_start_tick')
    diff = result['first_different_sample_s']
    if result['source'] == RECORDED:
        source = 'Recorded pair'
        evidence = ('This replay uses two existing Isaac Sim and ROS2 recordings. It acquired no new '
                    'simulation runs. Each monitor was evaluated offline.')
        record = f'<p>Recording SHA-256<br><code>{p["record_sha256"]}</code></p>'
    else:
        source = 'New simulation pair'
        evidence = ('This study acquired a new reference and case in Isaac Sim with ROS2. '
                    'Each monitor was evaluated offline after acquisition.')
        record = ''
    if start is None:
        scenario = 'Both runs used ordinary startup with no scheduled pickup hold.'
        interval = 'All post-warmup seconds count as clean time.'
    else:
        scenario = (f'The reference had no pickup hold. The case requested a {opt["hold_s"]:g} s hold '
                    f'after inspection of job {target}. Both runs used ordinary startup.')
        stop = pairs[target-1][1]['observed_export_s']
        interval = (f'Clean time includes the full scored reference and the case outside seconds {start} '
                    f'through {stop}, inclusive. The first second contains the hold onset. '
                    'An alarm in that second may precede the physical hold.')
        if tick is not None:
            scenario += f' Pickup was held from tick {tick:,} ({seconds(tick)} s).'
    if diff is None:
        caveat = 'Every public sample matched. One-second readings can hide smaller physical timing differences.'
    elif not result['prehold_identical'] and start is not None:
        onset = f'at tick {tick:,}' if tick is not None else f'in the {start} s bin'
        caveat = (f'Fixture occupancy first differed at {diff} s, before the hold began {onset}. '
                  'The hold alone cannot explain differences that were already present.')
    else:
        caveat = (f'Fixture occupancy first differed at {diff} s. Matching earlier one-second readings '
                  'cannot establish identical robot motion.')
    case_late = sum(b['lateness_ticks'] > 0 for _, b in pairs)
    ref_late = sum(a['lateness_ticks'] > 0 for a, _ in pairs)
    def ids(values):
        return ', '.join(str(v) for v in values) or 'none'
    cards = [(f'{n} / {n}', 'Matched jobs'), (len(new), 'New primary misses'),
             (len(cal['new_misses']), 'New schedule misses'),
             (f'{sum(m["eligible"] for m in result["monitors"].values())} / {len(metrics)}', 'Eligible monitors')]
    stats = ''.join(f'<div><b>{value}</b>{name}</div>' for value, name in cards)
    fixed_only = [i for i, (_, b) in enumerate(pairs, 1) if b['lateness_ticks'] > 0
                  and b['observed_export_s'] <= b['observed_due_s']]
    example = ''
    if fixed_only:
        i = fixed_only[0]
        job = pairs[i-1][1]
        example = (f'<p class="brief"><strong>Why job {i} differs.</strong> Its case delivery counted at '
                   f'{job["observed_export_s"]} s against its own deadline of {job["observed_due_s"]} s. '
                   f'The fixed schedule required delivery at {75*i} s. The package arrived '
                   f'{seconds(job["lateness_ticks"])} s after that deadline.</p>')
    gaps = [seconds(cal[role]['deficit']['area_package_ticks']) for role in ('reference', 'case')]
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>PlantArena · Robot handoff</title><style>{CSS}</style></head>
<body><header><div><p class="kicker">PlantArena &nbsp; / &nbsp; Local robot study &nbsp; / &nbsp; {source}</p>
<h1>Robot handoff at the inspection station</h1>
<p>{scenario}</p><div class="stats">{stats}</div></div></header>
<main><nav aria-label="Sections"><a href="#design">Study design</a><a href="#delivery">Delivery clocks</a>
<a href="#alarms">Alarms</a><a href="#custody">Package custody</a><a href="#scope">Evidence</a></nav>
<section id="design"><h2>Study design</h2><p class="brief" dir="auto">{label(plan['request']['brief'], 4096)}</p>
<p>{evidence}</p><p>{n} packages per run · Seed {opt['plant_seed']} · {opt['end_tick']:,} seconds per run</p>
<p class="caution"><strong>Timing caveat.</strong> {caveat} This comparison does not isolate a causal effect.</p></section>
<section id="delivery"><h2>Two ways to measure delivery</h2>
<p><strong>Primary service.</strong> Each package has 75 seconds from birth. Late job counts were
{primary['reference']} in the reference and {primary['candidate']} in the case.</p>
<p><strong>Fixed schedule.</strong> A package is due every 75 seconds from simulation start.
Late job counts were {ref_late} in the reference and {case_late} in the case.
This separate calendar does not change alarm scoring.</p>
<p>Newly late jobs under primary service — <b>{ids(new)}</b>. Under the schedule — <b>{ids(cal['new_misses'])}</b>.
A new miss means the same job met that deadline in the reference.</p>
{example}{delivery_plot(pairs)}
<p class="note">Scheduled backlog totalled {gaps[0]} package-seconds in the reference and {gaps[1]} package-seconds in the case.
One package waiting one second past its scheduled deadline adds one package-second.</p></section>
<section id="alarms"><h2>Warning and clean alarm burden</h2>
<p>Each monitor received only fixture occupancy at 1 Hz. The first reading in each run initialized history.
Each monitor made {p['allowance']['scored']:,} scored decisions across both runs. {interval}</p>
{alarm_table(p, result, metrics)}</section>
<section id="custody"><h2>Package custody and deadlines</h2>
<p>Each row pair follows the same package and its two input items across both runs. Birth marks the appearance
of the package in the simulation. Delivery requires a stable, supported package at the output after inspection.</p>
{custody(pairs, target if start is not None else None)}
<p class="note">Primary scoring rounds the observed delivery and the birth-based deadline up to whole seconds.
The fixed schedule uses exact ticks, 60 per second. Matching a deadline counts as on time. A late package
can still reach the output.</p></section></main>
<footer id="scope"><h2>Evidence and scope</h2>
<p>These results cover one paired simulation. The monitors had no control over the robot.
No hardware qualification, production credit or ranking follows. The report displays supplied records.
Verify the original receipts and physical evidence separately.</p>
{record}<p>Public input group SHA-256<br><code>{result['public_group']}</code></p></footer></body></html>
"""
