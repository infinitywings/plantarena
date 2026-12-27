"""Static, offline presentation of reviewed water-family diagnostics.

This module accepts summary data, never executes a monitor or solver, and
does not validate native evidence. Review the original receipt separately.
"""
from collections import Counter
from html import escape
import json
import math
import re


VERSION = 'plantarena.water_family.report.v1'
STATUSES = ('verified', 'withheld', 'failed')


def text(value):
    return escape(str(value), quote=True)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def integer(x, limit=10**9):
    return type(x) is int and 0 <= x <= limit


def validate(summary):
    require(summary['version'] == VERSION and summary['admitted'] is False and
            summary['formal_rank'] is None, 'Expected a local water comparison without ranking')
    require(re.fullmatch(r'[a-fA-F0-9]{64}', summary['plan_sha256']) and
            isinstance(summary['brief'], str) and isinstance(summary['assumptions'], list) and
            isinstance(summary['coverage'], dict), 'Missing experiment context')
    roster = summary['roster']
    require(isinstance(roster, list) and all(isinstance(k, str) and k.strip() for k in roster)
            and len(set(roster)) == len(roster), 'Ambiguous monitor roster')
    ids = set()
    for r in summary['rows']:
        key = r['id']
        require(type(key) is str and key and key not in ids and r['status'] in STATUSES,
                'Missing or repeated pair')
        ids.add(key)
        s = r['spec']
        require(all(type(s[k]) is int and s[k] in (1, 2) for k in ('filters', 'outlets')) and
                s['join'] in ('upstream', 'downstream') and s['split'] == 'equal'
                and number(s['capacity_m3']) and s['capacity_m3'] > 0 and
                number(float(s['demand_lps'])) and float(s['demand_lps']) > 0, 'Unknown layout')
        if r['status'] != 'verified':
            require(not r.get('monitors') and not r.get('series'), 'Unverified pair has scored evidence')
            continue
        require(all(number(r[k]) for k in ('reference_l', 'case_l', 'excess_l'))
                and integer(r['qualifying_s'],3600), 'Missing service quantity')
        for k in ('onset_s','recovery_s'):
            require(r[k] is None or integer(r[k],3600), 'Invalid event timing')
        require((r['onset_s'] is not None) == bool(r['qualifying_s']) and
                (r['recovery_s'] is None or (r['onset_s'] is not None and
                 r['onset_s'] <= r['recovery_s'] <= 3580)), 'Inconsistent recovery')
        require(set(r['monitors']) == set(roster), 'Monitor roster changed')
        for m in r['monitors'].values():
            require(type(m['eligible']) is bool and (m['timely'] is None or type(m['timely']) is bool)
                    and (m['lead_s'] is None or number(m['lead_s']))
                    and integer(m['clean_s'],7200) and integer(m['occupied_clean_s'],m['clean_s'])
                    and integer(m['false_starts']) and integer(m['silent_s'],r['qualifying_s']),
                    'Invalid monitor exposure')
        require(len(r['series']) == 120 and all(len(v) == 4 and v[0] == 30*i and all(map(number,v))
                for i,v in enumerate(r['series'])), 'Expected 120 consecutive 30-second bins')


def amount(value):
    if value == 0:
        return '0'
    if abs(value) < .01:
        return f'{value:.3g}'
    return f'{value:,.2f}'.rstrip('0').rstrip('.')


def proportion(n, d):
    return f'{n:,} / {d:,}' if d else '—'


def named(r):
    label = r.get('label') or r.get('short_label')
    return text(r['id']) + (' · '+text(label) if label and label != r['id'] else '')


def layout(spec):
    filters = '1 filter' if spec['filters'] == 1 else '2 parallel filters'
    outlets = '1 outlet' if spec['outlets'] == 1 else '2 equal outlets'
    return (f'{filters} · {outlets} · {spec["join"].title()} reserve'
            f'<small>{spec["capacity_m3"]:g} m³ storage · {text(spec["demand_lps"])} L/s total</small>')


