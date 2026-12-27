"""Standalone English view of handoff recovery. No access to traces or models."""
from html import escape


COHORT = {
    'factor': ('Matched loads · Single-factor trials',
               'The trials vary the hold duration, affected package or number of jobs. '
               'Both arms carry matching items and masses. The birth-relative deadline is primary.'),
    'sweep': ('Matched loads · Additional campaigns',
              'The short and long campaigns use the birth-relative deadline. '
              'Some settings also occur in the single-factor trials.'),
    'lineage': ('Upstream response · Changing loads',
                'The package identifiers match but new admissions can change the payload. '
                'These comparisons are outside the matched-load group. The original cadence is 72.45 s.'),
    'repeat': ('Controls · Repeated normal starts',
               'Two normal runs share the same workload. There is no scheduled hold. '
               'These controls reuse the reference runs of the upstream study.'),
    'guided': ('Your handoff study',
               'The original deadline follows each package from birth. The two fixed calendars '
               'show the implications of keeping the production schedule unchanged.'),
}
NAMES = {'candidate':'Your rule', 'rolling':'10 samples', 'inventory':'20 samples',
         'prior':'18 samples', 'guest':'Guest · 13 samples', 'always':'Always on',
         'quiet':'Always quiet'}
LABEL = {'4500':'75 s','4347':'72.45 s'}
STATE = {'no_deficit':'No backlog', 'no_hold':'No hold', 'right_censored':'Right-censored',
         'observed_with_followup':'Confirmed', 'not_observed':'Unobserved',
         'insufficient_time':'Insufficient time', 'impaired':'Impaired'}
LAG = {'unresolved_at_cutoff':'Unresolved at cutoff', 'observed_recovery':'Observed recovery',
       'no_positive_excursion':'No lag above 1 s', 'relapsed':'Relapsed'}

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f2f5f6;color:#123244;font:16px/1.48 system-ui,sans-serif;
     font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main{width:min(94%,74rem);margin:1.6rem auto}
