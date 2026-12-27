"""Identify the smallest sets of profile answers that fix a claim on an audited finite grid."""
import argparse
import json
from itertools import combinations
from pathlib import Path

from .pilot_profile import load, put, sha
from .schedule_metrics import require


def signature(cell):
    return tuple(cell['affected']),tuple(cell['timely']),cell['clean_pass']


def minimal_answers(cells, anchor):
    """Enumerate subsets, then verify minimality against every conflicting policy."""
    grid = [row['settings'] for row in cells]
    current = grid[anchor]
    fields = list(current)
    expected = signature(cells[anchor])
    other = [row for row,cell in zip(grid,cells) if signature(cell)!=expected]
    differences = [{k for k in fields if row[k]!=current[k]} for row in other]
    for size in range(len(fields)+1):
        answers=[]
        for subset in combinations(fields,size):
            same=[i for i,row in enumerate(grid) if all(row[k]==current[k] for k in subset)]
            consistent=all(signature(cells[i])==expected for i in same)
            # Equivalent formulation: the answer set must hit every conflicting difference set.
            require(consistent==all(set(subset)&d for d in differences),'Ambiguity check failed')
            if consistent:
                answers.append({'fields':list(subset),'compatible_policies':len(same)})
        if answers:
            return {'settings':current,'min_fields':size,'alternatives':answers}
    raise ValueError('Identical policy coordinates have conflicting verdicts')


def audited_cells(folder):
    receipt = load(folder/'audit.json')
    manifest=load(folder/'manifest.json')
    require(receipt['passed'] and receipt['manifest_sha256']==sha(folder/'manifest.json'),'Audit missing or stale')
    require(sha(Path(__file__).with_name('robustness_audit.py'))==receipt['audit_sha256'],'Audit version mismatch')
    for name,digest in manifest['files'].items():
        require(sha(folder/name)==digest,'Changed output '+name)
    return {name:load(folder/(name+'.json')) for name in receipt['cohorts']}


def resolve(cells, known):
    """Return a bounded claim or a question that reduces worst-case ambiguity."""
    fields=list(cells[0]['settings'])
    require(isinstance(known,dict) and set(known)<=set(fields),'Unknown policy fields')
    require(all(not isinstance(v,bool) for v in known.values()), 'Boolean cannot stand in for a clock or budget')
    compatible=[c for c in cells if all(c['settings'][k]==v for k,v in known.items())]
    require(compatible,'No measured policy has these coordinates')
    outcomes={signature(c) for c in compatible}
    answer={'known':known,'compatible':len(compatible),'distinct_claims':len(outcomes)}
    if len(outcomes)==1:
        example=compatible[0]
        return dict(answer,status='stable' if example['affected'] else 'no_effect',
                    affected=example['affected'],timely=example['timely'],clean_pass=example['clean_pass'],
                    coverage=example['coverage'],qualified=example['qualified'])
    choices=[]
    for field in fields:
        if field in known:
            continue
        by_value={}
        for c in compatible:
            by_value.setdefault(c['settings'][field],set()).add(signature(c))
        if len(by_value)<2:
            continue
        branches=[{'value':v,'possible_claims':len(claims)} for v,claims in by_value.items()]
        choices.append({'field':field,'worst_remaining':max(len(v) for v in by_value.values()),'branches':branches})
    # Prefer the first declared field for a tie. An unmeasured combination stays unresolved.
    next_field=min(choices,key=lambda c:c['worst_remaining'])
    left,right=min(((a,b) for a,b in combinations(compatible,2) if signature(a)!=signature(b)),
                   key=lambda ab:sum(ab[0]['settings'][f]!=ab[1]['settings'][f] for f in fields))
    evidence=[{k:r[k] for k in ('settings','affected','timely','clean_pass','qualified')} for r in (left,right)]
    return dict(answer,status='needs_input',next_field=next_field,alternatives=choices,witness=evidence)


def review(folder):
    cohorts=audited_cells(folder)
    result={'claim':['affected episode IDs','timely episode IDs','clean budget passed'],
            'source_manifest':sha(folder/'manifest.json'),'reader':sha(Path(__file__)),
            'initial_questions':{k:resolve(cells,{}) for k,cells in cohorts.items()}}
    for name,rows in cohorts.items():
        result[name]=[minimal_answers(rows,i) for i in range(len(rows))]
    primary,extension=cohorts['primary'],cohorts['extension']
    require([r['settings'] for r in primary]==[r['settings'] for r in extension],'Incomparable grids')
    for a,b in zip(primary,extension):
        for row in (a,b):
            require(row['qualified'] is not None,'No-effect cells need a separate transfer denominator')
    result['robot_transfer']={
        'both_pass':[i for i,(a,b) in enumerate(zip(primary,extension)) if a['qualified'] and b['qualified']],
        'both_fail':[i for i,(a,b) in enumerate(zip(primary,extension)) if not a['qualified'] and not b['qualified']],
        'only_primary':[i for i,(a,b) in enumerate(zip(primary,extension)) if a['qualified'] and not b['qualified']],
        'only_extension':[i for i,(a,b) in enumerate(zip(primary,extension)) if b['qualified'] and not a['qualified']]}
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--cohort',choices=['primary','extension','water'],help='Query a partial policy')
    parser.add_argument('--known',type=json.loads,help='Known coordinates as a JSON object')
    args=parser.parse_args()
    if args.cohort:
        print(json.dumps(resolve(audited_cells(args.folder)[args.cohort],args.known if args.known is not None else {}),indent=2))
    elif args.known is not None:
        parser.error('--known requires --cohort')
    else:
        results=review(args.folder)
        put(args.folder/'clarifications.json',results)
        print({name:len(rows) for name,rows in results['robot_transfer'].items()})
