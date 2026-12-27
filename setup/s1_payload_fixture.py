"""Reconstruct one measured S1 pickup boundary without re-running upstream production."""
import csv
import gzip
import json
import math
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from setup.s1_local_cases import ROOT, read, write, verify, digest
from sim.materialflow.filling import body_properties

ARCHIVE=ROOT/'outputs/s1_speed_20261213/optimized/campaign/run02/attempt_1'
PINS={
    'manifest.json':'225c607fa2065d4e0e66d221e3e54bde02de3bae7204f8d3ca25e373c23301a0',
    'result.json':'39be3004e6afe3f6be3cb70d72391457eec5b3ce8c0dead22f674d8c6b030f23',
    'liquid_transfer_events.json':'10198d380706e4f06239f82c864c83cc7a86e1e7712caa8d091bee9d89168fa5',
    'native_line/join.json':'057fd015e5eef80312a2c55b56bac996ad5ad247abb98ca3ef557c1ed29860d5',
    'native_line/line_res.csv':'0b122c0511f94cd4f9eff26c38a3e592ec73f4f59d929a444f8c0253379af946',
    'closure_formation.json':'d151c06ae5a57a96fbf7f2bbb5416c0547af77d9087c10c2b4d725c268ee4a1c'
}
UID='A016'
LID='LA015'


def fixture(cases):
    verify(all(digest(ARCHIVE/name)==h for name,h in PINS.items()),'changed upstream archive')
    m=read(ARCHIVE/'manifest.json')
    results=read(ARCHIVE/'result.json')
    packets=[r for r in read(ARCHIVE/'liquid_transfer_events.json')
             if r['actual_receiver']==UID and r['classification']=='physical']
    mass=math.fsum(r['body_received'][0] for r in packets)
    last=max(r['tick'] for r in packets if r['outlet_packet'][0]>1e-10)
    verify(abs(mass-results['contents']['items'][UID][0])<1e-12,'measured fill differs')
    target=read(ARCHIVE/'native_line/join.json')['join_tick']+last//60
    with (ARCHIVE/'native_line/line_res.csv').open(newline='') as f:
        rows=csv.reader(f)
        fields=next(rows)
        row=next(v for i,v in enumerate(rows) if i==target)
        verify(abs(float(row[0])-target/10)<1e-6,'wrong density stamp')
        density=float(row[fields.index('line[1].productDensity')])
    verify(990.<density<1000.,'outside recorded density range')
    package=m['package']
    body_mass,com,inertia=body_properties(package['body_size_m'],package['body_wall_m'],
                                         package['body_tare_kg'],mass,density)
    forms=[e for e in read(ARCHIVE/'closure_formation.json') if e['body']==UID]
    verify(len(forms)==1 and forms[0]['lid']==LID and forms[0]['force_N']==m['capper_plan']['fastener_break_N']
           and not results['physical_retainers']['A'][LID]['broken'],'wrong closure')
    verify(digest(cases/'capper.jsonl.gz')=='76522b4c3de95c206714cea118c9b84a5eb206c5bce95cff7a3f94c4bd85071d',
           'incorrect pickup evidence')
    with gzip.open(cases/'capper.jsonl.gz','rb') as f:
        i,_,s=next(rec for rec in map(json.loads,f) if rec[1]=='PICK_HOVER:A016')
    verify(i==49342 and s['A']['frame']==592104,'unexpected pickup observation')
    sample=s['A']
    verify(sample['geometries'][UID+':'+LID]['seated'],'unseated lid')
    return dict(body_id=UID,lid_id=LID,body=sample['bodies'][UID],lid=sample['lids'][LID],
                body_kg=body_mass,contents_kg=mass,density=density,com_m=com,inertia=inertia,
                lid_kg=package['lid_tare_kg'],prior_gross=results['weigh_claims']['A'][UID],
                fill_tick=last,density_index=target,source_frame=sample['frame'],pins=PINS,
                assumption='Prepared at rest before first physics. Only the archived poses and load properties are used.')


if __name__=='__main__':
    data=fixture(Path(sys.argv[1]))
    write(Path(sys.argv[2]),data)
    print(data['body_kg'],data['density'],data['fill_tick'],data['density_index'])
