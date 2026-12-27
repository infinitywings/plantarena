"""Independent study reconstruction from two immutable bridge matrices. No application imports."""
import argparse
import csv
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import struct


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT/'docs/evidence/plantarena-bridge-20261222'
TRIALS = ROOT/'outputs/plantarena_bridge_20261222'
OLD = ROOT/'outputs/plantarena_checked_20261222'
PINS = [
    ('df9dab37d6e4170fe9728c2bfcaa727b47c94380f7ddecb09f08cc55cdb21d0a',
     '5ab294f85e2c634af5504d0fbf9dd116a3f68b1fca4529835469733edde8ab32'),
    ('32801f310fbb094688a9345937cbad8f9a9ed52adbb3450e67b0286c9b0c9b51',
     '3a947f4036964ddbfe52cf79ce1ee7a74cda4e7a22eed3194968b35fd254be77')]
PRIOR = dict(unknown=('campaign01/unspecified','b63eea1de6399a31b7a100012a2d9cde0ff9b62563b30c0b20f2b65fa6d38cc1'),
             translated=('check_user/scheduled01','f11ae2c6c3ed53c800153e2ebb1b8e001e5292e2a9c566e28bd120f4c73db98c'),
             neutral=('check_user/control01','a2dc1fc8be9baffa39acdc2bc6ddef501c4a3940dc4e17f13c4d9d1e6d06c781'))
ARMS = ('reference', 'case')
JOINS = ('downstream', 'upstream')
NATIVE = ('hydraulic.inp', 'hydraulic.bin', 'boundary.csv', 'observations.json')
MONITOR = 'ffc32f1698040c6478f4a9615908af004d3727a3755260ffd8f51fb13402a298'
OPERATOR = '7767cd5393ea9b550a4825089f660bb3afcc8d46faed683c46250eae61293609'


def require(condition, label):
    if not condition:
        raise ValueError(label)


def sha(file):
    with file.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read(file):
    return json.loads(file.read_bytes())


def receipt(root, pin):
    require(sha(root/'receipt.json') == pin, 'Receipt pin')
    files = {f.relative_to(root).as_posix():sha(f) for f in root.rglob('*')
             if f.is_file() and f != root/'receipt.json'}
    require(files == read(root/'receipt.json'), 'Inventory')
    return files


def wet(folder, join, capacity, demand, operator, score):
    raw = (folder/'hydraulic.bin').read_bytes()
    require(struct.unpack_from('<i', raw, 1368)[0] == (2 if join == 'downstream' else 1),
            'Wrong reserve incidence')
    rows = list(struct.iter_unpack('<84f', memoryview(raw)[1556:-28]))
    require(len(rows) == 3601, 'Native horizon')
    reserve = [v[30] for v in rows[:-1]]
    reverse = [(i, k, r[28+k]) for i,r in enumerate(rows) for k in (2,3,5,6) if r[28+k] < -1e-5]
    stock = [r[20]*capacity/4 for r in rows[:-1]]
    require(stock == read(folder/'observations.json'), 'Raw stock release')
    with (folder/'boundary.csv').open(newline='') as f:
        meters = list(csv.DictReader(f))
    require(len(meters) == 3600 and all(int(row['tick']) == i and float(row['storage_m3']) == stock[i]
            and Decimal(row['demand_m3_s']) == demand for i, row in enumerate(meters)), 'Ledger release')
    service = [Decimal(r['delivery_m3_s']) for r in meters]
    require(score == (folder/'scores.json').exists(), 'Missing decisions or leakage into a withheld pair')
    active = False
    predictions = []
    for t, v in enumerate(stock):
        if operator:
            if v < capacity*.575:
                active = True
            if v > capacity*.65:
                active = False
        else:
            active = t >= 30 and stock[t-30]-v > capacity*.005
        predictions.append(int(active))
    if score:
        require(read(folder/'scores.json') == [[t,t,v] for t,v in enumerate(predictions)], 'Detector mismatch')
    bins = [max(Decimal(0), 10*demand-sum(service[i:i+10])) for i in range(60,3600,10)]
    return dict(stock=stock, decisions=predictions if score else None, reserve=math.fsum(reserve),
                after=math.fsum(reserve[1800:]), reverse=reverse, bins=bins, service=service)


