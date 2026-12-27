"""Read-only USD cutaway for the S1 dual native line. No physics or control APIs.

Cylinders use the HFix cross sections and heights. Vertical differences are
defined by the model. The horizontal layout and pipe widths are for display.
"""
import csv
import json
import math
from pathlib import Path

from pxr import Gf, Sdf, UsdGeom, UsdShade

GEOMETRY = Path(__file__).resolve().parents[2] / 'models/wetplant/geometry_hfix_dual.json'
ROOT = '/World/WetLine'
STEEL = (.44, .55, .65)
FRAME = (.048, .088, .128)
WHITE = (.81, .88, .91)
DARK = (.014, .035, .060)
TEAL = (.008, .71, .59)
AMBER = (1., .39, .035)
WATER = (.034, .39, .96)
STOCK = (.71, .22, .036)
HOT = (.95, .103, .036)
COLD = (.015, .62, 1.)
DRAIN = (.33, .25, .45)
COLORS = {'A': TEAL, 'B': AMBER}
EYE = [5.15, -10.7, 6.05]
TARGET = [3.85, .96, 1.83]
VESSELS = ('mix1', 'mix2', 'reactor', 'buffer', 'receiver', 'waste')


class NativeRows:
    """Incremental causal reader. Refuse missing rows instead of using old values."""
    def __init__(self, run):
        folder = Path(run) / 'native_line'
        join = json.loads((folder / 'join.json').read_text())
        self.heads = join['lane_heads']
        if self.heads != {'A': [1, 'A'], 'B': [2, 'B']}:
            raise ValueError('Unsupported wet skid / lane binding')
        self.offset = join['join_native_time_s']
        self.stream = (folder / 'line_res.csv').open(newline='', encoding='utf-8-sig')
        self.names = next(csv.reader([self.stream.readline()]))
        if self.names[0] != 'time' or len(set(self.names)) != len(self.names):
            self.close()
            raise ValueError('Invalid S1 native column map')
        self.current = None

    def read(self, native_s):
        if not math.isfinite(native_s) or native_s < 0:
            raise ValueError('Invalid native time')
        while self.current is None or self.current['time'] < native_s - 1e-6:
            line = self.stream.readline()
            if not line.endswith('\n'):
                raise ValueError(f'Incomplete wet evidence at {native_s} s')
            if float(line.partition(',')[0]) < native_s - 1e-6:
                continue
            values = next(csv.reader([line]))
            if len(values) != len(self.names):
                raise ValueError('Partial wet row')
            self.current = {k: (v == 'True' if v in ('False', 'True') else float(v))
                            for k,v in zip(self.names, values)}
        if abs(self.current['time'] - native_s) > 1e-6:
            raise ValueError(f'No exact wet row at {native_s} s')
        return self.current

    def coupled(self, frame):
        t = frame['wet']['native_time_s']
        if abs(t - self.offset - frame['sim_s']) > 1e-6:
            raise ValueError('Wet and packaging clocks diverged')
        return self.read(t)

    def close(self):
        self.stream.close()


