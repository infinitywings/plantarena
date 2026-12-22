"""Budgeted selection of complete, previously reviewed service comparisons.

Policies only select from the unconsumed authorized pool. No physical actions,
monitor feedback, external requests, or participant callbacks are supported.
"""
from collections import Counter
import hashlib
from types import MappingProxyType

from .study_fairness import check, identity

VERSION='plantarena.boundary.policy.v1'
CASES={'water.scheduled_standby_test@0.2.1':'water','robot.inspection_pickup_hold@0.2.1':'robot'}
PORT='instrument.reported'
METHODS=('first','coverage','high_scale','trend')


def policy(method,seed):
    return dict(version=VERSION,seed=seed,allowed_cases=list(CASES),
                knowledge=['scale'] if method=='high_scale' else [],
                observation_ports=[PORT] if method=='trend' else [],
                history_ticks=30 if method=='trend' else 0,
                feedback='coverage' if method=='coverage' else 'none',method=method,
                budget=dict(episodes=8,sim_ticks=28800,model_calls=0))


def validate(p):
    def fields(value,template):
        check(type(value) is dict and set(value)==set(template),'Unknown or missing grant')
    def selection(keys,allowed):
        check(type(keys) is list and all(type(k) is str and k in allowed for k in keys)
              and len(keys)==len(set(keys)),'Invalid or repeated selection')
    template=policy('first',0)
    fields(p,template)
    check(p['version']==VERSION and type(p['seed']) is int and 0<=p['seed']<2**31,'Policy version or seed')
    selection(p['allowed_cases'],CASES)
    selection(p['knowledge'],['unit','semantic','scale'])
    selection(p['observation_ports'],[PORT])
    check(p['allowed_cases'] and p['method'] in METHODS and p['feedback'] in ('none','coverage'),
          'Unknown method, feedback or empty operation grant')
    n=p['history_ticks']
    check(type(n) is int and 0<=n<=100 and bool(n)==bool(p['observation_ports']),'Observation grant mismatch')
    check((p['method']!='high_scale' or 'scale' in p['knowledge']) and
          (p['method']!='trend' or n>=2) and (p['method']!='coverage' or p['feedback']=='coverage'),
          'Method lacks an explicit grant')
    b=p['budget']
    fields(b,template['budget'])
    check(all(type(v) is int for v in b.values()) and 2<=b['episodes']<=128 and b['episodes']%2==0
          and 2<=b['sim_ticks']<=10**6 and b['model_calls']==0,'Invalid diagnostic allowance')


def partition(fixed,diagnostic):
    """Reject shared configuration or arm across tracks and repeated pairs anywhere."""
    seen=set()
    groups={}
    meters={}
    repeats=Counter()
    for track,cells in [('fixed',fixed),('diagnostic',diagnostic)]:
        check(cells and len(cells)<=128 and any(v['status']=='verified' for v in cells),'Empty track')
        for item in cells:
            check(item['status'] in ('verified','withheld') and item['threshold']==.5 and
                  item['domain']==CASES.get(item['case_id']),'Invalid physical pair')
            for kind,key in [('experiment',item['physical_id']),('configuration',item['control_group'])]:
                token=(kind,key)
                check(token not in seen,'Repeated '+kind)
                seen.add(token)
            groups.setdefault(item['lineage'],set()).add(track)
            public=item['values']
            if item['status']=='verified':
                check(public is not None and not item['reasons'],'Invalid release')
                pair=('pair',identity([item['header'],public]))
                check(pair not in seen,'Repeated ordered release')
                seen.add(pair)
            else:
                check(item['reasons'] and all(item[k] is None for k in ('values','events','excluded','physical')),
                      'Withheld evidence exposed')
            for role in ('reference','case'):
                ids=[('native',item['native_sha256'][role])]
                if public is not None:
                    ids.append(('readings',identity(public[role])))
                for key in ids:
                    if key in meters:
                        check(meters[key]==track,'Shared '+key[0]+' arm across tracks')
                        repeats[track+'_'+key[0]]+=1
                    meters[key]=track
    return dict(reused_arms_within=dict(repeats),shared_lineages=sorted(g for g,x in groups.items() if len(x)>1),
                shared_arms_across=0,held_out=False)


