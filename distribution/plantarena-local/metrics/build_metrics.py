"""Prepare a pinned overlay for the original private water wheel build."""
from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
VERSION = '0.1.0.dev2'
ORIGINAL = '0.1.0.dev1'
BASE = HERE.parent


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check(ok, why):
    if not ok:
        raise ValueError(why)


def build(destination):
    check(sys.version_info[:2] == (3,12), 'Build requires CPython 3.12')
    pins = json.loads((HERE/'inputs.json').read_bytes())
    for key,h in pins.items():
        path = ROOT/key
        check(path.is_file() and path.resolve().is_relative_to(ROOT) and not path.is_symlink() and
              digest(path) == h, 'Changed prerequisite '+key)
    # Import the pinned validator only after checking the original build tool.
    spec = importlib.util.spec_from_file_location('private_water_build', BASE/'build.py')
    original = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(original)
    required = [*original.ASSETS,'sim/profile_demo/service_coverage.py']
    check(set(required) <= pins.keys(), 'Every runtime dependency must be pinned')
    destination = destination.resolve()
    destination.mkdir(parents=True,exist_ok=False)
    stage = destination/'staging'
    package = stage/'plantarena_local'
    package.mkdir(parents=True)
    for key in required:
        path = package/key
        path.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/key,path)
        check(digest(path) == pins[key], 'Staged source drift '+key)
    for path in [BASE/'entry.py',HERE/'metrics_entry.py',HERE/'water_coverage.py']:
        shutil.copyfile(path,package/path.name)
    (package/'__init__.py').write_bytes(b'"""PlantArena local water-delivery development package."""\n')
    (package/'__main__.py').write_bytes(b'from .metrics_entry import main\nraise SystemExit(main())\n')
    source = {f.relative_to(package).as_posix():digest(f) for f in sorted(package.rglob('*')) if f.is_file()}
    config = (BASE/'wheel.toml').read_text(encoding='utf8')
    check(config.count(ORIGINAL)==1 and config.count('plantarena_local.entry:main')==1, 'Unexpected wheel metadata')
    config = config.replace(ORIGINAL, VERSION).replace('plantarena_local.entry:main','plantarena_local.metrics_entry:main')
    (stage/'pyproject.toml').write_bytes(config.encode('utf8'))
    shutil.copyfile(HERE/'README.md',stage/'README.md')
    shutil.copyfile(ROOT/'sim/profile_demo/requirements-pilot.txt',stage/'requirements-pilot.txt')
    receipt = dict(scope='water-delivery-development',version=VERSION,sha256=source,
                   build_inputs={str(f.relative_to(ROOT).as_posix()):digest(f) for f in
                        (Path(__file__), HERE/'README.md', HERE/'inputs.json', BASE/'wheel.toml', BASE/'build.py',
                         BASE/'requirements-win-py312.lock', ROOT/'sim/profile_demo/requirements-pilot.txt')})
    (package/'sources.json').write_bytes((json.dumps(receipt,indent=2,sort_keys=True)+'\n').encode('utf8'))
    release = destination/'release'
    release.mkdir()
    # A new process reads the staged project only. No imports from the working study.
    subprocess.run([sys.executable,'-I','-B','-c','from setuptools.build_meta import build_wheel; import sys; build_wheel(sys.argv[1])',
                    str(release)],cwd=stage,check=True,env={**os.environ,'SOURCE_DATE_EPOCH':'1767225600'})
    wheel,=release.glob('*.whl')
    check(wheel.name==f'plantarena_local-{VERSION}-py3-none-any.whl','Wrong package version')
    original.validate_archive(wheel,source)
    for path in (HERE/'README.md',BASE/'requirements-win-py312.lock',package/'sources.json',HERE/'inputs.json'):
        shutil.copyfile(path,release/path.name)
    sums = {f.name:digest(f) for f in sorted(release.iterdir())}
    (release/'SHA256SUMS').write_bytes(''.join(f'{h}  {name}\n' for name,h in sums.items()).encode())
    import zipfile
    bundle = destination/'plantarena-local-water-metrics.zip'
    with zipfile.ZipFile(bundle,'x') as archive:
        for path in sorted(release.iterdir()):
            info = zipfile.ZipInfo(path.name,(2026,1,1,0,0,0))
            archive.writestr(info,path.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    report = dict(version=VERSION,wheel=wheel.name,wheel_sha256=digest(wheel),bundle=bundle.name,
                  bundle_sha256=digest(bundle),files=len(source),source_identity=sums['sources.json'],
                  coverage_sha256=source['sim/profile_demo/service_coverage.py'])
    (destination/'build.json').write_bytes((json.dumps(report,indent=2)+'\n').encode())
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path,help='Fresh build directory')
    print(json.dumps(build(parser.parse_args().output)))
