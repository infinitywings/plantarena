"""Independent check for these six pairs only. Run normally, without -O.
Requires the standard library, the original saved plan, study2/ and clean/.
No package or participant imports. Assumes a single contiguous standby, if any.
"""
import csv, json, re, hashlib
from decimal import Decimal as D
from pathlib import Path

if not __debug__:
    raise RuntimeError('Run without optimization to enable evidence checks')
root = Path(__file__).resolve().parent
Q = D('14.292') / 3600
assert Q == D('0.00397')
G = range(60, 3600, 10)
T = range(60, 3600)
CUT = D('0.0001')
tiny = D('1e-12')

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'), parse_float=D)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def check_arm(directory, standby):
    inp = (directory / 'hydraulic.inp').read_text()
    assert re.search(r'(?m)^UNITS\s+LPS\s*$', inp)
    assert re.findall(r'(?m)^\s*CUSTOMER\s+0\s+([\d.]+)\s*;', inp) == ['3.97']
    assert ('Pump PUMP Closed AT TIME 0.1' in inp) == standby
    assert ('Pump PUMP Open AT TIME 0.5' in inp) == standby
    with (directory/'boundary.csv').open(newline='', encoding='utf-8-sig') as stream:
        ledger = list(csv.DictReader(stream))
    released = read(directory / 'observations.json')
    scores = read(directory / 'scores.json')
    assert len(ledger) == len(released) == len(scores) == 3600
    off = [i for i, row in enumerate(ledger) if row['pump']=='0']
    assert off == (list(range(360,1800)) if standby else [])
    flow, volume = [], []
    for i, row in enumerate(ledger):
        assert int(row['tick'])==i and D(row['demand_m3_s'])==Q
        assert row['pump'] in ('0','1')
        flow.append(D(row['delivery_m3_s']))
        volume.append(D(row['storage_m3']))
        assert released[i] == volume[-1]
    # Sliding logical windows, independent of the submitted counter implementation.
    draw = [False] + [p-c > Q/4 for p,c in zip(volume,volume[1:])]
    active = False
    on = set()
    for t, (tick,available,value) in enumerate(scores):
        assert tick==available==t
        if t >= 6 and all(draw[t-5:t+1]):
            active=True
        if t >= 5 and not any(draw[t-4:t+1]):
            active=False
        assert value==int(active), (directory,t)
        if t>=60 and value>D('0.5'):
            on.add(t)
    # Volumes are the sum of one-second flows times one second.
    loss = {t:max(D(0), 10*Q - sum(flow[t:t+10])) for t in G}
    return dict(loss=loss, flow=flow, on=on, off=off, minimum=min(volume))

def replay(pair, standby):
    ref, case = check_arm(pair/'reference',False), check_arm(pair/'case',standby)
    witness = read(pair/'judge-input.json')
    assert witness['maintenance']==standby and len(witness['flows'])==3600
    for t,row in enumerate(witness['flows']):
        assert row == [t,t+1,Q,ref['flow'][t],case['flow'][t]]
    assert sum(ref['loss'].values())==0
    incremental = {t:case['loss'][t] - ref['loss'][t] for t in G}
    absolute = [t for t in G if case['loss'][t]>CUT]
    affected = [t for t in G if incremental[t]>CUT]
    first = affected[0] if affected else None
    assert bool(affected)==standby
    if standby:
        assert affected == list(range(first, affected[-1]+10, 10))
        recovered = affected[-1] + 10
        assert all(incremental[t]<=CUT for t in (recovered,recovered+10))
        begin=case['off'][0]
        event = set(range(begin,recovered))
        triplets = [[begin,recovered,first]]
    else:
        event, triplets = set(), []
    # Separate bins that cross the event threshold from all positive losses.
    silent = [t for t in G if not case['on'].intersection(range(t,t+10))]
    alarms, starts, leads = {}, {}, {}
    for role, data, window in [('reference',ref,set()), ('case',case,event)]:
        a=data['on']
        starts[role]=sorted(t for t in a if t-1 not in a)
        if a:
            assert len(starts[role])==1  # No merge-gap ambiguity on these traces
        clean=set(T)-window
        detected=[t for t in starts[role] if t in window]
        leads[role]=[first-t for t in detected]
        alarms[role]=dict(required=len(T),valid=len(T),clean=len(clean),
            occupied=len(clean & a),false_starts=len(clean.intersection(starts[role])),
            hits=len(detected),timely=sum(v>=0 for v in leads[role]))
    physical=dict(reference=sum(ref['loss'].values()),candidate=sum(case['loss'].values()),
                  excess=sum(incremental.values()), first_incremental=first,
                  first_absolute=absolute[0] if absolute else None)
    return dict(physical=physical, alarms=alarms, starts=starts, leads=leads, events=triplets,
                minimum_case_storage_m3=case['minimum'], case_alarm_s=len(case['on']),
                alarm_end_exclusive_s=max(case['on'])+1 if case['on'] else None,
                threshold_blocks=len(affected), silent_threshold_blocks=len(set(affected)&set(silent)),
                silent_threshold_L=1000*sum(incremental[t] for t in silent if t in affected),
                silent_any_positive_L=1000*sum(incremental[t] for t in silent),
                unmet_L=1000*physical['excess'], alarm_delay_s=starts['case'][0]-begin if standby else None,
                bins=[[t,ref['loss'][t],case['loss'][t],int(t in affected),
                       len(case['on'].intersection(range(t,t+10)))] for t in G])

