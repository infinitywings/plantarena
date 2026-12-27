"""Export a standalone Python 3.12 study kit with authenticated offline dependencies."""
from pathlib import Path
import argparse
import hashlib
import json
import zipfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
PROOF=ROOT/'docs/evidence/plantarena-boundaries-20261222'
PLAN='062afc95ac843e45c4aa63f9b0d8f815cc8b96d9a03c0ef4b6a5461e030ddb21'
EXTRA={'sim/__init__.py':'9e1d63cc3b758553404d33fa036e5b78120dca447117b24b8c0dfa16e71c3c68',
       'sim/profile_demo/__init__.py':'b532a682f64ca201a83f2d245dbb08a9d89ac2d4210741d5d7a5880869902c30',
       'configs/design/boundary_pilot_v1.json':'91978453a297736819dd32ec78066c314661e6c1b4ee0a06b55e8ca62964d9c1'}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def bound(path,pin,lf=False):
    data=path.read_bytes()
    if lf:
        data=data.replace(b'\r\n',b'\n')
    if sha(data)!=pin or path.is_symlink():
        raise ValueError('Changed source '+path.name)
    return data


def export(folder):
    plan=bound(PROOF/'plan01.json',PLAN)
    registered=json.loads(plan)['software']
    files={n:bound(ROOT/n,pin,True) for n,pin in {**registered,**EXTRA}.items()}
    files['plan01.json']=plan
    files['policies.json']=bound(PROOF/'policies.json','772ad2cdbac338e23a0297e3db81d4ec663f98b2a7d2ba18f02596c3db623bed')
    files['source-pins.json']=bound(PROOF/'source-pins.json','d0dd2a91896abe164fbc6b99baabafd481874da482f4444be7f54e60c67c1297')
    files['participant.json']=bound(ROOT/'docs/evidence/plantarena-guided-20261222/first-use/detector.json',
            '6bef02ef785ce545c260b7f06e6a1cd2d69930c7b8ca80f9e9e5b1a2ac04afc4')
    files['START_HERE.md']=(HERE/'START_HERE.md').read_bytes().replace(b'\r\n',b'\n')
    files['setup/reproduce_boundary_exam.py']=(ROOT/'setup/reproduce_boundary_exam.py').read_bytes().replace(b'\r\n',b'\n')
    files['manifest.json']=(json.dumps(dict(version='plantarena.boundary.kit.v1',
           files={n:sha(raw) for n,raw in files.items()},admitted=False,formal_rank=None),
           sort_keys=True,indent=2)+'\n').encode()
    folder.mkdir(parents=True,exist_ok=False)
    out=folder/'PlantArena-boundary-kit.zip'
    with zipfile.ZipFile(out,'x') as z:
        for name,raw in sorted(files.items()):
            item=zipfile.ZipInfo(name,(2026,12,22,0,0,0))
            item.create_system=3
            item.external_attr=0o100644<<16
            z.writestr(item,raw)
    with zipfile.ZipFile(out) as z:
        if z.namelist()!=sorted(files) or not all(z.read(k)==v for k,v in files.items()):
            raise ValueError('Export differs from source')
    print(json.dumps(dict(bundle=out.name,sha256=sha(out.read_bytes()),members=len(files),bytes=out.stat().st_size)))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    export(p.parse_args().folder)
