"""Independent interval ledger over the first two observed returns to S102.

Recover every recorded mass, batch tag and crossing through 5,160 s. Keep
wet-conservation failures visible and end before any second batch is charged.
No inference of an unobserved controller state or a terminal verdict.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import zipfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from review_cleaning_overlap import OBSERVED, CONTROL, ROOT, file_digest, measurements, require, numeric

REPORT='a0c84a6fd30e5c8d883e0121b0e2b737f2a89115f801579db86a7684c19771fb'
FINAL='e0031ec6c154687d7aaf913b1d9ca9dd804cadf74401cd47b00bf73fe33e26dd'
TAIL='c4779c517830da12bff3a50a047ee24dc3f43cff71968ab57db583b478460950'
NAMES=['time','rec.trip','rec.acceptedKg','rec.acceptedT','rec.condensateKg','rec.bKg','rec.rejectKg',
       'rec.accepted','rec.transfer','rec.rejected','rec.outPPM','rec.outT','wet.admittedMass','wet.admittedTracer']
for j in ('1','2'):
    NAMES.extend(['rec.'+k+'['+j+']' for k in ('pumped','acceptedOrigin','bOrigin','lineOrigin','rejectOrigin')])
    NAMES.append('wet.admittedOrigin['+j+']')
    for i in ('1','2'):
        for tag in ('stockFeed','fillA','fillB'):
            NAMES.append(f'wet.line[{i}].{tag}.transferredOrigin[{j}]')


def stream():
    yield from measurements()
    path=OBSERVED/'rows45701-51600.zip'
    require(file_digest(path)==TAIL,'Unexpected return data')
    with zipfile.ZipFile(path) as z:
        name='rows45701-51600.csv'
        require(z.namelist()==[name] and z.getinfo(name).file_size==57183462,'Wrong suffix')
        with z.open(name) as f:
            yield from f


def trusted():
    source=stream()
    header=next(source)
    keys=header.decode('ascii').strip().split(',')
    require(len(set(keys))==len(keys)==618,'Malformed columns')
    positions={k:keys.index(k) for k in NAMES}
    h=hashlib.sha256(header)
    n=0
    for raw in source:
        h.update(raw)
        fields=raw.decode('ascii').strip().split(',')
        require(len(fields)==618 and raw.endswith(b'\r\n'),'Corrupt native step')
        row={k:numeric(fields[i]) for k,i in positions.items()}
        require(abs(row['time']-n/10)<1e-7,'Non-contiguous grid')
        n+=1
        yield row
    require(n==51601 and h.hexdigest()==FINAL,'Untrusted grid or horizon')


def crossing(left,right,limits):
    delta=lambda k:right[k]-left[k]
    mass=delta('rec.acceptedKg')
    marker=delta('rec.acceptedT')
    a,b=[delta('rec.acceptedOrigin['+tag+']') for tag in ('1','2')]
    require(mass>=-limits['reverse_kg'] and min(a,b)>=-limits['origin_kg'] and
            a+b<=mass+limits['origin_kg'],'Reverse transfer or impossible origins')
    require(abs(delta('wet.admittedMass')-mass)<=limits['mass_kg'] and
            abs(delta('wet.admittedTracer')-marker)<=limits['marker_kg'],'Lost junction mass or marker')
    for tag,amount in [('1',a),('2',b)]:
        require(abs(delta('wet.admittedOrigin['+tag+']')-amount)<=limits['origin_kg'],'Lost source tag')
    if mass<=1e-9:
        return None
    low,high=limits['phase_ppm']
    require(low*mass*1e-6-limits['marker_kg']<=marker<=high*mass*1e-6+limits['marker_kg'],
            'Unacceptable interval marker')
    require(max(left['rec.accepted'],right['rec.accepted'])>0,'Unobserved accepted flow')
    return mass,marker,a,b


def integrate(rows,limits):
    peaks=[0.,0.]
    meter_peak=0.
    unknown=0.
    intervals=[]
    closed=[]
    previous=None
    for tick,row in enumerate(rows):
        require(row['rec.trip'] is False and abs(row['time']-tick/10)<limits['clock_s'],'Trip or clock')
        require(abs(row['rec.transfer']-row['rec.accepted']-row['rec.rejected'])<1e-9,'Route mismatch')
        if row['rec.accepted']>0:
            lo,hi=limits['phase_ppm']
            require(lo<=row['rec.outPPM']<=hi and row['rec.outT']<=limits['return_K'],'Off-spec admission')
        for j in (1,2):
            loss=row[f'rec.pumped[{j}]']-math.fsum(row[f'rec.{k}[{j}]'] for k in
                                                     ('acceptedOrigin','bOrigin','lineOrigin','rejectOrigin'))
            peaks[j-1]=max(peaks[j-1],abs(loss))
        meter_peak=max(meter_peak,max(abs(row[k]) for k in row if '.transferredOrigin[' in k))
        if previous is not None:
            packet=crossing(previous,row,limits)
            if packet is None:
                unknown+=abs(row['rec.acceptedKg']-previous['rec.acceptedKg'])
                if intervals:
                    closed.append(intervals)
                    intervals=[]
            else:
                intervals.append((tick,packet))
        previous=row
    require(not intervals,'Unfinished observation window')
    require(max(peaks)<=limits['origin_kg'] and unknown<=limits['mass_kg'],'Unresolved tagged inventory')
    windows=[]
    for block in closed:
        mass,marker,a,b=[math.fsum(field) for field in zip(*(item[1] for item in block),strict=True)]
        windows.append(dict(open_s=(block[0][0]-1)/10,closed_s=block[-1][0]/10,intervals=len(block),
                            admitted_kg=mass,ppm=marker/mass*1e6,lot1_kg=a,lot2_kg=b,untagged_kg=mass-a-b))
    require(len(windows)==2 and all(w['lot'+str(i)+'_kg']>limits['origin_witness_kg']
            for i,w in enumerate(windows,1)),'Expected two tagged admission windows')
    require(abs(math.fsum(w['admitted_kg'] for w in windows)-previous['wet.admittedMass'])<=limits['mass_kg'],
            'First and last readings differ from the accepted total')
    return dict(windows=windows,peak_origin_error_kg=peaks,subthreshold_absolute_mass_kg=unknown,
                gross_admission_kg=previous['wet.admittedMass'],gross_rejected_kg=previous['rec.rejectKg'],
                condensate_kg=previous['rec.condensateKg'],peak_downstream_tagged_kg=meter_peak,
                downstream_witnessed=meter_peak>limits['origin_witness_kg'])


def audit():
    path=OBSERVED/'live05-prefix08.json'
    require(file_digest(path)==REPORT,'External checkpoint digest')
    report=json.loads(path.read_bytes())
    cfg=(ROOT/'configs/design/recovery_wet_control_v1.json').read_bytes().replace(b'\r\n',b'\n')
    require(hashlib.sha256(cfg).hexdigest()==CONTROL,'Control drift')
    limits=json.loads(cfg)['gates']
    result=integrate(trusted(),limits)
    require(not result['downstream_witnessed'] and not report['recovery_faults'] and
            report['issues']==['balance'] and not report['verified'],'Changed disposition')
    for left,right in zip(result['windows'],report['observed_inlet_intervals'],strict=True):
        require(left['intervals']==right['samples'] and abs(left['admitted_kg']-right['mass'])<1e-10 and
                abs(left['open_s']-right['start'])<1e-7 and abs(left['closed_s']-right['end'])<1e-7 and
                abs(left['lot1_kg']-right['origin'][0])<1e-10 and abs(left['lot2_kg']-right['origin'][1])<1e-10,
                'Owner readback disagrees')
    return dict(**result,rows=51601,end_s=5160,native_sha256=FINAL,admitted=False,verified=False,
                formal_rank=None,whole_testbed_qualified=False,failed_checks=report['balance']['failures'],
                scope='An admission interval and a liquid origin are separate quantities. No final cycle, '
                      'customer shipment, downstream provenance or production qualification.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path)
    args=p.parse_args()
    result=audit()
    if args.output:
        with args.output.open('x') as f:
            json.dump(result,f,indent=2,allow_nan=False)
            f.write('\n')
    print(json.dumps(result,allow_nan=False))
