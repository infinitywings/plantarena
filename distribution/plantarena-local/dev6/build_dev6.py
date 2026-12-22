"""Build dev6 from a reproduced dev5 tree and the original demand-law reader."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile


HERE=Path(__file__).resolve().parent
BASE=HERE.parent
ROOT=HERE.parents[2]
OLD='0.1.0.dev5'
VERSION='0.1.0.dev6'
PREV_WHEEL='87804ca419a25cb779977f216d8c80285c0d249a82c408ece73b8915fdff0c24'
PREV_ZIP='2be46f44bf3dddcb0087daf39f8bae7439cedb5accfe6c56193bc6db52bf6b80'
BUILDER='d4ea83f5764126066e7f9e4b2ec8050ff3a472178557f8be6eede66b0f460bfb'
VALIDATOR='fde9854555b41276935bedecbfdb579c440b022968408d3d7cecc52f9a928e82'
GUARD='setup/check_guarded_demand.py'
PIN='bb49d41c45be1907c2acda923f0d4362ed06485c1281a99830105a410840cb7b'


def check(ok,why):
    if not ok:
        raise ValueError(why)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def module(path,expected):
    check(digest(path)==expected,'Changed build prerequisite '+path.name)
    spec=importlib.util.spec_from_file_location(path.stem,path)
    result=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def amend(path,src,dst,n=1):
    data=path.read_bytes()
    check(data.count(src.encode())==n,'Unexpected versioned input '+path.name)
    path.write_bytes(data.replace(src.encode(),dst.encode()))


def build(out):
    check(digest(ROOT/GUARD)==PIN,'Guard source drift')
    prior=module(BASE/'dev5/build_dev5.py',BUILDER)
    out=out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    parent=out/'prerequisite'
    previous=prior.build(parent)
    check(previous['wheel_sha256']==PREV_WHEEL and previous['bundle_sha256']==PREV_ZIP,'Historical dev5 release drift')
    before=parent/'staging/plantarena_local'
    stage=out/'staging'
    package=stage/'plantarena_local'
    frozen=json.loads((before/'sources.json').read_bytes())
    check(digest(before/'sources.json')==previous['source_index'] and len(frozen['sha256'])==37,'Wrong historical index')
    for name,h in frozen['sha256'].items():
        target=package/name
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(before/name,target)
        check(digest(target)==h,'Changed inherited asset')
    (package/GUARD).parent.mkdir()
    shutil.copyfile(ROOT/GUARD,package/GUARD)
    shutil.copyfile(HERE/'guard_entry.py',package/'guard_entry.py')
    shutil.copyfile(HERE/'README.md',stage/'README.md')
    for name in ('pyproject.toml','requirements-pilot.txt'):
        shutil.copyfile(parent/'staging'/name,stage/name)
    for name in ('intake_entry.py','decimal_entry.py','water_coverage.py'):
        amend(package/name,OLD,VERSION)
    amend(package/'intake_entry.py',"len(index['sha256'])==37","len(index['sha256'])==39")
    amend(package/'__main__.py','decimal_entry','guard_entry')
    config=stage/'pyproject.toml'
    amend(config,OLD,VERSION)
    amend(config,'decimal_entry:main','guard_entry:main')
    amend(config,'["sources.json",','["sources.json", "setup/check_guarded_demand.py",')
    assets={p.relative_to(package).as_posix():digest(p) for p in sorted(package.rglob('*')) if p.is_file()}
    changed={k for k,h in frozen['sha256'].items() if assets[k]!=h}
    check(changed=={'__main__.py','intake_entry.py','decimal_entry.py','water_coverage.py'} and
          len(assets)==39 and assets[GUARD]==PIN,'Unexpected change to the calibration, reader or scoring library')
    inputs={p.name:digest(p) for p in [Path(__file__),HERE/'guard_entry.py',HERE/'README.md',
                                     BASE/'requirements-win-py312.lock',BASE/'dev5/install.py']}
    index=dict(version=VERSION,source_commit=frozen['source_commit'],scope='dev5 evidence with numerical pressure screen',
               predecessor=previous,sha256=assets,guard_sha256=PIN,build_inputs=inputs)
    (package/'sources.json').write_bytes((json.dumps(index,indent=2,sort_keys=True)+'\n').encode())
    release=out/'release'
    release.mkdir()
    subprocess.run([sys.executable,'-I','-B','-c',
                    'from setuptools.build_meta import build_wheel; import sys; build_wheel(sys.argv[1])',str(release)],
                   cwd=stage,check=True,env={**os.environ,'SOURCE_DATE_EPOCH':'1767225600'})
    wheel,=release.glob('*.whl')
    check(wheel.name==f'plantarena_local-{VERSION}-py3-none-any.whl','Incorrect release identity')
    module(BASE/'build.py',VALIDATOR).validate_archive(wheel,assets)
    for file in [HERE/'README.md',package/'sources.json',BASE/'requirements-win-py312.lock',
                 parent/'release/LEGACY.md',parent/'release/install.py']:
        shutil.copyfile(file,release/file.name)
    amend(release/'install.py',OLD,VERSION,2)
    (release/'SHA256SUMS').write_bytes(''.join(f'{digest(f)}  {f.name}\n' for f in sorted(release.iterdir())).encode())
    archive=out/'PlantArena-Local-dev6.zip'
    with zipfile.ZipFile(archive,'x') as z:
        for file in sorted(release.iterdir()):
            info=zipfile.ZipInfo(file.name,(2026,1,1,0,0,0))
            z.writestr(info,file.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    report=dict(version=VERSION,previous_wheel=PREV_WHEEL,previous_zip=PREV_ZIP,guard_sha256=PIN,
                bundle=archive.name,bundle_sha256=digest(archive),wheel=wheel.name,wheel_sha256=digest(wheel),
                install_sha256=digest(release/'install.py'),assets=len(assets),unchanged_dev5_assets=37-len(changed),
                source_index=digest(package/'sources.json'),build_inputs=inputs)
    (out/'build.json').write_bytes((json.dumps(report,indent=2)+'\n').encode())
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    print(json.dumps(build(parser.parse_args().output)))
