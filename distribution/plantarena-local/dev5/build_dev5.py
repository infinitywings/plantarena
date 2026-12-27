"""Rebuild the pinned dev4 release, then stage an additive missing-measurement release."""
import argparse
from hashlib import sha256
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
VERSION='0.1.0.dev5'
OLD_VERSION='0.1.0.dev4'
WHEEL='c815fe5f86483ea1697d9ac98564433f308282c3c66d61c6f88ec9e3401e2136'
ARCHIVE='368634280a3df2d1157eaff914311c21f2196d1401a96348439b2a78d0365f50'
BUILDER='28b874f9c894b3830c7d73c744b621d985670104d818a6de6b4b38cd70dd3ed9'
MODULE='sim/profile_demo/intake_dev5.py'
SOURCE='c349ef8a7ba6c7732f197920d139b1c46f91c41c58c516a8966ebec874932be0'


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def check(ok,message):
    if not ok:
        raise ValueError(message)


def build(folder):
    source=BASE/'decimal/build_dev4.py'
    check(digest(source)==BUILDER and digest(ROOT/MODULE)==SOURCE,'Unexpected builder or intake module')
    spec=importlib.util.spec_from_file_location('build_dev4',source)
    prior=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prior)
    folder=folder.resolve()
    folder.mkdir(parents=True,exist_ok=False)
    parent=folder/'prerequisite'
    old=prior.build(parent)
    check(old['wheel_sha256']==WHEEL and old['bundle_sha256']==ARCHIVE,'Earlier release drift')
    before=parent/'staging/plantarena_local'
    stage=folder/'staging'
    app=stage/'plantarena_local'
    frozen=json.loads((before/'sources.json').read_bytes())
    check(len(frozen['sha256'])==36 and digest(before/'sources.json')==old['source_index'],'Earlier sources')
    for name,h in frozen['sha256'].items():
        dest=app/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(before/name,dest)
        check(digest(dest)==h,'Unexpected staged contents')
    for k in ['pyproject.toml','requirements-pilot.txt']:
        shutil.copyfile(parent/'staging'/k,stage/k)
    shutil.copyfile(HERE/'README.md',stage/'README.md')
    shutil.copyfile(ROOT/MODULE,app/MODULE)
    check(digest(app/MODULE)==SOURCE,'Changed intake')
    prior.amend(app/'decimal_entry.py',[(OLD_VERSION,VERSION),('intake_precision as decimal','intake_dev5 as decimal'),
                                        ('plantarena.intake.water.v2','plantarena.intake.water.v3'),
                                        ('decimal.PLAIN','decimal.v2.PLAIN')])
    prior.amend(app/'intake_entry.py',[(OLD_VERSION,VERSION),
                ("len(index['sha256'])==36","len(index['sha256'])==37")])
    prior.amend(app/'water_coverage.py',[(OLD_VERSION,VERSION)])
    prior.amend(stage/'pyproject.toml',[(OLD_VERSION,VERSION)])
    assets={p.relative_to(app).as_posix():digest(p) for p in sorted(app.rglob('*')) if p.is_file()}
    changed={k for k,h in frozen['sha256'].items() if assets[k]!=h}
    check(len(assets)==37 and changed=={'decimal_entry.py','intake_entry.py','water_coverage.py'},
          'Unexpected changed assets')
    inputs={p.name:digest(p) for p in (Path(__file__),HERE/'README.md',HERE/'install.py',BASE/'requirements-win-py312.lock')}
    # source_commit is the dev4 source baseline required by the historical
    # reader. The additional development module has its own independent pin.
    index=dict(version=VERSION,scope='explicit unknowns for water delivery and archived handoff',
               source_commit=old['source_commit'],new_sources={MODULE:SOURCE},
               predecessor=old,sha256=assets,build_inputs=inputs)
    (app/'sources.json').write_bytes((json.dumps(index,sort_keys=True,indent=2)+'\n').encode())
    release=folder/'release'
    release.mkdir()
    subprocess.run([sys.executable,'-I','-B','-c',
                    'from setuptools.build_meta import build_wheel; import sys; build_wheel(sys.argv[1])',str(release)],
                   cwd=stage,check=True,env={**os.environ,'SOURCE_DATE_EPOCH':'1767225600'})
    wheel,=release.glob('*.whl')
    check(wheel.name==f'plantarena_local-{VERSION}-py3-none-any.whl','Unexpected distribution')
    prior.module(BASE/'build.py').validate_archive(wheel,assets)
    for item in (stage/'README.md',HERE/'install.py',app/'sources.json',BASE/'requirements-win-py312.lock',
                 parent/'release/LEGACY.md'):
        shutil.copyfile(item,release/item.name)
    (release/'SHA256SUMS').write_bytes(''.join(f'{digest(f)}  {f.name}\n' for f in sorted(release.iterdir())).encode())
    archive=folder/'PlantArena-Local-dev5.zip'
    with zipfile.ZipFile(archive,'x') as z:
        for path in sorted(release.iterdir()):
            info=zipfile.ZipInfo(path.name,(2026,1,1,0,0,0))
            z.writestr(info,path.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    result=dict(version=VERSION,old_wheel=WHEEL,old_zip=ARCHIVE,bundle=archive.name,
                bundle_sha256=digest(archive),wheel=wheel.name,wheel_sha256=digest(wheel),assets=len(assets),
                source_index=digest(app/'sources.json'),unchanged_dev4_assets=len(frozen['sha256'])-len(changed),
                new_sources=index['new_sources'],build_inputs=inputs)
    (folder/'build.json').write_bytes((json.dumps(result,indent=2)+'\n').encode())
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    print(json.dumps(build(parser.parse_args().output)))
