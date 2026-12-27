"""Deterministic gravity source kit and readback. Standard library only.

Use --show-pins to review a candidate lock. Missing overlays are null and
return status 2. Build with a fresh positional directory after finalizing
the lock. Use --verify DIR_OR_ZIP --sha256 EXTERNAL_ZIP_HASH for readback.
The builder neither reads study outputs nor imports or runs bundled code.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PARENT = ROOT/'docs/evidence/plantarena-guided-20261222/revised/PlantArena-guided-source.zip'
ZIP_PIN = '4455d7471b90222f65541404c0908fcc3173706f9507c3c33fc1d7d33a91d9ba'
MANIFEST_PIN = 'bd20d2972d47dbf5813de4f729116698cb022fa4359b9550ded8b9017062190b'
ENGINE = '2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
PLAN_PIN = '6f6ed33c223ce075b331f09582196fc6ee837e55e1cf22aec741a0aa70748356'
MAP_PIN = '1012f127f69469162c094eaca6e27844c1d7b79918258261a14eadc301432d25'
DESIGN = 'configs/design/elevated_delivery_v1.json'
DESIGN_PIN = '658752d9da9cb591697f201380b27847439618ce7ce36a4fe4ead2dd58cd4699'
DETECTOR = 'docs/evidence/plantarena-guided-20261222/first-use/detector.json'
DETECTOR_PIN = '6bef02ef785ce545c260b7f06e6a1cd2d69930c7b8ca80f9e9e5b1a2ac04afc4'
VERSION = 'plantarena.gravity.source.v1.1'
BUNDLE = 'PlantArena-gravity-source.zip'
STAMP = (2026, 12, 22, 0, 0, 0)
MODE = 0o100644 << 16
RENAME = {'START_HERE.md': 'GUIDE.md', 'sources.json': 'guided-sources.json'}
REGISTERED = (
    DESIGN, 'setup/service_study.py',
    *('sim/profile_demo/gravity_'+name+'.py' for name in
      ('engine', 'service', 'review', 'profile', 'report', 'study')),
    *('sim/profile_demo/boundary_'+name+'.py' for name in
      ('worker', 'policy', 'exam', 'replay', 'sources')),
)
ADDITIONS = ('START_HERE.md', 'setup/compare_defenses.py', 'setup/compare_networks.py',
             'sim/profile_demo/gravity_compare.py', 'sim/profile_demo/gravity_cells.py',
             'sim/profile_demo/gravity_reference.py', 'setup/compare_gravity_reference.py',
             'configs/design/elevated_independent_reference_v1.json')
OVERLAY = REGISTERED + ADDITIONS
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
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False)+'\n').encode()


def unique(items):
    out = dict(items)
    check(len(out) == len(items), 'Duplicate JSON key')
    return out


def regular(path):
    name = Path(os.path.abspath(path))
    check(name.is_file() and name.resolve() == name and not name.is_symlink(),
          'Missing or indirect input '+name.name)
    return name.read_bytes()


def source(path):
    check(path.is_relative_to(ROOT), 'Source outside checkout')
    data = regular(path).replace(b'\r\n', b'\n')
    check(b'\r' not in data and not data.startswith(b'\xef\xbb\xbf'), 'Expected UTF-8 without BOM')
    return data


def inspect(name, data):
    path = PurePosixPath(name)
    check(path.as_posix() == name and not path.is_absolute() and not {'..', 'outputs'} & set(path.parts)
          and re.fullmatch(r'[A-Za-z0-9_./-]+', name), 'Unsafe ZIP path')
    check(data and b'\0' not in data and not data.startswith((b'MZ', b'\x7fELF', b'PK\x03\x04'))
          and not UNSAFE.search(data), 'Unexpected binary or private path or marker in '+name)
    text = data.decode('utf-8')
    if name in OVERLAY and name.endswith('.py'):
        ast.parse(text, filename=name)
    if name.endswith('.json'):
        json.loads(data, object_pairs_hook=unique)


def entries(data):
    """Read only the canonical, stored-file ZIP format. Never extract a supplied path."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        check(not z.comment and names == sorted(names) and len({k.casefold() for k in names}) == len(names),
              'ZIP order, duplicate or comment')
        result = {}
        for info in z.infolist():
            name = info.filename
            check(info.orig_filename == name and info.compress_type == zipfile.ZIP_STORED and
                  info.date_time == STAMP and info.external_attr == MODE and info.create_system == 3
                  and not info.extra and not info.flag_bits and not info.comment, 'Unexpected ZIP metadata')
            raw = z.read(info)
            inspect(name, raw)
            result[name] = raw
    return result


