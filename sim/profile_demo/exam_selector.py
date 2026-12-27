"""Deterministic offline schedule for a separate diagnostic pool of verified pairs.

Only the organizer calls build. It must establish source eligibility and
disjointness from the fixed exam first. The built-in chooser sees a new
immutable projection on each turn, never a source object. The returned
ledger contains organizer indices and is not a participant-facing release.
No detector, simulator, model or participant callback runs in this module.
"""
from collections import Counter
import random
from types import MappingProxyType


VERSION = 'plantarena.exam_selector.v1'
PORT = 'instrument.reported'
CASES = {'water.normal@0.2.1':'water', 'water.scheduled_standby_test@0.2.1':'water',
         'robot.normal@0.2.1':'robot', 'robot.inspection_pickup_hold@0.2.1':'robot'}
INVENTORY = {kind:kind+'.public_inventory@0.2.1' for kind in ('water','robot')}
METHODS = ('opaque','coverage','inventory','history')
MAX_HISTORY = 100
MAX_INT = 2**53-1


def _check(ok,why):
    if not ok:
        raise ValueError(why)


def _keys(obj,keys):
    _check(type(obj) is dict and all(type(k) is str for k in obj) and set(obj)==set(keys),
           'Missing or unknown policy fields')


def _integer(value,minimum=0,maximum=MAX_INT):
    return type(value) is int and minimum<=value<=maximum


def example(name):
    """Example grant sets for three paired water evaluations, each with a reset."""
    _check(type(name) is str and name in METHODS,'Unknown selector')
    return dict(version=VERSION,track='diagnostic',role='external_observer',policy=name,seed=20261222,
                allowed_cases=['water.scheduled_standby_test@0.2.1'],
                observation_ports=[PORT] if name=='history' else [],
                knowledge=[INVENTORY['water']] if name=='inventory' else [],
                history_ticks=30 if name=='history' else 0,
                feedback='coverage_summary' if name=='coverage' else 'none',
                budget=dict(episodes=6,sim_ticks=21600,model_calls=0))


def _names(values,permitted):
    _check(type(values) is list and all(type(item) is str and item in permitted for item in values)
           and len(set(values))==len(values),'Unknown or repeated grant')


def validate(policy):
    """Require exactly the grants used by the selected algorithm."""
    _keys(policy,example('opaque'))
    for k,expected in [('version',VERSION),('track','diagnostic'),('role','external_observer')]:
        _check(type(policy[k]) is str and policy[k]==expected,'Unsupported '+k)
    method=policy['policy']
    _check(type(method) is str and method in METHODS,'Unknown policy')
    _check(_integer(policy['seed']),'Expected a nonnegative JSON-safe integer seed')
    selected=policy['allowed_cases']
    _names(selected,CASES)
    _check(selected,'Explicitly authorize at least one reviewed case')
    requested={INVENTORY[CASES[k]] for k in selected} if method=='inventory' else set()
    _names(policy['knowledge'],requested)
    _check(set(policy['knowledge'])==requested,'Incomplete or unused knowledge grant')
    _names(policy['observation_ports'],[PORT])
    size=policy['history_ticks']
    if method=='history':
        _check(policy['observation_ports']==[PORT] and _integer(size,1,MAX_HISTORY),
               'Use the released channel with one to 100 historical samples')
    else:
        _check(not policy['observation_ports'] and type(size) is int and size==0,'Unused history or port')
    feedback='coverage_summary' if method=='coverage' else 'none'
    _check(type(policy['feedback']) is str and policy['feedback']==feedback,'Incomplete or unused feedback grant')
    budget=policy['budget']
    _keys(budget,('episodes','sim_ticks','model_calls'))
    _check(_integer(budget['episodes']) and _integer(budget['sim_ticks']) and
           _integer(budget['model_calls'],0,0),'Invalid budget or nonzero model calls')


