"""Recover the exact 4,010 s production prefix from two local archives.

Only the native grid, balance and recipe can be checked here. The closed
acquisition, full owner log, original PLC, timing and terminal state are
not inferred from this checkpoint. A verified failure is still ineligible.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys
import zipfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(HERE))
from recovered_balance import Balance
from audit_recovered_recipe import RecipeWitness
from review_wet_progress import heads, numeric, record_heads, require

EVIDENCE=ROOT/'docs/evidence/plantarena-recovery-20261222/joint'
REPORT='18442b772ed4774e45410d251312cea6048cc76ac29289d5da62ef75d6bdd968'
CONTROL='04a8a9dc06316a85e4a6c494e2d0356adc510987de97cfb2bdecce9dcb3d089c'
PARTS=(('shared.zip','instruments.csv',
        '67bb04d965a65161f873ffb572b9e806bcd809a4500a07ca61fc1c5cadf1e76b',80179934),
       ('live05/rows12001-40100.zip','rows12001-40100.csv',
        '0a693a884585a386f3545f4fd5a4fdcd24204f8c0b124fa55d11f163e2bb90ae',206075189))
FULL='f4ab83c24ec6b15a5b66ad0fb930b715040bf8685803a98624a2b411c11bcccf'


def file_digest(path):
    require(path.is_file() and not path.is_symlink(),'Missing or linked archive')
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def lines():
    for path,name,pin,size in PARTS:
        archive=EVIDENCE/path
        require(file_digest(archive)==pin,'Unexpected archive digest')
        with zipfile.ZipFile(archive) as z:
            require(z.namelist().count(name)==1 and z.getinfo(name).file_size==size,'Unexpected stream')
            with z.open(name) as stream:
                for raw in stream:
                    require(raw.endswith(b'\r\n') and len(raw)<65536,'Partial row')
                    yield raw


def audit():
    target=EVIDENCE/'live05/live05-prefix06.json'
    require(file_digest(target)==REPORT,'Unexpected accepted prefix reference')
    prior=json.loads(target.read_bytes())
    config=(ROOT/'configs/design/recovery_wet_control_v1.json').read_bytes()
    require(hashlib.sha256(config.replace(b'\r\n',b'\n')).hexdigest()==CONTROL or
            hashlib.sha256(config).hexdigest()==CONTROL,'Wrong policy')
    cfg=json.loads(config)
    recipe=RecipeWitness(cfg)
    balance=Balance(cfg)
    head=heads()
    raw=lines()
    h=hashlib.sha256()
    header=next(raw)
    h.update(header)
    fields=next(csv.reader([header.decode('ascii')]))
    require(len(fields)==len(set(fields))==618,'Wrong number of fields')
    for k,line in enumerate(raw):
        h.update(line)
        row=dict(zip(fields,map(numeric,line.decode('ascii').strip().split(',')),strict=True))
        balance.add(row)
        recipe.add(row)
        record_heads(head,row,k,cfg['gates']['origin_witness_kg'])
    require(h.hexdigest()==FULL==prior['source_prefixes']['native.csv']['sha256'] and
            balance.n==40101==recipe.count,'Incomplete primary grid')
    b=balance.report()
    require(not b['passed'] and [(f['sample'],f['check']) for f in b['failures']]==[
        (28787,'phase_energy_J'),(28791,'whole_energy_J'),(34199,'wet_energy_J')],
        'Energy failure did not reproduce')
    require({key:b[key] for key in ('failures','peaks','end')}==prior['balance'],'Different balance readback')
    require(head==prior['heads'] and recipe.join==prior['join_tick'] and recipe.errors==prior['recipe_errors']
            and recipe.receipts==prior['first_accepted_source_s'] and recipe.crossed==prior['first_stock_source_s'],
            'Recipe or gross outlet disagreement')
    return dict(prefix_matched=True,sha256=h.hexdigest(),steps=b['samples'],join_tick=recipe.join,
                failures=b['failures'],gross_head_kg={key:value['kg'] for key,value in head.items()},
                first_source_s=recipe.receipts,active_recipe_phase=[v.phase for v in recipe.lines],
                balance_passed=False,verified=False,admitted=False,whole_testbed_qualified=False,formal_rank=None,
                scope='Native prefix only. No terminal, full owner audit, product, shipment or ranking credit.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    data=audit()
    if args.output:
        with args.output.open('x') as f:
            json.dump(data,f,allow_nan=False,indent=2)
            f.write('\n')
    print(json.dumps(data,allow_nan=False))


if __name__=='__main__':
    main()
