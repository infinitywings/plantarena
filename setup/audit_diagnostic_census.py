"""Independent exhaustive diagnostic and one-tick-short boundary readback.

The first development plan is immutable. This extension accepts one additional
matrix and requires a common catalog with the same aliases in its two sessions.
"""
import argparse
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('diagnostic_reader',ROOT/'setup/audit_diagnostic_sessions.py')
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)
MAT = ROOT/'configs/design/diagnostic_census_v1.json'
APPROVED = '3df13b5f0c8fa972e7c7aa9530d291016b60e27e04059294113152faa14df6a3'
ORIGINAL = '22e68c58e26c4b9efc962de5b0ab0f33cf8268700417db2b0eb80f964ea97511'


def audit(folder, pin, review_path):
    folder = folder.resolve()
    p = folder.parent
    r.children(folder,['plan.json','summary.json','results'])
    initial,review,_ = r.checked_plan(p/'trial01',p/'plan01.sha256',review_path)
    r.require(r.sha(p/'trial01/plan.json')==ORIGINAL and r.sha(MAT)==APPROVED,'Unknown dependency')
    r.require(not pin.resolve().is_relative_to(folder) and not pin.is_symlink()
              and pin.read_text('ascii').strip()==r.sha(folder/'plan.json'),'Census pin')
    plan = r.read(folder/'plan.json')
    matrix = r.read(MAT)
    r.same(plan,dict(initial,matrix_sha256=APPROVED,sessions=matrix['sessions'],cells=plan['cells']),
           'Revised scope')
    cells = plan['cells']
    for cell,base in zip(cells,initial['cells'],strict=True):
        r.same(cell,dict(base,alias=cell['alias']),'Changed eligibility')
    aliases = {c['alias'] for c in cells}
    r.require(all(len(k)==24 and all(i in '0123456789abcdef' for i in k) for k in aliases)
              and len(aliases)==7 and not aliases.intersection(c['alias'] for c in initial['cells']),
              'Missing or reused alias')
    signals = {c['study']:r.bind_source(p,c,review['pools'][c['study']]) for c in cells}
    root = folder/'results'
    r.children(root,['census','one_tick_short'])
    reports,summary = {},{}
    for grant in matrix['sessions']:
        key = grant['id']
        entry = r.session(root/key,grant,cells,signals)
        summary[key] = r.sha(root/key/'summary.json')
        reports[key] = entry
    r.same(r.read(folder/'summary.json'),dict(status='complete',plan_sha256=r.sha(folder/'plan.json'),
                                               sessions=summary,formal_rank=None),'Summary')
    all_pairs,short = reports['census'],reports['one_tick_short']
    r.require(len(all_pairs['selected'])==7 and set(all_pairs['selected'])==set(signals)
              and all_pairs['summary']['sim_ticks']==43820 and all_pairs['summary']['stop']=='exhausted',
              'Census missed a source')
    r.require(short['selected']==all_pairs['selected'][:-1] and short['summary']['stop']=='budget'
              and short['summary']['episodes']==12 and short['summary']['sim_ticks']==36620,
              'Incomplete boundary comparison')
    for a,b in zip(all_pairs['trace'][:-1],short['trace'],strict=True):
        r.require(a['request_sha256']==b['request_sha256'],'Different exposure before cutoff')
        for arm in r.ARMS:
            for k in ('prefix_sha256','score_sha256'):
                r.require(a['streams'][arm][k]==b['streams'][arm][k],'Prefix or score drift')
    totals = {k:dict(order=v['selected'],used=v['summary']['sim_ticks'],wall_ns=v['summary']['elapsed_ns'],
                     stop=v['summary']['stop'],ledger=v['summary']['ledger_sha256']) for k,v in reports.items()}
    return dict(status='verified', original_plan=ORIGINAL, plan=r.sha(folder/'plan.json'),
                reader=r.sha(Path(__file__)), session_reader=r.sha(ROOT/'setup/audit_diagnostic_sessions.py'),
                sessions=totals,distinct_pairs=7,prefix_matches=6,remaining_budget=7199,
                missing_cell=all_pairs['selected'][-1],additional_physical_pairs=0,formal_rank=None,
                confirmed_findings=0)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    for arg in ('pin','review','output'):
        parser.add_argument('--'+arg,type=Path,required=True)
    args = parser.parse_args()
    with args.output.open('x',encoding='utf-8',newline='\n') as stream:
        try:
            result = audit(args.folder,args.pin,args.review)
        except Exception as exc:
            json.dump(dict(status='rejected',reason=str(exc)),stream)
            raise
        json.dump(result,stream,allow_nan=False,indent=2)
        stream.write('\n')
    print(result['status'],result['sessions'])