class WetLine:
    def __init__(self, stage, *, geometry=GEOMETRY):
        self.stage = stage
        if stage.GetPrimAtPath(ROOT):
            raise ValueError('Wet display already attached')
        if UsdGeom.GetStageUpAxis(stage) != 'Z' or abs(UsdGeom.GetStageMetersPerUnit(stage)-1.) > 1e-8:
            raise ValueError('S1 requires Z-up and metres')
        self.geo = json.loads(geometry.read_text()) if geometry else None
        self.root = UsdGeom.Xform.Define(stage, ROOT)
        if self.geo:
            self.root.GetPrim().SetCustomDataByKey('sourceXML', self.geo['source_xml_sha256'])
        self.group = ROOT
        self.n = 0
        self.materials, self.liquids, self.valves, self.heads = {}, {}, {}, {}
        self._build()

    def paint(self, obj, color, key=None):
        name = key or color
        if name not in self.materials:
            path = f'{ROOT}/Looks/{key or "Finish"+str(len(self.materials))}'
            mat = UsdShade.Material.Define(self.stage, path)
            shader = UsdShade.Shader.Define(self.stage, path+'/Surface')
            shader.CreateIdAttr('UsdPreviewSurface')
            tint = shader.CreateInput('diffuseColor', Sdf.ValueTypeNames.Color3f)
            tint.Set(Gf.Vec3f(*color))
            shader.CreateInput('metallic', Sdf.ValueTypeNames.Float).Set(.48 if color == STEEL else .14)
            shader.CreateInput('roughness', Sdf.ValueTypeNames.Float).Set(.31 if color == STEEL else .39)
            mat.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), 'surface')
            self.materials[name] = (mat, tint)
        mat, tint = self.materials[name]
        UsdShade.MaterialBindingAPI.Apply(obj.GetPrim()).Bind(mat)
        obj.CreateDisplayColorAttr([Gf.Vec3f(*color)])
        return tint

    def shape(self, kind, xyz, size, color, name='part', key=None, direction=None):
        self.n += 1
        obj = kind.Define(self.stage, f'{self.group}/{name}_{self.n}')
        if kind == UsdGeom.Cylinder:
            obj.CreateRadiusAttr(1.)
            obj.CreateHeightAttr(1.)
        elif kind == UsdGeom.Cube:
            obj.CreateSizeAttr(1.)
        elif kind == UsdGeom.Sphere:
            obj.CreateRadiusAttr(1.)
        move = obj.AddTranslateOp()
        move.Set(Gf.Vec3d(*xyz))
        if direction is not None:
            rot = Gf.Rotation(Gf.Vec3d(0, 0, 1), Gf.Vec3d(*direction))
            obj.AddOrientOp().Set(Gf.Quatf(rot.GetQuat()))
        scale = obj.AddScaleOp()
        scale.Set(Gf.Vec3f(*size))
        tint = self.paint(obj, color, key)
        return obj, move, scale, tint

    def box(self, xyz, size, color, **kw):
        return self.shape(UsdGeom.Cube, xyz, size, color, **kw)

    def cyl(self, xyz, radius, height, color, **kw):
        return self.shape(UsdGeom.Cylinder, xyz, (radius, radius, height), color, **kw)

    def tube(self, a, b, r, color):
        v, w = Gf.Vec3d(*a), Gf.Vec3d(*b)
        if (w-v).GetLength() < 1e-6:
            return
        self.cyl((v+w)*.5, r, (w-v).GetLength(), color, direction=w-v, name='Pipe')

    def route(self, points, color, signal=None, radius=.022):
        for a, b in zip(points, points[1:]):
            self.tube(a, b, radius, color)
        for p in points[1:-1]:
            self.shape(UsdGeom.Sphere, p, (radius*1.13,)*3, color, 'Elbow')
        if signal:
            a,b = max(zip(points, points[1:]), key=lambda p: math.dist(*p))
            v,w = Gf.Vec3d(*a), Gf.Vec3d(*b)
            m, d = (v+w)*.5, (w-v).GetNormalized()
            self.cyl(m, .043, .099, STEEL, direction=d, name='Valve')
            self.cyl(m, .046, .058, DARK, direction=d)
            led = self.cyl(m, .049, .042, FRAME, key='Lamp'+str(self.n), direction=d, name='Active')
            self.valves[signal] = led[3]

    def platform(self, x, y, top, sx, sy, color):
        self.box((x,y,top-.051),(sx,sy,.102),FRAME)
        self.box((x,y,top-.006),(sx+.016,sy+.016,.014),STEEL)
        self.box((x,y-sy/2-.005,top-.057),(sx,.012,.028),color)
        for i in (-1,1):
            for j in (-1,1):
                p,q = x+i*(sx/2-.05), y+j*(sy/2-.05)
                self.box((p,q,top/2),(.051,.051,top),STEEL)
                self.box((p,q,.075),(.104,.104,.15),FRAME)
            if top > 1.8:
                self.tube((p, y-sy/2+.05, .2),(p,y+sy/2-.05,top-.18),.018,FRAME)
        self.box((x,y,.08),(sx+.08,sy+.08,.12),DARK)
        if top>1.8:
            for z in (.48*top,.79*top):
                self.box((x,y+sy/2-.05,z),(sx-.05,.046,.046),FRAME)
                for i in (-1,1):
                    self.box((x+i*(sx/2-.05),y,z),(.046,sy-.06,.046),FRAME)
            self.tube((x-sx/2+.05,y+sy/2-.05,.14),
                      (x+sx/2-.05,y+sy/2-.05,top-.14),.016,FRAME)

    def tank(self, name, pos, spec, accent, fill, level, temperature=None):
        x,y,z = pos
        h = spec['height_m']
        r = math.sqrt(spec['cross_area_m2']/math.pi)
        self.group = ROOT+'/Vessels/'+name
        # Open front with a rolled stainless back, gauge and top/bottom seals.
        shell = UsdGeom.Mesh.Define(self.stage, self.group+'/Shell')
        pts=[]
        for j in range(33):
            a = math.radians(-17+214*j/32)
            for dz in (0,h):
                pts.append((x+1.025*r*math.cos(a),y+1.025*r*math.sin(a),z+dz))
        shell.CreatePointsAttr(pts)
        shell.CreateFaceVertexCountsAttr([4]*32)
        shell.CreateFaceVertexIndicesAttr([v for k in range(0,64,2) for v in (k,k+2,k+3,k+1)])
        shell.CreateSubdivisionSchemeAttr('none')
        shell.CreateDoubleSidedAttr(True)
        self.paint(shell, STEEL)
        for dz in (0,h):
            self.cyl((x,y,z+dz),r+.013,.042,STEEL)
            self.cyl((x,y,z+dz+(.033 if not dz else -.033)),r+.006,.021,accent)
        self.cyl((x,y,z+h+.046),r*.56,.052,FRAME)
        self.cyl((x,y,z+h+.079),r*.45,.017,STEEL)
        for side in (-1,1):
            self.cyl((x+side*.96*r,y-.31*r,z+h/2),.007,h,FRAME)
        for j in range(1,10):
            self.box((x-.86*r,y-.57*r,z+h*j/10),(.045 if j==5 else .022,.012,.007),WHITE)
        liquid = self.cyl((x,y,z+.005),r,.01,fill,name='Inventory',key='Liquid_'+name)
        self.liquids[name] = (pos,r,h,spec,level,liquid,temperature,fill)
        self.group = ROOT+'/Pipework'

    def _build(self):
        g = self.geo
        self.group = ROOT+'/Structure'
        pipes = g['line']['1']['pipes']
        receiver = 1.0-pipes['fillA']['rise_m']
        buffer = receiver-pipes['toReceiver']['rise_m']
        reactor = buffer-pipes['toBuffer']['rise_m']
        mix = reactor-pipes['toReactor']['rise_m']
        raw = mix-pipes['waterFeed']['rise_m']
        self.platform(7.81,2.25,raw,1.44,.87,WATER)
        self.platform(3.99,2.94,reactor,1.39,.72,COLD)
        for kind,x,c in [('water',7.5,WATER),('stock',8.12,STOCK)]:
            self.tank(kind,(x,2.25,raw),g['supplies'][kind]['raw'],c,c,kind+'.raw.mass')
            self.route([(x,2.25,raw+.085),(x,1.65,raw+.085),(x,1.65,raw+.24)],c,radius=.033)
            self.cyl((x,1.65,raw+.085),.091,.185,FRAME,direction=(0,1,0),name='Pump')
            self.cyl((x,1.547,raw+.085),.074,.028,c,direction=(0,1,0))
        for kind,x,c in [('hot',3.68,HOT),('cold',4.29,COLD)]:
            self.tank(kind,(x,2.94,reactor),g['utilities'][kind]['reservoir'],c,c,None,kind+'.reservoirTemperature')
        for i,(lane,y,x0) in enumerate([('A',1.81,3.58),('B',.44,4.47)],1):
            prefix = f'line[{i}].'
            color = COLORS[lane]
            b,rx,m = x0+.63,x0+1.38,x0+2.34
            self.platform(x0,y,receiver,.51,.52,color)
            self.platform(b,y,buffer,.49,.52,color)
            self.platform(rx,y,reactor,.51,.52,color)
            self.platform(m+.237,y,mix,.97,.52,color)
            wz = reactor+pipes['toWaste']['rise_m']
            self.platform(rx,y+.60,wz,.51,.46,DRAIN)
            nodes = {'receiver':(x0,y,receiver),'buffer':(b,y,buffer),'reactor':(rx,y,reactor),
                     'mix1':(m+.47,y,mix),'mix2':(m,y,mix),'waste':(rx,y+.60,wz)}
            for kind,pos in nodes.items():
                ink = DRAIN if kind=='waste' else color
                self.tank(lane+'_'+kind,pos,g['line'][str(i)]['vessels'][kind],ink,ink,prefix+kind+'.level',
                          f'reactorTemperature[{i}]' if kind=='reactor' else None)
            for supply,x,dx,c,key,dy in [('water',7.5,.47,WATER,'waterFeed',.17),('stock',8.12,0,STOCK,'stockFeed',-.17)]:
                height = raw+.24+(0 if supply=='water' else .10)
                self.route([(x,1.65,raw+.24),(x,1.65,height),(x,y+dy,height),
                            (m+dx,y+dy,height),(m+dx,y+dy,mix+.12),(m+dx,y,mix+.12)],
                           c,prefix+key+'.massFlow')
            self.route([(m,y,mix+.055),(m+.47,y,mix+.055)],STEEL)
            self.route([(m+.47,y,mix+.22),(m+.47,y-.21,mix+.22),(m,y-.21,mix+.22),(m,y,mix+.22)],
                       color,prefix+'recirculation.dischargeCheck.m_flow')
            for u,v,key in [('mix2','reactor','toReactor'),('reactor','buffer','toBuffer'),
                            ('buffer','receiver','toReceiver'),('reactor','waste','toWaste')]:
                a,d,e = nodes[u]
                f,j,k = nodes[v]
                self.route([(a,d,e+.075),((a+f)/2,(d+j)/2,e+.075),
                            ((a+f)/2,(d+j)/2,k+.075),(f,j,k+.075)],DRAIN if v=='waste' else color,prefix+key+'.massFlow')
            for util,x,c,dz,offset in [('hot',3.68,HOT,.33,.16),('cold',4.29,COLD,.56,.215)]:
                z = reactor+dz
                # Each utility goes to a separate jacket collar, never the product outlet.
                self.cyl((rx,y,z),.112,.048,c,name='Jacket')
                self.route([(x,2.94,z),(x,2.65,z),(rx+offset,2.65,z),(rx+offset,y,z),(rx,y,z)],
                           c,f'{util}.branchFlow[{i}]',radius=.016)
                self.route([(rx,y,z+.023),(rx-offset,y,z+.023),(rx-offset,2.74,z+.023),
                            (x,2.74,z+.023),(x,2.94,z+.023)],c,radius=.009)
            hy = -.35 if lane=='A' else -.75
            hz = 1.49 if lane=='A' else 1.30
            self.route([(x0,y,receiver+.085),(x0-.2,y,receiver+.085),(x0-.2,y,hz),
                        (x0-.2,hy,hz),(3.15,hy,hz)],color,prefix+'fill'+lane+'.massFlow',.026)
            self.cyl((3.15,hy,hz),.056,.078,FRAME)
            self.cyl((3.15,hy,1.125),.042,.119,STEEL)
            self.cyl((3.15,hy,1.126),.043,.053,color)
            self.group = ROOT+'/Outlets/'+lane
            stem = self.cyl((3.15,hy,1.05),.014,.1,STEEL,name='TelescopingStem')
            jet = self.cyl((3.15,hy,.89),.005,.02,color,name='Flow')
            jet[0].MakeInvisible()
            self.heads[lane]=(hy,hz,stem,jet)
            self.group=ROOT+'/Pipework'
        # Gantry uprights sit outside both transport lanes.
        for v in (-1.01,-.08):
            self.box((3.15,v,.76),(.052,.052,1.52),FRAME)
            self.box((3.15,v,.053),(.16,.14,.106),STEEL)
        self.box((3.15,-.545,1.535),(.064,.99,.064),STEEL)
        self.group=ROOT+'/ConveyorFrames'
        UsdGeom.Xform.Define(self.stage,self.group)
        for lane,y in [('A',-.35),('B',-.75)]:
            for x,width in [(1.80,1.10),(5.375,5.05)]:
                self.box((x,y,.716),(width,.205,.068),FRAME)
                self.box((x,y-.103,.706),(width,.008,.016),COLORS[lane])
            for x in (1.32,2.18,3.48,4.54,5.60,6.66,7.72):
                self.box((x,y,.35),(.055,.143,.7),STEEL)
                self.box((x,y,.05),(.104,.20,.1),FRAME)

    def update(self, row, frame=None):
        for name, (pos,r,h,spec,level,liquid,temp,base) in self.liquids.items():
            x,y,z = pos
            height = row[level] if level else spec['initial_mass_kg']
            if not level or level.endswith('.mass'):
                height /= 997. * spec['cross_area_m2']
            if not math.isfinite(height) or not -.00001 <= height <= h+.00001:
                raise ValueError(f'Invalid inventory height {name}: {height}')
            obj,move,scale,tint = liquid
            move.Set(Gf.Vec3d(x,y,z+height/2))
            scale.Set(Gf.Vec3f(r,r,max(.00001,height)))
            if height <= 0:
                obj.MakeInvisible()
            else:
                obj.MakeVisible()
            if temp:
                f = max(0.,min(1.,(row[temp]-298.15)/48.))
                cold = COLD if not level else base
                tint.Set(Gf.Vec3f(*[a+(b-a)*f for a,b in zip(cold,HOT)]))
        for channel, lamp in self.valves.items():
            lamp.Set(Gf.Vec3f(*((.17,1.,.15) if abs(row[channel]) > 1e-7 else FRAME)))
        for lane,(hy,hz,stem,jet) in self.heads.items():
            p = frame['mechanism_positions_m']['Nozzle_'+lane] if frame else (3.15,hy,.98)
            if math.hypot(p[0]-3.15,p[1]-hy)>.001 or not .89 < p[2] < 1.02:
                raise ValueError('Nozzle pose is outside the S1 gantry')
            stem[1].Set(Gf.Vec3d(p[0],p[1],(hz+p[2]+.02)/2))
            stem[2].Set(Gf.Vec3f(.016,.016,hz-p[2]-.02))
            jet[0].MakeInvisible()
            if frame and frame['wet'][lane]['nozzleFlow'] > 1e-7:
                end=.80
                for uid,item in frame['items'].items():
                    x,y,z=item['position_world_m']
                    if abs(p[0]-x)<.078 and abs(p[1]-y)<.058:
                        end=z-.038+package_height(frame,uid)
                        break
                jet[1].Set(Gf.Vec3d(p[0],p[1],(p[2]-.02+end)/2))
                jet[2].Set(Gf.Vec3f(.004,.004,max(.001,p[2]-.02-end)))
                jet[0].MakeVisible()
        self.root.GetPrim().SetCustomDataByKey('nativeSeconds',float(row['time']))


def package_height(frame,uid):
    # Match the actual S1 LiquidVisual. Native execution already owns that prim.
    mass=frame['contents']['items'][uid][0]
    return mass/(frame['wet'][uid[0]]['nozzleDensity']*.156*.116)


class NativeWetView:
    """Optional recording companion. The producer already flushes each committed row."""
    @classmethod
    def attach(cls,stage,run):
        join=Path(run)/'native_line/join.json'
        if not join.is_file() or json.loads(join.read_text()).get('lane_heads')!={'A':[1,'A'],'B':[2,'B']}:
            return None
        manifest=Path(run)/'manifest.json'
        if not manifest.is_file():
            return None
        cfg=json.loads(manifest.read_text()).get('native_line') or {}
        if json.loads(GEOMETRY.read_text())['source_build'] not in (cfg.get('build'),cfg.get('qualified_build')):
            return None
        return cls(stage,run)

    def __init__(self,stage,run):
        self.rows=NativeRows(run)
        self.view=WetLine(stage)
        self.view.update(self.rows.read(self.rows.offset))

    def refresh(self,frame):
        self.view.update(self.rows.coupled(frame),frame)

    def close(self):
        self.rows.close()