def recovery(row):
    if row['onset_s'] is None:
        return 'No qualifying shortage'
    if row['recovery_s'] is None:
        return 'Unconfirmed by horizon'
    return f'{row["recovery_s"]:,} s'


def table(title, columns, body):
    header = ''.join(f'<th scope="col">{text(label)}</th>' for label in columns)
    lines = ''.join(f'<tr><th scope="row">{row[0]}</th>'+''.join(f'<td>{q}</td>' for q in row[1:])+'</tr>'
                    for row in body)
    return (f'<div class="scroll" tabindex="0" role="region" aria-label="{text(title)}"><table>'
            f'<caption>{text(title)}</caption><thead><tr>{header}</tr></thead><tbody>{lines}</tbody></table></div>')


def chart(row,index):
    """Use independent vertical axes, identical physical time. Bins are never upsampled."""
    series = row['series']
    spec = row['spec']
    cap = max(spec['capacity_m3'],max(max(v[1:3]) for v in series))
    low = min(0.,min(min(v[1:3]) for v in series))
    neg = min(0.,min(v[3] for v in series))
    high = max(0.,max(v[3] for v in series))
    height = high-neg or 1.
    vol = lambda x: 168 - (x-low)*130/(cap-low)
    loss = lambda x: 297 - (x-neg)*79/height
    top = 37
    uid = f'plot{index}'
    desc = (f'{row["id"]}. Storage axis in cubic metres. Time from 0 to 60 minutes. '
            'Standby runs from minute 6 to minute 30. '
            f'Reference mean storage ranges from {amount(min(v[1] for v in series))} to '
            f'{amount(max(v[1] for v in series))} cubic metres. '
            f'Case mean storage ranges from {amount(min(v[2] for v in series))} to '
            f'{amount(max(v[2] for v in series))} cubic metres. '
            f'Signed extra shortage ranges from {amount(min(v[3] for v in series))} to '
            f'{amount(max(v[3] for v in series))} litres per 30 seconds.')
    parts = [f'<figure><div class="plot" tabindex="0" role="region" aria-label="Time series for {text(row["id"])}">'
             f'<svg viewBox="0 0 966 350" role="img" aria-labelledby="{uid}t {uid}d">'
             f'<title id="{uid}t">Storage and incremental shortage · {text(row["id"])}</title>'
             f'<desc id="{uid}d">{text(desc)}</desc>'
             '<rect x="84" y="37" width="840" height="260" fill="#f6f9fa"/>'
             '<rect x="168" y="37" width="336" height="260" fill="#fdf0d9"/>'
             '<text x="336" y="25" text-anchor="middle">Standby · 6–30 min</text>'
             '<text x="84" y="25">Storage (m³)</text>'
             '<text x="84" y="204">Extra shortage (L per 30 s)</text>']
    for minute in (0,6,15,30,45,60):
        x = 84+14*minute
        parts.append(f'<path d="M{x} {top}V168 M{x} 218V297" class="grid"/>'
                     f'<text x="{x}" y="316" text-anchor="middle">{minute}</text>')
    for val in (low,(cap+low)/2,cap):
        y = vol(val)
        parts.append(f'<path d="M84 {y:g}H924" class="grid"/>'
                     f'<text x="75" y="{y+5:g}" text-anchor="end">{amount(val)}</text>')
    # Each polyline joins bin means at their midpoints, never native samples.
    for channel, color, dash in ((1,'#244762','7 4'),(2,'#007769','none')):
        points = ' '.join(f'{87.5+7*i:g},{vol(v[channel]):.3f}' for i,v in enumerate(series))
        parts.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2.8" '
                     f'stroke-dasharray="{dash}"/>')
    for i,(_,_,_,val) in enumerate(series):
        if val:
            parts.append(f'<rect x="{84+i*7}" y="{min(loss(val),loss(0)):.4f}" '
                         f'width="6.7" height="{abs(val)*79/height:.4f}" fill="#ad4a19"/>')
    for level in sorted({neg,high}):
        y = loss(level)
        parts.append(f'<path d="M84 {y:.4f}H924" class="grid"/>'
                     f'<text x="75" y="{y+5:g}" text-anchor="end">{amount(level)}</text>')
    if neg < 0 < high:
        parts.append(f'<path d="M84 {loss(0):.4f}H924" stroke="#49687b"/>')
    if not high and not neg:
        parts.append('<text x="510" y="260" text-anchor="middle">Zero incremental shortage in every bin</text>')
    for i,(start,ref,case,extra) in enumerate(series):
        parts.append(f'<rect x="{84+7*i}" y="37" width="7" height="260" class="bin">'
                     f'<title>{int(start)}–{int(start)+30} s · Reference {amount(ref)} m³ · '
                     f'Standby {amount(case)} m³ · Extra {amount(extra)} L</title></rect>')
    parts.append('<text x="504" y="342" text-anchor="middle">Elapsed simulation time (minutes)</text>'
                 '</svg></div><figcaption>Dashed navy shows reference storage. Solid teal shows standby storage. '
                 'Rust bars show signed extra shortage. Curves join 30-second means. '
                 'The shaded interval marks standby. Hover over a bin for its values.</figcaption></figure>')
    return ''.join(parts)


