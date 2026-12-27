"""Stage unchanged PlantArena modules under a private package, produce a water-only wheel."""
import argparse
from base64 import urlsafe_b64encode
from hashlib import sha256
from pathlib import Path
import csv
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CONTRACT = 'docs/research/evaluation-profile-v0.2/'
MODULES = ('__init__.py','study.py','pilot.py','pilot_profile.py','pilot_backends.py','pilot_audit.py',
           'pilot_judge.mjs','guarded_water.py','guarded_readback.py','audit.py',
           'detector_gateway.py','detector_host.py','example_user_detector.py','native_handoff.py')
ASSETS = ['sim/__init__.py', *('sim/profile_demo/'+name for name in MODULES),
          *(CONTRACT+name for name in ('water.example.json','evaluation-profile.schema.json',
                                     'adjudicate.mjs','conformance.mjs'))]


def validate_archive(archive,manifest):
    with zipfile.ZipFile(archive) as z:
        files = z.namelist()
        if len(files)!=len(set(files)):
            raise ValueError('Duplicate wheel entry')
        record, = [p for p in files if p.endswith('.dist-info/RECORD')]
        indexed = {}
        for name, checksum, size in csv.reader(io.StringIO(z.read(record).decode())):
            if name!=record:
                data = z.read(name)
                expected = urlsafe_b64encode(sha256(data).digest()).decode().rstrip('=')
                if checksum!='sha256='+expected or int(size)!=len(data):
                    raise ValueError('Incorrect wheel record '+name)
            indexed[name] = checksum
        if set(indexed)!=set(files):
            raise ValueError('Missing wheel record')
        resources = {n.removeprefix('plantarena_local/') for n in files if n.startswith('plantarena_local/')}
        if resources!=set(manifest)|{'sources.json'}:
            raise ValueError('Unexpected wheel assets')
        for name,digest in manifest.items():
            if sha256(z.read('plantarena_local/'+name)).hexdigest()!=digest:
                raise ValueError('Changed staged file '+name)


def make_wheel(output):
    if sys.version_info[:2]!=(3,12):
        raise RuntimeError('Build with Python 3.12')
    from setuptools.build_meta import build_wheel
    output=output.resolve()
    output.mkdir(parents=True,exist_ok=False)
    stage=output/'staging'
    package=stage/'plantarena_local'
    package.mkdir(parents=True)
    (package/'__init__.py').write_bytes(b'"""PlantArena local water-delivery development package."""\n')
    (package/'__main__.py').write_bytes(b'from .entry import main\nraise SystemExit(main())\n')
    shutil.copyfile(HERE/'entry.py', package/'entry.py')
    for name in ASSETS:
        src=ROOT/name
        if not src.is_file() or src.is_symlink() or not src.resolve().is_relative_to(ROOT):
            raise FileNotFoundError('Missing or unsafe source '+name)
        (package/name).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,package/name)
    files={f.relative_to(package).as_posix():sha256(f.read_bytes()).hexdigest()
           for f in sorted(package.rglob('*')) if f.is_file()}
    receipt={'scope':'water-delivery-development','sha256':files}
    (package/'sources.json').write_bytes((json.dumps(receipt,indent=2,sort_keys=True)+'\n').encode())
    shutil.copyfile(HERE/'wheel.toml',stage/'pyproject.toml')
    shutil.copyfile(HERE/'README.md',stage/'README.md')
    shutil.copyfile(ROOT/'sim/profile_demo/requirements-pilot.txt',stage/'requirements-pilot.txt')
    release=output/'release'
    release.mkdir()
    os.environ.setdefault('SOURCE_DATE_EPOCH','1767225600')
    previous=Path.cwd()
    try:
        os.chdir(stage)
        wheel=release/build_wheel(str(release))
    finally:
        os.chdir(previous)
    validate_archive(wheel,files)
    shutil.copyfile(HERE/'README.md',release/'README.md')
    shutil.copyfile(HERE/'requirements-win-py312.lock',release/'requirements-win-py312.lock')
    shutil.copyfile(package/'sources.json',release/'sources.json')
    checks={f.name:sha256(f.read_bytes()).hexdigest() for f in sorted(release.iterdir())}
    (release/'SHA256SUMS').write_bytes(''.join(f'{h}  {n}\n' for n,h in checks.items()).encode())
    bundle=output/'plantarena-local-water.zip'
    with zipfile.ZipFile(bundle,'x',compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(release.iterdir()):
            info=zipfile.ZipInfo(path.name,(2026,1,1,0,0,0))
            archive.writestr(info,path.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    descriptor={'wheel':wheel.name,'wheel_sha256':checks[wheel.name],'bundle_sha256':sha256(bundle.read_bytes()).hexdigest(),
                'files':len(files),'source_identity':checks['sources.json']}
    (output/'build.json').write_text(json.dumps(descriptor,indent=2)+'\n',encoding='utf-8')
    return descriptor


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path,help='Fresh build directory')
    print(json.dumps(make_wheel(parser.parse_args().output)))
