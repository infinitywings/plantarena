"""Trial-only successor to the pinned S1 capper read. No simulator imports.

Preserve the original view order, pose convention, force summation order, and
retention callbacks. Only the CPU processing of returned samples is changed.
"""
from __future__ import annotations

import numpy as np

from . import frame_fastpath as fp


def _states(view, ids):
    p,q=view.get_world_poses()
    v,w=view.get_velocities()
    return fp.state_rows(p.numpy(),q.numpy(),v.numpy(),w.numpy(),ids)


def _forces(view, dt):
    normal=view.get_contact_force_matrix(dt=dt).numpy()
    friction,_,counts,starts=view.get_friction_data(dt=dt)
    return normal,fp.friction_sums(normal,friction.numpy(),counts.numpy(),starts.numpy())


def read_capper(cap, frame, dt, seat_geometry, rotation, cache):
    """Use a separate bounds cache per physical station. The original law owns all joints."""
    cap.frame=frame
    for path in cap.break_pending:
        cap.law.broken(path,frame)
        if cap.stage.GetPrimAtPath(path):
            cap.stage.RemovePrim(path)
    cap.break_pending.clear()
    bodies=_states(cap.bodies,cap.body_ids)
    lids=_states(cap.lids,cap.lid_ids) if cap.lids else {}
    mech=_states(cap.mechanics,list(cap.axes))
    if cap.lids:
        contact,friction=_forces(cap.lids,dt)
    else:
        contact=np.zeros((0,len(cap.contact_paths),3))
        friction=np.zeros_like(contact)
    hn,hf=_forces(cap.head,dt)
    head_force=float((hn+hf)[0,:,2].sum())
    geometries=fp.capper_lid_loop(cap,frame,dt,bodies,lids,mech,contact,friction,seat_geometry,rotation,cache)
    raw={'frame':frame,'bodies':bodies,'lids':lids,'mechanisms':mech,'geometries':geometries,'head_force_N':head_force,
         'lid_normal_forces_N':contact.astype(float).tolist(),'lid_friction_forces_N':friction.astype(float).tolist(),
         'contact_paths':cap.contact_paths,'joint_targets_m':cap.targets.copy(),
         'head_normal_force_N':hn[0].sum(axis=0).astype(float).tolist(),'head_friction_force_N':hf[0].sum(axis=0).astype(float).tolist(),
         'lid_source_custody':{lid:('CAP_NEST' if lid in cap._arrived else ('TRANSIT' if lid in cap._departed
                                else 'EXTERNAL_LID_SOURCE')) for lid in cap.lid_ids},
         'retainers':dict(cap.law.records),'roller_angular_velocity_rad_s':cap.rollers.get_velocities()[1].numpy().astype(float).tolist()}
    cap.last=raw
    return raw
