"""Check the published wet trajectory, hydraulic and robot archives without a simulator.

Run with Python 3.12 -I -S -B from a complete checkout. A successful check
means the prior results were reproduced, including the negative energy verdict.
"""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import sys
import json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import check_changeover_hold as prefix
from audit_recovered_recipe import RecipeWitness
from audit_recovered_stands import StandWitness
from recovered_balance import Balance
from review_wet_progress import decode, numeric, require, pin

FOLDER = ROOT/'docs/evidence/plantarena-closeout-20261226'
WET = FOLDER/'wet'
INDEX = '9618a23d93a6e6a6945aa82be899adf67788ebf788bb95ab24114745cd69cb10'
REVIEW = '004a030873e5b8fb883841d99422082377e595357dcc042a25091d8f06a5f938'


def archives():
    pin(FOLDER/'index.json', INDEX)
    book = decode((FOLDER/'index.json').read_bytes())['archives']
    paths = {'kit/robot':'kit/robot.zip', 'kit/water':'kit/water.zip',
             'guest/robot':'guest/robot.zip', 'guest/water':'guest/water-retry.zip',
             'native':'native/record.zip', 'prior_overlay':'kit/overlay01.zip',
             'review':'native/review.zip'}
    pin(WET/'screen02/comparison.json', '6e1a5cdd19216e144085971d5172718730bba45bae8cb82151351ad04a33e093')
    screen = decode((WET/'screen02/comparison.json').read_bytes())
    pin(WET/'screen02/screen.json', screen['protocol'])
    for name in screen['results']:
        paths['screen/'+name] = 'wet/screen02/'+name+'.zip'
    for label, relative in paths.items():
        target = FOLDER/relative
        pin(target, book[label]['sha256'])
        with ZipFile(target) as z:
            names = z.namelist()
            require(len(names)==len(set(names))==book[label]['files'] and z.testzip() is None,
                    'Invalid study archive '+label)
            if label.startswith('screen/'):
                keys = screen['results'][label.split('/')[1]]['files']
                require(all(sha256(z.read(n)).hexdigest()==keys[n] for n in names),
                        'Changed numerical screen')
            elif 'receipt' in book[label]:
                require(sha256(z.read('receipt.json')).hexdigest()==book[label]['receipt'],
                        'Wrong study receipt')
            elif label=='native':
                require(sha256(z.read('record.json')).hexdigest()==book[label]['record'],
                        'Wrong native record')
    pin(FOLDER/'kit/PlantArena-recovery-source.zip',
        '1a78c09e8c68f098ddce047aa2ab101f034d0f354888151712def99710d4126d')
    return book


def frames(book):
    yield from prefix.frames()
    for name in ('rows76001-95500','rows95501-115000'):
        info = book['wet/'+name+'.zip']
        path = WET/(name+'.zip')
        pin(path,info['sha256'])
        h = sha256()
        with ZipFile(path) as z:
            member = name+'.csv'
            require(z.namelist()==[member], 'Unknown extension volume')
            n = 0
            with z.open(member) as src:
                for line in src:
                    n += 1
                    h.update(line)
                    yield line
        require(n == info['rows'] and h.hexdigest()==info['unpacked_sha256'], 'Invalid tail')


def verify():
    book = archives()
    pin(WET/'independent.json',REVIEW)
    original = decode((WET/'independent.json').read_bytes())
    pin(WET/'receipt.json',original['receipt'])
    receipt = decode((WET/'receipt.json').read_bytes())
    for name,digest in receipt.items():
        if name!='native.csv' and '/' not in name:
            pin(WET/name,digest)
    policy = ROOT/'configs/design/recovery_wet_control_v1.json'
    raw = policy.read_bytes().replace(b'\r\n',b'\n')
    require(sha256(raw).hexdigest()==original['control'],'Changed wet control contract')
    cfg = decode(raw)
    history = decode((WET/'history.json').read_bytes())
    stream = frames(book)
    header = next(stream)
    names = header.decode('ascii').strip().split(',')
    h = sha256(header)
    balance, recipes, stands = Balance(cfg), RecipeWitness(cfg), StandWitness(cfg)
    total = 0
    for line in stream:
        h.update(line)
        row = dict(zip(names,map(numeric,line.decode('ascii').rstrip().split(',')),strict=True))
        balance.add(row)
        recipes.add(row)
        stands.add(row)
        total += 1
    require(total==115001 and h.hexdigest()==receipt['native.csv'],'Native history changed')
    for name, report in [('balances',balance.report()),('recipe_witness',recipes.report(history)),
                         ('stand_witness',stands.report(history))]:
        require(json.dumps(report,sort_keys=True,allow_nan=False)==
                json.dumps(original[name],sort_keys=True,allow_nan=False),'Changed readback '+name)
    return dict(records=total, archived_results_reproduced=True, recipe=original['recipe_witness']['passed'],
                stand=original['stand_witness']['passed'], energy_failures=original['balances']['failures'],
                production_verified=original['verified'], whole_testbed_qualified=original['whole_testbed_qualified'],
                formal_rank=None)


if __name__=='__main__':
    print(json.dumps(verify(),allow_nan=False,indent=2))
