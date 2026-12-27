"""Offline-only V2 collector journal verification and split planning.

validated_records(folder) verifies the complete arm before returning an
iterator. Each iteration decodes an independent copy of the archived record.
split_records(folder, first_after) uses a half-open prefix, then a suffix
whose first wet scan is first_after. No PLC or simulation is started here.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit_collector_v2 as v2

v1 = v2.v1
ROOT,D,J,STOP = v2.ROOT,v2.D,v2.J,v2.STOP
check,sha,read,records,exact = v2.check,v2.sha,v2.read,v2.records,v2.exact
ARMS = {'recovery':'v2_recovery01','matched':'v2_matched01'}
RECEIPTS = {
    'matched':'0767d791969132fb244c06d17fcc5f83d63ac247ee376069b3db1deb4f36cf9d',
    'recovery':'bc84239963a703d5f12e118dcbb4b7d66697dfe38948a8e5dfb0f432a0a2ca76',
}
PAIR = '8b3bc0f07396873b100190a46efba9ee80981f36e7e017b4d8fadf8494db9feb'
READER = '4b21e9eddbad7a5c0d606206f4b8e07c8fbfea13b7b91494b4649106a1914202'
WET = 'native_line/wet_plc_trace.jsonl'
EXCHANGE = 29613
QA_ATTEMPT = v1.QA/'run01/attempt_1'
DRY_HASH = '1440e8a8457d6ec3b9d43800c39bfdfdbf23c3d183e1a8a4c1ba5e73b27bdea4'
LEGACY = '1c8a9c8e3e83c4339b87c3cbac8a4d100254d1f48f788745e725ed31a8606c90'


def next_seq(previous):
    """Zero is only the uninitialized value. Request identifiers cycle over 1..65535."""
    check(type(previous) is int and 0<=previous<=65535,'invalid sequence')
    return previous%65535+1


def location(folder):
    directory = (D/ARMS[str(folder)] if str(folder) in ARMS else Path(folder)).resolve()
    matching = [k for k,name in ARMS.items() if directory==(D/name).resolve()]
    check(len(matching)==1,'unsupported V2 recording')
    return matching[0],directory


def check_sequence(row,t,previous):
    check(type(t) is int and t>=1 and type(row['tick']) is type(row['seq']) is int and
          row['tick']==t and row['seq']==next_seq(previous)==(t-1)%65535+1,'wet order')
    seq = row['seq']
    words,output,longs = row['written'],row['qw'],row['ql']
    v1.validate_words(words,108,16)
    v1.validate_words(output,122,16)
    v1.validate_words(longs,21,64,True)
    check(words[0]==output[0]==seq and longs[0]==t and
          sum(words[16+k]<<shift for k,shift in enumerate((48,32,16,0)))==t,'PLC ack or application time')
    if t>=J:
        check(words[14]==output[47]==seq and words[5] in (1,3,5)
              and words[6]<=350 and words[7]<=350 and
              all(words[k] in (0,1) for k in (*range(8,14),15)),'collector echo or input')
    else:
        check(not any(words[5:16]) and not any(output[k] for k in v1.META),'prejoin activity')
    return seq


def ledger_bytes(path,expected):
    data = path.read_bytes()
    check(sha256(data).hexdigest()==expected and data.endswith(b'\n'),'unbound wet ledger')
    rows = data.splitlines()
    check(len(rows)==STOP-1,'wrong ledger duration')
    return tuple(rows)


def validate_joined(arm,path,wet):
    """Rebuild the whole post-join collector image at the actual sample edges."""
    receipts = list(records(path/'receipts.jsonl'))
    frames = list(records(path/'frames.jsonl'))
    waste = list(records(path/'waste.jsonl'))
    check(len(receipts)==420 and len(frames)==5041 and len(waste)==190,'incomplete evidence')
    model = v1.Collector(arm)
    meter = v2.Meter()
    exchanges = []
    with (path/'native_line/line_res.csv').open('rb') as stream:
        header = next(stream).decode().strip().split(',')
        channel = [header.index(name) for name in v1.wire.input_names()]
        flow,drive = [header.index(v1.HEAD+name) for name in ('massFlow','drive.position')]
        check(len(header)==len(set(header))==388,'wet schema')
        for j,raw in enumerate(islice(stream,J,STOP)):
            t = J+j
            fields = raw.decode().strip().split(',')
            check(abs(float(fields[0])-t/10)<1e-7,'CSV clock')
            inputs = [float(fields[k]) for k in channel]
            quiet = abs(float(fields[flow]))<1e-6 and abs(float(fields[drive]))<1e-4
            q = round(inputs[15]*v1.SCALE)
            frame = frames[12*j]
            sig,cmd,state = model.step(j,frame,q,quiet)
            cup,draw = meter.indications(j,frame,q,sig,cmd)
            logged = receipts[j]
            v2.verify_signals(sig,logged['signals'],cup,draw)
            check(logged['frame']==12*j and logged['tick']==t and exact(logged['command'],cmd)
                  and exact(logged['grant'],v1.expected_grant(t,state)),'collector receipt')
            obs = v1.decode(wet[t-1])
            base = v1.submitted(t,inputs,v1.signal_regs(sig,t))
            check(obs['written']==v2.image(base,cup,draw) and v1.command(obs['qw'])==cmd and
                  obs['qw'][91]==state,'collector observation or decision')
            event = logged['exchange']
            check((event is not None)==(model.serviced==j),'exchange order')
            if event is not None:
                check(event['tick']==t==EXCHANGE and event['service_since']==t-50 and
                      event['sealed_receiver_id']=='WASTE-B-001' and event['replacement_id']=='WASTE-B-002'
                      and event['recipient_id']=='sealed-storage','exchange record')
                exchanges.append(t)
            if j>=230:
                meter.observe(j,waste[j-230],cmd,frames[12*(j+1)])
    check(j==419 and exchanges==([EXCHANGE] if arm=='recovery' else []),'exchange count or horizon')
    return meter.summary(),model.report(),exchanges


def validated_data(folder,full=False):
    arm,path = location(folder)
    check(sha(Path(v2.__file__))==READER and sha(Path(v1.__file__))==v2.PINS[ROOT/'setup/audit_collector_plc.py'],
          'reader identity')
    pair = v2.REPORTS/'pair01.json'
    review = v2.REPORTS/(arm+'01.json')
    check(sha(pair)==PAIR and sha(review)==RECEIPTS[arm] and
          read(pair)['reports'][review.name]==RECEIPTS[arm],'unrecognized review')
    receipt = read(review)
    check(receipt['verified'] is receipt['passed'] is receipt['prior_reverified'] is True and
          receipt['arm']==arm and receipt['folder']==path.name and receipt['reader_sha256']==READER and
          receipt['whole_testbed_qualified'] is False,'wrong arm or scope')
    hashes = receipt['files']
    dependencies = ('protocol.json','result.json','receipts.jsonl','frames.jsonl','waste.jsonl',
                    'native_line/line_res.csv','native_line/join.json','native_line/result.json',
                    'wet_transactions.jsonl','scene.usda')
    for name in hashes if full else dependencies:
        check(sha(path/name)==hashes[name],'changed evidence '+name)
    check(sha(v2.BUILD/'build_receipt.json')==v2.PINS[v2.BUILD/'build_receipt.json'] and
          sha(v2.BUILD/'plant_gc/PlantControl.st')==v2.PINS[v2.BUILD/'plant_gc/PlantControl.st'] and
          sha(v2.BUILD/'build/libplc_plant.so')==v2.PINS[v2.BUILD/'build/libplc_plant.so'],'PLC identity')
    data = ledger_bytes(path/WET,hashes[WET])
    chain,seq = sha256(),0
    for t,record in enumerate(data,1):
        chain.update(record)
        seq = check_sequence(v1.decode(record),t,seq)
    check(chain.hexdigest()==receipt['controller']['trace_sha256']==
          read(path/'native_line/result.json')['wet_plc']['trace_sha256_chain'],'wet chain mismatch')
    meter,controls,events = validate_joined(arm,path,data)
    check(v2.same_report(meter,receipt['controller']['meter']),'metrology reconstruction')
    check(controls['permit_scan']==receipt['controller']['permission_scan'],'permit changed')
    return data,dict(arm=arm,verified_review=RECEIPTS[arm],file_sha256=hashes[WET],
                     wet_chain=chain.hexdigest(),scans=t,last_ack=seq,exchange_ticks=events,
                     permit_scan=controls['permit_scan'],meter=meter,full_input_hash_check=full)


def validated_records(folder):
    """Return an iterator of independent dicts over a pre-verified immutable recording."""
    data,_ = validated_data(folder)
    return map(v1.decode,data)


def split_records(folder, first_after=EXCHANGE):
    """Separate iterators ending before and starting exactly at first_after."""
    check(type(first_after) is int and 1<first_after<STOP,'choose an internal split tick')
    data,_ = validated_data(folder)
    return map(v1.decode,data[:first_after-1]),map(v1.decode,data[first_after-1:])