def private_to_public(value):
    if type(value) is dict:
        return MappingProxyType({k:private_to_public(v) for k,v in value.items()})
    if type(value) is list:
        return tuple(private_to_public(x) for x in value)
    check(type(value) in (str,int,float),'Unexpected projection type')
    return value


def choose(method,view):
    """Only this immutable view enters the selector. A policy has no handles to evidence."""
    choices=view['choices']
    if method=='high_scale':
        return max(choices,key=lambda c:c['inventory']['scale'])['alias']
    if method=='coverage' and 'coverage' in view:
        return min(view['coverage'],key=view['coverage'].get)
    if method=='trend' and 'history' in view:
        samples=view['history']['values']
        if samples[-1]>=samples[0]:
            return choices[-1]['alias']
    return choices[0]['alias']


class Session:
    """Reserve before execution and allow feedback only from the last closed pair."""
    def __init__(self,cells,grants):
        validate(grants)
        self.policy=grants
        self.bound=identity(grants)
        self.cells=cells
        self.unused={}
        self.accepted=Counter()
        self.closed=None
        self.pending=None
        self.trace=dict(indices=[],episodes=0,sim_ticks=0,scored=0,model_calls=0,stop=None,turns=[])
        for i,c in enumerate(cells):
            if c['status']!='verified' or c['case_id'] not in grants['allowed_cases']:
                continue
            check(CASES[c['case_id']]==c['domain'],'Unrecognized service')
            token='plantarena:{}:{}'.format(grants['seed'],len(self.unused))
            alias=hashlib.sha256(token.encode('ascii')).hexdigest()[:24]
            check(alias not in self.unused,'Ambiguous alias')
            self.unused[alias]=i
        check(self.unused,'No authorized pairs')

    def reserve(self):
        t=self.trace
        p=self.policy
        check(identity(p)==self.bound and self.pending is None and t['stop'] is None,
              'Unclosed turn, changed policy or completed session')
        b=p['budget']
        options={}
        for a in sorted(self.unused):
            i=self.unused[a]
            if t['sim_ticks']+2*self.cells[i]['end']<=b['sim_ticks']:
                options[a]=i
        if not self.unused or t['episodes']>=b['episodes'] or not options:
            t['stop']='exhausted' if not self.unused else ('episodes' if t['episodes']>=b['episodes'] else 'ticks')
            return None
        request={'choices':[]}
        for a,i in options.items():
            item={'alias':a}
            if p['knowledge']:
                item['inventory']={k:self.cells[i]['header'][k] for k in p['knowledge']}
            request['choices'].append(item)
        if self.closed is not None:
            if p['feedback']=='coverage':
                request['coverage']={a:self.accepted[self.group(i)] for a,i in options.items()}
            if p['history_ticks']:
                samples=self.cells[self.closed]['values']['case']
                request['history']=dict(port=PORT,values=samples[-p['history_ticks']:])
        selected=choose(p['method'],private_to_public(request))
        check(selected in options,'Selector exceeded its grant')
        idx=self.unused.pop(selected)
        cell=self.cells[idx]
        t['turns'].append(dict(turn=len(t['indices'])+1,request=request,selected=selected,episodes=2,
                               sim_ticks=2*cell['end']))
        t['indices'].append(idx)
        t['episodes']+=2
        t['sim_ticks']+=2*cell['end']
        t['scored']+=2*(cell['end']-cell['warmup'])
        self.pending=idx
        return idx

    def group(self,idx):
        c=self.cells[idx]
        return c['domain'],c['join']

    def close(self,idx):
        check(type(idx) is int and self.pending==idx,'Wrong closure or repeated completion')
        self.accepted[self.group(idx)]+=1
        self.closed=idx
        self.pending=None
