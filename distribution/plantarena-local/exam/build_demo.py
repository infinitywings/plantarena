"""Reproducible private offline example from pinned local water studies and original wheels."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE))
from run_demo import PINS,APP,digest,require,read

SOURCE=ROOT/'outputs/plantarena_fixed_20261222/kit/build01/PlantArena-exam-source.zip'
KIT='71de73f6b038145d09dc8dfa967352e683d70802c9b1f673779e4953ed9715a2'
DATA={'fixed':ROOT/'outputs/plantarena_schedule_20261222/user01/water_standby/study',
      'diagnostic':ROOT/'outputs/plantarena_bridge_20261222/comparison02/middle'}
TRIAL=ROOT/'outputs/plantarena_fixed_20261222/trial01'
WHEELS=ROOT/'outputs/plantarena_offline_20261221/wheels'
POLICY='9aae70f367ab7ac26d944e2884b4a98fa848d4dcf9ec2401714b1dd943deadb5'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(document):
    return (json.dumps(document,allow_nan=False,sort_keys=True,indent=2)+'\n').encode()


def water(root, expected):
    receipt=root/'receipt.json'
    require(digest(receipt)==expected and read(root/'results.json')['source']=='fresh_checked_epanet23',
            'Original water receipt required')
    result={}
    for f in root.rglob('*'):
        require(not f.is_symlink() and f.resolve().is_relative_to(root.resolve()), 'External study file')
        if f.is_file() and f!=receipt:
            require(f.suffix in ('.bin','.inp','.json','.csv','.rpt'),'Unknown native input')
            content=f.read_bytes()
            require(not any(t in content for t in (b'C:/Users/',b'C:\\Users',b'Bearer ',b'192.168.',b'D:\\CPS')),
                    'Local metadata in study')
            result[f.relative_to(root).as_posix()]=content
    require({k:sha(v) for k,v in result.items()}==read(receipt),'Changed native evidence')
    result['receipt.json']=receipt.read_bytes()
    return result


def materialize():
    require(digest(SOURCE)==KIT,'Unknown source release')
    with ZipFile(SOURCE) as archive:
        require(archive.testzip() is None,'Source compression')
        app={k:archive.read(k) for k in archive.namelist()}
    require(sha(app['sources.json'])==APP,'Wrong isolated application')
    files={'app/'+k:v for k,v in app.items()}
    for role,path in DATA.items():
        files.update({'data/'+role+'/'+k:v for k,v in water(path,PINS[role]).items()})
    wheels=json.loads(app['wheels-win-py312.json'])
    require(len(wheels)==24,'Wrong wheel roster')
    for spec in wheels:
        name=spec['url'].rsplit('/',1)[-1]
        file=WHEELS/name
        require(file.parent==WHEELS and file.suffix=='.whl' and not file.is_symlink() and
                file.stat().st_size==spec['size'] and digest(file)==spec['sha256'],'Incorrect offline wheel')
        files['wheels/'+name]=file.read_bytes()
    require(digest(TRIAL/'plan.json')==POLICY,'Unknown source study')
    plan=read(TRIAL/'plan.json')
    for entrant in plan['submissions']:
        files['examples/'+entrant['id']+'.json']=encode(entrant['rule'])
    for selector in plan['selectors']:
        spec=selector['policy']
        files['examples/'+spec['policy']+'_policy.json']=encode(spec)
        if spec['policy']=='coverage':
            files['examples/coverage.json']=encode(spec)
    for name in ('run_demo.py','demo_report.py','DEMO.md'):
        files[name]=(HERE/name).read_bytes()
    require(len({k.casefold() for k in files})==len(files),'Duplicate names')
    for name in files:
        p=PurePosixPath(name)
        require(not p.is_absolute() and p.as_posix()==name and '..' not in p.parts and ':' not in name
                and '\\' not in name,'Unsafe path')
    files['bundle.json']=encode(dict(version='plantarena.offline.demo.v1',sources=PINS,app_sha256=APP,
        files={k:sha(blob) for k,blob in files.items()},physical_acquisitions=0,formal_rank=None,admitted=False))
    return files


def build(dest):
    files=materialize()
    dest.mkdir(parents=True,exist_ok=False)
    pkg=dest/'PlantArena-offline-exam-win-x64.zip'
    with ZipFile(pkg,'x') as archive:
        for name,body in sorted(files.items()):
            item=ZipInfo(name,(2026,12,22,0,0,0))
            item.create_system=3
            item.external_attr=0o100644<<16
            archive.writestr(item,body,compress_type=ZIP_STORED if name.endswith('.whl') else ZIP_DEFLATED)
    with ZipFile(pkg) as archive:
        require(archive.namelist()==sorted(files) and archive.testzip() is None and
                all(archive.read(name)==data for name,data in files.items()),'ZIP readback error')
    report=dict(file=pkg.name,package_sha256=digest(pkg),manifest_sha256=sha(files['bundle.json']),
                bytes=pkg.stat().st_size,entries=len(files),sources=PINS,wheels=24,builder=digest(Path(__file__)),
                original_source=KIT,private_local=True,physical_acquisitions=0,admitted=False,formal_rank=None)
    (dest/'demo.json').write_bytes(encode(report))
    print(json.dumps(report))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    build(parser.parse_args().output.resolve())
