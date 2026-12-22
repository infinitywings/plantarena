"""Present a verified native duration study as offline English HTML."""

from html import escape


HOURS = ('3600', '7200', '14400')
LABELS = {'submission': 'Your rule', 'rolling': 'Rolling drop', 'inventory': 'Inventory',
          'candidate': 'Earlier candidate', 'always': 'Always on', 'quiet': 'Always quiet',
          'guest': 'Guest rule'}
MISSING = {'not_observed': 'Incomplete', 'impaired': 'Impaired',
           'measurement_disagreement': 'Meter disagreement'}


STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f3f6f6;color:#112f41;font:16px/1.48 system-ui,sans-serif;
     font-variant-numeric:tabular-nums}
main{width:min(72rem,94%);margin:1.8rem auto}
h1,h2,h3,p{margin:0 0 .6rem}
h1{font:normal clamp(2rem,5vw,3.5rem)/1.1 Georgia,serif;letter-spacing:-.025em}
h2{font-size:1.36rem;letter-spacing:-.02em}
h3{font-size:1rem}
a{color:#005957;text-underline-offset:.2rem}
header,section,article,details{padding:clamp(1rem,2.7vw,1.9rem);background:white;
                             border:1px solid #d3dfe2;border-radius:.8rem}
header{background:#0d3144;color:white;border:0}
header p{max-width:50rem;color:#e6f1f5}
.kicker{font-size:.76rem;letter-spacing:.11em;text-transform:uppercase;font-weight:bold;color:#93e1d7}
nav{display:flex;flex-wrap:wrap;gap:.6rem 1.45rem;margin:1rem 0;font-size:.94rem}
section,.stories{margin:1rem 0}
section p{max-width:61rem}
aside,figcaption,.muted,footer,.grid p{color:#425765;font-size:.92rem}
aside,.note{border-left:4px solid #b14923;padding:.4rem .9rem;background:#fff4eb;color:#723213}
aside+aside{margin-top:.4rem}
.inputs td{white-space:normal;text-align:left;overflow-wrap:anywhere}
.inputs th{text-align:left}
.grid,.stories{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.9rem}
figure{margin:1rem 0 0}
.grid>div{border-top:1px solid #cfdadd;padding:.8rem 0 .35rem}
.value{display:block;color:#006660;font-size:1.7rem;font-weight:650}
.bar{display:flex;height:.8rem;border-radius:3px;overflow:hidden;background:#e3eaed;margin:.55rem 0}
.bar i{background:#00756c}
.stories{grid-template-columns:repeat(auto-fit,minmax(min(23rem,100%),1fr))}
article{border-top:4px solid #bd582d}
article h2{font-size:1.14rem}
.wrap{overflow-x:auto;margin:.75rem 0}
table{width:100%;border-collapse:collapse;white-space:nowrap;text-align:right;font-size:.9rem}
caption{text-align:left;font-weight:650;padding-bottom:.4rem}
th,td{padding:.56rem .68rem;border-bottom:1px solid #d3dfe2}
thead{background:#eaf0f3}
th:first-child{text-align:left}
tbody tr:hover{background:#f3f7f8}
.mine{background:#e5f5f2;color:#004c46}
details{padding:.8rem 1rem;border-radius:.4rem;margin-top:.45rem}
summary{font-weight:630;cursor:pointer}
summary span{font-size:.88rem;font-weight:450;color:#425765}
summary::marker{color:#00756c}
:focus-visible{outline:3px solid #b64916;outline-offset:2px}
code,aside,.brief{overflow-wrap:anywhere;white-space:normal}
footer{padding:.65rem 0 1.2rem}
@media screen and (max-width:43rem){
.inputs thead{display:none}
.inputs table,.inputs tbody,.inputs tr,.inputs th,.inputs td{display:block;white-space:normal}
.inputs th,.inputs td{padding:.12rem 0;border:none;overflow-wrap:anywhere}
.inputs tr{padding:.65rem 0;border-top:1px solid #d3dfe2}
.inputs td:nth-child(2){color:#006660;font-size:1rem;font-weight:600}
.inputs td:nth-child(3)::before{content:"Source · ";color:#425765}
.inputs td:nth-child(5)::before{content:"Uncertain · ";color:#425765}
.inputs td:nth-child(3),.inputs td:nth-child(5){color:#425765;font-size:.85rem}
.grid{grid-template-columns:1fr;gap:.25rem}
.value{display:inline;font-size:1.3rem}.grid h3{display:inline;margin-right:1rem}}
@media print{
  @page{margin:12mm}
  body,header,header p,.kicker,.value{color:#000;background:white}
  body,aside,footer,figcaption,.muted,.grid p{font-size:10pt}
  main{width:100%;margin:0}
  section,article,header{padding:8pt;border:0}
  h1{font-size:19pt}h2{font-size:14pt}
  nav,.bar,.screen-only{display:none}
  .grid,.stories{display:block}
  .grid>div{padding:.25rem 0}
  .grid h3,.value,.grid p{display:inline;margin-right:.6rem;font-size:10pt}
  .wrap{overflow:visible}
  details::details-content{display:block;content-visibility:visible}
  details{break-inside:avoid}
  th,td{padding:3pt}
  table{white-space:normal;font-size:8pt}
  article,figure,tr,.wrap:not(.long){break-inside:avoid}
  h2,h3,caption{break-after:avoid}
  a{color:inherit;text-decoration:none}
}
"""


def _fmt(value):
    if value is None:
        return 'Unavailable'
    return f'{value:,}' if type(value) is int else escape(str(value))


def _ratio(value, count):
    return f'{_fmt(value)} / {_fmt(count)}' if count and value is not None else 'Unavailable'


def _table(title, headers, rows, long=False):
    group = 'wrap long' if long else 'wrap'
    html = [f'<div class="{group}" tabindex="0" role="region" aria-label="{escape(title)}">',
            f'<table><caption>{escape(title)}</caption><thead><tr>']
    html.extend(f'<th scope="col">{escape(h)}</th>' for h in headers)
    html.append('</tr></thead><tbody>')
    for row in rows:
        css = ' class="mine"' if row[0] == LABELS['submission'] else ''
        html.append(f'<tr{css}><th scope="row">{_fmt(row[0])}</th>')
        html.extend(f'<td>{_fmt(v)}</td>' for v in row[1:])
        html.append('</tr>')
    return ''.join(html) + '</tbody></table></div>'


def _coverage(verified, first):
    count = len(verified)
    bars = []
    for t in HOURS:
        arms = [row['service'][t] for row in verified]
        windows = [row['rules'][first][t]['followup'] for row in verified]
        matched = sum(w['alarm_s'] is not None for w in windows)
        absolute = sum(a['absolute_clear_s'] is not None for a in arms)
        relative = sum(a['incremental_clear_s'] is not None for a in arms)
        width = matched * 100 / count if count else 0.
        bars.append(f'<div><h3>{int(t)//3600} h</h3><span class="value">{_ratio(matched,count)}</span>'
                    f'<div class="bar" aria-hidden="true"><i style="width:{width:.3f}%"></i></div>'
                    f'<p>Gap closed in {relative} · Supply clear in {absolute}<br>'
                    f'Unavailable follow-ups · {count-matched}</p></div>')
    return ('<figure><div class="grid">' + ''.join(bars) + '</div>'
            '<figcaption>Each bar counts verified pairs with 300 consecutive seconds of adequate '
            'supply in both runs, starting when the gap closed. This also requires agreement between '
            'meter readings and the binary record. An incomplete or impaired interval stays unavailable.'
            '</figcaption></figure>')


def _stories(verified):
    by_id = {row['id']: row for row in verified}
    cards = []
    nine = by_id.get('case_009')
    if nine and 'guest' in nine['rules']:
        early, later = (nine['rules']['guest'][t] for t in (HOURS[0], HOURS[-1]))
        a, b = (r['original_formula'] for r in (early, later))
        active = a['occupied_clean_s']
        if (not a['eligible'] and b['eligible'] and a['reasons'] == ['OCCUPANCY']
                and active == b['occupied_clean_s'] and b['clean_s'] > a['clean_s'] > 0):
            message = (f'<p>The guest rule spent <strong>{active:,} s</strong> in alarm during clean time '
                       f'at both horizons. Clean exposure grew from {a["clean_s"]:,} to {b["clean_s"]:,} s. '
                       f'The fraction fell from {active/a["clean_s"]:.2%} to {active/b["clean_s"]:.2%}, '
                       'changing the verdict from ineligible at 1 h to eligible at 4 h.</p>')
            alarm = later['followup']['alarm_s']
            if alarm is not None:
                message += f'<p>The fixed follow-up captured <strong>{alarm} of 300 s</strong> in alarm.</p>'
            cards.append('<article><h2>Case 009 · More clean time changed eligibility</h2>'
                         + message + '</article>')
    fifteen = by_id.get('case_015')
    if fifteen:
        s = fifteen['service'][HOURS[-1]]
        gap, ref = s['incremental_clear_s'], s['first_baseline_impairment_s']
        if (ref is not None and gap is not None and ref < gap and s['absolute_clear_s'] is None
                and s['clearance_followup'] == 'impaired'):
            cards.append('<article><h2>Case 015 · The reference also ran short</h2>'
                         f'<p>The uninterrupted supply first fell short at <strong>{ref:,} s</strong>. '
                         f'The gap closed at {gap:,} s. The standby supply never met the two-interval '
                         'clearance requirement by 4 h.</p>'
                         f'<p>In the final 10 s the shortfalls were {s["case_last_shortage_l"]:.3f} L '
                         f'for standby and {s["reference_last_shortage_l"]:.3f} L for the reference. '
                         'The matched follow-up is unavailable.</p></article>')
    return '<div class="stories">' + ''.join(cards) + '</div>' if cards else ''


def _horizons(verified, names, totals, labels):
    rows = []
    for name in names:
        series = [totals[t][name] for t in HOURS]
        pairs = [f"{v['eligible']} / {v['timely_eligible']}" for v in series]
        outcomes = [row['rules'][name][HOURS[-1]]['original_formula'] for row in verified]
        silent = sum(x['silent_s'] for x in outcomes)
        full = series[-1]
        follow = full['follow_count']
        rows.append([labels.get(name, name), *pairs, silent,
                     _ratio(full['alarm_in_followup_s'], 300*follow),
                     _ratio(full['above_six_s'], follow)])
    table = _table("Rule outcomes across verified pairs",
                   ('Rule', '1 h', '2 h', '4 h', 'Silent (s)', 'Follow-up alarm (s)', 'Over 6 s'), rows)
    total = sum(row['service'][HOURS[-1]]['qualifying_s'] for row in verified)
    return ('<section id="rules"><h2>What each rule detected</h2>'
            '<p>Each horizon shows two counts, <b>eligible / eligible and early</b>. '
            'The final three columns use the full four hours.</p>' + table +
            f'<p><b>Silent</b> counts seconds without an alarm across {total:,} s of additional shortage '
            'in the standby runs. A rule can warn early and later fall silent during a shortage.</p>'
            '<p><b>Follow-up alarm</b> divides active seconds by all measured seconds in the fixed windows. '
            '<b>Over 6 s</b> counts windows above 2% of 300 s. This descriptive comparison leaves '
            'the original eligibility decisions unchanged.</p></section>')

def _number(t):
    return 'Unconfirmed' if t is None else f'{t:,}'


def _flow(spec):
    taps = spec['outlets']
    routing = 'Shared main' if spec['layout'] == 'trunk' else 'Direct'
    return (f"{routing} · {taps} {'tap' if taps == 1 else 'taps'} · "
            f"{spec['capacity_m3']:g} m³ · {spec['demand_lps']} L/s")


def _case_details(row, names, labels):
    name = row['id']
    title = escape(name)
    layout = escape(_flow(row['spec'])) if row.get('spec') else ''
    if row['status'] != 'verified':
        reasons = row.get('reasons') or [row.get('error', 'No further explanation supplied')]
        problem = ' · '.join(escape(str(r)) for r in reasons)
        return (f'<aside><b>{title} · {_fmt(row["status"])}</b> {layout}<br>{problem}</aside>')
    full = row['service'][HOURS[-1]]
    times = []
    for t in HOURS:
        s = row['service'][t]
        times.append([f'{int(t)//3600} h', _number(s['onset_s']), _number(s['incremental_clear_s']),
                      _number(s['absolute_clear_s']), s['baseline_impaired_s'], s['qualifying_s'],
                      f'{s["extra_l"]:,.2f}'])
    table = _table('Water service by horizon', ('Horizon', 'Onset (s)', 'Gap closed (s)',
                   'Supply clear (s)', 'Reference short (s)', 'Extra shortage (s)', 'Extra loss (L)'), times)
    checks = []
    for rule in names:
        series = row['rules'][rule]
        full_rule = series[HOURS[-1]]
        alarm = full_rule['original_formula']
        follow = full_rule['followup']
        verdicts = []
        for t in HOURS:
            result = series[t]['original_formula']
            if result['eligible']:
                verdicts.append('Early' if result['timely'] else 'Eligible')
            else:
                verdicts.append('Ineligible')
        observation = follow['alarm_s']
        if observation is None:
            observation = MISSING.get(follow['status'], 'Unavailable')
        checks.append([labels.get(rule, rule), *verdicts, _fmt(alarm['lead_s']),
                       alarm['silent_s'], _ratio(alarm['occupied_clean_s'], alarm['clean_s']),
                       observation])
    details = _table('Eligibility by horizon and four-hour measurements',
                     ('Rule','1 h','2 h','4 h','Lead (s)','Silent (s)','Clean alarm (s)','Follow-up (s)'),checks)
    issue = ''
    if row.get('reference', {}).get('flagged'):
        issue = '<aside>The independent projection differs beyond the study limits.</aside>'
    return (f'<details><summary>{title} · {layout} '
            f'<span> · {full["extra_l"]:,.2f} L additional loss at 4 h</span></summary>'
            f'{issue}{table}{details}</details>')


def _input(data):
    if data.get('scope') != 'generated':
        return ''
    brief = escape(str(data.get('brief', '')))
    assumptions = []
    for item in data.get('assumptions', []):
        values = item.get('values')
        if isinstance(values, list):
            values = ', '.join(map(str, values))
        label = {'demand_lps':'Total demand (L/s)', 'capacity_m3':'Capacity (m³)',
                 'elevated':'Elevated storage', 'layout':'Pipe layout', 'outlets':'Taps',
                 'operation':'Standby interval (s)', 'split':'Demand split'}.get(item['field'], item['field'])
        assumptions.append([label, values, item['origin'], item['meaning'],
                            'Yes' if item['uncertain'] else 'No'])
    table = _table('Profile choices', ('Field','Values','Origin','Meaning','Uncertain'), assumptions)
    return (f'<section class="inputs"><h2>Your request</h2><p class="brief">{brief}</p>'
            + (table if assumptions else '') + '</section>')


def render(data: dict) -> str:
    """Render a local development study without changing its records or calling a solver."""
    rows = data['rows']
    verified = [r for r in rows if r['status'] == 'verified']
    total, count = len(rows), len(verified)
    if total != data['attempts'] or count != data['verified']:
        raise ValueError('Coverage totals disagree with the case records')
    names = list(data['totals'][HOURS[-1]]) if count else []
    unit = 'pair' if total == 1 else 'pairs'
    labels = LABELS.copy()
    first = 'submission' if 'submission' in names else 'candidate' if data.get('scope') == 'generated' else None
    if first and first in names:
        names.remove(first)
        names.insert(0, first)
        labels[first] = 'Your rule'
    if count and (not names or any(set(row['rules']) != set(names) for row in verified)):
        raise ValueError('Incomplete participant records')
    html = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width,initial-scale=1">',
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">',
            '<title>Water delivery and alarm recovery | PlantArena</title>', f'<style>{STYLE}</style></head>',
            '<body><main><header><p class="kicker">PlantArena · Elevated water delivery</p>',
            '<h1>When does supply recover?</h1>',
            '<p>Each pair compares continuous pumping with a pump on standby from 360 to 1,800 s. '
            'Check the same simulated runs after one, two and four hours.</p>',
            f'<p><b>{count} of {total} {unit} verified</b> · Development study · No formal ranking</p></header>',
            '<nav aria-label="Report sections">',
            '<a href="#rules">Rule outcomes</a>' if count else '',
            '<a href="#cases">Case records</a><a href="#method">Definitions</a></nav>', _input(data)]
    if count:
        html.extend(['<section><h2>Matched follow-up after the supply gap closed</h2>',
                     '<p>A gap closes when the extra shortage relative to the reference subsides. '
                     'Supply clears when the standby run itself meets the delivery threshold.</p>',
                     _coverage(verified, names[0]), '</section>',
                     _horizons(verified, names, data['totals'], labels), _stories(verified)])
    else:
        html.append('<aside>No verified pair was available for detector comparison. '
                    'Review the recorded reasons below.</aside>')
    html.append('<section id="cases"><h2>Case records</h2>')
    if count:
        html.append('<p class="muted">Open any verified case for its water and alarm readings. '
                    'Early means eligible with advance warning. Eligible alone means no early warning. '
                    'Clean alarm shows active seconds divided by clean exposure. '
                    'An unavailable follow-up carries no alarm duration.</p>')
    html.extend(_case_details(row,names,labels) for row in rows)
    html.append('</section><section id="method"><h2>How to read the evidence</h2>'
                '<p><b>Shortage.</b> After 60 s of warm-up, the judge sums unmet demand by tap '
                'in each 10 s interval. An additional loss of 0.1 L or more relative to continuous '
                'pumping defines extra shortage. Its first interval marks onset.</p>'
                '<p><b>Clearance.</b> After restart, both clearance measures require two consecutive '
                'intervals below 0.1 L. Each time shown is the start of the first clear interval. '
                'Confirmation arrives 20 s later. An impairment in the reference can hide persistent loss.</p>'
                '<p><b>Alarms.</b> Rules receive a tank volume reading each second. Eligibility requires '
                'a measurable event, positive clean exposure, at most one false start per clean hour '
                'and at most 2% alarm occupancy during clean time. The judge pools clean time across '
                'both runs, excluding reference shortages from both and the event from the standby run. '
                'An early warning starts during the event before the extra shortage begins.</p>'
                '<p><b>Limits.</b> These simulated comparisons support diagnosis only. '
                'Field accuracy and production readiness remain unverified.</p></section>')
    if data.get('raw_sha256'):
        html.append(f'<footer>Native receipt SHA-256<br><code>{_fmt(data["raw_sha256"])}</code></footer>')
    html.append('</main></body></html>')
    return ''.join(html)
