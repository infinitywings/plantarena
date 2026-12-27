"""Restore both instrument streams and compare them to the original solver outputs.

This offline reader needs the standard library only. The complete launch and
native event journal are reviewed on the acquisition host by audit_recovered_plant.
"""
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import sys
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(HERE))
from recovered_balance import Balance

DATA=ROOT/'docs/evidence/plantarena-recovery-20261222/joint'
ZIP='647fa850c274916dc1e40f0d968b5abaad1a1076ec0bdfb96d00aaaee136ec47'
PINS=('1bbb61cfbfa6e18f9dc9b095eb100ae41b05107e606b405963b2c109d771f364',
      'bc562d558a14ab4b4538b54c0b8499fd046401481fe0cc94fea66aae5af9c9bd')
PROTOCOL='04a8a9dc06316a85e4a6c494e2d0356adc510987de97cfb2bdecce9dcb3d089c'
CONTRACT='7911b32811d0a6aa2c623e021117497bf15546c02d2385af0aa4c2fc315d8988'


def check(ok, why):
    if not ok:
        raise ValueError(why)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def document(path,pin):
    raw=path.read_bytes()
    if sha(raw)!=pin:
        raw=raw.replace(b'\r\n',b'\n')
    check(sha(raw)==pin,'Different '+path.name)
    return json.loads(raw)


def restore(contents, receipts):
    header,opening,rest=contents['native.csv'].split(b'\n',2)
    old=contents['unpublished.csv']
    check(old.endswith(b'\n') and old.count(b'\n')==1,'Missing initial sample')
    histories=(header+b'\n'+old+rest,contents['native.csv'])
    for trace,manifest in zip(histories,receipts,strict=True):
        check(sha(trace)==manifest['native.csv'] and sha(contents['solver.csv'])==manifest['owner/native_res.csv'],
              'Original recording digest mismatch')
    return histories


def number(text):
    if text in ('False','True'):
        return text=='True'
    value=float(text)
    check(math.isfinite(value),'Nonfinite value')
    return value


def replay():
    policy=document(ROOT/'configs/design/recovery_wet_control_v1.json',PROTOCOL)
    contract=document(DATA/'build/contract.json',CONTRACT)
    receipts=[document(DATA/('live0'+str(i))/'receipt.json',pin) for i,pin in enumerate(PINS,1)]
    for key in ('history.json','progress.jsonl','result.json'):
        check(receipts[0][key]==receipts[1][key],'Different physical result')
        for arm in ('live01','live02'):
            check(sha((DATA/arm/key).read_bytes())==receipts[0][key],'Changed history')
    payload=(DATA/'connection.zip').read_bytes()
    check(sha(payload)==ZIP,'Timing archive changed')
    with ZipFile(io.BytesIO(payload)) as z:
        check(z.namelist()==['unpublished.csv','native.csv','solver.csv'],'Unexpected recording selection')
        content={name:z.read(name) for name in z.namelist()}
    old,new=restore(content,receipts)
    meta=document(DATA/'live02/initialization.json',receipts[1]['initialization.json'])
    columns=contract['spec']['read_channels']
    check(len(columns)==len(set(columns))==618,'Channel contract')
    before=next(csv.DictReader(io.TextIOWrapper(io.BytesIO(old))))
    samples=csv.reader(io.TextIOWrapper(io.BytesIO(new)))
    check(next(samples)==columns,'Wrong order')
    solver=csv.reader(io.TextIOWrapper(io.BytesIO(content['solver.csv'])))
    fields=next(solver)
    check(len(fields)==len(set(fields))==750,'Changed solver coverage')
    indices=[fields.index(k) for k in columns]
    record=next(solver,None)
    reads=0
    balance=Balance(policy)
    zero=None
    transactions=[]
    grid=0
    offgrid=0
    n=0
    for n,values in enumerate(samples,1):
        stamp=(n-1)/10
        row=dict(zip(columns,map(number,values),strict=True))
        check(abs(stamp-row['time'])<1e-7,'Unaligned public record')
        balance.add(row)
        if n==1:
            zero={k:[number(before[k]),v] for k,v in row.items() if number(before[k])!=v}
            check(zero==meta['observations'] and len(zero)==4 and
                  not set(zero)&{contract['aliases'][k] for k in contract['public']} and
                  meta['before']==meta['after']==0,'Different zero-time change')
        if row['consumedEpoch']!=len(transactions):
            check(row['consumedEpoch']==len(transactions)+1 and
                  abs(row['consumedAt']-(stamp-.1))<1e-7, 'Invalid epoch')
            transactions.append(n-1)
        matches=0
        while record is not None and number(record[0])<=stamp+1e-7:
            check(len(record)==len(fields),'Truncated raw row')
            if abs(number(record[0])-stamp)<=1e-7:
                matches+=int(all(math.isclose(row[k],number(record[j]),rel_tol=1e-11,abs_tol=1e-11)
                                 for k,j in zip(columns,indices,strict=True)))
            else:
                offgrid+=1
            reads+=1
            record=next(solver,None)
        check(matches>0,'No raw publication at '+str(n-1))
        grid+=1
    ledger=balance.report()
    check(n==3001 and not record and reads==5975 and len(transactions)==11 and ledger['passed'],
          'Short or invalid conservation history')
    return dict(verified=True,raw_rows=reads,off_grid=offgrid,publications=grid,changed=zero,
                command_observed_ticks=transactions,closing_stock_kg=row['wet.stock.raw.mass'],
                origin_admitted_kg=row['wet.admittedMass'],max_whole_residuals={k:v for k,v in
                ledger['peaks'].items() if k.startswith('whole_')},simulator_invoked=False,
                controller_journal_verified=False,production_admitted=False,formal_rank=None)


if __name__=='__main__':
    print(json.dumps(replay(),indent=2,allow_nan=False))
