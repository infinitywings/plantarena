"""Read three exact native archive slices and reconstruct simultaneous cleaning and collection.

The liquid boundary stops at the two metered heads. No product release,
microbial, sanitation, closed-campaign or dry robot credit is possible.
"""
from pathlib import Path
import argparse
import hashlib
import json
import math
import sys
import zipfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from review_live05_archive import Balance, RecipeWitness, CONTROL, ROOT, EVIDENCE, file_digest, heads
from review_live05_archive import lines, numeric, record_heads, require

OBSERVED=EVIDENCE/'live05'
SHA='51d57af8710140d34a067fd3251f60046e8cf266f39f6be0b5da100928679ade'
MARGIN='6f2401c4ff659277d886bc3df742e20cf6130ae4aabedd3f2e6ab56895ab3b1c'
SHA_END='27c2999fa00d3ec8a8c1f44b06b60436c64ea5c5d1daffa94d34296d099ec8df'
SUFFIX='a2c7679c6d6923cd0d94a9ef91c9b0aba4dafebd9b4cc11b93843300d9d7791e'


def measurements():
    yield from lines()
    path=OBSERVED/'rows40101-45700.zip'
    require(file_digest(path)==SUFFIX,'Raw tail changed')
    with zipfile.ZipFile(path) as z:
        key='rows40101-45700.csv'
        require(z.namelist()==[key] and z.getinfo(key).file_size==53574292,'Unexpected archive')
        with z.open(key) as stream:
            yield from stream


def clean_totals(rows,clean,gate):
    """Every active interval is half-open. Meters at the final point close it."""
    require(clean['complete'] and len(clean['rinses'])==3,'Missing rinse')
    start,stop=round(10*clean['start_s']),round(10*clean['end_s'])
    require(stop>start and stop<gate and all(t in rows for t in range(start,stop+1)),'Missing clean interval')
    first=rows[start]
    last=rows[stop]
    def delta(key,a=start,b=stop):
        return rows[b][key]-rows[a][key]
    windows=[]
    prior=start
    for rinse in clean['rinses']:
        left,right=(round(rinse[k]*10) for k in ('start_s','end_s'))
        require(left==prior and left<right<=stop,'Rinse gap or double count')
        amounts={k:delta(k,left,right) for k in ('water','reactor_in','drain')}
        require(min(amounts.values())>0 and all(abs(amounts[q]-rinse[p])<1e-10 for q,p in
                [('water','water_kg'),('reactor_in','reactor_receipt_kg'),('drain','waste_receipt_kg')]),
                'Wrong rinse receipts')
        windows.append(dict(start_s=left/10,end_s=right/10,**amounts))
        prior=right
    require(prior==stop and clean['hot_s']>=59.5 and abs(delta('drain')-clean['drained_kg'])<1e-10
            and delta('drain')>=10,'Unresolved cleaning sequence')
    require(clean['prior_marker_fraction']>0 and 0<=clean['reactor_heel_fraction']<=
            .1*clean['prior_marker_fraction'],'Retained marker too high')
    # Also retain the tail after the controller declares rinse completion.
    first_fill=next((t for t in range(start,stop) if delta('out',t,t+1)>1e-6),None)
    first_in=next((t for t in range(start,stop) if delta('reactor_in',t,t+1)>1e-6),None)
    require(first_in is not None and first_fill is not None,'Missing observable movements')
    simultaneous=sum(delta('out',t,t+1)>1e-6 and delta('drain',t,t+1)>1e-6 for t in range(start,stop))
    peak=0.
    min_value=first['receiver']
    for t in range(start+1,stop+1):
        z=rows[t]
        # Include both head holdups. The receiver outlet itself is not metered.
        drift=z['receiver']-first['receiver']+delta('out',start,t)-delta('received',start,t)
        peak=max(peak,abs(drift))
        min_value=min(min_value,z['receiver'])
    return dict(start_s=start/10,end_s=stop/10,hot_s=clean['hot_s'],rinses=windows,
                rinse_water_kg=delta('water'),waste_kg=delta('drain'),residual_drain_to_checkpoint_kg=delta('drain',stop,max(rows)),
                remaining_reactor_kg=last['reactor'],reactor_marker_ratio=clean['reactor_heel_fraction']/clean['prior_marker_fraction'],
                buffer_tail_kg=delta('buffer'),buffer_after_first_rinse_flow_kg=delta('buffer',first_in),
                first_rinse_flow_s=first_in/10,first_head_flow_s=first_fill/10,
                received_during_cleaning_kg=delta('received'),gross_discharge_during_cleaning_kg=delta('out'),
                simultaneous_drain_and_discharge_s=simultaneous/10,
                minimum_receiver_and_hoses_kg=min_value,peak_receiver_and_hoses_mass_error_kg=peak)


