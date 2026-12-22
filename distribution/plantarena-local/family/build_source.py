"""Build a deterministic, data-free water-family source ZIP from pinned local inputs.

From checkout root, python -I -S -B distribution/plantarena-local/family/build_source.py NEW_DIR
Optionally pass --bootstrap PATH to an identical PlantArena-checked-source.zip.
No study, wheel, solver or network access is required by the exporter.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
VERSION = 'plantarena.water_family.source.v1'
PLAN = '63399698e2d6ae053e87a6b54c40019725a5391f758f3f9c9e57b892f52eb893'
SOURCE_SET = '58376de868b161b7ac52a01aec81f3efaae5fb8881cd32658f1d098ea187199a'
ENGINE = '2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
PARENT = ROOT/'outputs/plantarena_checked_20261222/kit/build02/PlantArena-checked-source.zip'
PARENT_PIN = 'd3937010cd82063f89336f0e77153e307385b5a6b3c7e268ee6b613d4d14373b'
PARENT_MANIFEST = 'd5cb31fa40a0f3ff3ac008c220950531f5bf8dcbba3e8df0097ff98e826b7117'
BOOTSTRAP = {
    'install_dependencies.py', 'provision_engine.py', 'requirements-win-py312.lock',
    'wheels-win-py312.json', 'notices/notice-index.json', 'notices/third-party-notices.txt',
    'notices/EPANET-v2.2/LICENSE', 'notices/EPANET-v2.2/AUTHORS',
    'notices/EPANET-v2.3/LICENSE', 'notices/EPANET-v2.3/AUTHORS',
}
EXTRAS = {
    'sim/__init__.py', 'sim/profile_demo/__init__.py', 'sim/profile_demo/family_portable.py',
    'sim/profile_demo/family_contrasts.py', 'setup/review_water_family.py', 'START_HERE.md',
    'docs/evidence/plantarena-fixed-20261222/guest/sustained.json',
}
UNSAFE = re.compile(rb'(?i)[a-z]:[\\/]+(?:users|cps)[\\/]+|/(?:home|users|mnt)/'
                    rb'|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'
                    rb'|(?:sk-|gh[pousr]_|github_pat_)[a-z0-9_-]{28,}|[a-z]+://[^/\s@:]+:[^/\s@]+@'
                    rb'|(?:authorization:\s*bearer|(?:password|api[_-]?key|access_token)\s*[:=]\s*["\x27])')


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False)+'\n').encode()


def unique(items):
    obj = dict(items)
    check(len(obj) == len(items), 'Duplicate field in source inventory')
    return obj


def source(path):
    check(path.is_file() and not path.is_symlink() and path.resolve() == path
          and path.is_relative_to(ROOT), 'Missing or indirect source '+path.name)
    return path.read_bytes().replace(b'\r\n', b'\n')


def inherited(path, pins):
    """Take ten static members only. Never execute, install or extract the parent kit."""
    check(path.is_file() and not path.is_symlink(), 'Provide the original checked source ZIP with --bootstrap')
    data = path.read_bytes()
    check(sha(data) == PARENT_PIN, 'Unexpected checked source ZIP')
    with zipfile.ZipFile(io.BytesIO(data)) as parent:
        raw = parent.read('sources.json')
        check(sha(raw) == PARENT_MANIFEST and len(set(parent.namelist())) == 47, 'Changed checked manifest')
        meta = json.loads(raw, object_pairs_hook=unique)
        check(meta['engine_sha256'] == ENGINE and meta['external_wheels'] == 24
              and meta['third_party_notices'] == 54, 'Unexpected bootstrap metadata')
        files = {key: parent.read(key) for key in sorted(BOOTSTRAP)}
    check(all(sha(data) == meta['sha256'][key] == pins[key] for key, data in files.items()),
          'Installer, wheel inventory or notice digest changed')
    return files


def members(bootstrap=PARENT):
    raw = source(HERE/'sources.lock.json')
    lock = json.loads(raw, object_pairs_hook=unique)
    check(set(lock) == {'version', 'registered_plan_sha256', 'sources', 'extras', 'bootstrap'}
          and lock['version'] == VERSION and lock['registered_plan_sha256'] == PLAN
          and set(lock['extras']) == EXTRAS and set(lock['bootstrap']) == BOOTSTRAP,
          'Unexpected kit lock or file set')
    # This canonical map is the complete sources object from the registered
    # plan. A bare checkout needs no copy of the acquisition or its records.
    frozen = lock['sources']
    check(len(frozen) == 52 and sha(json.dumps(frozen, sort_keys=True, separators=(',', ':')).encode())
          == SOURCE_SET, 'Registered source list or digest changed')
    files = inherited(bootstrap, lock['bootstrap'])
    for name, expected in {**frozen, **lock['extras']}.items():
        raw_path = PurePosixPath(name)
        check(name == raw_path.as_posix() and not raw_path.is_absolute() and '..' not in raw_path.parts
              and ':' not in name and '\\' not in name and 'outputs' not in raw_path.parts
              and raw_path.suffix in {'.py', '.ps1', '.mjs', '.json', '.md'}, 'Unsafe path '+name)
        payload = source((HERE if name == 'START_HERE.md' else ROOT)/name)
        check(sha(payload) == expected, 'Pin mismatch '+name)
        files[name] = payload
    check(len(files) == len({n.casefold() for n in files}) == 69, 'Member collision')
    for name, data in files.items():
        check(not data.startswith((b'MZ', b'PK\x03\x04', b'\x7fELF')) and b'\x00' not in data
              and not UNSAFE.search(data), 'Binary, local path or sensitive marker in '+name)
        data.decode('utf-8')
    manifest = dict(version=VERSION, portable=True, registered_plan_sha256=PLAN,
                    registered_source_map_sha256=SOURCE_SET, registered_sources=len(frozen),
                    build_script_sha256=sha(source(HERE/'build_source.py')), lock_sha256=sha(raw),
                    parent_bundle_sha256=PARENT_PIN, parent_sources_sha256=PARENT_MANIFEST,
                    inherited_unchanged=sorted(BOOTSTRAP), engine_sha256=ENGINE,
                    external_wheels=24, third_party_notices=54, native_robot=False,
                    scope='Private water-delivery source kit. The reviewer needs separate sealed evidence. '
                          'New acquisitions require the external diagnostic and pinned dependencies.',
                    sha256={n: sha(d) for n, d in files.items()})
    files['sources.json'] = encode(manifest)
    return files


def build(output, bootstrap=PARENT):
    files = members(bootstrap)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', allowZip64=False) as bundle:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, (2026, 12, 22, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    output.mkdir(parents=True, exist_ok=False)
    path = output/'PlantArena-family-source.zip'
    with path.open('xb') as f:
        f.write(stream.getvalue())
    with zipfile.ZipFile(path) as bundle:
        check(bundle.namelist() == sorted(files) and all(bundle.read(name) == data for name, data in files.items()),
              'ZIP readback differs')
    manifest = json.loads(files['sources.json'])
    result = dict(version=VERSION, bundle=path.name, bundle_sha256=sha(path.read_bytes()),
                  bytes=path.stat().st_size, members=len(files), sources_sha256=sha(files['sources.json']),
                  lock_sha256=manifest['lock_sha256'], parent_bundle_sha256=PARENT_PIN,
                  registered_plan_sha256=PLAN, registered_sources=52, third_party_notices=54,
                  separate_engine_sha256=ENGINE, native_robot=False, solver_binaries_included=0,
                  wheels_included=0, studies_included=0, admitted=False, formal_rank=None)
    for name, body in [('sources.json', files['sources.json']), ('build.json', encode(result))]:
        with (output/name).open('xb') as f:
            f.write(body)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('output', type=Path, help='new output directory')
    parser.add_argument('--bootstrap', type=Path, default=PARENT, help='pinned PlantArena-checked-source.zip')
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.output, args.bootstrap)))
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