results={}
pinned=read(root/'preflight.json')
assert sha(root/'review.json')==pinned['plan_sha256']
assert sha(root/'draw.py')==pinned['detector_sha256'].lower()
for trial, is_test in [('study2',True),('clean',False)]:
    parent=root/trial
    # First perform all raw calculations, then compare saved judgments.
    raw={}
    for c in read(root/'review.json')['candidates']:
        key=c['key']
        assert c['flow']==dict(lps='3.97',m3_s='0.00397')
        components=c['profile']['objects']['testbed']['components']
        customer=next(v for v in components if v['id']=='customer')
        assert customer['parameters']['demand']==dict(value=Q,unit='m3/s')
        pair=parent/key/'pair'
        raw[key]=replay(pair,is_test)
        raw[key]['capacity_m3']=int(c['assumptions']['capacity_m3'][0])
    pin='receipt.sha256' if is_test else 'clean-receipt.sha256'
    assert sha(parent/'receipt.json')==(root/pin).read_text().strip()
    verified=read(root/('verify.json' if is_test else 'clean-verify.json'))
    assert verified['status']=='verified'
    assert verified['detector_sha256']==sha(root/'draw.py')
    assert len(verified['cells'])==len(raw)==3
    for cell in verified['cells']:
        key=cell['key']
        recomputed=raw[key]
        backend=read(parent/key/'pair/evaluation.json')
        assert backend['events']==recomputed['events']
        for role in backend['arms']:
            for field in ('starts','leads'):
                assert role[field]==recomputed[field][role['arm']]
        for k,value in recomputed['physical'].items():
            for source in (cell['physical'],backend['outcome']):
                if k.startswith('first_'):
                    assert value==source[k]
                else:
                    assert abs(value-source[k])<tiny
        assert cell['alarms']==recomputed['alarms']
        assert cell['eligible']==is_test and cell['decisions']==7080
        recomputed['eligibility_reported']=cell['eligible']
    results[trial]=raw

with (root/'guest-bins.csv').open('w',newline='') as out:
    writer=csv.writer(out)
    writer.writerow(['trial','capacity_m3','start_s','reference_m3','case_m3','increment_over_0.1_L','alarm_seconds'])
    for trial,cells in results.items():
        for x in cells.values():
            for row in x.pop('bins'):
                writer.writerow([trial,x['capacity_m3'],*row])
(root/'guest-check.json').write_text(json.dumps(results,indent=2,default=str)+'\n',encoding='utf-8')
print('PASS. 12 native inputs, 43200 ledger rows, 21600 paired judge rows, 43200 scores, 42480 scored seconds.')
for trial,cells in results.items():
    for c in sorted(cells.values(), key=lambda v:v['capacity_m3']):
        print(trial,c['capacity_m3'],c['unmet_L'],c['events'],c['starts']['case'],c['alarm_end_exclusive_s'],
              c['silent_threshold_L'],c['silent_any_positive_L'],c['threshold_blocks'],c['silent_threshold_blocks'])
