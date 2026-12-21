"""Mass-fraction gauges for the low-order CIPPlant handoff, separate from S1.

The queue is an accounting boundary. Its lamps never spawn physical packages.
"""
import hashlib
import math
from pathlib import Path
from pxr import UsdGeom, UsdLux, Gf
from sim.materialflow import wet_display as usd
from sim.batchline.physics import A,B,MA,MB,R,BUF,D,NAMES

EYE=[.19,-4.28,2.66]
TARGET=[1.45,.21,.76]


def prepare_viewport(stage):
    import carb.settings
    from omni.kit.viewport.utility import get_active_viewport
    carb.settings.get_settings().set('/app/viewport/grid/enabled',False)
    if get_active_viewport() is not None:
        get_active_viewport().display_options=0
    for prim in stage.Traverse():
        if prim.HasAPI(UsdLux.LightAPI) and str(prim.GetPath()).startswith('/World/UR10/'):
            prim.GetAttribute('inputs:intensity').Set(0.)


def light_handoff(stage):
    """Studio lighting is visual only. Keep the physical floor intact."""
    stage.GetPrimAtPath('/World/Light').GetAttribute('inputs:intensity').Set(340.)
    key=UsdLux.DistantLight.Define(stage,'/World/WetLine/Daylight')
    key.CreateIntensityAttr(745.)
    key.CreateAngleAttr(4.)
    key.AddRotateXYZOp().Set(Gf.Vec3f(36,-28,-15))
    floor=UsdGeom.Cube.Define(stage,'/World/WetLine/Backdrop')
    floor.CreateSizeAttr(1.)
    floor.AddTranslateOp().Set(Gf.Vec3d(0,0,-.176))
    floor.AddScaleOp().Set(Gf.Vec3f(500,500,.10))
    floor.CreateDisplayColorAttr([Gf.Vec3f(.052,.082,.118)])


