"""Deterministic guided source export and independent ZIP readback (Python 3.12+).

--show-pins prints the proposed UTF-8 lock. Missing inputs are null and
prevent building. Review changes before writing the guided lock. Pass a
fresh directory for export. Verify either a ZIP or the entire output folder
with --verify PATH --sha256 ORIGINAL_ZIP_SHA256. Neither path imports kit
code, opens a study, executes a solver or contacts a dependency service.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PARENT = ROOT/'docs/evidence/plantarena-family-20261222/PlantArena-family-source.zip'
ZIP_PIN = 'ed341597acf94503c7a4c1099c43bbe0adca9b9315c10f5f7d66fa718df6e735'
SOURCE_PIN = '399279e00724d8d414566b2ff0ff7c2a2c68f2fd7a89cca6a74bcb663d006b2b'
ENGINE = '2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
VERSION = 'plantarena.guided.source.v1.1'
BUNDLE = 'PlantArena-guided-source.zip'
OVERLAY = ('START_HERE.md', 'setup/guided_water.py', 'setup/plantarena.py',
           'sim/profile_demo/guided_handoff.py', 'sim/profile_demo/guided_review.py',
           'sim/profile_demo/guided_report.py')
RENAME = {'START_HERE.md': 'FAMILY.md', 'sources.json': 'family-sources.json'}
STAMP = (2026, 12, 22, 0, 0, 0)
MODE = 0o100644 << 16
UNSAFE = re.compile(rb'(?i)[a-z]:[\\/]+(?:users|cps)[\\/]+|/(?:home|users|mnt)/'
                    rb'|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'
                    rb'|(?:sk-|gh[pousr]_|github_pat_)[a-z0-9_-]{28,}|[a-z]+://[^/\s@:]+:[^/\s@]+@'
                    rb'|(?:authorization:\s*bearer|(?:password|api[_-]?key|access_token)\s*[:=]\s*["\x27])')


def check(ok, why):
    if not ok:
        raise ValueError(why)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, allow_nan=False)+'\n').encode()


def unique(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs), 'Duplicate field in source index')
    return obj


def digest_map(files):
    return {name: sha(raw) for name, raw in files.items()}


def regular(path):
    check(path.is_file() and not path.is_symlink() and path.resolve() == path.absolute(),
          'Missing or indirect input '+path.name)
    return path.read_bytes()


def source(path):
    """Normalize only checkout line endings. Original kit payloads are byte-pinned."""
    check(path.is_relative_to(ROOT), 'Source outside checkout')
    raw = regular(path).replace(b'\r\n', b'\n')
    check(b'\r' not in raw and not raw.startswith(b'\xef\xbb\xbf'), 'Use UTF-8 without BOM '+path.name)
    return raw


def screen(name, raw):
    path = PurePosixPath(name)
    check(path.as_posix() == name and not path.is_absolute() and not {'..', 'outputs'} & set(path.parts)
          and re.fullmatch(r'[A-Za-z0-9_./-]+', name), 'Unsafe source name')
    check(raw and b'\0' not in raw and not raw.startswith((b'MZ', b'PK\x03\x04', b'\x7fELF'))
          and not UNSAFE.search(raw), 'Binary, sensitive marker or host path in '+name)
    raw.decode('utf-8')


def family():
    data = regular(PARENT)
    check(sha(data) == ZIP_PIN, 'Unexpected family release')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        index = z.read('sources.json')
        check(sha(index) == SOURCE_PIN, 'Unexpected family manifest')
        old = json.loads(index, object_pairs_hook=unique)
        check(old['version'] == 'plantarena.water_family.source.v1' and old['engine_sha256'] == ENGINE
              and old['registered_sources'] == 52 and old['external_wheels'] == 24
              and old['third_party_notices'] == 54 and not z.comment and len(z.infolist()) == 70
              and z.namelist() == sorted([*old['sha256'], 'sources.json']), 'Family inventory drift')
        files = {name: z.read(name) for name in old['sha256']}
    check(digest_map(files) == old['sha256'], 'Changed family contents')
    files['sources.json'] = index
    preserved = {RENAME.get(name, name): raw for name, raw in files.items()}
    check(len(preserved) == 70 and not preserved.keys() & set(OVERLAY), 'Conflicting inherited path')
    return preserved, old


def lock_for(pins):
    return dict(version=VERSION, parent_bundle_sha256=ZIP_PIN, parent_sources_sha256=SOURCE_PIN,
                overlay_sha256_lf=pins)


def overlay(preview=False):
    files = {}
    for name in OVERLAY:
        path = (HERE if name == 'START_HERE.md' else ROOT)/name
        if preview and not path.exists():
            continue
        raw = source(path)
        screen(name, raw)
        if name.endswith('.py'):
            compile(raw, name, 'exec', dont_inherit=True)
        files[name] = raw
    return files


def show_pins():
    proposed = digest_map(overlay(preview=True))
    return lock_for({name: proposed.get(name) for name in OVERLAY})


def locked():
    raw = source(HERE/'sources.lock.json')
    obj = json.loads(raw, object_pairs_hook=unique)
    pins = obj['overlay_sha256_lf']
    check(obj == lock_for(pins) and set(pins) == set(OVERLAY) and all(
        type(v) is str and re.fullmatch('[0-9a-f]{64}', v) for v in pins.values()),
        'Incomplete or unexpected overlay lock. Review --show-pins first.')
    return pins, sha(raw)


def manifest(old, hashes, lock_sha256):
    return dict(version=VERSION, parent_bundle_sha256=ZIP_PIN, parent_sources_sha256=SOURCE_PIN,
                inherited_count=70, renamed=RENAME, additions=list(OVERLAY),
                build_script_sha256=sha(source(HERE/'build_source.py')), lock_sha256=lock_sha256,
                paths='POSIX relative names. LF for overlays. Original family bytes preserved.',
                portable=True, native_robot=False, engine_sha256=ENGINE, external_wheels=24,
                third_party_notices=54, registered_sources=old['registered_sources'],
                registered_source_map_sha256=old['registered_source_map_sha256'],
                registered_plan_sha256=old['registered_plan_sha256'],
                scope='Local development sources only. Evidence, solver and dependencies supplied separately.',
                sha256=hashes)


def members():
    files, old = family()
    pins, lock_hash = locked()
    added = overlay()
    for name, data in added.items():
        check(sha(data) == pins[name], 'Overlay pin mismatch '+name)
    files.update(added)
    check(len(files) == len({k.casefold() for k in files}) == 70+len(OVERLAY), 'Repeated source member')
    for name, data in files.items():
        screen(name, data)
    files['sources.json'] = encode(manifest(old, digest_map(files), lock_hash))
    return files


def pack(files):
    """Stored members avoid compression-library differences between build hosts."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', allowZip64=False) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, STAMP)
            info.create_system = 3
            info.external_attr = MODE
            archive.writestr(info, files[name], compress_type=zipfile.ZIP_STORED)
    return out.getvalue()


