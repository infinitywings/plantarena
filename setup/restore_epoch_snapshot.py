"""Recover the exact 64 local source inputs and eight arm specifications for the timing study."""
import argparse
import io
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
from restore_band_snapshot import check, path_name, sha, transform, inspect, restore

REV='bdeecb43d1815ea64daf2c4c7a090d5a35ee6fe5'
PIN='4ef2bf0841336d0d8b9eae14b4ec5795afcaf56eb44c79fd393faeeba1d76649'
ARCHIVE='docs/evidence/plantarena-schedule-20261222'
PLAN='docs/research/HANDOFF_EPOCH_CONTROL_20261222_EN.md'


def retrieve(names):
    request=''.join(REV+':'+path_name(k)+'\n' for k in names).encode('utf-8')
    result=subprocess.run(['git','--no-replace-objects','cat-file','--batch'],cwd=ROOT,input=request,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=90,check=True)
    stream=io.BytesIO(result.stdout)
    for name in names:
        head=stream.readline().split()
        check(len(head)==3 and head[1]==b'blob','Missing Git object '+name)
        data=stream.read(int(head[2]))
        check(stream.read(1)==b'\n','Truncated Git blob')
        yield name,data
    check(stream.read()==b'','Additional Git records')


def original(data,expected):
    if sha(data)==expected:
        return data,'exact'
    crlf=transform(data,'crlf')
    check(sha(crlf)==expected,'Neither original nor CRLF encoding matches the recorded input')
    return crlf,'crlf'


def build():
    raw=(ROOT/ARCHIVE/'phase/registration.json').read_bytes()
    check(sha(raw)==PIN,'Unknown timing registration')
    spec=json.loads(raw)
    pinned=spec['source_hashes']|spec['other_hashes']
    check(len(pinned)==64 and len(spec['runs'])==8 and set(spec['order'])==set(spec['runs']),
          'Unknown input or run count')
    files={}
    converted=[]
    for name,data in retrieve(sorted(pinned)):
        content,mode=original(data,pinned[name])
        files[name]=content
        if mode=='crlf':
            converted.append(name)
    check(len(converted)==8,'Unexpected line ending changes')
    for k in (PLAN,ARCHIVE+'/phase/panel02.json',ARCHIVE+'/epochs/review01.json'):
        name,data=next(retrieve([k]))
        files[name]=data
    check(sha(files[PLAN])==spec['protocol_sha256'],'Wrong protocol')
    # Restore the two configuration controls used for enrollment, with
    # original numeric spellings (zero as integer, positive hold as float).
    for arm,tag,expected in [('reference','a_ordinary_ref','74beba20b9b04d04b4431149fdafa583190bfcfa8ebbca409e9375b1e303a3bc'),
                             ('case','a_ordinary_hold','fd95b54ab60f2b169a17e2f2bacd111cbeed0870d9b0dc0c1db50c7fb62407f9')]:
        data=(json.dumps(spec['runs'][tag],ensure_ascii=False,indent=2)+'\n').encode()
        data,_=original(data,expected)
        files['outputs/profile_demo/handoff_profile_sweep_20261211/s203_short/pair/'+arm+'/campaign.json']=data
    folder='outputs/plantarena_epoch_20261222/trial01/'
    files[folder+'protocol.json']=raw
    for name,config in spec['runs'].items():
        files[folder+path_name(name)+'.json']=transform(
            (json.dumps(config,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode(),'crlf')
    return files,dict(version='plantarena.epoch_snapshot.v1',git=REV,registration=PIN,
        inputs=64,converted=converted,arms=8,restored_files=len(files),native_execution=False,
        qualification=False,reader=sha(Path(__file__).read_bytes()))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--restore',type=Path)
    group.add_argument('--verify',type=Path)
    parser.add_argument('--receipt',type=Path)
    args=parser.parse_args()
    dest=(args.restore or args.verify).resolve()
    check(not args.receipt or not args.receipt.resolve().is_relative_to(dest),'Save the receipt separately')
    files,report=build()
    report.update(verified=True,inventory_sha256=(restore if args.restore else inspect)(dest,files))
    if args.receipt:
        with args.receipt.open('x',encoding='utf8',newline='\n') as stream:
            json.dump(report,stream,indent=2)
            stream.write('\n')
    print(report['inventory_sha256'],len(files))


if __name__=='__main__':
    main()