class HandoffSkid(usd.WetLine):
    def __init__(self,stage,plant):
        self.plant=plant
        self.capacity={}
        self.last=None
        self.frames=0
        super().__init__(stage,geometry=None)
        self.root.GetPrim().SetCustomDataByKey('model','CIPPlant / normalized inventory gauges')
        self.refresh(force=True)

    def gauge(self,key,position,capacity,radius,height,color,thermal=None):
        self.capacity[key]=capacity
        self.tank(key,position,{'cross_area_m2':math.pi*radius**2,'height_m':height},
                  color,color,key,thermal)

    def _build(self):
        self.group=usd.ROOT+'/Support'
        self.box((2.36,.61,-.061),(2.35,2.28,.122),usd.FRAME)
        self.box((1.6,-.35,.051),(.7,.25,.138),usd.FRAME)
        self.box((1.6,-.35,.124),(.7,.26,.008),usd.STEEL)
        self.leds=[]
        slots=self.plant.spec['downstream']['queue_slots']
        for i in range(slots):
            self.leds.append(self.box((1.28+i*.635/(slots-1),-.481,.066),(.038,.012,.046),
                                      usd.DARK,key='Queue'+str(i),name='QueueSlot')[3])
        self.platform(2.4,1.49,.82,1.95,.41,usd.STEEL)
        util=self.plant.spec['utilities']
        self.gauge('water',(3.08,1.49,.82),self.plant.spec['water']['capacity_kg'],.142,.71,usd.WATER)
        for kind,x,color in [('hot',2.18,usd.HOT),('cold',2.58,usd.COLD)]:
            self.gauge(kind,(x,1.49,.82),util[kind+'_mass_kg'],.116,.57,color,kind+'_kelvin')
        self.gauge('waste',(1.72,1.49,.82),self.plant.cip.spec['waste_capacity_kg'],.107,.44,usd.DRAIN)
        self.cip_led=self.cyl((1.72,1.49,1.37),.038,.06,usd.DARK,key='CIP',name='CIPActive')[3]
        for line,y,shift in zip(self.plant.lines,(.80,.025),(0,.12)):
            lane=line.name
            color=usd.COLORS[lane]
            self.platform(2.37+shift,y,.24,1.96,.45,color)
            self.platform(2.99+shift,y,.64,.72,.4,color)
            p=line.p
            gauges=[(A,3.16,.64,p['feed_capacity'],.084,.58),(B,2.85,.64,p['feed_capacity'],.084,.58),
                    (MA,2.56,.24,p['mix_capacity']/2,.062,.63),(MB,2.36,.24,p['mix_capacity']/2,.062,.63),
                    (R,2.1,.24,p['reactor_capacity'],.09,.60),(BUF,1.84,.24,p['buffer_capacity'],.08,.49),
                    (D,1.59,.24,p['dose_capacity'],.065,.29)]
            for idx,x,z,cap,r,h in gauges:
                self.gauge(lane+'_'+NAMES[idx],(x+shift,y,z),cap,r,h,color,lane+'_kelvin' if idx==R else None)
            for kind,x,c,z in [('hot',2.18,usd.HOT,.54),('cold',2.58,usd.COLD,.67)]:
                delta=-.13 if kind=='hot' else .13
                self.route([(x,1.49,.94),(x,1.27,.94),(2.1+shift+delta,1.27,.94),
                            (2.1+shift+delta,y,.94),(2.1+shift+delta,y,z),(2.1+shift,y,z)],c,
                           lane+('_heat_w' if kind=='hot' else '_cool_w'),.009)
                self.cyl((2.1+shift,y,z),.099,.035,c,name='Jacket')
            self.route([(3.08,1.49,1.02),(3.08,1.26,1.02),(3.16+shift,1.26,1.02),
                        (3.16+shift,y,1.02)],usd.WATER,radius=.016)
            for x,x2,offset,k in [(3.16,2.56,.128,'FIT101'),(2.85,2.36,-.128,'FIT102')]:
                self.route([(x+shift,y,.74),(x+shift,y+offset,.74),(x2+shift,y+offset,.74),
                            (x2+shift,y,.74)],color,lane+k,.014)
            self.route([(2.56+shift,y,.33),(2.36+shift,y,.33)],usd.STEEL,radius=.012)
            for x,x2,k in [(2.36,2.1,'FIT201'),(2.1,1.84,'FIT301'),(1.84,1.59,'FIT401')]:
                self.route([(x+shift,y,.329),(x2+shift,y,.329)],color,lane+k,.016)
            self.route([(1.59+shift,y,.32),(1.46+shift,y,.32),(1.46+shift,-.35,.32),
                        (1.46+shift,-.35,.226)],color,lane+'FIT402',.012)
            self.box((1.46+shift,-.35,.18),(.091,.13,.104),color)
        # The wet domain ends at the packing interface. Only the robot model
        # owns the rigid package and the conveyor beyond x=1.25 m.
        self.box((1.55,-.35,.236),(.35,.21,.018),usd.STEEL)

    def refresh(self,force=False):
        plant=self.plant
        if not force and self.last is not None and plant.time-self.last<1.-1e-7:
            return
        values={'water':plant.water_mass,'waste':float(plant.cip.waste[0]),
                'hot_kelvin':plant.hot_temperature+273.15,'cold_kelvin':plant.cold_temperature+273.15,
                'hot':self.capacity['hot'],'cold':self.capacity['cold']}
        for line in plant.lines:
            for idx in (A,B,MA,MB,R,BUF,D):
                values[line.name+'_'+NAMES[idx]]=float(line.inv.x[idx,0])
            values[line.name+'_kelvin']=line.inv.temperature(R)+273.15
            for key in ('FIT101','FIT102','FIT201','FIT301','FIT401','FIT402'):
                values[line.name+key]=line.actual.get(key,0.)
            for key in ('_heat_w','_cool_w'):
                values[line.name+key]=plant.branch_powers.get(line.name+key,0.)
        normalized=dict(values,time=plant.time)
        for k,cap in self.capacity.items():
            # The scale is a capacity gauge. Preserve the raw mass even if over range.
            normalized[k]=min(1.,max(0.,values[k]/cap))*self.liquids[k][2]
        super().update(normalized)
        for j,led in enumerate(self.leds):
            led.Set(Gf.Vec3f(*(usd.TEAL if j<len(plant.downstream.queue) else usd.DARK)))
        self.cip_led.Set(Gf.Vec3f(*(usd.AMBER if plant.cip.active else usd.DARK)))
        self.last=plant.time
        self.frames+=1
        self.snapshot={'plant_s':plant.time,'inventory_kg':{k:values[k] for k in self.capacity},
                       'queue_items':len(plant.downstream.queue),'cip_phase':plant.cip.telemetry()['phase'],
                       'reactor_c':{l.name:l.inv.temperature(R) for l in plant.lines}}

    def report(self):
        return {**self.snapshot,'samples':self.frames,'model':'CIPPlant','display':'normalized mass gauges, queue occupancy and CIP status',
                'shared_renderer_sha256':hashlib.sha256(Path(usd.__file__).read_bytes()).hexdigest(),
                'logical_queue_boundary':True,'controls_plant':False}
