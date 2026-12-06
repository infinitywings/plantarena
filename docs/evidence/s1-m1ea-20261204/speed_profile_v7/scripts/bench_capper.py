"""Offline replica of the per-lane O(lids x bodies) part of CapperScene.read() and of states()/forces(), synthetic shapes."""
import time,sys
import numpy as np
rng=np.random.default_rng(1)
def rotation(q):
    w,x,y,z=q
    return np.array([[1-2*(y*y+z*z),2*(x*y+w*z),2*(x*z-w*y)],[2*(x*y-w*z),1-2*(x*x+z*z),2*(y*z+w*x)],[2*(x*z+w*y),2*(y*z-w*x),1-2*(x*x+y*y)]])
def states(n):
    p=rng.random((n,3))*20;q=np.tile([1.,0,0,0],(n,1));v=np.zeros((n,3));w=np.zeros((n,3))
    return {f'u{i}':{'p':p[i].astype(float).tolist(),'q':q[i].astype(float).tolist(),'v':v[i].astype(float).tolist(),'w':w[i].astype(float).tolist()} for i in range(n)}
def forces(n,m):
    normal=np.zeros((n,m,3),np.float32);friction=np.zeros_like(normal);counts=np.zeros((n,m),np.int32);starts=counts.copy();f=np.zeros((8192,3),np.float32)
    for i in range(normal.shape[0]):
        for j in range(normal.shape[1]):
            st=int(starts[i,j]);k=int(counts[i,j])
            if k:friction[i,j]=f[st:st+k].sum(axis=0)
    return normal,friction
def lane(n_lids,n_bodies,n_contact):
    t=time.perf_counter()
    bodies=states(n_bodies);lids=states(n_lids);mech=states(7)
    contact,friction=forces(n_lids,n_contact)
    t1=time.perf_counter()
    for lid in lids:
        for body in bodies:
            if np.linalg.norm(np.array(lids[lid]['p'])-np.array(bodies[body]['p']))>.2:continue
        lp=lids[lid]['p'];r=rotation(lids[lid]['q']);sx,sy,sz=.1,.1,.02
        bounds=[(np.array([a*sx/2,b*sy/2,c*sz/2])@r+lp).tolist() for a in (-1,1) for b in (-1,1) for c in (-1,1)]
        supported=float((contact+friction)[0,:,2].sum())>.1
    t2=time.perf_counter()
    raw={'lid_normal_forces_N':contact.astype(float).tolist(),'lid_friction_forces_N':friction.astype(float).tolist()}
    t3=time.perf_counter()
    return t1-t,t2-t1,t3-t2
R=int(sys.argv[1]) if len(sys.argv)>1 else 50
for nl,nb in ((6,18),(30,60)):
    nc=nb+4
    a=np.array([lane(nl,nb,nc) for _ in range(R)]);m=np.median(a,axis=0)*1e3
    print(f'lane lids={nl} bodies={nb}: states+forces {m[0]:.2f} ms, pair+bounds loop {m[1]:.2f} ms, tolist {m[2]:.2f} ms, total {m.sum():.2f} ms per lane (x2 lanes per frame)')
