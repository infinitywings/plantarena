"""Offline replica of the per-frame Python in native_robot_cycle.snapshot() and the lid/jaw contact loops, on synthetic
arrays of the declared shapes (no Isaac). Gf.Matrix3d(Gf.Quatd) is replaced by an equivalent numpy quaternion matrix."""
import time,sys
import numpy as np
rng=np.random.default_rng(0)
def quat_matrix(q):
    w,x,y,z=q
    return np.array([[1-2*(y*y+z*z),2*(x*y+w*z),2*(x*z-w*y)],[2*(x*y-w*z),1-2*(x*x+z*z),2*(y*z+w*x)],[2*(x*z+w*y),2*(y*z-w*x),1-2*(x*x+y*y)]])
def snapshot_like(n_items,n_zones=32,n_mech=6,n_robot=5,touching=2):
    nf=n_zones+n_mech+n_robot
    positions=rng.random((n_items,3)).astype(np.float32);quats=np.tile(np.array([1,0,0,0],np.float32),(n_items,1))
    vel=rng.random((n_items,6)).astype(np.float32)
    contacts=np.zeros((n_items,nf,3),np.float32)
    for i in range(n_items):contacts[i,rng.integers(0,nf,touching)]=rng.random(3)
    counts=np.zeros((n_items,nf),np.int32);starts=np.zeros((n_items,nf),np.int32);ff=np.zeros((16384,3),np.float32)
    corners=rng.random((8,3));offset=np.zeros(3)
    zones=[f'Z{j}' for j in range(n_zones)];mech=[f'M{j}' for j in range(n_mech)];rob=[f'R{j}' for j in range(n_robot)]
    t=time.perf_counter()
    friction=np.zeros_like(contacts);items={}
    for i in range(n_items):
        for j in range(contacts.shape[1]):
            start=int(starts[i,j]);count=int(counts[i,j])
            if count:friction[i,j]=ff[start:start+count].sum(axis=0)
    t_fric=time.perf_counter()-t
    for i in range(n_items):
        q=quats[i].astype(float);p=positions[i].astype(float)
        rotation=quat_matrix(q)
        points=corners@rotation+p
        lo,hi=points.min(axis=0),points.max(axis=0)
        items[i]={'position_world_m':p.tolist(),'orientation_wxyz':q.tolist(),'velocity':vel[i].astype(float).tolist(),'aabb_min_world_m':lo.tolist(),
            'aabb_max_world_m':hi.tolist(),'aabb_min_cell_m':(lo-offset).tolist(),'aabb_max_cell_m':(hi-offset).tolist(),'position_cell_m':(p-offset).tolist(),
            'support_forces_N':{z:contacts[i,j].astype(float).tolist() for j,z in enumerate(zones) if np.linalg.norm(contacts[i,j])>1e-8},
            'mechanism_contact_forces_N':{k:contacts[i,n_zones+j].astype(float).tolist() for j,k in enumerate(mech) if np.linalg.norm(contacts[i,n_zones+j])>1e-8},
            'handling_contact_forces_N':{k:contacts[i,n_zones+n_mech+j].astype(float).tolist() for j,k in enumerate(rob) if np.linalg.norm(contacts[i,n_zones+n_mech+j])>1e-8},
            'friction_forces_N':{k:friction[i,j].astype(float).tolist() for j,k in enumerate(zones+mech+rob) if np.linalg.norm(friction[i,j])>1e-8}}
    return t_fric,time.perf_counter()-t
def vectorised(n_items,n_zones=32,n_mech=6,n_robot=5,touching=2):
    """Same outputs, norms computed once per frame with one array call and only nonzero pairs visited."""
    nf=n_zones+n_mech+n_robot
    contacts=np.zeros((n_items,nf,3),np.float32)
    for i in range(n_items):contacts[i,rng.integers(0,nf,touching)]=rng.random(3)
    counts=np.zeros((n_items,nf),np.int32)
    t=time.perf_counter()
    nz=np.linalg.norm(contacts,axis=2)>1e-8
    active=np.argwhere(counts>0)
    for i,j in active:pass
    out=[{j:contacts[i,j].astype(float).tolist() for j in np.flatnonzero(nz[i])} for i in range(n_items)]
    return time.perf_counter()-t
def lid_loop(n_lids,n_filters):
    ln=np.zeros((n_lids,n_filters,3),np.float32);lfr=np.zeros_like(ln);counts=np.zeros((n_lids,n_filters),np.int32);starts=counts.copy();ff=np.zeros((8192,3),np.float32)
    t=time.perf_counter();lid_contacts={}
    for i in range(n_lids):
        for j in range(n_filters):
            c0=int(counts[i,j])
            if c0:lfr[i,j]=ff[int(starts[i,j]):int(starts[i,j])+c0].sum(axis=0)
            total=ln[i,j]+lfr[i,j]
            if np.linalg.norm(total)>1e-8:lid_contacts[i]=1
    return time.perf_counter()-t
R=int(sys.argv[1]) if len(sys.argv)>1 else 200
for n in (18,60):
    a=[snapshot_like(n) for _ in range(R)];fr=np.median([x[0] for x in a])*1e3;tot=np.median([x[1] for x in a])*1e3
    v=np.median([vectorised(n) for _ in range(R)])*1e3
    print(f'snapshot items={n}: friction loop {fr:.2f} ms, item dicts {tot:.2f} ms, total {fr+tot:.2f} ms; vectorised equivalent {v:.2f} ms')
for n,f in ((12,4),(60,4)):
    print(f'lid contact loop lids={n} filters={f}: {np.median([lid_loop(n,f) for _ in range(R)])*1e3:.2f} ms')
print(f'jaw loop 2 jaws x 18 bodies: {np.median([lid_loop(2,18) for _ in range(R)])*1e3:.2f} ms; x 60 bodies: {np.median([lid_loop(2,60) for _ in range(R)])*1e3:.2f} ms')