def inherited():
    data = regular(PARENT)
    check(sha(data) == ZIP_PIN, 'Changed guided source ZIP')
    items = entries(data)
    index = items['sources.json']
    check(sha(index) == MANIFEST_PIN and len(items) == 77, 'Unexpected guided ZIP or manifest')
    old = json.loads(index, object_pairs_hook=unique)
    check(old['version'] == 'plantarena.guided.source.v1.1' and old['engine_sha256'] == ENGINE
          and old['external_wheels'] == 24 and old['third_party_notices'] == 54 and
          old['sha256'] == {k: sha(v) for k, v in items.items() if k != 'sources.json'},
          'Mismatch in guided contents or bootstrap')
    out = {RENAME.get(k, k): v for k, v in items.items()}
    check(len(out) == 77 and not set(out).intersection((*OVERLAY, DETECTOR)), 'Member name collision')
    return out


def registration(files):
    """Validate the exact 54 inherited and 13 added study sources against the registered map."""
    extras = {'__init__', 'family_contrasts', 'guided_review', 'guided_report'}
    guided = json.loads(files['guided-sources.json'], object_pairs_hook=unique)['sha256']
    shared = [k for k in guided if (k.startswith(('sim/profile_demo/', 'configs/', 'docs/research/'))
              or k == 'setup/water_family.py') and PurePosixPath(k).stem not in extras]
    pins = {k: sha(files[k].replace(b'\r\n', b'\n')) for k in (*shared, *REGISTERED)}
    check(len(shared) == 54 and len(pins) == 67 and
          sha(json.dumps(pins, sort_keys=True, separators=(',', ':')).encode()) == MAP_PIN,
          'Registered source map differs from the frozen 24+3 study')
    check(pins[DESIGN] == DESIGN_PIN and sha(files[DETECTOR]) == DETECTOR_PIN
          == json.loads(files[DESIGN], object_pairs_hook=unique)['candidate_sha256'],
          'Study design or original detector bytes changed')
    return pins


def overlay(preview=False):
    files = {}
    for name in (*OVERLAY, DETECTOR):
        path = (HERE if name == 'START_HERE.md' else ROOT)/name
        if preview and name in ADDITIONS and not path.exists():
            continue
        # The experimental design binds the raw participant file, including its final CRLF.
        files[name] = regular(path) if name == DETECTOR else source(path)
        inspect(name, files[name])
    return files


def lock_for(pins):
    return dict(version=VERSION, parent_bundle_sha256=ZIP_PIN, parent_sources_sha256=MANIFEST_PIN,
                registered_plan_sha256=PLAN_PIN, registered_source_map_sha256=MAP_PIN,
                exact_sha256={DETECTOR: DETECTOR_PIN}, overlay_sha256_lf=pins)


def show_pins():
    added = overlay(preview=True)
    registration({**inherited(), **added})
    return lock_for({k: sha(added[k]) if k in added else None for k in OVERLAY})


def locked():
    raw = source(HERE/'sources.lock.json')
    record = json.loads(raw, object_pairs_hook=unique)
    pins = record['overlay_sha256_lf']
    check(type(pins) is dict and set(pins) == set(OVERLAY) and record == lock_for(pins)
          and all(type(p) is str and re.fullmatch('[a-f0-9]{64}', p) for p in pins.values()),
          'Missing or incorrect overlay pins. Review --show-pins before building.')
    return pins, sha(raw)


def manifest(files, lock_hash):
    pins = registration(files)
    return encode(dict(version=VERSION, portable=True, native_robot=False, engine_sha256=ENGINE,
                       external_wheels=24, third_party_notices=54, parent_bundle_sha256=ZIP_PIN,
                       parent_sources_sha256=MANIFEST_PIN, inherited_count=77, renamed=RENAME,
                       registered_plan_sha256=PLAN_PIN, registered_source_map_sha256=MAP_PIN,
                       registered_sources=len(pins), additions=sorted((*OVERLAY, DETECTOR)),
                       build_script_sha256=sha(source(HERE/'build_source.py')), lock_sha256=lock_hash,
                       paths='POSIX relative paths. Original guided files and registered detector are byte-exact. '
                             'New code, configuration and guide use UTF-8 with LF.',
                       scope='Local source kit. Supply solver, wheels and study records independently.',
                       sha256={k: sha(v) for k, v in files.items()}))