def consequence(row, traces):
    a, b = traces
    result = dict(key=row['key'], join=row['join'], status=row['status'],
                  reserve_L=b['reserve'], reserve_from_1800_L=b['after'], reverse=b['reverse'],
                  decisions=row['decisions'], eligible=row['eligible'], reasons=row['reasons'])
    require(not a['reverse'], 'Unexpected reference reversal')
    if row['status'] == 'withheld':
        require(row['decisions'] == 0 and b['reverse'] and 'physical' not in row, 'Withheld claim')
        return result
    require(row['status'] == 'verified' and not b['reverse'] and row['decisions'] == 7080, 'Admission')
    extra = [y-x for x,y in zip(a['bins'], b['bins'], strict=True)]
    secs = [s for i, x in enumerate(extra) if x >= Decimal('.0001') for s in range(60+i*10,70+i*10)]
    inactive = sum(1-b['decisions'][t] for t in secs)
    signed = float(sum(extra)*1000)
    svc = row['service']
    require(abs(svc['signed_excess_L']-signed) < 1e-7 and (len(secs),inactive) ==
            (svc['qualifying_s'], svc['silent_s']), 'Service and coverage')
    require(svc['first_incremental_bin_s'] == (secs[0] if secs else None), 'Onset')
    return dict(result, signed_extra_L=signed, silent_s=inactive, qualifying_s=len(secs),
                recovery=svc['recovery_state'], warning=svc['warning']['classification'])


def neutral_check(left, right, capacity, operator):
    if left['reserve'] or right['reserve']:
        return None
    max_stock = max(abs(a-b) for a,b in zip(left['stock'],right['stock'],strict=True))
    max_flow = max(abs(a-b) for a,b in zip(left['service'],right['service'],strict=True))
    require(max_stock <= 2e-5 and max_flow <= Decimal('1e-6'), 'Inactive reserve equivalence')
    out = dict(max_stock_delta_m3=max_stock, max_flow_delta_m3_s=float(max_flow), changes=None)
    if left['decisions'] is None or right['decisions'] is None:
        return out
    changed = [i for i in range(60,3600) if left['decisions'][i] != right['decisions'][i]]
    out['changes'] = changed
    if changed and not operator:
        margins = [[(arm['stock'][t-30]-arm['stock'][t]-.005*capacity)*1e6 for arm in (left,right)]
                   for t in changed]
        require(all(min(pair) <= 0 < max(pair) for pair in margins), 'Threshold mismatch')
        out.update(drop_threshold_L=5*capacity, margin_mL=margins,
                   positive_seconds=[sum(x['decisions'][60:]) for x in (left,right)])
    return out