def audit():
    target=OBSERVED/'live05-prefix07.json'
    margins=OBSERVED/'margin4570.json'
    require(file_digest(target)==SHA and file_digest(margins)==MARGIN,'External checkpoint identity')
    prior=json.loads(target.read_bytes())
    expected=json.loads(margins.read_bytes())
    cfg=(ROOT/'configs/design/recovery_wet_control_v1.json').read_bytes()
    require(hashlib.sha256(cfg.replace(b'\r\n',b'\n')).hexdigest()==CONTROL,'Policy drift')
    config=json.loads(cfg)
    recipe=RecipeWitness(config)
    balance=Balance(config)
    head=heads()
    captured=[{},{}]
    raw=measurements()
    header=next(raw)
    h=hashlib.sha256(header)
    cols=header.decode('ascii').strip().split(',')
    require(len(set(cols))==len(cols)==618,'Wrong contract')
    for t,line in enumerate(raw):
        require(line.endswith(b'\r\n') and len(line)<65536,'Invalid channel row')
        h.update(line)
        z=dict(zip(cols,map(numeric,line.decode('ascii').strip().split(',')),strict=True))
        balance.add(z)
        recipe.add(z)
        record_heads(head,z,t,config['gates']['origin_witness_kg'])
        if t>=36000:
            for i,lane in enumerate(captured,1):
                base=f'wet.line[{i}].'
                lane[t]=dict(water=z[base+'waterFeed.transferredMass'],reactor_in=z[base+'toReactor.transferredMass'],
                     drain=z[base+'toWaste.transferredMass'],reactor=z[base+'reactor.mass'],
                     buffer=z[base+'toBuffer.transferredMass'],received=z[base+'toReceiver.transferredMass'],
                     receiver=math.fsum(z[base+s+'.mass'] for s in ('receiver','fillA','fillB')),
                     out=math.fsum(z[base+s+'.transferredMass'] for s in ('fillA','fillB')))
    require(h.hexdigest()==SHA_END and balance.n==recipe.count==45701,'Unexpected observation grid')
    report=balance.report()
    require(not report['passed'] and {k:report[k] for k in ('failures','peaks','end')}==prior['balance']
            and len(report['failures'])==3,'Energy failure not reproduced')
    require(recipe.join==prior['join_tick']==39028 and head==prior['heads'] and not recipe.errors,
            'Unexpected join or controller behavior')
    runs=[]
    for i,lane in enumerate(recipe.lines):
        require(not lane.faults and lane.phase=='wait' and lane.step==2 and
                lane.cip==prior['lines'][i]['cleaning']==expected['lines'][i]['cleaning'],'Cleaning readback mismatch')
        runs.append(clean_totals(captured[i],lane.cip,10*config['program'][i]['second_charge_not_before_s']))
    return dict(rows=balance.n,native_sha256=SHA_END,balance_passed=False,failures=report['failures'],
                join_tick=recipe.join,lines=runs,completed_grid_replay=True,verified=False,
                whole_testbed_qualified=False,formal_rank=None,admitted=False,
                scope='Controller-defined rinse boundaries only. Movement means more than 1 mg in a 100 ms '
                      'meter interval. Gross collection includes prime and tails. No assay, batch, grade, '
                      'dry custody, recovered-origin receipt at head or terminal production claim.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path)
    opts=parser.parse_args()
    data=audit()
    if opts.output:
        with opts.output.open('x',encoding='utf-8') as target:
            json.dump(data,target,indent=2,allow_nan=False)
            target.write('\n')
    print(json.dumps(dict(rows=data['rows'],cleaned=[v['end_s'] for v in data['lines']],
                          overlap_s=[v['simultaneous_drain_and_discharge_s'] for v in data['lines']],
                          balance_passed=False,admitted=False)))
