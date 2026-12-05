import json,sys
p=sys.argv[1];join=int(sys.argv[2])
req=[];pub=[]
for line in open(p):
    d=json.loads(line);e=d.get('event')
    if e=='native_step_requested':req.append(d)
    elif e=='native_step_published':pub.append(d)
print('req',len(req),'pub',len(pub))
def stats(name,v):
    v=sorted(v);m=len(v)
    if m:print(f'{name}: n={m} sum={sum(v):.1f}s mean={sum(v)/m*1e3:.2f}ms p50={v[m//2]*1e3:.2f} p90={v[int(.9*m)]*1e3:.2f} p99={v[int(.99*m)]*1e3:.2f} max={v[-1]*1e3:.1f}')
pre=pub[:join];post=pub[join:]
print('pre-join wall span',pre[-1]['owner_wall_s']-req[0]['owner_wall_s'],'native s',pre[-1]['time_s'])
print('post-join wall span',post[-1]['owner_wall_s']-post[0]['owner_wall_s'])
stats('pre wall_duration',[d['wall_duration_s'] for d in pre])
stats('post wall_duration',[d['wall_duration_s'] for d in post])
# idle between publish and next request post join = waiting for the Isaac side
idle=[b['owner_wall_s']-a['owner_wall_s'] for a,b in zip(pub[join:],req[join+1:])]
stats('post idle (publish -> next request)',idle)
