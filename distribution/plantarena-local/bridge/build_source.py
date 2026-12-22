"""Deterministic local source kit. Run with CPython 3.12 -I -S -B.

Reuse the checked kit's frozen source selection and notice verification.
The archive contains no wheels, recordings, participant files or native binaries.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
from pathlib import Path, PurePosixPath
import zipfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'checked'
ROOT = HERE.parents[2]
VERSION = 'plantarena.bridge.source.v1'
PARENT_BUILDER = '88efcd65014880b10d7ffb18c770581175212d09f3300459d18ec100956a3d79'
PARENT_LOCK = '3483a9a40d2c2de06edf684e27c9979fd57af839aef93cb2c6cec230b25851e6'
PARENT_MANIFEST = 'd5cb31fa40a0f3ff3ac008c220950531f5bf8dcbba3e8df0097ff98e826b7117'
MODULES = ('bridge', 'flow_brief', 'reserve_study', 'reserve_review', 'water_structure', 'completion_report')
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
    # The original builder is an immutable fixture. Execute the exact bytes
    # after checking its digest, with no writes or imports from the checkout.
    script = BASE / 'build_source.py'
    code = source(script, PARENT_BUILDER)
    source(BASE / 'sources.lock.json', PARENT_LOCK)
    spec = importlib.util.spec_from_file_location('_checked_export', script)
    module = importlib.util.module_from_spec(spec)
    exec(compile(code, str(script), 'exec'), vars(module))
    files = module.collect()
    digest = files.pop('sources.json')
    manifest = json.loads(digest)
    check(sha(digest) == PARENT_MANIFEST and manifest['version'] == 'plantarena.checked.source.v1'
          and len(files) == 46 and {name: sha(data) for name, data in files.items()} == manifest['sha256'],
          'Checked kit parent differs from its frozen release')
    check(not set(files).intersection(ADDED) and OVERLAY <= set(files), 'Unexpected parent selection')
    return files, manifest


def members():
    files, previous = parent()
    locked = (HERE / 'sources.lock.json').read_bytes()
    pins = json.loads(locked)
    check(set(pins) == {'version', 'parent_sources_sha256', 'additional', 'launcher'} and
          pins['version'] == VERSION and pins['parent_sources_sha256'] == PARENT_MANIFEST and
          set(pins['additional']) == ADDED and set(pins['launcher']) == OVERLAY, 'Changed bridge selection')
    for group, folder in [('additional', ROOT), ('launcher', HERE)]:
        for name, pin in pins[group].items():
            files[name] = source(folder / name, pin)
    check(len(files) == 52 and len({n.casefold() for n in files}) == 52, 'Repeated member')
    for name, raw in files.items():
        path = PurePosixPath(name)
        check(name == path.as_posix() and not path.is_absolute() and ':' not in name and '\\' not in name
              and '..' not in path.parts and 'outputs' not in path.parts, 'Untrusted member name')
        check(not raw.startswith((b'MZ', b'PK\x03\x04', b'\x7fELF')) and b'\0' not in raw,
              'Binary in source archive')
        raw.decode('utf8')
    manifest = dict(version=VERSION, portable=True, native_robot=False, engine_sha256=previous['engine_sha256'],
                    external_wheels=previous['external_wheels'], third_party_notices=previous['third_party_notices'],
                    scope='Local diagnostic. Both reserve joins and archived handoff. Native binaries separate.',
                    build_script_sha256=sha(Path(__file__).read_bytes()), lock_sha256=sha(locked),
                    parent_sources_sha256=PARENT_MANIFEST, parent_lock_sha256=PARENT_LOCK,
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
    path = output / 'PlantArena-bridge-source.zip'
    with path.open('xb') as target:
        target.write(data.getvalue())
    with zipfile.ZipFile(path, 'r') as archive:
        check(archive.namelist() == sorted(files) and archive.testzip() is None
              and all(archive.read(k) == files[k] for k in files), 'ZIP export mismatch')
    manifest = json.loads(files['sources.json'])
    result = dict(version=VERSION, bundle=path.name, bundle_sha256=sha(path.read_bytes()),
                  bytes=path.stat().st_size, members=len(files), sources_sha256=sha(files['sources.json']),
                  lock_sha256=manifest['lock_sha256'], parent_sources_sha256=PARENT_MANIFEST,
                  inherited_unchanged=44, added=6, replaced=2, third_party_notices=54,
                  separate_engine_sha256=manifest['engine_sha256'], modified_engine_required_separately=True,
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
