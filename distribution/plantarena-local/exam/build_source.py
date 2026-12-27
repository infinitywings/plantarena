"""Deterministic local source kit. Run with CPython 3.12 -I -S -B.

Reuse the scheduled kit's frozen source selection and notice verification.
The archive contains no wheels, recordings, participant files or native binaries.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
from pathlib import Path, PurePosixPath
import sys
import zipfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'scheduled'
ROOT = HERE.parents[2]
VERSION = 'plantarena.exam.source.v1'
PARENT_BUILDER = 'ffedc87088954e2b69d89aa4fe4ae7c89cf7ab43e8bb782e5fe702a0d4624956'
PARENT_LOCK = '68ee00d96993f7c0715b21652ae1bd035da98516bb7f747d5d5419039f8c34ac'
PARENT_MANIFEST = 'ec8806de1392afd8a641d5c93eb23f0ebaa46d65d625181b1fd27de929d81a20'
RELEASE_METADATA = 'c1e3e608a6631b340f147742215e4a83d4280025feba166b82b3f5e150570506'
MODULES = ('fixed_study', 'exam_source', 'exam_selector', 'passive_rules', 'passive_readback')
ADDED = {'sim/profile_demo/' + name + '.py' for name in MODULES}
OVERLAY = {'plantarena.py', 'START_HERE.md'}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def source(path, expected):
    check(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(ROOT),
          'Missing or indirect input ' + path.name)
    data = path.read_bytes()
    check(sha(data) == expected, 'Pin mismatch ' + path.name)
    return data


def parent():
    record = json.loads(source(ROOT / 'docs/evidence/plantarena-schedule-20261222/release/build.json',
                               RELEASE_METADATA))
    check(record['sources_sha256'] == PARENT_MANIFEST and record['lock_sha256'] == PARENT_LOCK
          and record['members'] == 57, 'Unexpected previous release receipt')
    script = BASE / 'build_source.py'
    source(script, PARENT_BUILDER)
    source(BASE / 'sources.lock.json', PARENT_LOCK)
    spec = importlib.util.spec_from_file_location('_scheduled_export', script)
    module = importlib.util.module_from_spec(spec)
    check(sys.dont_write_bytecode, 'Use python -B to avoid writing into the parent kit.')
    spec.loader.exec_module(module)
    files = module.members()
    digest = files.pop('sources.json')
    manifest = json.loads(digest)
    check(sha(digest) == PARENT_MANIFEST and manifest['version'] == 'plantarena.scheduled.source.v1'
          and len(files) == 56 and {name: sha(data) for name, data in files.items()} == manifest['sha256'],
          'Scheduled kit parent differs from its frozen release')
    check(not set(files).intersection(ADDED) and OVERLAY <= set(files), 'Unexpected parent selection')
    return files, manifest


def members():
    files, previous = parent()
    locked = (HERE / 'sources.lock.json').read_bytes()
    pins = json.loads(locked)
    check(set(pins) == {'version', 'parent_sources_sha256', 'additional', 'launcher'} and
          pins['version'] == VERSION and pins['parent_sources_sha256'] == PARENT_MANIFEST and
          set(pins['additional']) == ADDED and set(pins['launcher']) == OVERLAY, 'Changed exam selection')
    for group, folder in [('additional', ROOT), ('launcher', HERE)]:
        for name, pin in pins[group].items():
            files[name] = source(folder / name, pin)
    check(len(files) == 61 and len({n.casefold() for n in files}) == 61, 'Repeated member')
    for name, raw in files.items():
        path = PurePosixPath(name)
        check(name == path.as_posix() and not path.is_absolute() and ':' not in name and '\\' not in name
              and '..' not in path.parts and 'outputs' not in path.parts, 'Untrusted member name')
        check(not raw.startswith((b'MZ', b'PK\x03\x04', b'\x7fELF')) and b'\0' not in raw,
              'Binary in source archive')
        raw.decode('utf8')
    manifest = dict(version=VERSION, portable=True, native_robot=False, engine_sha256=previous['engine_sha256'],
                    external_wheels=previous['external_wheels'], third_party_notices=previous['third_party_notices'],
                    scope='Offline paired JSON monitors plus scheduled studies. External engine for new water studies only.',
                    build_script_sha256=sha(Path(__file__).read_bytes()), lock_sha256=sha(locked),
                    parent_sources_sha256=PARENT_MANIFEST, parent_lock_sha256=PARENT_LOCK,
                    parent_release_sha256=RELEASE_METADATA,
                    additions=sorted(ADDED), replacements=sorted(OVERLAY),
                    sha256={k: sha(v) for k, v in sorted(files.items())})
    files['sources.json'] = (json.dumps(manifest, indent=2, sort_keys=True) + '\n').encode()
    return files


def build(output):
    files = members()
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as archive:
        for name, raw in sorted(files.items()):
            entry = zipfile.ZipInfo(name, (2026, 12, 22, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, raw, compress_type=zipfile.ZIP_DEFLATED)
    output.mkdir(parents=True, exist_ok=False)
    path = output / 'PlantArena-exam-source.zip'
    with path.open('xb') as target:
        target.write(data.getvalue())
    with zipfile.ZipFile(path, 'r') as archive:
        check(archive.namelist() == sorted(files) and archive.testzip() is None
              and all(archive.read(k) == files[k] for k in files), 'ZIP export mismatch')
    manifest = json.loads(files['sources.json'])
    result = dict(version=VERSION, bundle=path.name, bundle_sha256=sha(path.read_bytes()),
                  bytes=path.stat().st_size, members=len(files), sources_sha256=sha(files['sources.json']),
                  lock_sha256=manifest['lock_sha256'], parent_sources_sha256=PARENT_MANIFEST,
                  inherited_unchanged=54, added=5, replaced=2, third_party_notices=54,
                  separate_engine_sha256=manifest['engine_sha256'], modified_engine_required_for_new_water_study_only=True,
                  native_robot=False, solver_binaries_included=0, wheels_included=0, admitted=False, formal_rank=None)
    with (output / 'sources.json').open('xb') as f:
        f.write(files['sources.json'])
    with (output / 'build.json').open('x', encoding='utf8', newline='\n') as f:
        json.dump(result, f, indent=2)
        f.write('\n')
    print(json.dumps(result))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    build(parser.parse_args().output.resolve())