def reasons(item):
    return ', '.join(text(s) for s in item.get('reasons') or []) or '—'


def pairs_table(rows):
    data = []
    maximum = max((abs(r['excess_l']) for r in rows if r['status']=='verified'), default=0)
    for i,r in enumerate(rows):
        label = f'<a href="#pair{i}">{named(r)}</a>' if r['status']=='verified' else named(r)
        first = [label,layout(r['spec'])]
        if r['status']!='verified':
            data.append(first+[f'<span class="warning">{r["status"].title()}</span><small>{reasons(r)}</small>',
                               '—','—','—','—'])
            continue
        d = r['excess_l']
        width = (abs(d)/maximum*100) if maximum else 0
        bar = f'<span class="scale" aria-hidden="true"><i style="width:{width:.3f}%"></i></span>'
        group = r.get('public_group')
        exposed = f'<small>Input group {text(group)}</small>' if group else ''
        onset = f'{r["onset_s"]:,} s' if r['onset_s'] is not None else '—'
        data.append(first+['Verified'+exposed,amount(r['reference_l']),amount(r['case_l']),
                           f'<b>{amount(d)}</b>{bar}',f'{onset}<small>{recovery(r)}</small>'])
    return table('Water shortfall by layout · litres',
                 ('Pair','Hydraulic layout','Record','Reference (L)','Standby (L)','Extra (L)','Onset / recovery'),data)


def monitor_table(rows,roster,detail=False):
    body = []
    for name in roster:
        pairs = [r['monitors'][name] for r in rows]
        affected = [r['monitors'][name] for r in rows if r['qualifying_s']]
        timely = sum(m['timely'] is True for m in affected)
        eligible = sum(m['eligible'] for m in pairs)
        both = sum(m['eligible'] and m['timely'] is True for m in affected)
        clean = sum(m['clean_s'] for m in pairs)
        occupied = sum(m['occupied_clean_s'] for m in pairs)
        false = sum(m['false_starts'] for m in pairs)
        silence = sum(m['silent_s'] for m in pairs)
        exposure = sum(r['qualifying_s'] for r in rows)
        if detail:
            m = pairs[0]
            when = '—' if not affected or m['timely'] is None else ('Yes' if m['timely'] else 'No')
            lead = '—' if m['lead_s'] is None else amount(m['lead_s'])+' s'
            status = 'Yes' if m['eligible'] else 'No'
            body.append([text(name),when,lead,status,f'{false:,}',proportion(occupied,clean),
                         proportion(silence,exposure),reasons(m)])
        else:
            body.append([text(name),proportion(timely,len(affected)),proportion(eligible,len(pairs)),
                         proportion(both,len(affected)),f'{false:,}',proportion(occupied,clean),
                         proportion(silence,exposure)])
    if detail:
        return table('Alarm evidence for this pair',
                     ('Monitor','Timely','Lead','Eligible','False starts','Clean alarm (s)','Silent (s)','Reasons'),body)
    return table('Recorded alarm outcomes · original submission order',
                 ('Monitor','Timely','Eligible','Both','False starts','Clean alarm (s)','Silent (s)'),body)


