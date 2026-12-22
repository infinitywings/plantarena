"""Offline presentation of independently checked elevated supply episodes."""
from . import family_report as common

text=common.text
amount=common.amount


def label(spec):
    if spec['layout']=='trunk':
        return 'Shared main · 2 taps'
    return 'Direct · '+str(spec['outlets'])+(' tap' if spec['outlets']==1 else ' taps')


def diagram(items):
    layouts=sorted({(r['spec']['layout'],r['spec']['outlets']) for r in items})
    height=len(layouts)*116+30
    parts=[f'<figure class="map"><div class="plot" tabindex="0" role="region" aria-label="Hydraulic paths">'
           f'<svg viewBox="0 0 960 {height}" role="img" aria-labelledby="paths">'
           '<title id="paths">Separate configurations of the elevated delivery system</title>'
           '<defs><marker id="arrow" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">'
           '<path d="M0 0L6 3L0 6Z" fill="#007769"/></marker></defs>']
    def pipe(d):
        parts.append(f'<path d="{d}" fill="none" stroke="#007769" stroke-width="3" marker-end="url(#arrow)"/>')
    def node(x,y,width,desc):
        parts.append(f'<rect x="{x}" y="{y-18}" width="{width}" height="36" rx="5" fill="#edf5f7" stroke="#7798a8"/>'
                     f'<text class="node" x="{x+width/2}" y="{y+5}" text-anchor="middle">{desc}</text>')
    for i,(layout,count) in enumerate(layouts):
        y=i*116+65
        node(8,y,87,'Source')
        pipe(f'M95 {y}h39')
        node(136,y,81,'Pump')
        pipe(f'M217 {y}h39')
        node(258,y,110,'Resistance')
        pipe(f'M368 {y}h43')
        parts.append(f'<path d="M413 {y-37}v72h100v-72" stroke="#244762" stroke-width="3" fill="none"/>'
                     f'<rect x="415" y="{y-19}" width="96" height="52" fill="#b3ece4"/>'
                     f'<text class="node" x="463" y="{y+5}" text-anchor="middle">Tank</text>'
                     f'<path d="M423 {y+37}v11m80 0v-11" stroke="#244762" stroke-width="4"/>')
        if layout=='trunk':
            pipe(f'M513 {y}h75')
            node(590,y,131,'45 m main')
            x=721
        else:
            x=513
            parts.append(f'<text x="652" y="{y-6}" text-anchor="middle">Direct service</text>')
        for j in range(count):
            end=y if count==1 else y+(-29 if j==0 else 29)
            pipe(f'M{x} {y} H766 V{end} H824')
            node(826,end,108,'Outlet '+str(j+1))
        if i+1<len(layouts):
            parts.append(f'<path class="grid" d="M8 {y+58}h932"/>')
    parts.append('</svg></div><figcaption>Each row represents an alternative network. All water passes through '
                 'storage. Elevation provides the outlet pressure. The main adds resistance before the split. '
                 'The filter represents head loss only.</figcaption></figure>')
    return ''.join(parts)


def render(summary):
    rows=summary['rows'][:summary['primary']]
    ok=[r for r in rows if r['status']=='verified']
    effects=[r for r in ok if r['onset_s'] is not None]
    recovered=sum(r['recovery_s'] is not None for r in effects)
    cards=[(f'{len(ok)} / {len(rows)}','Physical checks'),(len(effects),'Shortage observed'),
           (recovered,'Recovered in one hour'),(len(rows)-len(ok),'Unscored')]
    stats=''.join(f'<div><b>{n}</b>{tag}</div>' for n,tag in cards)
    parts=[f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>Elevated water delivery · PlantArena</title><style>{common.CSS}</style></head>
<body><header><div><p class="kicker">PlantArena &nbsp; / &nbsp; Service study</p>
<h1>Elevated water delivery</h1><p>What happens at the taps when the supply pump stops for 24 minutes?</p>
<div class="stats">{stats}</div></div></header><main>
<nav><a href="#design">Design</a><a href="#results">Shortage</a><a href="#alarms">Alarms</a>
<a href="#traces">Traces</a><a href="#scope">Evidence</a></nav>
<section id="design"><h2>Service request</h2><p class="brief">{text(summary['brief'])}</p>
{diagram(rows)}<details><summary>Assumptions and limits</summary>{common.notes(summary['assumptions'])}</details>
</section><section id="results"><h2>Shortage and recovery</h2>
<p>A pump pause begins at 360 s. Restart is scheduled for 1,800 s. The tank initially holds 75% of its capacity.
Each user receives an equal share of the requested rate. Actual delivery depends on pressure.</p>"""]
    body=[]
    for r in rows:
        s=r['spec']
        base=[text(r['id']),label(s),f"{text(s['demand_lps'])} L/s · {s['capacity_m3']:g} m³"]
        if r['status']=='verified':
            body.append(base+[amount(r['reference_l']),amount(r['case_l']),amount(r['excess_l']),
                              '—' if r['onset_s'] is None else str(r['onset_s'])+' s',common.recovery(r)])
        else:
            body.append(base+['—','—','—',text(r['status']),common.reasons(r)])
    parts.append(common.table('One matched reference and case per layout',
                              ('Pair','Path','Demand and tank','Normal (L)','Standby (L)','Extra (L)','Onset','Recovery'),body))
    parts.append('<p class="note">The first 60 seconds are warm-up. Positive unmet volumes are counted per outlet '
                 'over each 10-second bin. An extra 0.1 L qualifies. Recovery begins at the first of two '
                 'consecutive clear bins after restart. Unconfirmed recovery is censored at one hour.</p></section>')
    parts.append('<section id="alarms"><h2>Alarm performance</h2>')
    if ok:
        parts.append(common.monitor_table(ok,summary['roster']))
        parts.append('<p class="note">Both counts early warnings that also passed the clean burden limits. '
                     'Silent time measures missing alarm coverage during qualifying shortage. '
                     'The two constant controls expose trivial behavior.</p>')
    else:
        parts.append('<p>No scored pairs.</p>')
    parts.append('</section><section id="traces"><h2>Paired histories</h2>')
    for j,row in enumerate(ok):
        parts.append('<details'+(' open' if not j else '')+'><summary>'+text(row['id'])+' · '+
                     label(row['spec'])+'</summary>'+common.materials(row)+common.chart(row,j)+
                     common.monitor_table([row],summary['roster'],True)+'</details>')
    parts.append('</section></main><footer id="scope"><h2>Evidence limits</h2><p>Local hydraulic development. '
                 'The diagnostic engine is modified. No water quality, field calibration or ranking claim. '
                 'Sensor input is stored volume only. Repetition controls are excluded from the primary counts.</p>'
                 '<p>Plan SHA-256<br><code>'+text(summary['plan_sha256'])+'</code></p></footer></body></html>')
    return ''.join(parts)
