"""Create a bounded, lossless local extract of V2 coupled measurements."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
POOL=ROOT/'outputs/plantarena_plc_20261221'
AUTHORITY={
    'matched':'5b84c0873545800d342f64e9fbdd1039b68c7b01f9b95dc78995f040447bc8c5',
    'recovery':'3171ff6c039bb547027ed4722e7babd46b336aa3274d7283837d43b94a1a365b'}
FIRST=29318
N=420


def digest(data):
    return hashlib.sha256(data).hexdigest()


def emit(folder,name,data,manifest):
    if b'Users' in data or b'/mnt/' in data:
        raise ValueError('Unexpected local paths in excerpt')
    file=folder/name
    file.parent.mkdir(parents=True,exist_ok=True)
    with file.open('xb') as out:
        out.write(gzip.compress(data,compresslevel=6,mtime=0))
    if gzip.decompress(file.read_bytes())!=data:
        raise ValueError('Truncated output')
    manifest[name]=dict(bytes=len(data),sha256=digest(data))


def build(out):
    if not out.resolve().is_relative_to(ROOT):
        raise ValueError('Use a local, fresh destination')
    out.mkdir(parents=True)
    files={}
    for arm,pin in AUTHORITY.items():
        report=(POOL/'clock_reader'/('v2_'+arm+'01.json')).read_bytes()
        if digest(report)!=pin:
            raise ValueError('Review changed')
        receipt=json.loads(report)
        if not receipt['verified'] or not receipt['strict_timing_passed'] or receipt['arm']!=arm:
            raise ValueError('Unverified capture')
        root=POOL/('v2_'+arm+'01')
        for name in ('frames.jsonl','waste.jsonl','receipts.jsonl','waste_summary.json','clock.json',
                     'native_line/wet_plc_trace.jsonl','native_line/line_res.csv'):
            data=(root/name).read_bytes()
            if digest(data)!=receipt['files'][name]:
                raise ValueError('Changed capture '+name)
            short=arm+'/'+name+'.gz'
            if name.endswith('line_res.csv'):
                rows=data.splitlines(keepends=True)
                if len(rows)!=FIRST+N+2:
                    raise ValueError('Wrong native horizon')
                data=rows[0]+b''.join(rows[FIRST+1:])
                short='joined.csv.gz'
                if short in files:
                    if digest(data)!=files[short]['sha256']:
                        raise ValueError('Nonidentical source histories')
                    continue
            elif name.endswith('trace.jsonl'):
                rows=data.splitlines(keepends=True)
                if len(rows)!=FIRST+N-1:
                    raise ValueError('Wrong PLC horizon')
                data=b''.join(rows[FIRST-2:])
                short=arm+'/controller.jsonl.gz'
            emit(out,short,data,files)
    meta=dict(sources=AUTHORITY,files=files,version='s1.collector.extract.v2',from_tick=FIRST,intervals=N)
    with (out/'index.json').open('x',encoding='utf8',newline='\n') as f:
        json.dump(meta,f,indent=2,sort_keys=True)
        f.write('\n')
    print(digest((out/'index.json').read_bytes()),sum(p.stat().st_size for p in out.rglob('*.gz')))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination',type=Path)
    build(parser.parse_args().destination)