def materials(row):
    parts = []
    power = row.get('electric_kwh')
    if isinstance(power,dict):
        values = [f'{amount(power[k])} kWh' if number(power.get(k)) else 'Unavailable'
                  for k in ('reference','case')]
        parts.append(f'<p>Electricity use · Reference {values[0]} · Standby {values[1]}</p>')
    customers = row.get('by_customer')
    if customers:
        cells = []
        for outlet,entry in customers.items():
            cells.append([text(outlet)]+[amount(entry[k]) if number(entry.get(k)) else '—'
                                      for k in ('reference_l','case_l','excess_l')])
        parts.append(table('Shortfall at each outlet',('Outlet','Reference (L)','Standby (L)','Extra (L)'),cells))
    return ''.join(parts)


def contrasts(rows, roster):
    """Compare joins only with an otherwise identical, unique planned sibling."""
    matches = {}
    for r in rows:
        s = r['spec']
        key = (s['filters'],s['outlets'],s['capacity_m3'],s['demand_lps'])
        matches.setdefault(key,{}).setdefault(s['join'],[]).append(r)
    table_rows = []
    compared = 0
    for pair in matches.values():
        if len(pair) != 2:
            continue
        if any(len(group)!=1 for group in pair.values()):
            table_rows.append(['Repeated setting','—','Ambiguous pairing','—','—'])
            continue
        u, d = pair['upstream'][0], pair['downstream'][0]
        ids = [text(u['id']), text(d['id'])]
        if u['status']!='verified' or d['status']!='verified':
            table_rows.append(ids+['Unavailable','—','—'])
            continue
        compared += 1
        delta = u['excess_l']-d['excess_l']
        dt = u['qualifying_s']-d['qualifying_s']
        change = [text(m) for m in roster if u['monitors'][m]['eligible']!=d['monitors'][m]['eligible']]
        table_rows.append(ids+[('+' if delta>0 else '')+amount(delta), f'{dt:+,d}', ', '.join(change) or 'None'])
    if not table_rows:
        return ''
    return (f'<details><summary>Reserve connection · {compared} of {len(table_rows)} matched settings comparable</summary>'
            '<p>Each difference is upstream minus downstream with the same filters, outlets, total demand and storage. '
            'A positive value means a larger increment with the reserve connected before the filters.</p>'+
            table('Effect of the reserve connection',('Upstream','Downstream','Change (L)','Change (s)',
                  'Eligibility changed for'), table_rows)+'</details>')


def notes(assumptions):
    if not assumptions:
        return '<p>No further assumptions were supplied.</p>'
    lines = []
    for item in assumptions:
        if isinstance(item,dict) and {'field','origin','meaning','values'} <= item.keys():
            values = item['values']
            value = ', '.join(text(x) for x in values) if type(values) is list else text(values)
            lines.append(f'<li><b>{text(item["field"].replace("_"," ").title())}</b> · {value} '
                         f'({text(item["origin"])})<br>{text(item["meaning"])}</li>')
        else:
            description = json.dumps(item,ensure_ascii=False,sort_keys=True) if type(item) is dict else item
            lines.append(f'<li>{text(description)}</li>')
    return '<ul>'+''.join(lines)+'</ul>'