def metadata(data, index):
    obj = json.loads(index, object_pairs_hook=unique)
    return dict(version=VERSION, bundle=BUNDLE, bundle_sha256=sha(data), bytes=len(data),
                members=len(obj['sha256'])+1, sources_sha256=sha(index), lock_sha256=obj['lock_sha256'],
                parent_bundle_sha256=ZIP_PIN, parent_sources_sha256=SOURCE_PIN,
                inherited_count=70, overlay_count=len(OVERLAY), third_party_notices=54,
                wheels_included=0, solver_binaries_included=0, studies_included=0,
                separate_engine_sha256=ENGINE, native_robot=False, admitted=False, formal_rank=None)


def verify(path, expected):
    """Use the original family ZIP and reviewed lock, independent of the live overlay files."""
    path = path.absolute()
    folder = path.is_dir()
    if folder:
        check(path.resolve() == path and {p.name for p in path.iterdir()} == {BUNDLE, 'build.json', 'sources.json'},
              'Unexpected build directory contents')
    data = regular(path/BUNDLE if folder else path)
    check(sha(data) == expected, 'ZIP digest mismatch')
    inherited, old = family()
    pins, lock_hash = locked()
    expected_hashes = dict(digest_map(inherited), **pins)
    index = encode(manifest(old, expected_hashes, lock_hash))
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        check(not archive.comment and archive.namelist() == sorted([*expected_hashes, 'sources.json']),
              'Unregistered ZIP layout')
        for entry in archive.infolist():
            name = entry.filename
            check(entry.orig_filename == name and entry.compress_type == zipfile.ZIP_STORED
                  and entry.date_time == STAMP and entry.external_attr == MODE and entry.create_system == 3
                  and not entry.flag_bits and not entry.extra and not entry.comment, 'Noncanonical ZIP member')
            raw = archive.read(entry)
            screen(name, raw)
            if name == 'sources.json':
                check(raw == index, 'Manifest drift')
            elif name in inherited:
                check(raw == inherited[name], 'Inherited payload drift '+name)
            else:
                check(b'\r' not in raw and sha(raw) == pins[name], 'Changed overlay '+name)
    result = metadata(data, index)
    if folder:
        check(regular(path/'sources.json') == index and regular(path/'build.json') == encode(result),
              'External build metadata mismatch')
    return result


def build(output):
    files = members()
    data = pack(files)
    index = files['sources.json']
    result = metadata(data, index)
    output = output.resolve()
    check(not output.is_relative_to(PARENT.parent) and not output.is_relative_to(HERE),
          'Keep exports separate from the release inputs')
    output.mkdir(parents=True, exist_ok=False)
    for name, raw in ((BUNDLE, data), ('sources.json', index), ('build.json', encode(result))):
        with (output/name).open('xb') as f:
            f.write(raw)
    return verify(output, result['bundle_sha256'])


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument('output', type=Path, nargs='?', help='fresh export directory')
    cli.add_argument('--show-pins', action='store_true', help='print proposed overlay lock only')
    cli.add_argument('--verify', type=Path, help='ZIP or export directory')
    cli.add_argument('--sha256', help='original ZIP hash for verification')
    args = cli.parse_args()
    if sum((args.output is not None, args.show_pins, args.verify is not None)) != 1 or (
            (args.verify is None) != (args.sha256 is None)):
        cli.error('Use NEW_DIR, --show-pins, or --verify PATH --sha256 DIGEST')
    try:
        if args.show_pins:
            result = show_pins()
            sys.stdout.buffer.write(encode(result))
            return 0 if all(result['overlay_sha256_lf'].values()) else 2
        result = build(args.output) if args.output else verify(args.verify, args.sha256.lower())
        print(json.dumps(result, allow_nan=False))
        return 0
    except (OSError, SyntaxError, KeyError, TypeError, ValueError, zipfile.BadZipFile) as exc:
        cli.error(str(exc))


if __name__ == '__main__':
    raise SystemExit(main())
