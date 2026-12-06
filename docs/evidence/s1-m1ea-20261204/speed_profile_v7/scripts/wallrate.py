import json,sys,collections
p=sys.argv[1]
rows=[]
ev=collections.Counter()
for line in open(p):
    d=json.loads(line);ev[d['event']]+=1
    if d.get('frame') is not None and d.get('wall_s'):rows.append((d['frame'],d['wall_s'],d.get('clock_s')))
print(ev)
rows.sort()
f0,w0,_=rows[0];f1,w1,_=rows[-1]
print('frames',f0,f1,'wall',w1-w0,'ms/frame',(w1-w0)/(f1-f0)*1e3)
B=12000
bins={}
for f,w,c in rows:
    b=f//B;bins.setdefault(b,[f,w,f,w]);bins[b][2]=f;bins[b][3]=w
for b,(fa,wa,fb,wb) in sorted(bins.items()):
    if fb>fa:print(f'sim {b*100:5d}-{b*100+100:5d}s  ms/frame {(wb-wa)/(fb-fa)*1e3:7.1f}  rtf {(fb-fa)/120/(wb-wa):.4f}')
g=[(w2-w1)/(f2-f1)*1e3 for (f1,w1,_),(f2,w2,_) in zip(rows,rows[1:]) if f2>f1]
g.sort();n=len(g)
print('gap ms/frame pctl',{q:round(g[int(q*(n-1))],1) for q in (0.01,0.1,0.25,0.5,0.75,0.9,0.99,0.999)})