def diagram(rows):
    """Show the union of selected flow paths, with choices stated as alternatives."""
    choices = lambda k: ' or '.join(str(v) for v in sorted({r['spec'][k] for r in rows}))
    upstream = any(r['spec']['join']=='upstream' for r in rows)
    downstream = any(r['spec']['join']=='downstream' for r in rows)
    paths = ''
    if upstream:
        paths += ('<path d="M296 44H208V113" class="reserve" marker-end="url(#reserve)"/>'
                  '<text x="200" y="28" text-anchor="middle">Before filters</text>')
    if downstream:
        paths += ('<path d="M444 44H535V95" class="reserve" marker-end="url(#reserve)"/>'
                  '<text x="535" y="28" text-anchor="middle">After filters</text>')
    if upstream and downstream:
        desc = 'Reserve supply joins before the filters or after them at the manifold. Each layout uses one join.'
    elif upstream:
        desc = 'Reserve supply joins before the filters and shares their resistance.'
    else:
        desc = 'Reserve supply joins at the manifold after the filters.'
    filters = choices('filters')
    outlets = choices('outlets')
    return f"""<figure class="map">
<div class="plot" tabindex="0" role="region" aria-label="Water pathways">
<svg viewBox="0 0 960 222" role="img" aria-labelledby="mapname mapdesc">
<title id="mapname">Water paths across the planned layouts</title>
<desc id="mapdesc">The pump feeds {filters} filters. Storage exchanges water with the manifold,
which serves {outlets} outlets. {desc}</desc>
<defs>
<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto">
<path d="M0 0L10 5L0 10Z" fill="#244762"/></marker>
<marker id="reserve" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto">
<path d="M0 0L10 5L0 10Z" fill="#007769"/></marker>
</defs>
<g fill="#f2f6f8" stroke="#9cb5bf" stroke-width="1.4">
<rect x="23" y="96" width="138" height="50" rx="8"/>
<rect x="264" y="96" width="151" height="50" rx="8"/>
<rect x="467" y="96" width="137" height="50" rx="8"/>
<rect x="760" y="96" width="170" height="50" rx="8"/>
<rect x="620" y="169" width="130" height="42" rx="8"/>
<rect x="296" y="23" width="148" height="42" rx="8" fill="#d6f3ed" stroke="#007769"/>
</g>
<g class="flow" marker-end="url(#arrow)">
<path d="M161 121H262"/><path d="M415 121H465"/><path d="M604 121H758"/>
<path d="M536 146V190H618"/><path d="M750 190H772V154H580V147"/>
</g>
{paths}
<g text-anchor="middle" class="node"><text x="92" y="127">Source pump</text>
<text x="340" y="127">{filters} filter{'s' if filters!='1' else ''}</text><text x="535" y="127">Manifold</text>
<text x="845" y="127">{outlets} outlet{'s' if outlets!='1' else ''}</text>
<text x="685" y="196">Storage</text><text x="370" y="50">Reserve</text></g>
</svg></div>
<figcaption>{desc} Two filters operate in parallel. Two outlets split requested demand equally.
Storage fills through a check valve and returns water on a separate line.</figcaption></figure>"""


