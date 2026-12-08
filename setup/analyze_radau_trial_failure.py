"""Recover the captured failed Jacobian probe and its declared geometric bounds."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import sys
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sim.repo_paths import relocate  # noqa: E402  checkout relocation 2026-12-08


def fmu_path(stored):
    """A stored FMU path on this host: relocated from the old checkout root, else the earlier /mnt/c -> C: mapping."""
    moved=relocate(stored,form='windows')
    return moved if moved!=stored else stored.replace('/mnt/c/','C:/')


def main():
    p=argparse.ArgumentParser();p.add_argument('case',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    raw=(a.case/'radau_trial_diagnostic.json').read_bytes();data=json.loads(raw)
    plan=json.loads((a.case/'plan.json').read_text());path=Path(plan['fmu'])
    if not path.is_file():path=Path(fmu_path(plan['fmu']))
    if hashlib.sha256(path.read_bytes()).hexdigest()!=plan['fmu_sha256']:raise ValueError('Frozen FMU differs')
    failed=data['failed_trial'];same=[r for r in data['recent_rhs_trials'] if r['time_s']==failed['time_s'] and r['status']=='ok']
    if len(same)<72:raise ValueError('Insufficient same-point Jacobian probes for the componentwise mode')
    names=[s['name'] for s in data['state_order']]
    base=[Counter(r['states'][i] for r in same).most_common(1)[0][0] for i in range(len(names))]
    with zipfile.ZipFile(path) as archive:
        tree=ET.fromstring(archive.read('modelDescription.xml'));variables=list(tree.find('ModelVariables'))
        state_vars=[variables[int(variables[int(d.attrib['index'])-1].find('Real').attrib['derivative'])-1] for d in tree.findall('ModelStructure/Derivatives/Unknown')]
        code=archive.read('sources/ProcessNet_02nls.c').decode().splitlines()
        start=next(i for i,line in enumerate(code) if line.startswith('void residualFunc2643('))
        end=next(i for i in range(start+1,len(code)) if code[i]=='}')
    changes=[]
    for i,(value,old) in enumerate(zip(failed['states'],base)):
        if value==old:continue
        attributes=state_vars[i].find('Real').attrib
        changes.append({'index':i,'state':names[i],'base_mode':old,'failed_trial_value':value,'increment':value-old,
            'declared_min':attributes.get('min'),'declared_max':attributes.get('max'),'unit':attributes.get('unit')})
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/'executed_reader.py').write_bytes(Path(__file__).read_bytes())
    (a.output/'residualFunc2643.c.txt').write_text('\n'.join(code[start:end+1])+'\n')
    record={'scope':'Captured unaccepted Jacobian trial, not a physical excursion or general CVODE root-cause proof',
        'whole_testbed_qualified':False,'failed_time_s':failed['time_s'],'failed_rhs_index':failed['rhs_index'],
        'last_accepted_time_s':data['last_accepted']['time_s'],'same_time_successful_trials':len(same),
        'base_estimator':'Componentwise most frequent value over the same-time successful Jacobian evaluations',
        'changed_coordinates':changes,'trial_source_sha256':hashlib.sha256(raw).hexdigest(),'fmu_sha256':plan['fmu_sha256']}
    if (a.case/'radau_trial_diagnostic.json').read_bytes()!=raw:raise ValueError('Trial source changed')
    (a.output/'readback.json').write_text(json.dumps(record,indent=2,allow_nan=False)+'\n');print(json.dumps(record,indent=2))


if __name__=='__main__':main()
