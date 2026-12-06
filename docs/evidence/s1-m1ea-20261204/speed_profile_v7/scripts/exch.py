import json,sys,gzip,collections
def opener(p):return gzip.open(p,'rt') if p.endswith('.gz') else open(p)
for p in sys.argv[1:]:
    n=0;keys=collections.Counter();ms=collections.defaultdict(list);ticks=[]
    for line in opener(p):
        d=json.loads(line);n+=1
        for k,v in d.items():
            if isinstance(v,(int,float)) and ('ms' in k or 'wall' in k or k.endswith('_s')):ms[k].append(v)
        if 'tick' in d:ticks.append(d['tick'])
        if n<=2:keys.update(d.keys())
    print(p.split('/')[-1],'rows',n,'keys',list(keys))
    if ticks:print(' tick range',ticks[0],ticks[-1])
    for k,v in ms.items():
        s=sorted(v);m=len(s)
        print(f'  {k}: n={m} sum={sum(s):.1f} mean={sum(s)/m:.3f} p50={s[m//2]:.3f} p90={s[int(.9*m)]:.3f} p99={s[int(.99*m)]:.3f} max={s[-1]:.3f}')