CSS = """
*{box-sizing:border-box}body{margin:0;background:#f2f5f6;color:#152e40;font:16px/1.48 "Segoe UI",Arial,sans-serif;
font-variant-numeric:tabular-nums}main,header>div,footer{max-width:1190px;margin:auto;padding:20px 30px}
header{background:#102f46;color:white;border-top:5px solid #6de1c9}header>div{padding-block:32px}
h1,h2,h3,p,figure{margin:0 0 10px}h1{font-size:clamp(2.15rem,4.6vw,3.6rem);line-height:1.12;letter-spacing:-.04em}
h2{font-size:1.5rem;letter-spacing:-.025em}p{max-width:96ch}
.kicker{font-size:.78rem;letter-spacing:.16em;text-transform:uppercase;font-weight:700;color:#7ee3cc}
header p{color:#dce9ef}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:1em;margin-top:24px}
.stats div{border-left:2px solid #75d8c6;padding-left:14px;color:#e6f3f6}.stats b{display:block;color:#fff;
line-height:1.2;font-size:1.95rem}.brief{white-space:pre-wrap;overflow-wrap:anywhere;font-size:1.08rem;border-left:3px solid #007769;
padding:7px 16px;margin:10px 0 18px;background:#edf8f6}
nav{display:flex;flex-wrap:wrap;gap:20px;margin:4px 0 18px}a{color:#005e64;font-weight:650;text-underline-offset:3px}
section{margin:0 0 18px;border:1px solid #d6e2e7;border-radius:12px;background:white;padding:22px;scroll-margin-top:15px}
section:target{border-color:#007769}small,.note,figcaption,footer{color:#496172;font-size:.91rem}
small{display:block;font-size:.83rem}.warning{color:#8e3c0e;font-weight:650}
.scroll,.plot{overflow:auto;margin:10px 0 14px}.plot{margin-top:0}table{border-collapse:collapse;text-align:left;width:100%;min-width:790px}
caption{text-align:left;font-weight:600;margin-bottom:9px;font-size:.94rem;color:#435e72}
td,th{padding:12px 10px;border-bottom:1px solid #dbe5e8;vertical-align:top;overflow-wrap:anywhere}
th[scope=row]{font-family:Consolas,monospace;max-width:180px}thead th{background:#edf2f6;font-size:.86rem}
td:first-of-type{min-width:90px}tbody tr:hover{background:#f7fafc}.scale{display:block;min-width:70px;
height:6px;border-radius:4px;overflow:hidden;background:#e6ebee;margin:7px 0}.scale i{display:block;height:100%;background:#ad4a19}
summary{padding:12px 4px;cursor:pointer;font-weight:650;overflow-wrap:anywhere}details{border-top:1px solid #dae5e9;
scroll-margin-top:12px}summary:hover{background:#f1f8f8}summary span{color:#31516a;font-weight:450}
details:target summary{box-shadow:inset 4px 0 #007769;background:#e7f7f5;padding-left:12px}
:focus-visible{outline:3px solid #b24c1e;outline-offset:1px}code,li,summary{overflow-wrap:anywhere}li{margin:10px 0}
.grid{stroke:#b9cbd3;stroke-width:1;fill:none}.flow,.reserve{stroke:#244762;fill:none;stroke-width:3}
.bin{fill:transparent;cursor:crosshair}.bin:hover{fill:#132f4526}
.reserve{stroke:#007769;stroke-dasharray:7 4}.node{font-weight:650}.map{max-width:930px;margin:0 auto 16px}
svg{display:block;width:100%;min-width:630px;height:auto}svg text{font:15px "Segoe UI",Arial,sans-serif;fill:#193849}
.node text{font-size:17px;font-weight:650}figcaption{margin:0 0 12px}
footer{padding-bottom:28px}.pairdata{padding:10px 4px}.pairdata p{font-size:.95rem}
@media(max-width:710px){main,header>div,footer{padding:16px 12px}header>div{padding-block:24px}
section{padding:14px}.stats{grid-template-columns:1fr 1fr}.stats b{font-size:1.65rem}td,th{padding:9px 7px}
nav{gap:10px 16px}table{font-size:.92rem}}
@media print{body,header,header p,.kicker,.stats b,.stats div{background:white;color:black}nav{display:none}
main,header>div,footer,section{padding:8px}svg,table{min-width:0}.scroll,.plot{overflow:visible}tr,figure{break-inside:avoid}
th,td{font-size:9pt;padding:5px}.scale{display:none}}
"""