header,section,aside,.panel{padding:clamp(1rem,2.5vw,2rem);border-radius:.85rem}
header{background:#103346;color:white}
h1{font:normal clamp(2rem,5vw,3.5rem)/1.12 Georgia,serif;letter-spacing:-.025em}
h1,h2,h3,h4,p{margin:0 0 .55rem}
h2{font-size:1.42rem;line-height:1.25}
h3{font-size:1.08rem}
h4{font-size:1rem}
p{max-width:62rem}
header p{color:#e5f5f9}
.tag{font-size:.78rem;letter-spacing:.12em;text-transform:uppercase;font-weight:700;color:#8ae2d2}
nav{display:flex;flex-wrap:wrap;gap:.35rem 1.4rem;margin:1rem .2rem}
a{color:#005c59;text-underline-offset:.18rem}
section,aside{margin:1rem 0;border:1px solid #cedde1;background:white}
.columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem;margin:.9rem 0}
.panel{padding:1rem;border:1px solid #d5e2e5;background:#f7fafb}
.panel.chosen{background:#eef9f6;border-color:#449988}
.big{font-size:1.6rem;font-weight:670;color:#125b58;line-height:1.25}
.bar{height:.87rem;display:flex;overflow:hidden;border-radius:3px;margin:.65rem 0;background:#c8d4da}
.confirm{background:#00766d}
.censored{background:#cf642f}
.key,.small,nav,footer{font-size:.92rem;color:#415966}
.key{display:flex;gap:.3rem 1rem;flex-wrap:wrap}
.dot{display:inline-block;width:.72rem;height:.72rem;margin-right:.35rem}
.note{background:#fff5eb;color:#78371c;border-left:4px solid #ae4c1b;padding:.7rem 1rem}
.lead{background:#eff7f6;border-left:4px solid #00766d;padding:.7rem 1rem}
.wrap{overflow:auto;margin:1rem 0}
table{border-collapse:collapse;width:100%;white-space:nowrap;font-size:.91rem;text-align:right}
caption{text-align:left;font-weight:650;color:#133a4b;padding-bottom:.4rem}
thead{background:#e9f1f4}
td,th{border-bottom:1px solid #d2dde0;padding:.55rem .63rem}
th:first-child{text-align:left}
tr.mine{background:#e2f4ef;color:#094744}
tbody tr:hover{background:#eef6f6}
details{border-top:1px solid #cbdadd;padding:.55rem 0}
details[open]{padding-bottom:1.05rem}
summary{font-weight:630;cursor:pointer;padding:.4rem 0;color:#134858}
summary span{font-weight:450}
article{margin:.7rem 0}
.rail{display:flex;margin:.6rem 0;height:1.1rem;border-radius:3px;overflow:hidden}
.rail i,.bar i{display:block}
:focus-visible{outline:3px solid #ae4c1b;outline-offset:.18rem}
@media(max-width:43rem){.columns{grid-template-columns:1fr;gap:.6rem}
main{margin:.7rem auto}summary span{display:block;margin-top:.45rem}h2{font-size:1.24rem}}
@media print{
 @page{margin:11mm}
 body,header,header p,.tag,.panel,.panel.chosen{background:white;color:#000;font-size:10pt}
 main{width:100%;margin:0}header,section,aside{padding:0;border:0}
 nav,.rail,.bar,.key{display:none}.wrap{overflow:visible}
 table{white-space:normal;font-size:8pt}td,th{padding:3pt}
 details::details-content{display:block;content-visibility:visible}
 h1{font-size:21pt}h2,h3,summary{break-after:avoid}
 .columns,.wrap,tr,article{break-inside:avoid}
}
"""


def text(x):
    return escape(str(x)) if x is not None else 'Unavailable'


def seconds(tick):
    """Approximate second display, using the unrounded measurement in the ledger."""
    if tick is None:
        return '—'
    return f'{tick/60:,.3f}'.rstrip('0').rstrip('.')


def exact(tick):
    if tick is None:
        return 'Unavailable'
    return f'{tick:,}/60 s'


def ratio(n, d):
    return f'{n:,} / {d:,}' if d else 'Unavailable'


def table(title, columns, rows):
    html = [f'<div class="wrap" role="region" tabindex="0" aria-label="{text(title)}">',
            f'<table><caption>{text(title)}</caption><thead><tr>']
    html.extend(f'<th scope="col">{text(title)}</th>' for title in columns)
    html.append('</tr></thead><tbody>')
    for label,*values in rows:
        css = ' class="mine"' if label == NAMES['candidate'] else ''
        html.append(f'<tr{css}><th scope="row">{text(label)}</th>')
        html.extend(f'<td>{text(value)}</td>' for value in values)
        html.append('</tr>')
    html.append('</tbody></table></div>')
    return ''.join(html)


def order(roster):
    return sorted(roster, key=lambda n: n != 'candidate')


def count(value, term):
    return f'{value:,} {term}' + ('' if value==1 else 's')


def calendars(valid, selected):
    html = ['<div class="columns">']
    for period,label in LABEL.items():
        windows = [r['calendar'][period] for r in valid]
        checks = [c['catch_up'] for c in windows]
        n = len(checks)
        confirmed = sum(x['status']=='observed_with_followup' for x in checks)
        censored = sum(x['status']=='right_censored' for x in checks)
        recurrent = sum(bool(x['recurrence_ticks']) for x in checks)
        extra = sum(len(x['new_misses']) for x in windows)
        late = sum(bool(x['new_misses']) for x in windows)
        mark = ' chosen' if period==selected else ''
        noun = 'delivery' if extra==1 else 'deliveries'
        html.append(f'<div class="panel{mark}"><h3>Every {label}{" · Selected" if mark else ""}</h3>'
                    f'<p class="big">{extra} new late {noun}</p>'
                    f'<p>New misses affected {late} of {count(n,"pair")}. '
                    f'Backlog returned in {count(recurrent,"pair")}.</p>'
                    f'<div class="bar" aria-hidden="true"><i class="confirm" style="width:{100*confirmed/n:.5f}%"></i>'
                    f'<i class="censored" style="width:{100*censored/n:.5f}%"></i></div>'
                    f'<div class="key"><span><i class="dot confirm"></i>{confirmed} confirmed</span>'
                    f'<span><i class="dot censored"></i>{censored} right-censored</span>'
                    f'<span>{n-confirmed-censored} without hold or backlog</span></div></div>')
    return ''.join(html)+'</div>'


def summary(rows, total, names, selected):
    n = len(rows)
    divergence = sum(r.get('diverged_before_hold') is True for r in rows)
    available = sum(r.get('diverged_before_hold') is not None for r in rows)
    groups = {r.get('public_group') for r in rows} - {None}
    arms = {d for r in rows for d in r.get('public_arms',{}).values()}
    repeat = len(rows)*2-len(arms) if arms else None
    streams = (f' {len(groups)} distinct pairs of sensor traces. {repeat} repeated arm traces.'
               if groups and arms and n>1 else '')
    born = sum(len(r['relative_incremental']) for r in rows)
    hits = sum(bool(r['relative_incremental']) for r in rows)
    result = [f'<p><b>{born} new birth-relative {"miss" if born==1 else "misses"}</b> '
              f'in {hits} of {count(n,"verified pair")}.{streams}</p>']
    if available:
        result.append(f'<p class="{"note" if divergence else "small"}">Fixture occupancy differed before '
                      f'the hold in {divergence} of {count(available,"pair")}. The recordings alone cannot attribute '
                      'changes solely to the hold.</p>')
    result.append(calendars(rows,selected))
    body = []
    for name in names:
        rule = total['rules'][name]
        body.append([NAMES.get(name,name), ratio(rule['primary_timely_eligible'],rule['primary_events']),
                     rule['false_starts'],rule['strict_started'],rule['inactive_before_export'],
                     *(exact(rule['fixed'][p]['silent_ticks']) for p in LABEL)])
    result.append(table('Alarm performance over verified pairs',
                        ['Rule','Eligible early','False starts','New alarm','Off before export',
                         'Silent · 75 s','Silent · 72.45 s'],body))
    result.append('<p class="small">Eligible early counts pairs with an eligible advance warning among pairs '
                  'with a new birth-relative miss. False starts cover both arms. New alarm and off columns count '
                  'pairs. Silent duration counts each tick with overdue work and no active alarm once.</p>')
    if names:
        key = names[0]
        fixed = total['rules'][key]['fixed']
        result.append('<p class="small">Total case backlog time over the same pairs was '
                      f'{exact(fixed["4500"]["debt_ticks"])} at 75 s cadence and '
                      f'{exact(fixed["4347"]["debt_ticks"])} at 72.45 s cadence.</p>')
    if n==1 and 'candidate' in names:
        r=rows[0]['monitors']['candidate']
        delta=r.get('inactive_minus_export_ticks')
        if delta is not None and delta<0:
            result.append(f'<p class="lead">Your rule first went quiet <b>{seconds(-delta)} s</b> '
                          'before the target package reached stable output.</p>')
    return ''.join(result)


def timeline(motion):
    fields = ('hold_begin_tick','hold_end_tick','machine_pick_tick','held_tick','lifted_tick','export_tick')
    labels = ('Hold begins','Hold ends','Pickup issued','Gripped','Lifted','Stable delivery')
    rows = [[label, *(seconds(motion[k].get(field)) for k in ('reference','case'))]
            for field,label in zip(fields,labels)]
    case = motion['case']
    html = ['<article><h4>Target package</h4>']
    marks = [case.get(k) for k in fields if k!='machine_pick_tick']
    if all(k is not None for k in marks) and marks==sorted(marks) and marks[-1]>marks[0]:
        parts = [(b-a) for a,b in zip(marks,marks[1:])]
        colors = ('#bb5424','#567693','#108780','#17394b')
        names = ('On hold','To grip','To lift','To delivery')
        html.append('<div class="rail" aria-hidden="true">'+''.join(
            f'<i style="background:{c};width:{100*t/sum(parts):.5f}%"></i>' for t,c in zip(parts,colors))+'</div>')
        html.append('<div class="key">'+''.join(
            f'<span><i class="dot" style="background:{color}"></i>{label} · {seconds(t)} s</span>'
            for t,color,label in zip(parts,colors,names))+'</div>')
    html.append(table('Measured milestones in seconds',('Stage','Reference','Case'),rows))
    return ''.join(html)+'</article>'


def details(row, names, opened):
    key = text(row.get('key','Comparison'))
    if row.get('status') != 'verified':
        reason = row.get('reason',row.get('error','See the run record.'))
        return f'<p class="note"><b>{key}</b> · {text(row.get("status"))} · {text(reason)}</p>'
    settings = row.get('settings',{})
    motion = row['motion']
    info = (f'Seed {text(settings.get("seed"))} · {text(settings.get("jobs"))} jobs · '
            f'Target {text(settings.get("delay"))}')
    if motion['case'].get('hold_begin_tick') is None:
        info += ' · No hold'
    else:
        info += f' · Requested hold {text(settings.get("hold"))} s'
    html = [f'<details{" open" if opened else ""}><summary>{key} <span>{info}</span></summary>']
    if row.get('diverged_before_hold'):
        html.append(f'<p class="note">The first occupancy difference occurred at '
                    f'{text(row.get("first_different_s"))} s, before the hold.</p>')
    if row.get('changed_generations'):
        changed = ', '.join(map(str,row['changed_generations']))
        html.append(f'<p class="note">Item mass changed in jobs {text(changed)}. '
                    'These arms have different loads.</p>')
    html.append(timeline(motion))
    windows = []
    for k,label in LABEL.items():
        c = row['calendar'][k]
        w = c['catch_up']
        windows.append([label, len(c['new_misses']), seconds(w['first_clear_tick']),
                        len(w['recurrence_ticks']),seconds(w['first_sustained_clear_tick']),
                        seconds(w['first_following_export_tick']),STATE.get(w['status'],w['status'])])
    html.append(table('Production schedule and actual clearance times in seconds',
                      ('Cadence','New misses','First clear','Returns','Lasting clear','Next on time','Evidence'),windows))
    timing = row.get('timing',{})
    html.append('<p class="small">Paired delivery lag · '+text(LAG.get(timing.get('status'),timing.get('status')))+
                '. This compares the actual exports of matching jobs across arms.</p>')
    interventions = []
    for k in names:
        r = row['monitors'][k]
        birth = 'No new miss' if r['timely'] is None else (
            'Eligible early' if r['timely'] and r['eligible'] else 'Ineligible' if not r['eligible'] else 'No early warning')
        interventions.append([NAMES.get(k,k),seconds(r['strict_start_tick']),seconds(r['first_inactive_tick']),
                              birth,r['false_starts'],*(exact(r['fixed'][t]['silent_ticks']) for t in LABEL)])
    html.append(table('Alarm timing and service exposure',
                      ('Rule','Start (s)','First off (s)','Birth-relative','False starts','Silent · 75 s','Silent · 72.45 s'),
                      interventions))
    checks = []
    for name in names:
        record = [NAMES.get(name,name)]
        for period in LABEL:
            s = row['monitors'][name]['fixed'][period]
            duration = s['follow_alarm_s']
            reason = s['follow_status']
            record.extend([seconds(s['lead_to_first_new_miss_ticks']),
                           f'{duration} / 30' if duration is not None else STATE.get(reason,reason)])
        checks.append(record)
    html.append(table('Lead to first new fixed miss and alarm seconds during matched follow-up',
                      ('Rule','Lead · 75 s','Alarm · 75 s','Lead · 72.45 s','Alarm · 72.45 s'),checks))
    jobs = row.get('jobs')
    if jobs:
        lines = []
        for i,(left,right) in enumerate(zip(jobs['reference'],jobs['case'],strict=True)):
            lines.append([right['body'],seconds(left['export_tick']),seconds(right['birth_tick']),
                          seconds(right['export_tick']),right['observed_due_s'],right['observed_export_s'],
                          *(seconds(row['calendar'][k]['fixed_due_ticks'][i]) for k in LABEL)])
        html.append(table('Job ledger in seconds · All fields after reference delivery describe the case',
                    ('Package','Ref. delivered','Born','Delivered','Relative due','Observed','Due · 75 s','Due · 72.45 s'),
                    lines))
    return ''.join(html)+'</details>'


def render(result: dict) -> str:
    """Render measured outcomes by cohort without assigning scores or ranks."""
    rows = result.get('rows',[])
    overview = result.get('overview',{})
    if set(overview)!={r['cohort'] for r in rows}:
        raise ValueError('Incomplete cohort summary')
    selected = str(result.get('selected_cadence_ticks',''))
    if result.get('selected_cadence_ticks') is None:
        selected = ''
    if selected and selected not in LABEL:
        raise ValueError('Unsupported selected cadence')
    source = {'new_isaac_ros2':'New Isaac Sim and ROS 2 acquisition',
              'recorded_isaac_ros2':'Recorded Isaac Sim and ROS 2 trials'}.get(result.get('source'),'Service diagnostic')
    html = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width,initial-scale=1">',
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">',
            '<title>Robot handoff recovery | PlantArena</title>',f'<style>{CSS}</style></head><body><main>',
            '<header><p class="tag">PlantArena · Robot handoff</p><h1>When does production catch up?</h1>',
            '<p>Releasing a hold lets the arm move again. A stable delivery clears the current job. '
            'A later order tests whether the line can keep its schedule.</p>',
            f'<p>{source} · Development evidence · No formal ranking</p></header>',
            '<nav aria-label="Sections">']
    for i,kind in enumerate(overview):
        html.append(f'<a href="#group{i}">{text(COHORT.get(kind,(kind,""))[0])}</a>')
    html.append('<a href="#method">Definitions</a></nav>')
    if result.get('brief') or result.get('assumptions'):
        html.append(f'<aside><h2>Your request</h2><p>{text(result.get("brief",""))}</p>'
                    f'<p class="small">{text(result.get("assumptions",""))}</p></aside>')
    for i,(kind,summary_data) in enumerate(overview.items()):
        group = [r for r in rows if r['cohort']==kind]
        valid = [r for r in group if r['status']=='verified']
        if len(group)!=summary_data['attempts'] or len(valid)!=summary_data['verified']:
            raise ValueError('Coverage does not match recorded attempts')
        names = order(summary_data.get('rules',{}))
        if valid and (not names or any(set(x['monitors'])!=set(names) for x in valid)):
            raise ValueError('Missing monitor records')
        title, scope = COHORT.get(kind,(kind,''))
        html.append(f'<section id="group{i}"><h2>{text(title)}</h2><p>{text(scope)}</p>'
                    f'<p class="small">{len(valid)} of {count(len(group),"pair")} verified</p>')
        if valid:
            html.append(summary(valid,summary_data,names,selected))
        else:
            html.append('<p>No verified comparison was available.</p>')
        html.append('<h3>Individual records</h3>')
        html.extend(details(r,names,len(group)==1) for r in group)
        html.append('</section>')
    html.append('<section id="method"><h2>Reading the clocks</h2>'
                '<p><b>Timing.</b> Physical records use 60 ticks per second. Decimal seconds are rounded '
                'to three places. Fractions such as 24/60 s retain the exact tick count. A dash marks '
                'an unobserved or inapplicable time.</p>'
                '<p><b>Birth-relative service.</b> Each job has 75 s from its birth. Round the deadline '
                'and stable export up to whole seconds. A new miss means the reference was on time '
                'and the corresponding case job was late.</p>'
                '<p><b>Fixed service.</b> The first job is due at 75 s, then one job every 75 or 72.45 s. '
                'A delivery exactly on its deadline is on time. A return means backlog recurred after '
                'the first clearance. Lasting clearance requires another on-time job and no further '
                'backlog before recording ends. An empty line without this follow-up is right-censored.</p>'
                '<p><b>Paired lag.</b> After a delay above 1 s relative to reference delivery, '
                'two successive exports within ±1 s establish timing recovery. Later deviations are relapses.</p>'
                '<p><b>Detector.</b> Rules see fixture occupancy every second, with the first sample reserved '
                'for initialization. Eligibility uses the original birth-relative check. New alarm counts '
                'pairs with an alert starting at or after hold onset and before stable export. Off means '
                'the first inactive sample after that alert. Lead is the first new fixed deadline minus '
                'this start in seconds.</p>'
                '<p><b>Matched follow-up.</b> Count 30 whole seconds after lasting clearance. '
                'Both arms must remain free of backlog during this window. Missing observations have no score.</p>'
                '</section>')
    if result.get('source_receipt'):
        html.append('<footer>Source receipt SHA-256<br>'+text(result['source_receipt'])+'</footer>')
    return ''.join(html)+'</main></body></html>'
