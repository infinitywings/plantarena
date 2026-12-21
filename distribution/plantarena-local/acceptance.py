"""Read the preserved two-installation receipts and compare against the checkout."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import zipfile


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def load(p):
    return json.loads(p.read_bytes())


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def check_trial(root,checkout):
    builds=[root/f'build{x:02}' for x in (1,2)]
    envs=[root/f'clean {key}' for key in 'AB']
    info=load(builds[0]/'build.json')
    test=envs[0]/'evidence01'
    old=load(test/'user files/separate study/study.json')
    repeat=load(envs[1]/'user study/repeat/study.json')
    original=load(checkout/'study.json')
    for build,env in zip(builds,envs):
        require(load(build/'build.json')==info,'Build descriptor drift')
        require(digest(build/'plantarena-local-water.zip')==info['bundle_sha256'],'ZIP hash drift')
        require(digest(env/'release'/info['wheel'])==info['wheel_sha256'],'Wheel hash drift')
        require(digest(env/'release/sources.json')==info['source_identity'],'Changed sources')
        manifest=load(env/'release/sources.json')['sha256']
        with zipfile.ZipFile(env/'release'/info['wheel']) as archive:
            for name,h in manifest.items():
                require(sha256(archive.read('plantarena_local/'+name)).hexdigest()==h,'Changed packaged file')
        doctor=load(env/'doctor.json')
        require(doctor['assets']['manifest_sha256']==info['source_identity'] and
                doctor['runtime']['epanet']=='2.2' and doctor['status']=='ready','Preflight')
        require('All installed packages are compatible' in (env/'check.log').read_text(),'uv pip check')
        locked={l for l in (env/'release/requirements-win-py312.lock').read_text().splitlines() if '==' in l}
        installed={l for l in (env/'installed.txt').read_text().splitlines() if '==' in l}
        require(locked==installed and len(locked)==24,'Dependency mismatch')
    require(load(envs[0]/'doctor.json')==load(envs[1]/'doctor.json'),'Runtime drift')
    require(load(test/'environment.json')['isolated']==1,'Not isolated')
    require('Ran 6 tests' in (envs[0]/'test01.log').read_text() and (envs[0]/'test01.log').read_text().strip().endswith('OK'),
            'Installed tests failed')
    receipts={}
    for path in sorted(test.glob('*.json')):
        if path.name=='environment.json':
            continue
        result=load(path)
        require(result['expected']==result['exit'],'Exit mismatch '+path.name)
        receipts[path.stem]=result['exit']
    require(len(receipts)==17 and receipts['missing_node']==receipts['missing_asset']==receipts['changed_asset']==receipts['altered']==2
            and receipts['quality']==receipts['robot']==receipts['unsupported']==4 and receipts['ambiguous']==3,
            'Negative controls missing')
    control=load(test/'user files/clean control/study.json')
    require(control['rows'][0]['physical']['excess']==0 and
            set(control['rows'][0]['ineligibility'])=={'NO_EVENTS','OCCUPANCY','FALSE_STARTS'},'Zero effect')
    require(load(envs[1]/'verify_A.json')==old and load(envs[1]/'verify_B.json')==repeat and
            load(envs[1]/'verify_checkout.json')==original and load(envs[1]/'evaluate_B.json')==repeat,'Recomputed source mismatch')
    for other in (repeat,original):
        require(other['summary']==old['summary'] and other['status']=='verified' and not other['failures'],'Summary differs')
        for left,right in zip(old['rows'],other['rows'],strict=True):
            require({k:v for k,v in left.items() if k!='wall_s'}=={k:v for k,v in right.items() if k!='wall_s'},
                    'Candidate differs '+left['key'])
    return dict(scope='Windows x64, two isolated local installs on one host, water delivery only',
                builds_match=True,build=info,doctor=doctor,checks=receipts,dependencies=24,isolated=True,
                older_node=load(envs[1]/'path-node.stderr'),relocated_A_verified_by_B=True,
                checkout_verified_by_B=True,all_rows_match_except=['wall_s'],summary=old['summary'],
                candidate_sha256=[x['pair_id'] for x in old['rows']],
                total_new_decisions=sum(x['decisions'] for s in (old,repeat,control) for x in s['rows']),
                zero_effect_control=control['summary'],admitted=False)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('checkout',type=Path)
    p.add_argument('output',type=Path)
    a=p.parse_args()
    receipt=check_trial(a.root,a.checkout)
    with a.output.open('x',encoding='utf-8') as f:
        json.dump(receipt,f,indent=2,allow_nan=False)
    print(receipt['summary'], receipt['total_new_decisions'])
