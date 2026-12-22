"""Rebuild the two shared heat records and check terminal timing without running the plant."""
from pathlib import Path
import csv
import io
from zipfile import ZipFile
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from read_connection_recordings import document, sha, DATA, CONTRACT, PROTOCOL, number, check, ROOT
from recovered_balance import Balance
from review_recovery_heat import PhaseScans, ThermalOverlap
import json


ARCHIVE='67bb04d965a65161f873ffb572b9e806bcd809a4500a07ca61fc1c5cadf1e76b'
INPUTS=['28ccec60f8f7295189248aa3d746cd25a9b8bddfa386fb113bed104dcf47484e',
        '97410a136cb2a99ce86e4b8ce29185ec451997c3e6f3e48e025f63dc6f5e8b3a']
OUTPUTS=['b91325b2c24dbb4df2808442e421205c4d2bc24124b78cab10810d1db6546b7c',
         '944f3a20cd4751660c2d876b4cfa8940c5fa51f68cd53fa893965898844a0db9']


def restore(archive):
    raw=archive.read_bytes()
    check(sha(raw)==ARCHIVE,'Unexpected archive')
    with ZipFile(io.BytesIO(raw)) as z:
        check(z.namelist()==['original-end.csv','instruments.csv','solver.csv'],'Wrong recording set')
        last=z.read('original-end.csv')
        trace=z.read('instruments.csv')
        solver=z.read('solver.csv')
    check(last.endswith(b'\n') and last.count(b'\n')==1 and solver.endswith(b'\n'),'Invalid last row')
    # All earlier bytes are common. The receipt binds each file independently.
    original=solver.rsplit(b'\n',4)[0]+b'\n'+last
    for i,contents in enumerate((original,solver)):
        folder=DATA/f'live0{i+3}'
        pins=document(folder/'receipt.json',INPUTS[i])
        check(sha(trace)==pins['native.csv'] and sha(contents)==pins['owner/native_res.csv'],
              'Full solver or instrument recording mismatch')
        for field in ('history.json','result.json','registration.json','progress.jsonl'):
            check(sha((folder/field).read_bytes())==pins[field],'Changed acquisition record '+field)
    return trace,original,solver


def phases(payload, previous):
    scan=PhaseScans()
    f=csv.DictReader(io.TextIOWrapper(io.BytesIO(payload)))
    check(len(f.fieldnames)==len(set(f.fieldnames))==750,'Wrong native schema')
    prediction=0.
    observed=[]
    max_error=0.
    for row in f:
        current=scan.seen
        scan.add(row)
        if scan.seen!=current:
            max_error=max(max_error,abs(scan.last-prediction))
            prediction+=.2
            observed.append(scan.seen)
    check(observed==list(range(6000 if previous else 6001)) and
          max_error<=1e-12 and abs(scan.last-1200)<1e-8,'Different native coverage')
    if previous:
        check(scan.seen==5999 and 0<prediction-scan.last<=1e-8,'Missing historical defect')
        return dict(complete=False,scans=len(observed),last_event=scan.seen,
                    missing_trigger_s=prediction,raw_rows=scan.rows,worst_stamp_s=max_error)
    result=scan.report(1200)
    return dict(result,complete=True,worst_stamp_s=max_error)


def replay():
    policy=document(ROOT/'configs/design/recovery_wet_control_v1.json',PROTOCOL)
    cfg=document(DATA/'build/contract.json',CONTRACT)
    trace,old,new=restore(DATA/'shared.zip')
    earlier=document(DATA/'live03/rejected.json',OUTPUTS[0])
    later=document(DATA/'live04/review.json',OUTPUTS[1])
    original=phases(old,True)
    updated=phases(new,False)
    check(not earlier['verified'] and later['verified'] and
          earlier['thermal_overlap']==later['thermal_overlap'],'Incorrect experiment scope')
    pins=document(DATA/'live04/receipt.json',INPUTS[1])
    correction=document(DATA/'live04/terminal.json',pins['terminal.json'])
    check(correction['public_s']==1200 and correction['controller_invocations']==0 and
          not correction['scored'] and correction['requested'] and
          correction['observed_s']==original['missing_trigger_s']==correction['predicted_s'] and
          abs(updated['latest_s']-correction['observed_s'])<=1e-12,'Wrong terminal witness')
    control=document(DATA/'live04/result.json',pins['result.json'])
    events={int(k.split('-')[1])+1:v for k,v in control['transactions'].items()}
    check(len(events)==23 and control['exit_code']==0,'Wrong controller record')
    current={name:0. for name in cfg['spec']['payload']}
    sequence=0
    ledger=Balance(policy)
    heat=ThermalOverlap()
    data=csv.reader(io.TextIOWrapper(io.BytesIO(trace)))
    cols=next(data)
    check(cols==cfg['spec']['read_channels'],'Different measurement contract')
    lowest=None
    for index,values in enumerate(data):
        z=dict(zip(cols,map(number,values),strict=True))
        if index in events:
            entry=events[index]
            current=entry['payload']
            sequence+=1
            check(entry['status']=='consumed' and entry['payload_matches'] and entry['epoch']==sequence and
                  abs(z['consumedAt']-(index-1)/10)<1e-7,'Wrong control edge')
        check(z['consumedEpoch']==sequence and z['rejectedCommits']==0 and
              all(z[cfg['spec']['receipt'][k]]==v for k,v in current.items()),'Changed incoming command')
        ledger.add(z)
        heat.add(z)
        if lowest is None or z['wet.hot.reservoirTemperature']<lowest['temperature_K']:
            lowest=dict(time_s=z['time'],temperature_K=z['wet.hot.reservoirTemperature'])
    total=ledger.report()
    overlap=heat.report()
    check(index==12000 and sequence==23 and total['passed'] and overlap['passed'] and
          total['peaks']==later['balances']['peaks'] and overlap==later['thermal_overlap'] and
          updated['scans']==later['phase_witness']['scans'],'Independent reconstruction disagrees')
    return dict(verified=True,credited_points=index+1,command_changes=sequence,
                original=original,corrected=updated,thermal_overlap=overlap,lowest_hot=lowest,
                max_residuals={k:v for k,v in total['peaks'].items() if k.startswith('whole_')},
                process_kg=total['end']['whole_kg'],delivered_kg=total['end']['heads_kg'],
                complete_owner_journal=False,whole_plant_qualified=False,formal_rank=None)


if __name__=='__main__':
    print(json.dumps(replay(),indent=2,allow_nan=False))
