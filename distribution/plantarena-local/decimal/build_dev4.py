"""Build the opt-in dev4 kit directly from the byte-verified dev3 release."""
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
PREV=BASE/'intake'
VERSION='0.1.0.dev4'
COMMIT='f3705432b828730d3d18c0b8a92f263b4220269a'
PREVIOUS='408c652e7a149453f848c0ef6c9e8e233d50dd93cfa3e3f16fc7ebd626ae9b88'
ZIP='3d5ac33418f68f9c649fd2ae5d0058ab40c4e447b25c6e391aa850c24c058d62'
DECIMAL={
    'sim/profile_demo/intake_precision.py':'b0bc0a0fcc5f566ef2e4b1e6f680da0a3de883cfb9e057c0b3529f3d692908b7',
    'sim/profile_demo/intake_precision_review.py':'496a15b0bb413861b32bf8ce0b5680c53ac29389b42b90f3448effc684eee4d2',
}
FROZEN={
    'intake/build_intake.py':'102a227814908550e5d48fe5369cb89411a0818589797aa1d1269aa972142f34',
    'intake/inputs.json':'a7ec89097b912afee93a79068df01c50414e4bd6ed77c9e663f1ee2339a96418',
    'intake/intake_entry.py':'4b3ab4e2fdba0f96682a5a400a4f8c42feab481e29d0e7e5e9af2aa7dcafc545',
    'intake/README.md':'0f3ffaa4ee5028c64f137995ea1416078d5491f62bdec98f857c9ba2d7c60162',
    'build.py':'fde9854555b41276935bedecbfdb579c440b022968408d3d7cecc52f9a928e82',
    'requirements-win-py312.lock':'c37ed8660f864a0c6d8ddedb49dfe103c6422300a2ab5994fcef29d0f7772cf5',
}


def check(ok,reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def module(file):
    spec=importlib.util.spec_from_file_location(file.stem,file)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def amend(path,edits):
    data=path.read_bytes()
    for old,new in edits:
        check(data.count(old.encode())==1,'Unexpected packaging input '+old)
        data=data.replace(old.encode(),new.encode())
    path.write_bytes(data)


def build(folder):
    check(sys.version_info[:2]==(3,12),'Build using Python 3.12')
    for root,pins in ((BASE,FROZEN),(ROOT,DECIMAL)):
        for name,h in pins.items():
            file=root/name
            check(file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(root)
                  and digest(file)==h,'Changed input '+name)
    folder=folder.resolve()
    folder.mkdir(parents=True,exist_ok=False)
    old=module(PREV/'build_intake.py').build(folder/'prerequisite')
    check(old['wheel_sha256']==PREVIOUS and old['bundle_sha256']==ZIP,'Previous build differs')
    prev=folder/'prerequisite/staging'
    before=prev/'plantarena_local'
    stage=folder/'staging'
    app=stage/'plantarena_local'
    frozen=json.loads((before/'sources.json').read_bytes())
    check(len(frozen['sha256'])==33 and digest(before/'sources.json')==old['source_index'],'Prior sources')
    for key,h in frozen['sha256'].items():
        target=app/key
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(before/key,target)
        check(digest(target)==h,'Source copy changed '+key)
    for key,h in DECIMAL.items():
        shutil.copyfile(ROOT/key,app/key)
        check(digest(app/key)==h,'Decimal intake drift')
    shutil.copyfile(HERE/'decimal_entry.py',app/'decimal_entry.py')
    shutil.copyfile(prev/'pyproject.toml',stage/'pyproject.toml')
    shutil.copyfile(prev/'requirements-pilot.txt',stage/'requirements-pilot.txt')
    shutil.copyfile(HERE/'README.md',stage/'README.md')
    # Only release metadata and entrypoint wiring change in the copied package.
    amend(app/'intake_entry.py',[('0.1.0.dev3',VERSION),(frozen['source_commit'],COMMIT),
                                ("len(index['sha256'])==33","len(index['sha256'])==36")])
    amend(app/'water_coverage.py',[('0.1.0.dev3',VERSION)])
    amend(app/'__main__.py',[('.intake_entry','.decimal_entry')])
    amend(stage/'pyproject.toml',[('0.1.0.dev3',VERSION),('intake_entry:main','decimal_entry:main')])
    assets={p.relative_to(app).as_posix():digest(p) for p in sorted(app.rglob('*')) if p.is_file()}
    stable={name for name,h in frozen['sha256'].items() if assets.get(name)==h}
    check(len(assets)==36 and set(frozen['sha256'])-stable=={'water_coverage.py','intake_entry.py','__main__.py'},
          'Unexpected prior module change')
    index=dict(version=VERSION,source_commit=COMMIT,scope='water-decimal-and-recorded-handoff-development',
               predecessor=old,sha256=assets,
               build_inputs={path.name:digest(path) for path in
                             (Path(__file__),HERE/'decimal_entry.py',HERE/'README.md',BASE/'requirements-win-py312.lock')})
    (app/'sources.json').write_bytes((json.dumps(index,sort_keys=True,indent=2)+'\n').encode())
    release=folder/'release'
    release.mkdir()
    subprocess.run([sys.executable,'-I','-B','-c',
                    'from setuptools.build_meta import build_wheel; import sys; build_wheel(sys.argv[1])',str(release)],
                   cwd=stage,check=True,env={**os.environ,'SOURCE_DATE_EPOCH':'1767225600'})
    wheel,=release.glob('*.whl')
    check(wheel.name==f'plantarena_local-{VERSION}-py3-none-any.whl','Different wheel version')
    module(BASE/'build.py').validate_archive(wheel,assets)
    for file in (stage/'README.md',BASE/'requirements-win-py312.lock',app/'sources.json'):
        shutil.copyfile(file,release/file.name)
    shutil.copyfile(PREV/'README.md',release/'LEGACY.md')
    (release/'SHA256SUMS').write_bytes(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(release.iterdir())).encode())
    archive=folder/'PlantArena-Local-dev4.zip'
    with zipfile.ZipFile(archive,'x') as z:
        for path in sorted(release.iterdir()):
            info=zipfile.ZipInfo(path.name,(2026,1,1,0,0,0))
            z.writestr(info,path.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    result=dict(version=VERSION,source_commit=COMMIT,previous_wheel=PREVIOUS,previous_zip=ZIP,
                wheel=wheel.name,wheel_sha256=digest(wheel),bundle=archive.name,bundle_sha256=digest(archive),
                assets=len(assets),unchanged_dev3_assets=len(stable),source_index=digest(app/'sources.json'),
                build_inputs=index['build_inputs'],decimal_sources=DECIMAL)
    (folder/'build.json').write_bytes((json.dumps(result,indent=2)+'\n').encode())
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path,help='Fresh build directory')
    print(json.dumps(build(parser.parse_args().output)))
