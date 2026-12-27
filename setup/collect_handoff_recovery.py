"""Pack hash-bound native observations for the retrospective handoff study.

Only original paired materials and the stated campaign enter the volumes.
Detector output, service labels, paths and logs are excluded. Standard library.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.profile_demo import guided_handoff as gh
from sim.profile_demo.study_fairness import check, digest, decode, identity, read

POLICY = '34dcd21a298743c162bb704817ec0236ef2766dc9cb0013f9469ff8d3774abaf'
DESIGN = ROOT/'configs/design/handoff_service_recovery_v1.json'
HERE = ROOT/'outputs/profile_demo'
INPUTS = dict(factor='handoff_one_factor_20261211', sweep='handoff_profile_sweep_20261211',
              lineage='handoff_lineage_20261212')
META = 'native/manifest.json'
FILES = (*gh.RAW, META)
PRIVATE = re.compile(rb'(?i)(?:[A-Z]:[\\/](?:users|cps)[\\/]|/home/|/mnt/[a-z]/|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{28,})')


def string(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',',':'))+'\n').encode()


def emit(path, value):
    with path.open('xb') as f:
        f.write(string(value))


def policy():
    check(sha256(DESIGN.read_bytes().replace(b'\r\n',b'\n')).hexdigest() == POLICY, 'Protocol changed')
    return read(DESIGN)


def layout(p):
    for family, item in p['sources'].items():
        for seed in p['seeds']:
            for n, gen, hold in item['cases']:
                if family == 'lineage':
                    if n == 12 and seed != 201:
                        continue
                    label = f's{seed}_n{n}'
                elif family == 'sweep':
                    label = f's{seed}_'+('short' if n == 3 else 'long')
                else:
                    label = f's{seed}_n{n}_g{gen}_h{hold}'
                volume = f'{family}-{seed}' if family != 'sweep' else f'sweep-{n}'
                roles = ['reference','case']+(['repeat'] if family=='lineage' and n==8 else [])
                yield dict(key=family+'-'+label, folder=label, volume=volume, family=family, seed=seed,
                           jobs=n, target=gen, hold_s=hold, roles=roles)


def indexes(p):
    result = {}
    for family, folder in INPUTS.items():
        parent = HERE/folder
        index = parent/('release/SHA256SUMS.txt' if family=='lineage' else 'archive_sha256.json')
        protocol = parent/dict(factor='plan.json', sweep='frozen_plan.json', lineage='protocol.json')[family]
        check(digest(index) == p['sources'][family]['index'] and
              digest(protocol) == p['sources'][family]['protocol'], 'Unknown physical source index')
        if family=='lineage':
            result[family] = {row.split('  ',1)[1]:row.split('  ',1)[0]
                              for row in index.read_text(encoding='utf8').splitlines() if '  ' in row}
        else:
            result[family] = read(index)
    return result


def pinned(path, expected):
    check(path.is_file() and not path.is_symlink(), 'Missing physical source')
    data = path.read_bytes()
    check(sha256(data).hexdigest() == expected, 'Physical bytes changed '+path.name)
    return data


def sources(row, index, p):
    key, family, label = row['key'], row['family'], row['folder']
    root = HERE/INPUTS[family]/label
    lineage = family=='lineage'
    if lineage:
        seal = root/'analysis/verified.json'
        proof = index[seal.relative_to(ROOT).as_posix()]
        origin = decode(pinned(seal, proof))
        check(origin['protocol'] == p['sources'][family]['protocol'], 'Different long study')
        inputs, profile = origin['inputs'], pinned(root/'profile.json', origin['profile'])
    else:
        root = root/'pair'
        proof = index[label+'/pair/manifest.json']
        origin = decode(pinned(root/'manifest.json', proof))
        check(origin['stored_pair'] is True and origin['status']=='complete' and
              origin['reused_pair'] is None, 'Reused or incomplete pair')
        inputs = origin['outputs']
        check(index[label+'/pair/approved-profile.json'] == inputs['approved-profile.json'], 'Different profile')
        profile = pinned(root/'approved-profile.json', inputs['approved-profile.json'])
    yield 'approved-profile.json', profile
    sources = {}
    for role in row['roles']:
        for file in FILES:
            rel = role+'/'+file
            if not lineage:
                check(index[label+'/pair/'+rel] == inputs[rel], 'Recording index mismatch')
            data = pinned(root/rel, inputs[rel])
            if file == META:
                meta = decode(data)
                data = string({k:meta[k] for k in gh.MANIFEST})
                source_map = identity(meta['source_hashes'])
                check(decode(data) == gh.MANIFEST and
                      source_map == p['source_maps']['lineage' if lineage else 'matched'], 'Wrong physical source')
                sources[role] = dict(manifest_sha256=inputs[rel], source_map_sha256=source_map)
            yield rel, data
    yield 'source.json', string(dict(**row, original_receipt_sha256=proof,
                original_index_sha256=p['sources'][family]['index'], native=sources, admitted=False, formal_rank=None))


def pack(folder):
    policy_data = policy()
    indices = indexes(policy_data)
    folder.mkdir(parents=True)
    selected = list(layout(policy_data))
    emit(folder/'selection.json', dict(policy=POLICY, rows=selected, admitted=False, formal_rank=None))
    packed = {}
    for name in dict.fromkeys(row['volume'] for row in selected):
        path = folder/(name+'.zip')
        members = {}
        with ZipFile(path,'x') as z:
            for row in selected:
                if row['volume'] != name:
                    continue
                for rel, data in sources(row, indices[row['family']], policy_data):
                    member = row['key']+'/'+rel
                    check(member not in members and not PRIVATE.search(data), 'Private path or duplicate '+member)
                    stamp = ZipInfo(member, (2026,12,22,0,0,0))
                    stamp.external_attr = 0o100644 << 16
                    z.writestr(stamp, data, compress_type=ZIP_DEFLATED, compresslevel=5)
                    members[member] = sha256(data).hexdigest()
        with ZipFile(path) as z:
            check(z.namelist() == list(members) and
                  all(sha256(z.read(n)).hexdigest() == v for n,v in members.items()), 'Pack readback failed')
        packed[path.name] = dict(sha256=digest(path), bytes=path.stat().st_size, members=members)
        print(path.name,len(members),path.stat().st_size,flush=True)
    check(indexes(policy()) == indices, 'Source changed')
    seal = folder/'recordings.json'
    emit(seal,dict(policy=POLICY, volumes=packed, selection=digest(folder/'selection.json'),
                   admitted=False, formal_rank=None))
    print(digest(seal))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    pack(parser.parse_args().folder)
