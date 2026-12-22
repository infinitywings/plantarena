"""Check only the six data pairs for this one operator, without importing PlantArena."""
from decimal import Decimal as D
from pathlib import Path
import csv, hashlib, json

base=Path(__file__).resolve().parent
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
read=lambda f:json.loads(f.read_bytes(),parse_float=D)
pins=dict(scheduled01='f11ae2c6c3ed53c800153e2ebb1b8e001e5292e2a9c566e28bd120f4c73db98c',
          control01='a2dc1fc8be9baffa39acdc2bc6ddef501c4a3940dc4e17f13c4d9d1e6d06c781')
caps={'base':12,'capacity_m3_8':8,'capacity_m3_16':16}
def require(ok,what):
    if not ok:raise ValueError(what)
def check_sensors(root,guest,capacity,case):
    with (root/'boundary.csv').open(newline='')as f:
        meter=list(csv.DictReader(f))
    issued=read(root/'observations.json')
    scores=read(root/'scores.json')
    require(len(meter)==len(issued)==len(scores)==3600,'horizon')
    state=False
    alarms=set()
    delivered=[]
    for t,(r,x,score)in enumerate(zip(meter,issued,scores,strict=True)):
        require(int(r['tick'])==t and D(r['demand_m3_s'])==D('.004137'),'ledger or demand')
        require(int(r['pump'])==int(not(case and 360<=t<1800)),'pump schedule')
        require(x==D(r['storage_m3']),'instrument')
        if x<D('.575')*capacity:state=True
        if x>D('.65')*capacity:state=False
        require(score==[t,t,int(state)],'manual detector')
        if t>=60 and state:alarms.add(t)
        delivered.append(D(r['delivery_m3_s']))
    return alarms, {k:max(D(0),D('.04137')-sum(delivered[k:k+10]))for k in range(60,3600,10)}

result={}
for label,pin in pins.items():
    folder=base/label
    require(sha(folder/'receipt.json')==pin,'pin')
    actual={f.relative_to(folder).as_posix():sha(f)for f in folder.rglob('*')if f.is_file() and f!=folder/'receipt.json'}
    require(actual==read(folder/'receipt.json'),'inventory')
    entry=read(base/('run_'+label)/'stdout.json')
    require(entry==read(base/('review_'+label)/'stdout.json'),'independent reviewer difference')
    cells={r['key']:r for r in entry['cells']}
    require(cells.keys()==caps.keys() and len(entry['cells'])==3,'candidate coverage')
    summary=[]
    for key,capacity in caps.items():
        cell=cells[key]
        study=folder/key/'pair'
        case=label=='scheduled01'
        a,ref=check_sensors(study/'reference',cell,capacity,False)
        b,alt=check_sensors(study/'case',cell,capacity,case)
        require(not a and not sum(ref.values()),'healthy comparison')
        gaps={k:alt[k]-ref[k]for k in ref}
        excess=sum(gaps.values())
        qualifying=[k for k,y in gaps.items()if y>=D('.0001')]
        harmed={s for k in qualifying for s in range(k,k+10)}
        starts=sorted(t for t in b if t-1 not in b)
        require(len(starts)==int(case),'expected alarm schedule')
        if case:
            start=starts[0]
            clear=next(k for k in range(1800,3590,10)if max(gaps[k],gaps[k+10])<D('.0001'))
            require(qualifying==list(range(qualifying[0],clear,10)),'expected single service interval')
            event=[[360,clear,qualifying[0]]]
            lead=qualifying[0]-start
            occupancy=len(b-set(range(360,clear)))
            require(lead>0 and occupancy*50>7080-(clear-360),'timely and excessive occupancy')
        else:
            require(not b and not harmed,'clean')
            event,lead,occupancy=[],None,0
        require(cell['reasons']==(['OCCUPANCY']if case else['NO_EVENTS']) and
                cell['events']==event and cell['arms'][1]['starts']==starts and
                cell['arms'][1]['occupied']==occupancy and cell['arms'][1]['timely']==int(case),'scoring')
        require(cell['service']['qualifying_s']==len(harmed)and cell['service']['active_s']==len(b&harmed),'service')
        require(abs(cell['physical']['excess']-excess)<D('1e-12'),'decimal discrepancy')
        summary.append(dict(capacity_m3=capacity,excess_L=str(1000*excess),starts=starts,
            warning_lead_s=lead,original_reasons=cell['reasons'],occupied_clean_s=occupancy,
            qualifying_s=len(harmed),active_s=len(b&harmed),event=event,
            direct_peak_lps=max(float(a1['direct_peak_lps'])for a1 in cell['numerical'].values()),
            binary_peak_lps=max(float(a1['binary_peak_lps'])for a1 in cell['numerical'].values())))
    result[label]=dict(receipt=pin,cells=summary)
for k in caps:
    for f in ('hydraulic.inp','hydraulic.bin','scores.json','observations.json','boundary.csv'):
        hashes=[sha(base/d/k/'pair'/arm/f)for d,arm in [('scheduled01','reference'),('control01','reference'),('control01','case')]]
        require(len(set(hashes))==1,'reference identity')
report=dict(verified=True,standalone=True,participant_imports=False,submitted_detector=sha(base/'inventory_alarm.py'),
            checked_plan_sha256=sha(base/'plan03.json'),inventories_verified=True,decisions=42480,
            all_meter_and_detector_samples=43200,original_neutral_references_equal=True,
            formal_rank=None,admitted=False,runs=result)
print(json.dumps(report,indent=2))
