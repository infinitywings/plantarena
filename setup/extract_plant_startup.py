"""Freeze the first 1,156 complete S1 V3 intervals for portable readback.

Reads only the selected prefixes. Never reopens the runtime or drives a PLC.
Run on the acquisition host with a fresh destination.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]
ATTEMPT = ROOT / 'outputs/plantarena_plc_20261221/plant01/short/run01/attempt_1'
MANIFEST = '76fea51b6e27a55b4ef2fa03499a9f8bf33c5498b98fee135747e0a52f2087b6'
PROFILE = '4a99ae26a066077c40a72ee1c30d1cae2e184d39bed260b40364b64dd05f7059'
JOIN, N = 29318, 1156
FIRST_WASTE = 29515
BODY = struct.Struct('<11d')


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(obj):
    return (json.dumps(obj, separators=(',', ':'), allow_nan=False) + '\n').encode()


def lines(folder, name, count, sources):
    """Hash exactly the decompressed prefix, retaining original line endings."""
    h = hashlib.sha256()
    opener = gzip.open if name.endswith('.gz') else open
    with opener(folder / name, 'rb') as stream:
        for _ in range(count):
            raw = stream.readline()
            require(raw.endswith(b'\n'), 'Incomplete observation in ' + name)
            h.update(raw)
            yield raw
    sources[name] = dict(rows=count, sha256=h.hexdigest())


def native(folder, sources):
    channels = ['time']
    for head in ('line[1].fillA.', 'line[2].fillB.'):
        channels.extend(head + name for name in ('transferredMass', 'transferredTracer', 'transferredEnthalpy'))
    channels.extend(('line[2].fillB.massFlow', 'line[2].fillB.drive.position', 'applied[25]', 'applied[28]'))
    stream = lines(folder, 'native_line/line_res.csv', JOIN + N + 2, sources)
    header = next(csv.reader([next(stream).decode()]))
    require(len(set(header)) == len(header), 'Duplicate channel')
    indices = [header.index(k) for k in channels]
    for t, line in enumerate(stream):
        if t >= JOIN:
            fields = next(csv.reader([line.decode()]))
            require(len(fields) == len(header), 'Incomplete CSV row')
            yield encode([float(fields[i]) for i in indices])


def wet(folder, sources):
    for t, line in enumerate(lines(folder, 'native_line/wet_plc_trace.jsonl', JOIN + N - 1, sources), 1):
        if t >= JOIN:
            row = json.loads(line)
            require(row['tick'] == t and not row['diff'], 'Unusable wet sample')
            yield encode([row[k] for k in ('tick', 'seq', 'written', 'qw', 'ql')])


def dry(folder, sources):
    for i, line in enumerate(lines(folder, 'dry_plc_journal.jsonl', N * 5, sources), 1):
        r = json.loads(line)
        k = (i - 1) % 5
        right = 12 * ((i - 1) // 5 + 1)
        require(r['frame'] == right - (6 if k < 2 else 0) and r['tick'] == 5 * r['frame']
                and r['seq'] == i and r['block'] == ('K', 'C', 'K', 'C', 'S')[k]
                and r['rebuilt_ok'] and not r['mismatch'], 'Unusable dry sample')
        if k == 4:
            yield encode([r['frame'], r['tick'], r['seq'], r['written'][510:514],
                          r['qw'][:4], r['qw'][169:177], r['ql'][0], r['ql'][90]])


def bodies(folder, ids, sources):
    """Keep even distant candidate apertures. Record no selected nozzle owner here."""
    for i, line in enumerate(lines(folder, 'trace.delta.jsonl.gz', N, sources)):
        ordinal, _, _, m = json.loads(line)
        items, contents = m['items'], m['contents']['items']
        require(ordinal == i and list(items) == ids and list(contents) == ids and len(m['body_masses_kg']) == len(ids),
                'Unexpected body order or missing sample')
        binary = bytearray()
        for name, mass in zip(ids, m['body_masses_kg'], strict=True):
            b = items[name]
            require(b['body_path'] == '/World/Bodies/' + name, 'Unexpected body path')
            binary += BODY.pack(*b['position_world_m'], *b['orientation_wxyz'], mass, *contents[name])
        extras = dict(tick=m['tick'], sim_s=m['sim_s'], command=m['commands_m_s']['EXT_B'],
                      speed=m['drive_speed_m_s']['EXT_B'], nozzles=[m['mechanism_positions_m']['Nozzle_' + k]
                                                                  for k in 'AB'],
                      present=m['instrument_image']['FILL_B']['present'], feed=m['feed_commands_next'],
                      support=[items[k]['support_forces_N'] for k in ('A000', 'B000')],
                      velocity=[items[k]['velocity'] for k in ('A000', 'B000')])
        yield binary, encode(extras)


def extract(folder, out):
    info = (folder / 'manifest.json').read_bytes()
    profile = (ROOT / 'configs/design/s1_wet_startup_prime_v1.json').read_bytes()
    require(sha(info) == MANIFEST and sha(profile) == PROFILE, 'Unknown acquisition or candidate limits')
    m = json.loads(info)
    ids = list(m['initial_locations']) + [uid for lane in 'AB' for uid in m['boundary_supply']['body_pool_ids'][lane]]
    require(len(ids) == len(set(ids)) == 60, 'Missing supplied bodies')
    records, files = {}, {}
    out.mkdir(parents=True)

    def pack(name, chunks):
        buffer = io.BytesIO()
        with gzip.GzipFile(fileobj=buffer, mode='wb', mtime=0, compresslevel=9) as zipped:
            for chunk in chunks:
                zipped.write(chunk)
        data = buffer.getvalue()
        require(len(data) < 1_000_000, 'Oversized evidence file ' + name)
        with (out / name).open('xb') as f:
            f.write(data)
        files[name] = dict(bytes=len(data), sha256=sha(data))

    pack('native.jsonl.gz', native(folder, records))
    pack('wet.jsonl.gz', wet(folder, records))
    pack('dry.jsonl.gz', dry(folder, records))
    for key, count in [('collector_frames', N * 12 + 1), ('collector_routes', N),
                       ('collector_drain', JOIN + N - FIRST_WASTE), ('quality_events', 3)]:
        pack(key + '.jsonl.gz', lines(folder, key + '.jsonl', count, records))
    extra = []
    data = list(bodies(folder, ids, records))
    for k in range(4):
        chunk = data[k * 289:(k + 1) * 289]
        pack(f'poses-{k + 1}.bin.gz', (b for b, _ in chunk))
        extra.extend(row for _, row in chunk)
    pack('stations.jsonl.gz', extra)
    index = dict(format='S1.V3.first_packages.1', source=folder.relative_to(ROOT).as_posix(),
                 manifest=sha(info), limits_profile=sha(profile), limits=json.loads(profile)['limits'],
                 program=m['source_sha256']['outputs/plantarena_plc_20261221/build03/plant_gc/PlantControl.st'],
                 body_ids=ids, size_m=m['body_size_m'], wall_m=m['plan']['body_wall_m'], tare_kg=m['body_tare_kg'],
                 join=JOIN, intervals=N, prefix_sources=records, files=files)
    raw = (json.dumps(index, indent=2, sort_keys=True, allow_nan=False) + '\n').encode()
    with (out / 'index.json').open('xb') as f:
        f.write(raw)
    print('index', sha(raw), 'bytes', sum(v['bytes'] for v in files.values()) + len(raw))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    extract(ATTEMPT, parser.parse_args().out)