def members():
    pins, lock_hash = locked()
    files = inherited()
    extra = overlay()
    for key, pin in pins.items():
        check(sha(extra[key]) == pin, 'Overlay digest mismatch '+key)
    files.update(extra)
    files['sources.json'] = manifest(files, lock_hash)
    return files


def pack(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w', allowZip64=False) as z:
        for name, raw in sorted(files.items()):
            item = zipfile.ZipInfo(name, STAMP)
            item.create_system = 3
            item.external_attr = MODE
            z.writestr(item, raw, compress_type=zipfile.ZIP_STORED)
    return data.getvalue()


def metadata(data, index):
    return dict(version=VERSION, bundle=BUNDLE, bundle_sha256=sha(data), bytes=len(data),
                members=77+len(OVERLAY)+2, sources_sha256=sha(index),
                lock_sha256=json.loads(index)['lock_sha256'], parent_bundle_sha256=ZIP_PIN,
                parent_sources_sha256=MANIFEST_PIN, inherited_count=77, overlay_count=len(OVERLAY)+1,
                registered_plan_sha256=PLAN_PIN, registered_sources=67, separate_engine_sha256=ENGINE,
                solver_binaries_included=0, wheels_included=0, studies_included=0, third_party_notices=54,
                native_robot=False, admitted=False, formal_rank=None)


def verify(path, expected):
    """Verify from the external pin, registered map, original guided release and local lock."""
    path = Path(os.path.abspath(path))
    folder = path.is_dir()
    if folder:
        check(path.resolve() == path and {p.name for p in path.iterdir()} == {BUNDLE, 'build.json', 'sources.json'},
              'Unexpected external files')
    raw = regular(path/BUNDLE if folder else path)
    check(sha(raw) == expected, 'ZIP digest mismatch')
    files = entries(raw)
    check(pack(files) == raw, 'Noncanonical ZIP encoding')
    index = files.pop('sources.json')
    base = inherited()
    pins, lock_hash = locked()
    check(set(files) == set(base) | set(OVERLAY) | {DETECTOR}, 'Incorrect ZIP inventory')
    for name, original in base.items():
        check(files[name] == original, 'Changed inherited member '+name)
    for name, pin in pins.items():
        check(b'\r' not in files[name] and sha(files[name]) == pin, 'Changed overlay '+name)
    check(index == manifest(files, lock_hash), 'Changed source manifest')
    result = metadata(raw, index)
    if folder:
        check(regular(path/'sources.json') == index and regular(path/'build.json') == encode(result),
              'Changed external metadata')
    return result


def build(output):
    archive = members()
    raw = pack(archive)
    result = metadata(raw, archive['sources.json'])
    output = output.resolve()
    check(not output.is_relative_to(HERE) and not output.is_relative_to(PARENT.parent),
          'Keep new exports outside source and base-release folders')
    output.mkdir(parents=True, exist_ok=False)
    for name, data in ((BUNDLE, raw), ('sources.json', archive['sources.json']), ('build.json', encode(result))):
        with (output/name).open('xb') as target:
            target.write(data)
    return verify(output, result['bundle_sha256'])


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument('output', type=Path, nargs='?', help='new export directory')
    cli.add_argument('--show-pins', action='store_true')
    cli.add_argument('--verify', type=Path, help='source ZIP or entire export directory')
    cli.add_argument('--sha256', help='external ZIP SHA-256 required by --verify')
    args = cli.parse_args()
    if sum((args.output is not None, args.show_pins, args.verify is not None)) != 1 or (
            (args.verify is None) != (args.sha256 is None)):
        cli.error('Use NEW_DIR, --show-pins or --verify PATH --sha256 DIGEST')
    try:
        if args.show_pins:
            record = show_pins()
            sys.stdout.buffer.write(encode(record))
            return 0 if all(record['overlay_sha256_lf'].values()) else 2
        result = build(args.output) if args.output else verify(args.verify, args.sha256.lower())
        print(json.dumps(result, allow_nan=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError, SyntaxError, zipfile.BadZipFile) as exc:
        cli.error(str(exc))


if __name__ == '__main__':
    raise SystemExit(main())