def review():
    previous = {k:receipt(OLD/p,h) for k,(p,h) in PRIOR.items()}
    studies = []
    for idx, (h,g) in enumerate(PINS):
        prefix = 'repeat-' if idx else ''
        root = TRIALS/f'comparison0{idx+1}'
        require(sha(EVIDENCE/(prefix+'protocol.json')) == sha(root/'protocol.json') == h and
                sha(EVIDENCE/(prefix+'outcomes.json')) == g, 'Protocol or outcome pin')
        protocol = read(root/'protocol.json')
        outcomes = read(EVIDENCE/(prefix+'outcomes.json'))
        studies.append({})
        for job in protocol['cases']:
            key = job['key']
            folder = root/key
            files = receipt(folder,outcomes[key]['receipt_sha256'])
            require(sha(folder/'plan.json') == job['plan_sha256'] and outcomes[key]['verified_offline'],
                    'Unreviewed plan or unsupported verification')
            result = read(folder/'results.json')
            require(len(result['cells']) == job['pairs'] and result['admitted'] is False and
                    result['formal_rank'] is None and result['detector_sha256'] == (
                        OPERATOR if job.get('operator') else MONITOR), 'Unexpected scope')
            studies[idx][key] = (result,files)
    rows, checks = [], []
    repeated = historic = 0
    for key, (result,files) in studies[1].items():
        old, first = studies[0][key]
        require([x['status'] for x in result['cells']] == [x['status'] for x in old['cells']], 'Changed status')
        if key == 'robot':
            r, = result['cells']
            require(result['source'] == 'archived_isaac_ros2' and r['decisions'] == 618, 'Replay')
            late = []
            for arm in ARMS:
                path = f'handoff/robot/study/base/pair/{arm}/'
                for name in ('observations.json','scores.json','robot-witness.json'):
                    require(files[path+name] == first[path+name], 'Robot repeat')
                witness = read(root/key/path/'robot-witness.json')
                late.append(sum(q['observed_export']>q['due'] for q in witness['receipts']))
            require(late == [0,1] and r['physical']['excess'] == 1, 'Witness late count')
            continue
        pairs = {}
        for row, before in zip(result['cells'], old['cells'], strict=True):
            tag, join = row['key'], row['join']
            require(all(row.get(f)==before.get(f) for f in ('key','join','eligible','physical','service')),
                    'Changed condition or outcome')
            if row['status'] == 'withheld':
                require(row['reasons']['case'] == dict(producer=['BACKFLOW'],reader=['BACKFLOW']) and
                        before['reasons']['case'] == dict(producer=[],reader=['BACKFLOW']), 'Independent veto')
            path = root/key/join/tag/'pair'
            approved = read(path/'approved-profile.json')['objects']['testbed']
            params = {p['id']:p['parameters'] for p in approved['components']}
            cap = params['receiver']['capacity']['value']
            demand = Decimal(str(params['customer']['demand']['value']))
            traces = []
            for arm in ARMS:
                for name in (*NATIVE, 'observed.csv', *(['scores.json'] if row['decisions'] else [])):
                    f = f'{tag}/pair/{arm}/{name}'
                    require(files[join+'/'+f] == first[join+'/'+f], 'Changed raw result '+key+'/'+join+'/'+f)
                    repeated += 1
                    if key in previous and join=='downstream' and name != 'observed.csv':
                        require(previous[key][f] == files[join+'/'+f], 'Changed prior baseline '+key+'/'+f)
                        historic += 1
                traces.append(wet(path/arm,join,cap,demand,key in ('translated','neutral'),row['decisions']>0))
            rows.append(dict(consequence(row,traces),study=key))
            pairs.setdefault(tag,{})[join] = (cap,traces)
        for tag, pair in pairs.items():
            (cap, left),(cap2,right) = [pair[j] for j in JOINS]
            require(cap==cap2, 'Unpaired capacity')
            for arm,a,z in zip(ARMS,left,right,strict=True):
                report = neutral_check(a,z,cap,key in ('translated','neutral'))
                if report:
                    checks.append(dict(report,study=key,key=tag,arm=arm))
    require(len(rows)==28 and historic==110 and repeated==334, 'Missing comparison')
    return dict(version=1,reader=sha(Path(__file__)),cases=rows,controls=checks,prior_exact_files=historic,
                repeat_exact_files=repeated,water_decisions=sum(r['decisions'] for r in rows),
                robot_witness_late=late,robot_decisions=618,formal_rank=None,admitted=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    report=review()
    with args.output.open('x',encoding='utf-8',newline='\n') as f:
        json.dump(report,f,allow_nan=False,indent=2)
        f.write('\n')
    print(report['water_decisions'],len(report['controls']),report['prior_exact_files'],report['repeat_exact_files'])
