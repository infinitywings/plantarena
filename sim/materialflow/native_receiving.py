"""Supported +Y outbound decks for existing bodies; no body/lid authoring.

Import after SimulationApp. The scene uses the same registered rigid-body IDs
and supplies an ideal public scanner/load-cell image. Native integration and
same-body robot placement are still required before this module is qualified.
"""
import math
import numpy as np
from pxr import Gf,UsdGeom,UsdPhysics,UsdShade,PhysxSchema
from .dry_chain import BeltDrive,ZoneReading
from .receiving import topology,EntryReading
from .zone_visibility import overlaps_zone


class OutboundScene:
    def __init__(self,stage,plan):
        self.stage,self.plan=stage,plan
        self.zones,self.paths=topology(plan);self.drives={};self.surfaces={}
        self.contact_names=[];self.contact_paths=[];self.all_geometry_paths=[]
        self.material=UsdShade.Material.Define(stage,'/World/Outbound/Material')
        m=UsdPhysics.MaterialAPI.Apply(self.material.GetPrim());m.CreateStaticFrictionAttr(.6);m.CreateDynamicFrictionAttr(.5);m.CreateRestitutionAttr(0.)
        for zone in self.zones:
            y0,y1=-zone.inlet_x,-zone.outlet_x
            path='/World/Outbound/'+zone.id
            entry=zone.id==self.paths[zone.lane][0]
            width=plan['entry_width_m'] if entry else plan['transport_width_m']
            color=[.2,.5,.3] if zone.lane=='GOOD' else [.6,.25,.2]
            prim=self.box(path,[zone.y,(y0+y1)/2,zone.deck_z-.025],[width,y1-y0,.05],color)
            UsdPhysics.RigidBodyAPI.Apply(prim).CreateKinematicEnabledAttr(True)
            surface=PhysxSchema.PhysxSurfaceVelocityAPI.Apply(prim);surface.CreateSurfaceVelocityLocalSpaceAttr(False)
            self.surfaces[zone.id]=surface.CreateSurfaceVelocityAttr(Gf.Vec3f(0,0,0))
            self.drives[zone.id]=BeltDrive(plan['acceleration_m_s2'])
            self.contact_names.append('OUTBOUND:'+zone.id);self.contact_paths.append(path)
            self.box(path+'_Stand',[zone.y,(y0+y1)/2,(zone.deck_z-.05)/2],[.04,.08,zone.deck_z-.05],[.25,.3,.35])
        # Adjoins the existing floor's +Y edge. Actors remain supported after
        # the declared production boundary; external storage remains finite.
        ymax=max(-zone.outlet_x for zone in self.zones)+.2
        self.box('/World/Outbound/ExternalFloor',[-.20,(3.5+ymax)/2,-.05],[1.2,ymax-3.5,.1],[.20,.23,.27])

    def box(self,path,center,size,color):
        self.all_geometry_paths.append(path)
        if min(size)<=0:raise ValueError('Positive physical support dimensions required')
        g=UsdGeom.Cube.Define(self.stage,path);g.CreateSizeAttr(1.)
        g.AddTranslateOp().Set(Gf.Vec3d(*map(float,center)));g.AddScaleOp().Set(Gf.Vec3d(*map(float,size)));g.CreateDisplayColorAttr([Gf.Vec3f(*color)])
        UsdPhysics.CollisionAPI.Apply(g.GetPrim());c=PhysxSchema.PhysxCollisionAPI.Apply(g.GetPrim());c.CreateContactOffsetAttr(.0001);c.CreateRestOffsetAttr(0.)
        UsdShade.MaterialBindingAPI.Apply(g.GetPrim()).Bind(self.material,UsdShade.Tokens.weakerThanDescendants,'physics')
        return g.GetPrim()

    def before_physics(self,commands,dt):
        if set(commands)!=set(self.drives):raise ValueError('Explicit command for every outbound zone required')
        for name,drive in self.drives.items():
            requested=commands[name]
            if not math.isfinite(requested) or not 0<=requested<=self.plan['speed_limit_m_s']:raise ValueError('Outbound speed outside profile')
            speed=drive.step(requested,dt);self.surfaces[name].Set(Gf.Vec3f(0,speed,0))

    def instruments(self,items,robot_bounds,robot_raw):
        images={};entries={};p=self.plan
        for zone in self.zones:
            y0,y1=-zone.inlet_x,-zone.outlet_x
            present=[];full=[];approach=[];seated=[];stopped=[];loads={}
            for uid,b in items.items():
                lo,hi=b['aabb_min_world_m'],b['aabb_max_world_m'];pos=b['position_world_m']
                lane=(lo[0]>=zone.y-zone.width/2 and hi[0]<=zone.y+zone.width/2 and abs(lo[2]-zone.deck_z)<.005)
                if not lane:continue
                local=overlaps_zone(lo[1],hi[1],y0,y1)
                if local:present.append(uid)
                load=sum(b[group].get('OUTBOUND:'+zone.id,[0,0,0])[2] for group in ('handling_contact_forces_N','friction_forces_N'))/p['gravity_m_s2'];loads[uid]=load
                if lo[1]>y0+.015 and hi[1]<y1-.015 and load>.1:full.append(uid)
                if abs(pos[1]-(-zone.stop_x-p['encoder_anchor_distance_m']))<=.006:approach.append(uid)
                if uid in full and abs(pos[1]+zone.stop_x)<=.015:seated.append(uid)
                if local and math.sqrt(sum(v*v for v in b['velocity'][:3]))<=p['minimum_stationary_speed_m_s']:stopped.append(uid)
            drive=self.drives[zone.id]
            images[zone.id]=ZoneReading(tuple(present),tuple(full),tuple(approach),tuple(seated),tuple(stopped),drive.encoder,drive.speed,True)
            if zone.id==self.paths[zone.lane][0]:
                uid=present[0] if len(present)==1 else None
                center=np.array([zone.y,-zone.stop_x,zone.deck_z+.20]);size=np.array([.36,.36,.40])
                clear=bool(robot_bounds) and not any(np.all(np.array(b['max_m'])>center-size/2) and np.all(np.array(b['min_m'])<center+size/2) for b in robot_bounds.values())
                released=bool(robot_raw['jaws_open'] and abs(robot_raw['grip_load_kg'])<.1)
                entries[zone.lane]=EntryReading(uid,loads.get(uid,0.),bool(clear),released,bool(uid and uid in stopped))
        return images,entries
