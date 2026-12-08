"""Independently reconstruct successful-step error reports and prefix conservation."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

ROOT=Path(__file__).resolve().parents[1]
import sys;sys.path.insert(0,str(ROOT))
from sim.repo_paths import relocate  # noqa: E402  checkout relocation 2026-12-08


def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def fmu_path(path):
    original=Path(path)
    if original.is_file():return original
    moved=relocate(path,form='windows')  # checkout relocation 2026-12-08
    return Path(moved if moved!=path else path.replace('/mnt/c/','C:/'))


def main():
    p=argparse.ArgumentParser();p.add_argument('case',type=Path);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    reader=Path(__file__).read_bytes();(a.output/'executed_reader.py').write_bytes(reader)
    plan=json.loads((a.case/'plan.json').read_text());result=json.loads((a.case/'result.json').read_text())
    manifest=json.loads((a.case/'manifest.json').read_text())
    owner=json.loads(a.case.with_name(a.case.name+'_bounded_receipt.json').read_text())
    files={name:sha(a.case/name) for name in ['plan.json','result.json','manifest.json',
        'successful_solver_returns.jsonl','transient_prefix.csv']}
    checks={'owner_terminal':owner['status']=='terminal','frozen_fmu':sha(fmu_path(plan['fmu']))==plan['fmu_sha256'],
        'sources_match':all(sha(a.case/Path(n).name)==h for n,h in owner['source_sha256'].items()),
        'no_physical_pass':manifest['passed'] is False and result['physical_endpoints'] is None,
        'diagnostic_completed':result.get('diagnostic_completed') is True,'all_vectors_reconstructed':True}
    reports=[json.loads(line) for line in (a.case/'successful_solver_returns.jsonl').read_text().splitlines()]
    n=result['metadata']['continuous_states'];window=[r for r in reports if r['returned_time_s']>2+1e-7]
    groups={'all_successful_returns':reports,'feed_opening_window':window};summaries={}
    for r in reports:
        states=r['local_error']['states'];values=[]
        checks['all_vectors_reconstructed'] &= len(states)==n and {s['index'] for s in states}==set(range(n)) and len({s['name'] for s in states})==n
        for s in states:
            value=s['error_weight']*s['estimated_local_error'];values.append(value)
            checks['all_vectors_reconstructed'] &= math.isfinite(value) and s['error_weight']>0 and math.isclose(value,s['weighted_local_error'],rel_tol=1e-12,abs_tol=1e-15)
        norm=math.sqrt(sum(v*v for v in values))
        checks['all_vectors_reconstructed'] &= math.isclose(norm/math.sqrt(n),r['local_error']['weighted_rms'],rel_tol=1e-12,abs_tol=1e-15)
        for s in states:
            expected=(s['weighted_local_error']/norm)**2 if norm else 0.
            checks['all_vectors_reconstructed'] &= math.isclose(expected,s['squared_error_share'],rel_tol=1e-12,abs_tol=1e-15)
    for label,rows in groups.items():
        if not rows:summaries[label]=None;continue
        shares={s['name']:0. for s in rows[0]['local_error']['states']}
        for r in rows:
            for s in r['local_error']['states']:shares[s['name']]+=s['squared_error_share']/len(rows)
        summaries[label]={'returns':len(rows),'mean_pressure_squared_error_share':sum(v for n,v in shares.items() if n.endswith('.p')),
            'top_mean_squared_error_shares':sorted(shares.items(),key=lambda pair:pair[1],reverse=True)[:12],
            'maximum_weighted_rms':max(r['local_error']['weighted_rms'] for r in rows)}
    rows=list(csv.DictReader((a.case/'transient_prefix.csv').open(newline='')))
    previous=ROOT/'outputs/wet_jacobian_diagnosis_20261029/water_me_bdf2_v1/source_res.csv'
    baseline_digest=sha(previous)
    baseline=list(csv.DictReader(previous.open(newline='')))
    checks['exact_original_21_row_prefix']=rows[:len(baseline)]==baseline
    checks['complete_preregistered_window']=len(rows)==71 and len(window)==50 and abs(float(rows[-1]['time'])-2.05)<1e-9
    nodes=['source.'+name for name in ['raw','pump','header','bypass','suction']]+['feed[1]','feed[2]','receiver[1]','receiver[2]']
    maximum=[0.,0.,0.];initial=None
    for raw in rows:
        v={k:float(x) for k,x in raw.items()}
        total=[sum(v[node+'.'+field] for node in nodes) for field in ['mass','tracerMass','energy']]
        work=v['source.pump.work']+sum(v[node+'.mechanicalExchange'] for node in nodes if node!='source.pump')
        if initial is None:initial=total+[work]
        residual=[total[0]-initial[0],total[1]-initial[1],total[2]-initial[2]-work+initial[3]]
        if not all(math.isfinite(x) for x in residual):raise ValueError('Nonfinite primary prefix values')
        maximum=[max(a,abs(b)) for a,b in zip(maximum,residual)]
    fmu=fmu_path(plan['fmu'])
    with zipfile.ZipFile(fmu) as z:
        tree=ET.fromstring(z.read('modelDescription.xml'));variables=list(tree.find('ModelVariables'))
        code=z.read('sources/fmi-export/fmu2_model_interface.c').decode();start=code.index('fmi2Status internalGetNominalsOfContinuousStates(')
        end=code.index('\nfmi2Status fmi2GetNominalsOfContinuousStates(',start)
        (a.output/'frozen_nominal_function.c.txt').write_text(code[start:end])
    state_vars=[variables[int(variables[int(d.attrib['index'])-1].find('Real').attrib['derivative'])-1] for d in tree.findall('ModelStructure/Derivatives/Unknown')]
    observed={s['name']:s['observed_nominal'] for s in result['solver_diagnostics']['states']}
    nominal_differences=[{'state':v.attrib['name'],'unit':v.find('Real').get('unit'),
        'xml_nominal':float(v.find('Real').get('nominal','1')),'observed_runtime_nominal':observed[v.attrib['name']]}
        for v in state_vars if float(v.find('Real').get('nominal','1'))!=observed[v.attrib['name']]]
    checks['inputs_unchanged']=all(sha(a.case/name)==digest for name,digest in files.items()) and sha(previous)==baseline_digest
    audit={'diagnostic_audit_passed':all(checks.values()),'checks':checks,'scope':'Numerical diagnostic and short prefix only',
        'whole_testbed_qualified':False,'full_physical_endpoints':None,'summaries':summaries,
        'prefix_max_mass_tracer_energy_residuals':maximum,'prefix_end_s':float(rows[-1]['time']),
        'xml_runtime_nominal_differences':nominal_differences,'input_sha256':files,
        'original_prefix_sha256':baseline_digest,'reader_sha256':hashlib.sha256(reader).hexdigest()}
    (a.output/'readback.json').write_text(json.dumps(audit,indent=2,allow_nan=False)+'\n')
    print(json.dumps({k:v for k,v in audit.items() if k not in ['xml_runtime_nominal_differences','input_sha256','summaries']},indent=2))
    raise SystemExit(0 if audit['diagnostic_audit_passed'] else 1)


if __name__=='__main__':main()
