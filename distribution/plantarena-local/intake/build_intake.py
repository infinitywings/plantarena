"""Build private dev3 from immutable dev2 sources and the reviewed intake."""
from __future__ import annotations

from hashlib import sha256
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
ROOT = HERE.parents[2]
VERSION = '0.1.0.dev3'
COMMIT = '5dca76457ec558b742d0e0c9e84d426a558424cd'


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def build(out):
    check(sys.version_info[:2]==(3,12),'CPython 3.12 required')
    frozen=json.loads((HERE/'inputs.json').read_bytes())
    check(frozen['source_commit']==COMMIT,'Source revision changed')
    pins=frozen['inputs']
    for key,h in pins.items():
        p=ROOT/key
        check(p.is_file() and p.resolve().is_relative_to(ROOT) and not p.is_symlink() and
              digest(p)==h,'Missing or changed build input '+key)
    # Reuse the frozen dev2 source staging, wheel validation and configuration.
    spec=importlib.util.spec_from_file_location('metrics_build',BASE/'metrics/build_metrics.py')
    old=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    out=out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    previous=old.build(out/'prerequisite')
    check(previous['wheel_sha256']==frozen['previous_wheel'],'dev2 prerequisite could not be reproduced')
    prev=out/'prerequisite/staging'
    stage=out/'staging'
    app=stage/'plantarena_local'
    manifest=json.loads((prev/'plantarena_local/sources.json').read_bytes())
    for key,h in manifest['sha256'].items():
        target=app/key
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(prev/'plantarena_local'/key,target)
        check(digest(target)==h,'Staging drift '+key)
    # The old coverage adapter checks that its package version matches metadata.
    # Change just that distribution identity. No kernel or threshold changes.
    coverage=app/'water_coverage.py'
    marker=b"PACKAGE_VERSION='0.1.0.dev2'"
    data=coverage.read_bytes()
    check(data.count(marker)==1,'Unexpected coverage adapter version')
    coverage.write_bytes(data.replace(marker,f"PACKAGE_VERSION='{VERSION}'".encode()))
    for key in ('sim/profile_demo/intake.py','sim/profile_demo/study_fairness.py',
                'sim/profile_demo/native_handoff_audit.py','sim/profile_demo/native_handoff_run.ps1',
                'sim/profile_demo/rolling_monitor.py','docs/research/evaluation-profile-v0.2/robot.example.json',
                'configs/robot/plantwide_robot_v1.json'):
        dst=app/key
        dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/key,dst)
        check(digest(dst)==pins[key],'Changed source '+key)
    shutil.copyfile(HERE/'intake_entry.py',app/'intake_entry.py')
    (app/'__main__.py').write_bytes(b'from .intake_entry import main\nraise SystemExit(main())\n')
    config=(prev/'pyproject.toml').read_text(encoding='utf8')
    for before,after in (
            ('0.1.0.dev2',VERSION),
            ('Local water-delivery detector studies on WNTR and EPANET',
             'Reviewed local EPANET and recorded robot handoff studies'),
            ('plantarena_local.metrics_entry:main','plantarena_local.intake_entry:main'),
            ('["sources.json",','["sources.json", "configs/robot/plantwide_robot_v1.json",'),
            ('["pilot_judge.mjs"]','["pilot_judge.mjs", "native_handoff_run.ps1"]')):
        check(config.count(before)==1,'Unexpected packaging declaration '+before)
        config=config.replace(before,after)
    (stage/'pyproject.toml').write_bytes(config.encode('utf8'))
    shutil.copyfile(HERE/'README.md',stage/'README.md')
    shutil.copyfile(prev/'requirements-pilot.txt',stage/'requirements-pilot.txt')
    source={p.relative_to(app).as_posix():digest(p) for p in sorted(app.rglob('*')) if p.is_file()}
    expected={k:v for k,v in manifest['sha256'].items() if k not in ('water_coverage.py','__main__.py')}
    check(all(source[k]==h for k,h in expected.items()),'Old module changed')
    index=dict(scope='local-water-and-recorded-robot-development',version=VERSION,source_commit=COMMIT,
               predecessor=previous,sha256=source,build_inputs={p.name:digest(p) for p in
                   (Path(__file__),HERE/'inputs.json',HERE/'README.md',HERE/'intake_entry.py',
                    BASE/'requirements-win-py312.lock')})
    (app/'sources.json').write_bytes((json.dumps(index,sort_keys=True,indent=2)+'\n').encode('utf8'))
    release=out/'release'
    release.mkdir()
    subprocess.run([sys.executable,'-I','-B','-c',
                    'from setuptools.build_meta import build_wheel; import sys; build_wheel(sys.argv[1])',
                    str(release)],cwd=stage,check=True,env={**os.environ,'SOURCE_DATE_EPOCH':'1767225600'})
    wheel,=release.glob('*.whl')
    check(wheel.name==f'plantarena_local-{VERSION}-py3-none-any.whl','Wrong installable version')
    validator=importlib.util.spec_from_file_location('local_validation',BASE/'build.py')
    validate=importlib.util.module_from_spec(validator)
    validator.loader.exec_module(validate)
    validate.validate_archive(wheel,source)
    for path in (HERE/'README.md',BASE/'requirements-win-py312.lock',app/'sources.json',HERE/'inputs.json'):
        shutil.copyfile(path,release/path.name)
    (release/'SHA256SUMS').write_bytes(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(release.iterdir())).encode())
    bundle=out/'plantarena-local-intake.zip'
    with zipfile.ZipFile(bundle,'x') as z:
        for item in sorted(release.iterdir()):
            info=zipfile.ZipInfo(item.name,(2026,1,1,0,0,0))
            z.writestr(info,item.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    result=dict(version=VERSION,previous_wheel=previous['wheel_sha256'],source_commit=COMMIT,
                wheel=wheel.name,wheel_sha256=digest(wheel),bundle=bundle.name,bundle_sha256=digest(bundle),
                assets=len(source),source_index=digest(app/'sources.json'),unchanged_dev2_assets=len(expected))
    (out/'build.json').write_bytes((json.dumps(result,indent=2)+'\n').encode())
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path,help='Fresh build directory')
    print(json.dumps(build(parser.parse_args().output)))