def render(summary):
    """Return one self-contained English document. Escape every external label."""
    validate(summary)
    rows, roster = summary['rows'], summary['roster']
    good = [r for r in rows if r['status']=='verified']
    statuses = Counter(r['status'] for r in rows)
    layouts = {(r['spec']['filters'],r['spec']['outlets'],r['spec']['join']) for r in rows}
    groups = {r.get('public_group') for r in good if r.get('public_group')}
    observed = [r for r in good if r['onset_s'] is not None]
    recovered = sum(r['recovery_s'] is not None for r in observed)
    cards = [(f'{len(good)} / {len(rows)}','Verified pairs'),(len(layouts),'Planned layouts'),
             (statuses['withheld'],'Withheld'),(statuses['failed'],'Failed')]
    bars = ''.join(f'<div><b>{n}</b>{label}</div>' for n,label in cards)
    parts = [f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>PlantArena · Water delivery during standby</title><style>{CSS}</style></head>
<body><header><div><p class="kicker">PlantArena &nbsp; / &nbsp; Local water study</p>
<h1>Water delivery during standby</h1>
<p>Each layout runs against its own one-hour reference. The standby interval begins at 6 minutes and ends at 30 minutes.</p>
<div class="stats">{bars}</div></div></header>
<main><nav aria-label="Sections"><a href="#request">Study design</a><a href="#water">Water balance</a>
<a href="#alarms">Alarms</a><a href="#plots">Pair traces</a><a href="#evidence">Scope</a></nav>
<section id="request"><h2>Study design</h2><p class="brief" dir="auto">{text(summary['brief'])}</p>"""]
    if rows:
        parts.append(diagram(rows))
    parts.append('<details><summary>Assumptions and parameter choices</summary>'+
                 notes(summary['assumptions'])+'</details></section>')
    parts.append(f'<section id="water"><h2>Water shortfall</h2><p>{len(observed)} of {len(good)} verified pairs '
                 f'had a qualifying incremental shortage. {len(good)-len(observed)} had no qualifying shortage.</p>')
    if observed:
        parts.append(f'<p>Recovery was confirmed for {recovered} of {len(observed)} affected pairs. '
                     f'{len(observed)-recovered} remained unconfirmed at the end of the hour.</p>')
    if rows:
        parts.append(pairs_table(rows))
        parts.append(contrasts(rows,roster))
    else:
        parts.append('<p>No pairs were scheduled.</p>')
    parts.append('<p class="note">Water accounting excludes the first 60 seconds. Extra litres are the standby '
                 'shortfall minus the reference shortfall. Each 10-second interval with at least 0.1 extra litre qualifies. '
                 'Bar length shows absolute size on a shared scale. Recovery marks the start of a confirmed '
                 '20-second dwell. A dash indicates missing evidence or no applicable denominator.</p></section>')
    parts.append('<section id="alarms"><h2>Alarm timing and coverage</h2>')
    if not good:
        parts.append('<p>No verified pairs. Alarm comparisons are unavailable.</p>')
    elif not roster:
        parts.append('<p>No monitor observations were supplied.</p>')
    else:
        parts.append(monitor_table(good,roster))
        parts.append('<p class="note">Timely counts affected pairs with an early warning. Eligible counts verified '
                     'pairs passing the per-pair gates. Both counts affected pairs meeting both conditions. '
                     'Clean alarm time is measured over clean seconds. Silent time is measured over qualifying '
                     'shortage seconds. Eligibility alone does not establish an early warning.</p>')
        if groups:
            count = sum(bool(r.get('public_group')) for r in good)
            parts.append(f'<p class="note">{count} verified pairs have {len(groups)} distinct recorded input groups. '
                         'Pairs in the same group share public readings. The table counts scheduled pairs once '
                         'each and makes no independence assumption.</p>')
    parts.append('</section><section id="plots"><h2>Pair traces</h2>')
    if good:
        parts.append('<p>Open a pair to compare storage, additional shortfall and the alarm record. '
                     'Each chart uses its own vertical scale.</p>')
    else:
        parts.append('<p>No verified trace is available.</p>')
    shown = False
    for i,r in enumerate(rows):
        if r['status']!='verified':
            continue
        toggle = '' if shown else ' open'
        shown = True
        parts.append(f'<details id="pair{i}"{toggle}><summary>{named(r)} &nbsp; '
                     f'<span>{layout(r["spec"])}</span></summary><div class="pairdata">'
                     f'<p>Reference shortage {amount(r["reference_l"])} L · Standby shortage '
                     f'{amount(r["case_l"])} L · Qualifying time {r["qualifying_s"]:,} s · '
                     f'Recovery {recovery(r)}</p>')
        parts.append(materials(r))
        parts.append(chart(r,i))
        if roster:
            parts.append(monitor_table([r],roster,detail=True))
        parts.append('</div></details>')
    parts.append(f"""</section></main><footer id="evidence"><h2>Scope and evidence</h2>
<p>Local numerical diagnostics cover water quantity only. These observations provide no water-quality,
field-calibration or population ranking evidence. Failed and withheld pairs remain in the planned total.
This viewer uses the supplied summary. Verify the original records separately.</p>
<p>Plan SHA-256<br><code>{text(summary['plan_sha256'])}</code></p></footer></body></html>
""")
    return ''.join(parts)