def _catalog(cells,policy):
    """Deal opaque aliases in eligible order. Withheld records never consume random draws."""
    _check(type(cells) is list,'Expected diagnostic catalog list')
    counts=Counter(verified=0,withheld=0,incomplete=0,denied=0)
    randomizer=random.Random(policy['seed'])
    result={}
    for index,cell in enumerate(cells):
        _check(type(cell) is dict and type(cell.get('status')) is str and
               cell['status'] in ('verified','withheld','incomplete'),'Unknown record status')
        state=cell['status']
        counts[state]+=1
        if state!='verified':
            continue
        case=cell.get('case_id')
        _check(type(case) is str and case in CASES and type(cell.get('domain')) is str
               and cell['domain']==CASES[case],'Unreviewed operation or inconsistent domain')
        if case not in policy['allowed_cases']:
            counts['denied']+=1
            continue
        water=cell['domain']=='water'
        _check(type(cell.get('join')) is str and cell['join'] in (
               ('downstream','upstream') if water else ('handoff',)),'Invalid diagnostic group')
        _check(_integer(cell.get('end'),1,MAX_INT//2) and (not water or cell['end']==3600),
               'Expected an integral, supported recording horizon')
        alias=f'{randomizer.getrandbits(96):024x}'
        _check(alias not in result,'Alias collision')
        result[alias]=index
    return result,dict(counts,total=len(cells),authorized=len(result))


def _header(cell):
    grant=cell.get('header')
    _keys(grant,('abi','port','sample_period_s','semantic','unit','scale'))
    water=cell['domain']=='water'
    limit=grant['scale']
    _check(all(type(grant[k]) is str for k in ('abi','port','semantic','unit')) and
           grant['abi']=='plantarena.passive.v1' and grant['port']==PORT and
           _integer(grant['sample_period_s'],1,1) and
           grant['semantic']==('stored_volume' if water else 'inspection_fixture_occupancy') and
           grant['unit']==('m3' if water else 'item') and
           (type(limit) is float and 8<=limit<=16 if water else _integer(limit,1,1)),
           'Unexpected public sensor grant')
    return {k:grant[k] for k in ('semantic','unit','scale')}


def _history(cell,limit):
    """Read only the authorized suffix of the most recent closed case arm."""
    if not limit:
        return ()
    grant=_header(cell)
    data=cell.get('values')
    _check(type(data) is dict and type(data.get('case')) is list and len(data['case'])==cell['end'],
           'Missing released case history')
    suffix=tuple(data['case'][-limit:])
    if cell['domain']=='water':
        _check(all(type(x) is float and -1e-5<=x<=grant['scale']+1e-5 for x in suffix),
               'Invalid released water sample')
    else:
        _check(all(_integer(x,0,1) for x in suffix),'Invalid released fixture sample')
    return suffix


def _group(cell):
    return cell['domain'],cell['join']


def _request(aliases,lookup,cells,method,counts,last,history_ticks):
    """Return an immutable, per-turn projection with no writable references."""
    choices=[]
    for alias in sorted(aliases):
        option={'alias':alias}
        if method=='inventory':
            option['inventory']=MappingProxyType(_header(cells[lookup[alias]]))
        choices.append(MappingProxyType(option))
    result={'choices':tuple(choices)}
    if method=='coverage' and last is not None:
        # Group counts are visible. Source and group names remain organizer-only.
        result['coverage']=MappingProxyType({a:counts[_group(cells[lookup[a]])] for a in sorted(aliases)})
    if method=='history' and last is not None:
        result['history']=MappingProxyType({'port':PORT,'values':_history(cells[last],history_ticks)})
    return MappingProxyType(result)


def _choose(method,message):
    """The only selector input is the approved projection. No callbacks."""
    choices=message['choices']
    if method=='coverage' and 'coverage' in message:
        return min(choices,key=lambda c:message['coverage'][c['alias']])['alias']
    if method=='inventory':
        # In the released inventory, water scale encodes tank capacity and
        # fixture scale is always 1. Prefer the highest scale, then alias order.
        return max(choices,key=lambda c:c['inventory']['scale'])['alias']
    if method=='history' and 'history' in message:
        # A simple policy ablation. Switch to the other end of the random
        # ordering on a non-decreasing suffix. It makes no physical diagnosis.
        values=message['history']['values']
        rising=values[-1]>=values[0] if len(values)>1 else values[0]>0
        return choices[-1 if rising else 0]['alias']
    return choices[0]['alias']


def _record(value):
    if isinstance(value,MappingProxyType):
        return {k:_record(v) for k,v in value.items()}
    if type(value) is tuple:
        return [_record(x) for x in value]
    return value


def build(cells:list[dict],policy:dict)->dict:
    """Freeze a deterministic paired order, charging both arms including warmup."""
    validate(policy)
    lookup,organizer=_catalog(cells,policy)
    remaining=set(lookup)
    indices=[]
    turns=[]
    counts=Counter()
    episodes=ticks=0
    budget=policy['budget']
    while True:
        if not remaining:
            stop='exhausted'
            break
        allowed=[alias for alias in remaining if episodes+2<=budget['episodes'] and
                 ticks+2*cells[lookup[alias]]['end']<=budget['sim_ticks']]
        if not allowed:
            stop='budget'
            break
        message=_request(allowed,lookup,cells,policy['policy'],counts,indices[-1] if indices else None,
                         policy['history_ticks'])
        selected=_choose(policy['policy'],message)
        _check(type(selected) is str and selected in allowed,'Selection outside affordable grant')
        index=lookup[selected]
        cost=2*cells[index]['end']
        turns.append(dict(turn=len(turns)+1,request=_record(message),selected=selected,
                          episodes=2,sim_ticks=cost))
        indices.append(index)
        remaining.remove(selected)
        counts[_group(cells[index])]+=1
        episodes+=2
        ticks+=cost
    return dict(version=VERSION,track='diagnostic',indices=indices,episodes=episodes,sim_ticks=ticks,
                model_calls=0,stop=stop,turns=turns,organizer=organizer,confirmation_pairs=0,
                admitted=False,formal_rank=None)
