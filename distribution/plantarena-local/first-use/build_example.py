"""Build the private first-use companion from an intact installed development kit."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile

from check_water_blocks import verify,require,sha

HERE=Path(__file__).resolve().parent
KIT='3d5ac33418f68f9c649fd2ae5d0058ab40c4e447b25c6e391aa850c24c058d62'
PIN='c833dc7118ca292c16d9792f632154cce8114886ca4321c4e01a71214f704d5a'
SERVICE='f1b1c64b496a0c5c4418995bbb53d6f53412c31f9dbfa0370b9e79ffad2c2423'
DETECTOR='579bfa30b621b4bc863f860699101311c6f6d35425359e0d46d303fa65dd06bc'


def build(outputs,target):
    require(not target.exists(),'Use an empty output location')
    kit=outputs/'plantarena_intake_install_20261221/build01/plantarena-local-intake.zip'
    guest=outputs/'plantarena_user_20261221/guest_a'
    require(sha(kit)==KIT and sha(guest/'monitor.py')==DETECTOR and sha(guest/'service.json')==SERVICE,'Source drift')
    result=verify(guest/'run',guest/'service.json',PIN)
    target.mkdir(parents=True)
    with zipfile.ZipFile(kit) as original:
        data={name:original.read(name) for name in original.namelist()}
    require(len(data)==6 and all(Path(n).name==n for n in data),'Unexpected original kit')
    for name in ['START_HERE.md','check_water_blocks.py']:
        data[name]=(HERE/name).read_bytes()
    data['example/monitor.py']=(guest/'monitor.py').read_bytes()
    data['example/service.json']=(guest/'service.json').read_bytes()
    bundle=guest/'run'
    require({p.name for p in bundle.iterdir()}=={'study','receipt.json','independent.json','intake.json','execution.json'},
            'Unexpected files')
    for path in sorted(bundle.rglob('*')):
        require(not path.is_symlink() and path.resolve().is_relative_to(bundle.resolve()),'Indirect file')
        if not path.is_file():
            continue
        raw=path.read_bytes()
        require(path.suffix in {'.json','.jsonl','.csv','.bin','.inp','.rpt','.txt'} and
                not re.search(rb'(?i)(?:[a-z]:[\\/](?:users|cps|windows)|/mnt/[a-z]/|/home/)',raw),'Unexpected evidence '+path.name)
        data['example/'+path.relative_to(guest).as_posix()]=raw
    data.pop('SHA256SUMS')
    h=lambda raw:hashlib.sha256(raw).hexdigest()
    data['SHA256SUMS']=''.join(f'{h(raw)}  {name}\n' for name,raw in sorted(data.items())).encode()
    archive=target/'PlantArena-Local-dev3-with-example.zip'
    with zipfile.ZipFile(archive,'x') as z:
        for name,raw in sorted(data.items()):
            z.writestr(zipfile.ZipInfo(name,(2026,1,1,0,0,0)),raw,compress_type=zipfile.ZIP_DEFLATED)
    proof=dict(sha256=sha(archive),bytes=archive.stat().st_size,files=len(data),kit_sha256=KIT,
               input_sha256=PIN,service_sha256=SERVICE,monitor_sha256=DETECTOR,
               reader_sha256=sha(HERE/'check_water_blocks.py'),guide_sha256=sha(HERE/'START_HERE.md'),
               builder_sha256=sha(Path(__file__)),example=result,
               wheel_unchanged=True,additional_physical_pairs=0,formal_rank=None)
    with (target/'receipt.json').open('x',encoding='utf8',newline='\n') as f:
        json.dump(proof,f,indent=2)
        f.write('\n')
    print(archive,proof['sha256'],proof['files'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('outputs',type=Path)
    parser.add_argument('target',type=Path)
    args=parser.parse_args()
    build(args.outputs,args.target)
