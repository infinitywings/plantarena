"""Generate the wet-line design drawing set (A3 PDF + PNG sheets) from the model itself.

Sources, so the drawings cannot drift from the simulated plant:
  --geometry  models/wetplant/geometry_*.json   (parameters read from the compiled model's init XML)
  --layout    <wetplant build>/layout.json       (3D placement derived from the declared pipe lengths and rises)
  sim/materialflow/line_channels.py              (I/O contract: command payload, receipts, public channels)
  sim/materialflow/recipe_plc.py                 (recipes, CIP and thermostat constants)
Protection thresholds are those of CPSNativeLine.CommandedLine / CPSWetThermal.ProductionLine (quoted in NOTES).
P&ID sheets are schematic (not to scale); the general arrangement is to scale from the layout.

Run:  python setup/make_design_drawings.py --geometry models/wetplant/geometry_production_single.json \
        --layout outputs/wetplant_visual_20261102/build_production_single_v1/layout.json --output docs/drawings

Revision B (--rev B) draws the dual H-fix plant CPSWetHFix.DualFillingLineInputSLT and the coupled dry cell. It additionally
reads the build's init XML and manifest (via the geometry's source_build), asserts the protection snippets in the built .mo
sources, compares those sources with the repository, and reads configs/design/*.json for sheets 02 and 09:
      python setup/make_design_drawings.py --rev B --geometry models/wetplant/geometry_hfix_dual.json \
        --layout outputs/wetplant_visual_20261203/build_hfix_dual_v1/layout.json --output docs/drawings --date 2026-12-03
Rev A names and PDF metadata are unchanged; rev B PNGs are named CPS-WL-DWG_revB_sheetNN.png and its PDF has no creation date.
"""
import argparse
import datetime
import hashlib
import json
import math
from pathlib import Path
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Circle, FancyBboxPatch, Polygon, Rectangle

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from sim.materialflow.line_channels import thermal_line_spec  # noqa: E402
from sim.materialflow import recipe_plc as plc  # noqa: E402
from sim.repo_paths import relocate  # noqa: E402  checkout relocation 2026-12-08

A3=(420,297);INK='#1a1a1a';PROC='#1f4e9a';HOT='#c0392b';COLD='#2471a3';SIG='#555555'
STATUS={'passed':('#d5f0d5','#2e7d32','Native model, preregistered gate passed'),
        'run':('#fff1cc','#b7791f','Native model, run; formal gate FAIL or pending'),
        'legacy':('#e3ecf7','#2c5282','Exists on the legacy chain; not coupled to the native line'),
        'planned':('#f0f0f0','#888888','Planned (whole-testbed plan phase in brackets)')}
# Local protection (plant side, not bypassable by the controller): switch, threshold, valves it forces closed.
INTERLOCKS=[('I-1','inletHigh','mix1 or mix2 level > 0.85 m',['water_inlet','stock_inlet']),
            ('I-2','recirculationLow','mix1 level < 0.015 m',['recirculate']),
            ('I-3','reactorHigh','reactor level > 0.85 m',['to_reactor']),
            ('I-4','mix2 low','mix2 level < 0.015 m',['to_reactor']),
            ('I-5','bufferHigh','buffer level > 0.68 m',['to_buffer']),
            ('I-6','reactor low','reactor level < 0.015 m',['to_buffer','to_waste']),
            ('I-7','temperatureHigh','reactor temperature > 343.15 K (70 °C)',['to_buffer']),
            ('I-8','receiverHigh','receiver level > 0.85 m',['to_receiver']),
            ('I-9','buffer low','buffer level < 0.015 m',['to_receiver']),
            ('I-10','wasteHigh','waste level > 0.85 m',['to_waste'])]
CMD_TEXT={'water_pump':'water supply pump speed (0-1)','stock_pump':'stock supply pump speed (0-1)',
    'water_inlet':'water feed valve header -> mix1','stock_inlet':'stock feed valve header -> mix2','recirculate':'mix recirculation pump on/off',
    'to_reactor':'transfer valve mix2 -> reactor','to_buffer':'transfer valve reactor -> buffer','to_receiver':'discharge valve buffer -> receiver',
    'hot_source':'hot skid heater on/off (9 kW)','hot_pump':'hot skid pump speed','cold_source':'cold skid chiller on/off (3 kW)','cold_pump':'cold skid pump speed',
    'hot_jacket':'hot-water jacket valve','cold_jacket':'cold-water jacket valve','to_waste':'CIP drain valve reactor -> waste'}


def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class Sheets:
    def __init__(self,out,meta):self.out=out;self.meta=meta;self.pages=[];self.n=0

    def new(self,title,subtitle,scale='NOT TO SCALE'):
        self.n+=1;fig=plt.figure(figsize=(A3[0]/25.4,A3[1]/25.4));ax=fig.add_axes([0,0,1,1]);ax.set_xlim(0,A3[0]);ax.set_ylim(0,A3[1]);ax.axis('off')
        ax.add_patch(Rectangle((8,8),A3[0]-16,A3[1]-16,fill=False,lw=1.2,ec=INK))
        x0,y0,w,h=262,8,150,30;ax.add_patch(Rectangle((x0,y0),w,h,fill=False,lw=1,ec=INK))
        for yy in (y0+10,y0+20):ax.plot([x0,x0+w],[yy,yy],lw=.5,c=INK)
        ax.plot([x0+105,x0+105],[y0,y0+20],lw=.5,c=INK)
        T=lambda x,y,s,**k:ax.text(x,y,s,va='center',ha='left',color=INK,**k)
        T(x0+2,y0+25,self.meta.get('banner','CPS whole-factory testbed — native wet line'),fontsize=8.5,weight='bold')
        T(x0+2,y0+15,title,fontsize=8,weight='bold');T(x0+2,y0+5,f"{self.meta['id']}-{self.n:02d}   rev {self.meta['rev']}   {self.meta['date']}",fontsize=6.5)
        T(x0+107,y0+15,f'SHEET {self.n:02d}',fontsize=7);T(x0+107,y0+5,scale,fontsize=6)
        ax.text(12,11,f"Generated by setup/make_design_drawings.py from geometry {self.meta['geometry_sha'][:12]}…, layout {self.meta['layout_sha'][:12]}…, "
            f"model init XML {self.meta['xml_sha'][:12]}…. Engineering prototype drawing; values are model parameters, not vendor or as-built data.",fontsize=5,color='#666666')
        ax.text(14,A3[1]-16,subtitle,fontsize=11,weight='bold',color=INK,va='center')
        if self.meta.get('revmark'):revmark(ax,404,A3[1]-16,self.meta['rev'])
        self.pages.append((fig,title));return ax

    def save(self):
        pdf=self.out/f"{self.meta['id']}_rev{self.meta['rev']}.pdf"
        # Rev A keeps its original names and PDF metadata; later revisions carry the revision letter in every PNG name
        # (so they never overwrite rev A) and omit the PDF creation date (so a rerun from the same sources is identical).
        png=(lambda k:f"{self.meta['id']}_sheet{k:02d}.png") if self.meta['rev']=='A' else (lambda k:f"{self.meta['id']}_rev{self.meta['rev']}_sheet{k:02d}.png")
        kw={} if self.meta['rev']=='A' else {'metadata':{'CreationDate':None}}
        with PdfPages(pdf,**kw) as p:
            for k,(fig,_) in enumerate(self.pages,1):
                p.savefig(fig);fig.savefig(self.out/png(k),dpi=110)
        self.png_names=[png(k) for k in range(1,len(self.pages)+1)]
        return pdf


# ---- symbols ---------------------------------------------------------------------------------------------------------
def vessel(ax,x,y,w,h,tag,sub='',fc='white',ec=INK):
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0,rounding_size=3',fc=fc,ec=ec,lw=1.3))
    ax.text(x+w/2,y+h/2+2.5,tag,ha='center',va='center',fontsize=7.5,weight='bold',color=INK)
    if sub:ax.text(x+w/2,y+h/2-3,sub,ha='center',va='center',fontsize=5.2,color=INK,linespacing=1.15)


def pump(ax,x,y,tag,r=5,sub=''):
    ax.add_patch(Circle((x,y),r,fc='white',ec=INK,lw=1.3));ax.add_patch(Polygon([(x-r*.55,y-r*.6),(x-r*.55,y+r*.6),(x+r*.75,y)],fc=INK))
    ax.text(x,y-r-3,tag,ha='center',va='center',fontsize=6,weight='bold');sub and ax.text(x,y-r-6.5,sub,ha='center',va='center',fontsize=5)


def valve(ax,x,y,tag,vertical=False,interlock=None,il_xy=None):
    d=3.2
    pts=[(x-d,y-d*.8),(x-d,y+d*.8),(x+d,y-d*.8),(x+d,y+d*.8)] if not vertical else [(x-d*.8,y-d),(x+d*.8,y-d),(x-d*.8,y+d),(x+d*.8,y+d)]
    ax.add_patch(Polygon([pts[0],pts[1],pts[2],pts[3]],closed=True,fc='white',ec=INK,lw=1.1))
    sx,sy=(x,y+d*.8) if not vertical else (x+d*.8,y)
    ex,ey=(x,y+6) if not vertical else (x+6,y)
    ax.plot([sx,ex],[sy,ey],c=INK,lw=.8);ax.add_patch(Rectangle((ex-2,ey),4,2.2,fc='white',ec=INK,lw=.8) if not vertical else Rectangle((ex,ey-2),2.2,4,fc='white',ec=INK,lw=.8))
    ax.text(ex+(0 if not vertical else 4),ey+(4.5 if not vertical else 0),tag,ha='center' if not vertical else 'left',va='center',fontsize=5.6,weight='bold')
    if interlock:
        diamond(ax,*(il_xy or ((x+9,y-8) if not vertical else (x-10,y-6))),interlock)


def diamond(ax,ix,iy,text):
    w=2.6+1.35*len(text)
    ax.add_patch(Polygon([(ix,iy+3.6),(ix+w/2,iy),(ix,iy-3.6),(ix-w/2,iy)],fc='#fff6d6',ec=INK,lw=.7))
    ax.text(ix,iy,text,ha='center',va='center',fontsize=4.4)


def bubble(ax,x,y,top,bottom,anchor=None,r=4.2,field=True):
    if anchor:ax.plot([x,anchor[0]],[y,anchor[1]],c=SIG,lw=.5,ls=(0,(2,1.5)))
    ax.add_patch(Circle((x,y),r,fc='white',ec=INK,lw=.9))
    if not field:ax.plot([x-r,x+r],[y,y],c=INK,lw=.6)
    ax.text(x,y+1.3,top,ha='center',va='center',fontsize=4.8,weight='bold');ax.text(x,y-1.6,bottom,ha='center',va='center',fontsize=3.7)


def flow_el(ax,x,y,tag):
    ax.add_patch(Rectangle((x-2.5,y-1.8),5,3.6,fc='white',ec=INK,lw=.8));ax.text(x,y,'FE',ha='center',va='center',fontsize=3.6)
    ax.text(x,y-4,tag,ha='center',va='center',fontsize=4.5)


def pipe(ax,pts,c=PROC,lw=1.4,arrow=True,label=None,lpos=None,ls='-'):
    xs,ys=zip(*pts);ax.plot(xs,ys,c=c,lw=lw,ls=ls,solid_capstyle='butt')
    if arrow:
        (x1,y1),(x2,y2)=pts[-2],pts[-1];m=((x1+x2)/2,(y1+y2)/2)
        ax.annotate('',xy=(m[0]+(x2-x1)*.01,m[1]+(y2-y1)*.01),xytext=(m[0]-(x2-x1)*.01,m[1]-(y2-y1)*.01),
            arrowprops=dict(arrowstyle='-|>',color=c,lw=lw,mutation_scale=9))
    if label:
        lx,ly=lpos if lpos else ((pts[0][0]+pts[1][0])/2,(pts[0][1]+pts[1][1])/2+3)
        ax.text(lx,ly,label,fontsize=4.6,ha='center',va='center',color=c)


def note_block(ax,x,y,title,lines,size=5.6,w=None):
    ax.text(x,y,title,fontsize=7,weight='bold',va='top')
    ax.text(x,y-5,'\n'.join(lines),fontsize=size,va='top',linespacing=1.45,family='DejaVu Sans')


def table(ax,x,y,cols,rows,widths,size=5.3,rh=5.2,head_fc='#e8e8e8'):
    W=sum(widths);xs=[x];[xs.append(xs[-1]+w) for w in widths]
    def row(yy,cells,fc=None,bold=False):
        if fc:ax.add_patch(Rectangle((x,yy-rh),W,rh,fc=fc,ec='none'))
        for k,c in enumerate(cells):ax.text(xs[k]+1.2,yy-rh/2,str(c),fontsize=size,va='center',ha='left',weight='bold' if bold else 'normal')
        ax.plot([x,x+W],[yy-rh,yy-rh],c=INK,lw=.3)
    ax.plot([x,x+W],[y,y],c=INK,lw=.8);row(y,cols,head_fc,True)
    for k,r in enumerate(rows):row(y-rh*(k+1),r)
    yb=y-rh*(len(rows)+1)
    for xx in xs:ax.plot([xx,xx],[y,yb],c=INK,lw=.3)
    ax.plot([x,x+W],[yb,yb],c=INK,lw=.8);return yb


def fmt(v,d=3):return '—' if v is None else (f'{v:.{d}g}' if isinstance(v,float) else str(v))


# ---- sheets ----------------------------------------------------------------------------------------------------------
def sheet_index(S,g,spec):
    ax=S.new('Drawing index and status legend','Native wet line — design drawing set')
    rows=[('01','Drawing index, status legend, basis'),('02','Whole-testbed block flow diagram and implementation status (incl. robot cell)'),
          ('03','P&ID — supplies, mixing, reactor, buffer, receiver, CIP drain (one line)'),('04','P&ID — hot/cold utility skids and reactor jackets'),
          ('05','General arrangement — plan and elevation, to scale 1:25 (from the 3D layout)'),('06','Equipment and piping schedule'),
          ('07','Control I/O list, instruments, interlock matrix, controller set points'),('08','Control and simulation architecture'),
          ('09','Downstream packaging and robot cell (legacy chain; coupling = phase F)')]
    table(ax,16,270,['Sheet','Title'],rows,[16,170],size=6.5,rh=7)
    ax.text(16,190,'Status legend (used on sheet 02)',fontsize=8,weight='bold')
    for k,(key,(fc,ec,txt)) in enumerate(STATUS.items()):
        ax.add_patch(Rectangle((16,178-k*10),14,7,fc=fc,ec=ec,lw=1.2,ls='--' if key=='planned' else '-'));ax.text(34,181.5-k*10,txt,fontsize=6.5,va='center')
    note_block(ax,220,270,'Basis and conventions',[
        f"Plant model: {spec['model']} (OpenModelica 1.27.1, MSL 4.1.0, Buildings 14),",
        'native DASSL, constant-property utility water, tracer species for product composition.',
        'Tags on the drawings are the model component names (traceable 1:1 to the code);',
        'command numbers XV-n / C-n are the applied[] index of the native I/O receipt.',
        'Elevations are floor (vessel bottom) heights above the receiver floor = 0.000 m.',
        'Liquid medium: water; "stock" is water carrying a passive tracer at mass fraction 2e-6.',
        'Recipes R1/R2 and the CIP rinse are synthetic (no pasteurisation or chemistry claim).',
        'Local protection switches act inside the plant and cannot be bypassed by the',
        'controller; they are drawn as interlock diamonds I-n (matrix on sheet 07).',
        'P&ID sheets are schematic; sheet 05 is to scale and generated from the same',
        'layout that the Blender 3D build and replay videos use.',
        '',
        'Single-line build shown (ProductionLineInput, nLines = 1). The dual-line build',
        '(DualProductionLineInput) repeats line[1] as line[2], mirrored in -x, on the same',
        'shared water/stock headers and the same hot/cold skids; its command numbering',
        'is listed on sheet 07.'],size=6)
    note_block(ax,220,150,'Source identities',[f"geometry  {S.meta['geometry']}",f"   sha256 {S.meta['geometry_sha']}",f"layout    {S.meta['layout']}",
        f"   sha256 {S.meta['layout_sha']}",f"model init XML sha256 {S.meta['xml_sha']}",f"generator sha256 {S.meta['generator_sha']}",
        f"I/O contract line_channels.py {S.meta['channels_sha'][:16]}…   recipe_plc.py {S.meta['plc_sha'][:16]}…"],size=5.3)


def box(ax,x,y,w,h,text,status,size=6,pal=None):
    fc,ec,_=(pal or STATUS)[status];ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0,rounding_size=2',fc=fc,ec=ec,lw=1.2,ls='--' if status=='planned' else '-'))
    ax.text(x+w/2,y+h/2,text,ha='center',va='center',fontsize=size,linespacing=1.25)
    return (x,y,w,h)


def arrow(ax,a,b,c=PROC,ls='-',lw=1.2):
    ax.annotate('',xy=b,xytext=a,arrowprops=dict(arrowstyle='-|>',color=c,lw=lw,ls=ls,mutation_scale=9,shrinkA=0,shrinkB=0))


def sheet_bfd(S,g):
    ax=S.new('Block flow diagram and status','Whole testbed — block flow diagram and implementation status')
    box(ax,16,215,40,20,'Water supply\nraw tank 150 kg\npump + header','passed');box(ax,16,165,40,20,'Stock supply\nraw tank 100 kg\n(tracer 2e-6)','passed')
    for k,(yy,lab,st) in enumerate([(222,'Line 1','passed'),(152,'Line 2 (dual build)','passed')]):
        box(ax,74,yy-12,34,30,f'{lab}\nmix1 + mix2\nrecirculation\nmixing','passed',5.6)
        box(ax,118,yy-12,34,30,'Reactor\njacketed\nheat / hold / cool','passed',5.6)
        box(ax,162,yy-12,28,30,'Buffer','passed',5.6);box(ax,200,yy-12,30,30,'Receiver\n(~2 batches\ncapacity)','run',5.6)
        box(ax,118,yy-42,34,18,'CIP drain\n→ waste tank','run',5.6)
        for a,b in [((108,yy+3),(118,yy+3)),((152,yy+3),(162,yy+3)),((190,yy+3),(200,yy+3)),((135,yy-12),(135,yy-24))]:arrow(ax,a,b)
        ax.text(91,yy+21,'R1/R2 recipe batches (C2 pass, C3 fail 1 criterion)' if k==0 else 'dual line: A2 pass, C3 fail 1 criterion',fontsize=4.8,ha='center')
    arrow(ax,(56,225),(74,228));arrow(ax,(56,225),(74,158));arrow(ax,(56,175),(74,222));arrow(ax,(56,175),(74,152))
    box(ax,162,100,40,22,'Hot skid 9 kW\nCold skid 3 kW\n(shared utilities)','passed',5.6)
    ax.plot([157,157],[131,200],c=HOT,lw=1.1);ax.plot([182,182,157],[122,131,131],c=HOT,lw=1.1)
    arrow(ax,(157,145),(152,145),HOT);arrow(ax,(157,200),(152,200),HOT);ax.text(184,126,'HW / CW to jackets',fontsize=4.6,color=HOT)
    box(ax,74,62,78,20,'Concentration route E: RW103 → E300 → B302 → S102\ncondensate → COND304   [phase E, if kept]','planned',5.6)
    # downstream
    box(ax,248,215,30,20,'Filler\n(dosing nozzles)','legacy',5.6);box(ax,288,215,28,20,'Capper\n(lid feed)','legacy',5.6)
    box(ax,326,215,30,20,'Checkweigher\nWEIGH','legacy',5.6);box(ax,366,215,34,20,'Accumulation\nPICK station','legacy',5.6)
    box(ax,326,165,74,30,'UR10 robot arm\nIsaac Sim 6.2 + ROS2 Jazzy\nros2_control trajectory controller\npicks the filled, capped package','legacy',5.8)
    box(ax,248,165,68,30,'Q502 receiving / inspection\nGOOD / REJECT export\n(inspection + export: not yet qualified)','legacy',5.6)
    for a,b in [((278,225),(288,225)),((316,225),(326,225)),((356,225),(366,225)),((383,215),(383,195)),((326,180),(316,180))]:arrow(ax,a,b,'#2c5282')
    arrow(ax,(230,225),(248,225),'#888888','--');arrow(ax,(230,155),(248,222),'#888888','--')
    ax.text(239,236,'F1/F2: buffer/receiver → filler\non one causal clock [phase F]',fontsize=5.2,ha='center',color='#666666')
    box(ax,248,110,152,40,'Today the packaging chain and the UR10 run in Isaac Sim fed by finite PREPARED liquid\n'
        '(legacy ProcessNet / finite-buffer chain, 27 Oct). The native wet line on this drawing set ends\n'
        'at the receiver. Coupling the two — package fill mass taken from the actual wet inventory, one\n'
        'Isaac stage showing source → lines → thermal → buffer → filling → robot → export — is phase F/V3.\n'
        'This is why the wet-line replay videos contain no robot arm.','legacy',5.8)
    box(ax,16,40,120,14,'Recipe soft-PLC (Python, 0.1 s scan) — epoch/receipt transactions over OPC UA','passed',5.8)
    box(ax,146,40,100,14,'OpenPLC (Modbus) + ROS2 on the new chain, clock witnesses [phase G]','planned',5.8)
    note_block(ax,262,95,'Gate status (native line, 2–3 Nov 2026)',['A1 close-trip FAIL (1 criterion) → A2 dual-asym PASS; cold transfer PASS',
        'B1 thermal heat gate PASS (v4)   C2 R1 batch PASS (v3)   C3 dual R1/R2 FAIL (1 criterion)',
        'D2 R1 → CIP → R2: outcome on physical truth passes, gate FAIL (t = 0 BOOL-INIT row)','D3 dual-line production with CIP: running',
        'All whole-testbed gates G0–G7 remain incomplete.'],size=5.4)


def sheet_pid(S,g,spec):
    ax=S.new('P&ID — process line','P&ID — supplies, mixing, reactor, buffer, receiver and CIP drain (line[1])')
    L=g['line']['1'];V=L['vessels'];P=L['pipes'];R=spec['receipt'];num=lambda k:R[k].split('[')[1].rstrip(']')
    il={c:[i for i,_,_,cs in INTERLOCKS if c in cs] for c in CMD_TEXT}
    lab=lambda k:'/'.join(il[k]) if il.get(k) else None
    def vsub(v,extra=''):a=V[v]['cross_area_m2'];return f"A {a} m²  H {V[v]['height_m']} m\n{a*V[v]['height_m']*1000:.0f} L{extra}"
    for s,(y0,mass) in {'water':(222,150),'stock':(132,100)}.items():
        sp=g['supplies'][s];vessel(ax,22,y0,32,46,f'{s}/raw',f"A {sp['raw']['cross_area_m2']} m²  H {sp['raw']['height_m']} m\ninitial {mass} kg\nfloor +2.200")
        py=y0+8;pipe(ax,[(54,py),(76,py)],label=f"suction Ø{sp['suction']['diameter_m']*1000:.0f}",lpos=(65,py+3));pump(ax,80,py,f'{s}/pump',sub=f"C-{num(s+'_pump')}  {sp['pump']['nominal_volume_flow_m3_s']*1000:.2f} L/s, {sp['pump']['shutoff_head_m']} m")
        pipe(ax,[(85,py),(114,py)],label=f"header Ø{sp['header']['diameter_m']*1000:.0f} L{sp['header']['length_m']}",lpos=(100,py+3))
        ax.add_patch(Circle((116,py),1.6,fc=PROC,ec=PROC));ax.text(116,py-4.5,f'{s} node',fontsize=4.5,ha='center')
        pipe(ax,[(116,py),(116,y0+52),(38,y0+52),(38,y0+46)],label=f"bypass Ø{sp['bypass']['diameter_m']*1000:.0f} L{sp['bypass']['length_m']} (recycle)",lpos=(77,y0+55))
    vessel(ax,158,212,24,50,'line[1].mix1',vsub('mix1',f"\ninit {V['mix1']['initial_mass_kg']} kg\nfloor +1.800"))
    vessel(ax,158,128,24,50,'line[1].mix2',vsub('mix2',f"\ninit {V['mix2']['initial_mass_kg']} kg\nfloor +1.800"))
    pipe(ax,[(117,230),(158,230)]);valve(ax,130,230,f"XV-{num('line1_water_inlet')}",interlock=lab('water_inlet'));flow_el(ax,146,230,'waterFeed')
    ax.text(146,237,f"Ø{P['waterFeed']['diameter_m']*1000:.0f} L{P['waterFeed']['length_m']} rise {P['waterFeed']['rise_m']}",fontsize=4.4,ha='center',color=PROC)
    pipe(ax,[(117,140),(158,140)]);valve(ax,130,140,f"XV-{num('line1_stock_inlet')}",interlock=lab('stock_inlet'));flow_el(ax,146,140,'stockFeed')
    ax.text(146,147,f"Ø{P['stockFeed']['diameter_m']*1000:.0f} L{P['stockFeed']['length_m']} rise {P['stockFeed']['rise_m']}",fontsize=4.4,ha='center',color=PROC)
    pipe(ax,[(158,174),(151,174),(151,216),(158,216)])
    ax.text(153.5,198,f"equalizer Ø{P['equalizer']['diameter_m']*1000:.0f} L{P['equalizer']['length_m']}",fontsize=4.4,rotation=90,ha='left',va='center',color=PROC)
    rp=L['recirculation_pump']
    pipe(ax,[(182,216),(205,216),(205,201)],label='suction',lpos=(196,219));pump(ax,205,196,'recirculation',sub=f"C-{num('line1_recirculate')} on/off  {rp['nominal_volume_flow_m3_s']*1000:.2f} L/s")
    pipe(ax,[(205,183),(205,174),(182,174)],label=f"circulation Ø{P['circulation']['diameter_m']*1000:.0f}",lpos=(196,170))
    diamond(ax,215,192,'I-2')
    bubble(ax,170,272,'LSH','inletHigh',(170,262));bubble(ax,192,252,'AT','f1 τ0.5s',(182,250),field=False)
    bubble(ax,192,150,'AT','f2 τ0.5s',(182,150),field=False);bubble(ax,138,180,'WT','mix τ0.2s',(151,186),field=False)
    bubble(ax,170,120,'LSL','mix2<.015',(170,128));bubble(ax,145,256,'LSL','recircLow',(158,240))
    # reactor
    vessel(ax,240,80,34,62,'line[1].reactor',vsub('reactor','\ninit 1 kg (heel)\nfloor +0.800'))
    ax.add_patch(Rectangle((236,84),42,46,fill=False,ec=HOT,lw=1.,ls='--'));ax.text(279,132,f"jacket h {g['jacket_height_m']} m",fontsize=4.6,color=HOT)
    pipe(ax,[(182,134),(240,134)],label=f"toReactor Ø{P['toReactor']['diameter_m']*1000:.0f} L{P['toReactor']['length_m']} drop {-P['toReactor']['rise_m']} m",lpos=(222,139))
    valve(ax,200,134,f"XV-{num('line1_to_reactor')}",interlock=lab('to_reactor'));flow_el(ax,214,134,'toReactor')
    for yy,c,t in [(90,HOT,'HWS/HWR'),(122,COLD,'CWS/CWR')]:
        pipe(ax,[(222,yy),(236,yy)],c=c,lw=1.1);ax.text(221,yy,f'{t}\nsheet 04 ◂',fontsize=4.3,ha='right',va='center',color=c)
    bubble(ax,288,146,'TT','τ 1 s',(274,140),field=False);bubble(ax,300,132,'TSH','70 °C',(274,128));bubble(ax,288,118,'LSH','>.85 m',(274,118))
    bubble(ax,300,104,'WT','τ0.2s',(274,104),field=False);bubble(ax,288,90,'LSL','<.015 m',(274,90))
    pipe(ax,[(262,80),(262,62),(310,62)],label=f"toBuffer Ø{P['toBuffer']['diameter_m']*1000:.0f} L{P['toBuffer']['length_m']} drop {-P['toBuffer']['rise_m']}",lpos=(296,67))
    valve(ax,278,62,f"XV-{num('line1_to_buffer')}",interlock=lab('to_buffer'));flow_el(ax,292,62,'toBuffer')
    pipe(ax,[(250,80),(250,58),(232,58),(232,52),(212,52)],label=f"toWaste Ø{P['toWaste']['diameter_m']*1000:.0f} L{P['toWaste']['length_m']} drop {-P['toWaste']['rise_m']}",lpos=(222,48))
    valve(ax,240,58,f"XV-{num('line1_to_waste')}",interlock=lab('to_waste'));flow_el(ax,222,52,'')
    vessel(ax,180,42,32,40,'line[1].waste',vsub('waste',f"\ninit {V['waste']['initial_mass_kg']} kg  floor +0.400"))
    bubble(ax,172,90,'LSH','wasteHigh',(186,82))
    vessel(ax,310,42,28,52,'line[1].buffer',vsub('buffer',f"\ninit {V['buffer']['initial_mass_kg']} kg\nfloor +0.400"))
    bubble(ax,330,114,'LSH','>.68 m',(326,94));bubble(ax,346,108,'WT','τ0.2s',(336,94),field=False);bubble(ax,314,114,'LSL','<.015',(316,94))
    pipe(ax,[(338,48),(366,48)])
    ax.text(352,41.5,f"toReceiver Ø{P['toReceiver']['diameter_m']*1000:.0f} L{P['toReceiver']['length_m']} drop {-P['toReceiver']['rise_m']}",fontsize=4.4,ha='center',color=PROC)
    valve(ax,345,48,f"XV-{num('line1_to_receiver')}");flow_el(ax,358,48,'');diamond(ax,357,62,lab('to_receiver'))
    vessel(ax,366,42,28,62,'line[1].receiver',vsub('receiver',f"\ninit {V['receiver']['initial_mass_kg']} kg\nfloor ±0.000"))
    bubble(ax,380,114,'LSH','>.85 m',(380,104))
    pipe(ax,[(394,48),(405,48)],c='#888888',ls='--');ax.text(403,57,'to filler\n[phase F]',fontsize=4.6,ha='center',va='center',color='#888888')
    note_block(ax,226,268,'Notes',['1  XV-n: on/off command n of the native receipt (applied[n]); C-n: pump/heater command.',
        '   Valve actuators: first order, τ 0.2 s. Command changes are epoch/receipt transactions.','2  ◇ I-n: local plant protection forcing the valve closed (sheet 07).',
        '3  FE: metered pipe (transferred mass and tracer integrated, audit only).','4  Bubbles with a bar = public instrument read by the soft-PLC; plain = local switch.',
        '   WT/AT/TT are first-order lagged measurements of the true state.','5  Gravity cascade: mix floor +1.8 → reactor +0.8 → buffer +0.4 → receiver 0;',
        '   waste floor +0.4. Reactor 1 kg heel at start; mix tanks 0.5 kg each.','6  Smooth check valves (Buildings 14 CheckValve) at the 10 check sites of the',
        '   source/line hardware are not drawn individually.'],size=5.0)


def sheet_utilities(S,g,spec):
    ax=S.new('P&ID — utilities and jackets','P&ID — hot/cold utility skids and reactor jacket branches')
    U=g['utilities'];R=spec['receipt'];num=lambda k:R[k].split('[')[1].rstrip(']')
    for c,(y0,col,band) in {'hot':(170,HOT,plc.HOT_RESERVOIR_K),'cold':(60,COLD,plc.COLD_RESERVOIR_K)}.items():
        u=U[c];vessel(ax,30,y0,40,60,f'{c}.reservoir',f"A {u['reservoir']['cross_area_m2']} m²  H {u['reservoir']['height_m']} m\ninit {u['reservoir']['initial_mass_kg']} kg water\nfloor +0.800",ec=col)
        ax.add_patch(Rectangle((36,y0+4),28,5,fc=col,alpha=.35,ec=col));ax.text(50,y0+6.5,f"{'heater' if c=='hot' else 'chiller'} {u['maximum_power_W']/1000:.0f} kW  C-{num(c+'_source')}",fontsize=4.6,ha='center')
        bubble(ax,82,y0+52,'TT',f'{c} T',(70,y0+48),field=False)
        ax.text(74,y0+38,f"PLC thermostat {band[0]-273.15:.0f}–{band[1]-273.15:.0f} °C (hysteresis on C-{num(c+'_source')})",fontsize=5.5,color=col)
        pipe(ax,[(70,y0+12),(96,y0+12)],c=col);pump(ax,100,y0+12,f'{c}/pump',sub=f"C-{num(c+'_pump')} speed")
        pipe(ax,[(105,y0+12),(240,y0+12)],c=col,label=f"supply Ø{u['supply']['diameter_m']*1000:.0f} L{u['supply']['length_m']}",lpos=(122,y0+16))
        valve(ax,200,y0+12,f"XV-{num('line1_'+c+'_jacket')}")
        ax.add_patch(Rectangle((240,y0+2),36,52,fill=False,ec=col,lw=1.2,ls='--'));vessel(ax,246,y0+6,24,44,'reactor','line[1]')
        ax.text(258,y0+57,f"{c} jacket  V {u['jacket_volume_m3']*1000:.1f} L, h {g['jacket_height_m']} m",fontsize=5,ha='center',color=col)
        pipe(ax,[(276,y0+44),(300,y0+44),(300,y0+70 if c=='hot' else y0-6),(50,y0+70 if c=='hot' else y0-6),(50,y0+60 if c=='hot' else y0)],c=col,
             label=f"return Ø{u['returns']['diameter_m']*1000:.0f} L{u['returns']['length_m']}",lpos=(175,y0+73 if c=='hot' else y0-3))
        pipe(ax,[(150,y0+12),(150,y0+30),(180,y0+30)],c=col,ls='--',arrow=False);ax.text(182,y0+30,'→ line[2] jacket (dual build)',fontsize=4.6,va='center',color=col)
    note_block(ax,315,250,'Notes',['1  Utility water: constant-property CPSProcess.Water (declared',
        '   revision after B1 v3; IF97 utility mass drift 5.86 J).','2  Unused branch ports are tied to FixedTemperature boundaries.',
        '3  Reactor has no ambient heat loss (open physics issue);','   heat paths are the two jackets only.',
        '4  Split-range hold (C2 v3): heat ends 1.5 K below the set point;','   hot jacket opens below sp − 0.5 K, cold above sp + 0.5 K.',
        '5  CIP rinse 1 is heated through the hot jacket to ≥ 45 °C','   and circulated 60 s (sheet 07).',
        '6  Shared skids: in C3 both reactors drew up to 13.4 kW from','   the 9 kW heater; the hot reservoir sagged to 69.4 °C.'],size=5.3)


def sheet_ga(S,lay,den=25,ex0=226,notes=None,short=None,extra=None):
    ax=S.new('General arrangement',f'General arrangement — plan view and elevation (scale 1:{den}, dimensions in m)',scale=f'SCALE 1:{den} (A3)')
    k=1000/den  # mm on paper per m
    Vs,Ps,Pm,Vv=lay['vessels'],lay['pipes'],lay['pumps'],lay['valves']
    col=lambda n:HOT if n.startswith('hot') else COLD if n.startswith('cold') else PROC
    short=short or (lambda n:n.replace('line1/','').replace('/reservoir',' reservoir').replace('/raw',' raw'))
    pts=[(x,y) for p in Ps.values() for x,y,_ in p['points']]+[(v['center'][0]+s*v['radius_m'],v['center'][1]+s*v['radius_m']) for v in Vs.values() for s in (-1,1)]
    xmin,xmax=min(p[0] for p in pts),max(p[0] for p in pts);ymin,ymax=min(p[1] for p in pts),max(p[1] for p in pts)
    ox=16+(190-(xmax-xmin)*k)/2-xmin*k;oy=78+(186-(ymax-ymin)*k)/2-ymin*k  # fit the plan into x 16-206, y 78-264 mm
    P=lambda x,y:(ox+x*k,oy+y*k)
    for n,v in Vs.items():
        cx,cy=P(*v['center']);ax.add_patch(Circle((cx,cy),v['radius_m']*k,fc='#f7f7f7',ec=col(n),lw=1.1))
        ax.text(cx,cy+1.6,short(n),fontsize=4.6,ha='center',va='center',weight='bold');ax.text(cx,cy-2.2,f"Ø{2*v['radius_m']:.3f}",fontsize=4,ha='center')
    for n,p in Ps.items():
        xs,ys=zip(*[P(x,y) for x,y,_ in p['points']]);ax.plot(xs,ys,c=col(n),lw=.9)
    for p in Pm.values():x,y=P(*p['location'][:2]);ax.add_patch(Circle((x,y),1.6,fc=INK))
    for p in Vv.values():x,y=P(*p['location'][:2]);ax.add_patch(Rectangle((x-1.4,y-1.4),2.8,2.8,fc='white',ec=INK,lw=.8))
    ax.text(16,268,'PLAN VIEW (from layout.json; origin = line[1] mix deck reference)',fontsize=7.5,weight='bold')
    ax.annotate('',xy=(20,250),xytext=(32,250),arrowprops=dict(arrowstyle='<-',lw=.8));ax.text(33,250,'+x',fontsize=5,va='center')
    ax.annotate('',xy=(20,250),xytext=(20,262),arrowprops=dict(arrowstyle='<-',lw=.8));ax.text(20,264,'+y',fontsize=5,ha='center')
    mc,rc=Vs['line1/mix2']['center'],Vs['line1/receiver']['center'];yd=oy+(ymin-.08)*k;x1,x2=P(mc[0],0)[0],P(rc[0],0)[0]
    ax.annotate('',xy=(x1,yd),xytext=(x2,yd),arrowprops=dict(arrowstyle='<->',lw=.6));ax.text((x1+x2)/2,yd+2.2,f'{rc[0]-mc[0]:.3f} (mix2 ↔ receiver centres)',fontsize=4.8,ha='center')
    ax.text(x2+4,yd,f'plan extent {xmax-xmin:.2f} × {ymax-ymin:.2f} m',fontsize=4.8,va='center')
    # elevation looking +y: x horizontal, z vertical; vessels sharing x and floor are drawn once with joined names
    ez=56;E=lambda x,z:(ex0+(x-xmin)*k,ez+z*k)
    groups={}
    for n,v in Vs.items():groups.setdefault((round(v['center'][0],3),v['floor_z_m'],v['height_m'],round(v['radius_m'],3)),[]).append(short(n))
    used=[]
    for (cx,fz,h,r),names in sorted(groups.items(),key=lambda t:-t[0][3]):
        x0,z0=E(cx-r,fz);ax.add_patch(Rectangle((x0,z0),2*r*k,h*k,fc='#f7f7f7',ec=PROC,lw=1.,alpha=.9))
        lx,ly=x0+r*k,z0+h*k+2
        while any(abs(lx-u)<20 and abs(ly-v)<4 for u,v in used):ly+=4.5  # stacked vessels: lift the label clear
        used.append((lx,ly));ax.text(lx,ly,' + '.join(names),fontsize=4.4,ha='center')
    for n,p in Ps.items():
        xs,zs=zip(*[E(x,z) for x,_,z in p['points']]);ax.plot(xs,zs,c=col(n),lw=.8)
    gx0,gx1=E(xmin,0)[0],E(xmax,0)[0];ax.plot([gx0,gx1],[ez,ez],c=INK,lw=1.4)
    levels={};[levels.setdefault(v['floor_z_m'],v) for v in Vs.values()]
    top=max(v['floor_z_m']+v['height_m'] for v in Vs.values())
    for z in sorted(levels)+[top]:
        zz=E(0,z)[1];ax.plot([gx1+2,gx1+10],[zz,zz],c=INK,lw=.5)
        ax.text(gx1+11,zz,('±0.000' if z==0 else f'+{z:.3f}')+(' top' if z==top else ''),fontsize=5,va='center')
    ax.text(ex0,ez+top*k+12,'ELEVATION (looking +y)',fontsize=7.5,weight='bold')
    if extra:extra(ax,P,E)
    note_block(ax,16,62,'Notes',notes or ['1  Generated by models/wetplant/build.py: each pipe joins its ports with exactly its declared length and rise;',
        '   a short straight run gets one horizontal dog-leg; a violated length or rise aborts the build.',
        '2  Floors follow the declared drops: receiver 0, buffer +0.4, reactor +0.8, mix deck +1.8 (raised in C2 v2), raw +2.2.',
        '3  Utility skids stand at +0.8 (utility pipes declare zero rise); their long pipes are routed to the declared lengths.',
        '4  □ valve, ● pump; vessel diameters are equivalent circular diameters. Supports, platforms and access are not designed.'],size=4.9)


def sheet_schedule(S,g):
    ax=S.new('Equipment and piping schedule','Equipment and piping schedule (values from the compiled model)')
    L=g['line']['1'];floor={'mix1':1.8,'mix2':1.8,'reactor':.8,'buffer':.4,'receiver':0.,'waste':.4}
    func={'mix1':'mixing tank 1 (water side)','mix2':'mixing tank 2 (stock side)','reactor':'jacketed batch reactor','buffer':'product buffer',
          'receiver':'product receiver (to filling)','waste':'CIP waste tank'}
    rows=[]
    for s in ('water','stock'):
        v=g['supplies'][s]['raw'];rows.append((f'{s}/raw',f'{s} supply tank',v['cross_area_m2'],f"{2*math.sqrt(v['cross_area_m2']/math.pi):.3f}",v['height_m'],f"{v['cross_area_m2']*v['height_m']*1000:.0f}",v['initial_mass_kg'],'+2.200'))
    for n,v in L['vessels'].items():
        rows.append((f'line[1].{n}',func[n],v['cross_area_m2'],f"{2*math.sqrt(v['cross_area_m2']/math.pi):.3f}",v['height_m'],f"{v['cross_area_m2']*v['height_m']*1000:.0f}",fmt(v['initial_mass_kg']) if v['initial_mass_kg'] is not None else '1 (heel)',f'+{floor[n]:.3f}'))
    for c,u in g['utilities'].items():
        v=u['reservoir'];rows.append((f'{c}.reservoir',f"{c} utility reservoir, {u['maximum_power_W']/1000:.0f} kW",v['cross_area_m2'],f"{2*math.sqrt(v['cross_area_m2']/math.pi):.3f}",v['height_m'],f"{v['cross_area_m2']*v['height_m']*1000:.0f}",v['initial_mass_kg'],'+0.800'))
    y=table(ax,14,272,['Tag (model name)','Function','Area m²','Eq. Ø m','Height m','Volume L','Initial kg','Floor m'],rows,[40,60,16,16,17,17,18,16],size=6.2,rh=7)
    pumps=[(f'{s}/pump','supply pump',g['supplies'][s]['pump']['nominal_volume_flow_m3_s']*1000,g['supplies'][s]['pump']['shutoff_head_m'],g['supplies'][s]['pump']['fluid_volume_m3']*1000) for s in ('water','stock')]
    rp=L['recirculation_pump'];pumps.append(('line[1].recirculation','mix recirculation pump',rp['nominal_volume_flow_m3_s']*1000,rp['shutoff_head_m'],rp['fluid_volume_m3']*1000))
    y=table(ax,14,y-8,['Pump','Function','Nominal L/s','Shut-off head m','Fluid vol L'],[(a,b,f'{c:.3f}',d,f'{e:.2f}') for a,b,c,d,e in pumps],[40,60,24,28,22],size=6.2,rh=7)
    ax.text(14,y-6,f"Jackets: height {g['jacket_height_m']} m on the 1 m reactor shell; hot/cold jacket volume {g['utilities']['hot']['jacket_volume_m3']*1000:.1f} L each (design values, not supplier data).",fontsize=5.4)
    ends={'waterFeed':'water node → mix1','stockFeed':'stock node → mix2','toReactor':'mix2 → reactor','toBuffer':'reactor → buffer','toReceiver':'buffer → receiver',
          'circulation':'recirc. pump → mix2','equalizer':'mix2 ↔ mix1','suction':'mix1 → recirc. pump','toWaste':'reactor → waste'}
    prow=[]
    for s in ('water','stock'):
        for n,e in [('suction','raw → pump'),('header','pump → node'),('bypass','node → raw')]:
            p=g['supplies'][s][n];prow.append((f'{s}/{n}',e,p['length_m'],f"{p['diameter_m']*1000:.0f}",p.get('rise_m',0.),'—'))
    for n,p in L['pipes'].items():prow.append((f'line[1].{n}',ends[n],p['length_m'],f"{p['diameter_m']*1000:.0f}",p['rise_m'],'yes' if p['metered'] else '—'))
    for c,u in g['utilities'].items():
        for n,e in [('supply','pump → jacket'),('returns','jacket → reservoir')]:
            p=u[n];prow.append((f'{c}.{n}',e,p['length_m'],f"{p['diameter_m']*1000:.0f}",p['rise_m'],'—'))
    table(ax,236,272,['Pipe (model name)','From → to','Length m','DN mm','Rise m','Metered'],prow,[38,42,16,13,14,14],size=5.6,rh=6.6)


def sheet_io(S,g,spec):
    ax=S.new('I/O list, interlocks, set points','Control I/O list, instruments, interlock matrix and controller set points')
    R=spec['receipt'];rows=[]
    for k in spec['payload']:
        base=k.split('_',1)[1] if k.startswith('line') else k
        rows.append((R[k],k,CMD_TEXT.get(base,base),'0–1' if 'pump' in base else '0/1'))
    y=table(ax,14,272,['Receipt','Command (payload)','Meaning','Range'],rows,[22,34,64,12],size=5.0,rh=4.9)
    d2,_=thermal_line_spec(2,cip=True);R2=d2['receipt']
    items=[f"{k}={v.split('[')[1].rstrip(']')}" for k,v in R2.items() if k not in ('epoch','time','reject_count')]
    ax.text(14,y-4,'Dual build (DualProductionLineInput) applied[] numbering:\n'+'\n'.join(', '.join(items[i:i+8]) for i in range(0,len(items),8)),fontsize=4.6,va='top',linespacing=1.4)
    y-=17
    ax.text(14,y-10,f"Transaction: epoch '{R['epoch']}', consume time '{R['time']}', rejects '{R['reject_count']}'. Tick 0.1 s; a change is consumed on its tick and observed 0.1 s later.",fontsize=5)
    inst=[('line[1].measuredMixMass','WT mix1+mix2 mass','τ 0.2 s'),('line[1].measuredReactorMass','WT reactor mass','τ 0.2 s'),
          ('line[1].measuredBufferMass','WT buffer mass','τ 0.2 s'),('line[1].measuredFraction1/2','AT mix tracer fraction','τ 0.5 s'),
          ('measuredReactorTemperature[1]','TT reactor temperature','τ 1 s'),('hot/cold.reservoirTemperature','TT utility reservoir','instant')]
    y2=table(ax,14,y-16,['Public channel (soft-PLC input)','Instrument','Lag'],inst,[50,52,16],size=5.0,rh=4.9)
    ax.text(14,y2-5,f"Recorded contract: {len(spec['read_channels'])} read channels (truth + public); the controller receives only the public subset.",fontsize=5)
    valves=['water_inlet','stock_inlet','recirculate','to_reactor','to_buffer','to_receiver','to_waste']
    irows=[(i,sw,th,*['●' if v in cs else '' for v in valves]) for i,sw,th,cs in INTERLOCKS]
    y3=table(ax,190,272,['ID','Switch','Condition','water','stock','recirc','→reac','→buf','→rec','→waste'],irows,[10,26,52,11,11,11,11,11,11,12],size=4.9,rh=5)
    ax.text(190,y3-5,'● = forces the effective command to 0 while true (CPSNativeLine.CommandedLine, ProductionLine).',fontsize=5)
    rec=[(n,r['batch_kg'],r['stock_share'],f"{r['setpoint_K']-273.15:.0f}",r['hold_s'],f"{r['release_K']-273.15:.0f}") for n,r in plc.RECIPES.items()]
    y4=table(ax,190,y3-12,['Recipe','Batch kg','Stock share','Hold °C','Hold s','Release ≤ °C'],rec,[18,18,20,18,16,22],size=5.2)
    note_block(ax,190,y4-5,'Soft-PLC sequence and constants (sim/materialflow/recipe_plc.py)',[
        'Per line: wait → water → stock → mix → transfer → heat → hold → cool → release → done; programs such as R1,CIP,R2 run without state reset.',
        f'Mix ≥ {plc.MIX_MIN_S:.0f} s and |f1 − f2| ≤ {plc.MIX_FRACTION_GAP:g}; transfer to the {plc.TRANSFER_HEEL_KG} kg mix heel; stall close after {plc.TRANSFER_STALL_S:.0f} s.',
        f'Heat to sp − {plc.HEAT_ANTICIPATION_K} K, split-range hold ±{plc.HOLD_BAND_K} K (counted within ±1 K); release stops at {plc.RELEASE_HEEL_KG} kg reactor heel.',
        f'Buffer working inventory {plc.BUFFER_WORKING_KG} kg; buffer → receiver from {plc.DISCHARGE_START_KG} kg; stall test {plc.DISCHARGE_STALL_S:.0f} s only while not fed (D3).',
        'Heel-aware charging: stock target = share·(batch + reactor heel) − assumed heel share·(mix heel + reactor heel).',
        f'CIP: {plc.CIP_RINSES} rinses × {plc.CIP_RINSE_KG} kg water; rinse 1 ≥ {plc.CIP_TEMPERATURE_K-273.15:.0f} °C circulated {plc.CIP_CIRCULATE_S:.0f} s; each drained to {plc.CIP_DRAIN_HEEL_KG} kg.',
        f'Hot skid {plc.HOT_RESERVOIR_K[0]-273.15:.0f}–{plc.HOT_RESERVOIR_K[1]-273.15:.0f} °C, cold skid {plc.COLD_RESERVOIR_K[0]-273.15:.0f}–{plc.COLD_RESERVOIR_K[1]-273.15:.0f} °C (hysteresis).'],size=5.0)


def sheet_arch(S):
    ax=S.new('Control and simulation architecture','Control and simulation architecture')
    b=lambda x,y,w,h,t,st:box(ax,x,y,w,h,t,st,6)
    b(20,200,90,40,'Recipe soft-PLC (Python)\nRecipePLC: one sequencer per line\n+ utility thermostats, 0.1 s scan\nreads public channels only','passed')
    b(150,200,100,40,'NativeIOOwner\nepoch / receipt transactions\nstage → consume on tick → receipt\npublic subset filter','passed')
    b(290,200,110,40,'OpenModelica native plant\nDualProduction/ProductionLineInput\nDASSL 1e-9, 0.1 s tick, OPC UA server\nlocal protection switches inside','passed')
    for a,c in [((110,226),(150,226)),((250,226),(290,226))]:arrow(ax,a,c)
    for a,c in [((150,212),(110,212)),((290,212),(250,212))]:arrow(ax,a,c,SIG)
    ax.text(130,231,'commands',fontsize=5.5,ha='center');ax.text(130,207,'public instruments',fontsize=5.5,ha='center')
    ax.text(270,231,'requested[] + epoch',fontsize=5.5,ha='center');ax.text(270,207,'snapshot / applied[]',fontsize=5.5,ha='center')
    b(150,130,100,36,'Recording\nline_res.csv (public stream)\nnative_res.csv (native result)\nresult.json (transactions, log)','passed')
    b(20,130,100,36,'Replay reference\nsame plant, consumed commands at\ntheir consume times (offline Modelica)','passed')
    b(290,130,110,36,'Independent audit\ntransport, receipts, balances, reference,\nprotection, recipe / CIP outcomes\nfrom physical truth','passed')
    arrow(ax,(200,200),(200,166),SIG);arrow(ax,(150,148),(120,148),SIG);arrow(ax,(250,148),(290,148),SIG)
    b(150,70,100,30,'Blender 5.2 3D build + replay\nread-only consumer of recordings','passed')
    arrow(ax,(200,130),(200,100),SIG)
    b(20,62,110,30,'OpenPLC (Modbus) / ROS2 adapters\non the new chain   [phase G]','planned')
    b(290,62,110,30,'Isaac Sim stage: filling + UR10\non one causal clock   [phase F/V3]','planned')
    note_block(ax,20,270,'Principles',['The controller never sees truth channels; protection cannot be bypassed; visuals never feed back into physics.',
        'Every gate: preregistration in RKA → run → independent audit → report; failures and censoring are preserved.'],size=6)


def sheet_robot(S,cfg,img):
    ax=S.new('Packaging and robot cell','Downstream packaging and robot cell — legacy chain (not yet coupled to the native wet line)')
    if img.exists():
        im=plt.imread(img);h=200*im.shape[0]/im.shape[1];ax.imshow(im,extent=(14,214,272-h,272),zorder=1)
        ax.text(14,266-h,'Actual Isaac Sim viewport, 27 Oct 2026 (docs/evidence/original-body-loading-20261027/packaging.png):\n'
            'filled, capped body carried by the UR10 to the Q502 support. Fluid came from finite PREPARED buffers.',fontsize=5.5,va='top')
    rows=[('Robot','UR10 (Isaac Sim 6.2 articulation)'),('Control','ROS2 Jazzy, external ros2_control,\nJointTrajectoryController'),
          ('Gripper','dogleg tool, side jaws, underside ledges'),('Infeed A pick',str(cfg['infeeds']['A']['pickup_m'])),('Infeed B pick',str(cfg['infeeds']['B']['pickup_m'])),
          ('Conveyor','contact-driven, {:.2f} m/s'.format(abs(cfg['infeeds']['A']['speed_m_s']))),('Package',f"{cfg['package_size_m']} m, tare {cfg['carrier_tare_kg']} kg"),
          ('Joint profile peak',f"{cfg['joint_profile_peak_rad_s']} rad/s loaded, {cfg['unloaded_joint_profile_peak_rad_s']} unloaded"),
          ('Queue / capacity',f"{cfg['queue_slots']} slots, {cfg['capacity_per_line']} per line"),('Runtime','C:/cps-envs/robot-platform; Zenoh 7472, ROS domain 72')]
    table(ax,230,272,['Item','Value (configs/robot/native_factory_v1.json)'],rows,[34,140],size=5.3,rh=8)
    note_block(ax,230,180,'Station sequence',['Filler (dosing nozzles) → CAP (lid feed) → WEIGH → accumulation → PICK →',
        'UR10 carry → Q502 support → [inspection, GOOD/REJECT export: not yet qualified]','',
        'Coupling to the native wet line (phase F):','F1 trace-aware filler dosing from the new buffer/receiver;',
        'F2 OpenModelica ↔ Isaac on one causal clock, package fill mass from the',
        '   actual wet inventory, reject path and supported reject receiving;','F3 load-path config conflict (v4 ledge carry vs v2 40 N grip),',
        '   crash/restart reservation reconciliation.','V3: one Isaac stage showing source → lines → thermal → buffer → filling → robot.'],size=5.6)


# ======================================================================================================================
# Revision B (3 Dec 2026): dual H-fix plant, filling heads and the coupled dry chain to the boundary sink.
# Every value below is read from the model build (init XML, build manifest, .mo sources) or from configs/design/*.json;
# the asserted source snippets make the generator fail rather than draw a threshold the model no longer has.
# ======================================================================================================================
MODEL_B='CPSWetHFix.DualFillingLineInputSLT'
DRY='#2c5282'
STATUS_B={'passed':('#d5f0d5','#2e7d32','Native, preregistered gate passed on this configuration'),
          'pred':('#dbe8f7','#2c5282','Gate passed on a predecessor configuration; not yet rerun on this one'),
          'run':('#fff1cc','#b7791f','Implemented; no gate passed on it yet'),
          'planned':('#f0f0f0','#888888','Not started or planned (gate or item in brackets)')}
# Local protection of the rev-B plant (CPSNativeLine.CommandedLine with the CPSWetHFix flags, CPSWetThermal.ProductionLine
# and FillingLine). Columns of the matrix on sheet 07.
VALVES_B=['water_inlet','stock_inlet','recirculate','to_reactor','to_buffer','to_receiver','to_waste','fill_a','fill_b']
INTERLOCKS_B=[('I-1','inletHigh (latch, HF2)','mix1 or mix2 > 0.85 m; release both < 0.80 m',['water_inlet','stock_inlet','recirculate']),
              ('I-2','recirculationLow','mix1 level < 0.015 m',['recirculate']),
              ('I-3','reactorHigh','reactor level > 0.85 m',['to_reactor']),
              ('I-4','mixLow (latch, HF1)','(mix1 + mix2)/2 < 0.015 m; release > 0.040 m',['to_reactor']),
              ('I-5','bufferHigh','buffer level > 0.68 m',['to_buffer']),
              ('I-6','reactor low','reactor level < 0.015 m',['to_buffer','to_waste']),
              ('I-7','temperatureHigh','reactor temperature > 343.15 K (70 °C)',['to_buffer']),
              ('I-8','receiverHigh','receiver level > 0.85 m',['to_receiver']),
              ('I-9','buffer low','buffer level < 0.015 m',['to_receiver']),
              ('I-10','wasteHigh','waste level > 0.85 m',['to_waste']),
              ('I-11','receiverLow','receiver level < 0.015 m',['fill_a','fill_b'])]
CMD_TEXT_B={**CMD_TEXT,'recirculate':'recirculation pump on/off + isolating valve XV-5i (HF2)','fill_a':'filling head A dosing valve (receiver → package)',
            'fill_b':'filling head B dosing valve (receiver → package)'}
# Source text the drawings depend on (file, exact snippet). A change in the model breaks the generator, not the drawing.
SNIPPETS_B=[('CPSNativeLine.mo','when (mix1.level+mix2.level)/2<.015 then'),('CPSNativeLine.mo','elsewhen (mix1.level+mix2.level)/2>.04 then'),
    ('CPSNativeLine.mo','when mix1.level>.85 or mix2.level>.85 then'),('CPSNativeLine.mo','elsewhen mix1.level<.80 and mix2.level<.80 then'),
    ('CPSNativeLine.mo','effective[3]=if enableProtection and (recirculationLow or (isolatingRecirculation and inletHigh)) then 0 else command[3];'),
    ('CPSNativeLine.mo','(if mixLowHysteresis then mixLowLatched else mix2.level<.015)) then 0 else command[4];'),
    ('CPSNativeLine.mo','output Boolean recirculationLow=mix1.level<.015;'),('CPSNativeLine.mo','output Boolean reactorHigh=reactor.level>.85;'),
    ('CPSNativeLine.mo','output Boolean bufferHigh=buffer.level>.68;'),('CPSNativeLine.mo','output Boolean receiverHigh=receiver.level>.85;'),
    ('CPSNativeLine.mo','output Boolean temperatureHigh=reactor.temperature>343.15;'),
    ('CPSNativeLine.mo','effective[5]=if enableProtection and (bufferHigh or reactor.level<.015 or temperatureHigh) then 0 else command[5];'),
    ('CPSNativeLine.mo','effective[6]=if enableProtection and (receiverHigh or buffer.level<.015) then 0 else command[6];'),
    ('CPSWetThermal.mo','output Boolean wasteHigh=waste.level>.85;'),
    ('CPSWetThermal.mo','output Real effectiveWaste=if enableProtection and (wasteHigh or reactor.level<.015) then 0 else wasteCommand;'),
    ('CPSWetThermal.mo','output Boolean receiverLow=receiver.level<.015;'),('CPSWetThermal.mo','PipeModel fillA(nominalFlow=fillFlow,rise=-fillDrop,'),
    ('CPSWetThermal.mo','PipeModel fillB(nominalFlow=fillFlow,rise=-fillDrop,'),
    ('CPSWetThermal.mo','output Real effectiveFillA=if enableProtection and receiverLow then 0 else fillCommandA;'),
    ('CPSWetThermal.mo','output Real effectiveFillB=if enableProtection and receiverLow then 0 else fillCommandB;'),
    ('CPSWetProduction.mo','IsolatingValve recirculationIsolation(command=recirculation.command) if isolatingRecirculation;'),
    ('CPSWetProduction.mo','connect(circulation.outlet,recirculationIsolation.port_a);connect(recirculationIsolation.port_b,mix2.ports[2]);'),
    ('CPSWetHFix.mo','line(each mixLowHysteresis=true,each isolatingRecirculation=true,each inletHighHysteresis=true)'),
    ('CPSWetHFix.mo','model DualFillingLineInputSLT')]
CONFIGS_B=['outbound_receiving_v4','material_chain_v2','q502_retention_v9','drop_recovery_v2','robot_transfer_v2','robot_unloading_v3',
           'capping_commissioning_v3','body_gripper_v4','grip_hold_lock_v2','reference_package_v3','robot_packaging_commissioning_v3',
           'robot_packaging_native_line_dual_v1']
MO_DIRS=[ROOT/'models/materialflow',ROOT/'models/materialflow/vendor',ROOT/'models/processnet']


def repo_mo(n):
    hit=[d/n for d in MO_DIRS if (d/n).exists()]
    return (rel(hit[0]),sha(hit[0])) if hit else (None,None)


def rel(p):
    p=Path(p).resolve()
    try:return p.relative_to(ROOT).as_posix()
    except ValueError:return p.as_posix()


def revmark(ax,x,y,rev):
    ax.add_patch(Polygon([(x-3.2,y-2.4),(x+3.2,y-2.4),(x,y+3.2)],fc='white',ec=HOT,lw=.9,zorder=5))
    ax.text(x,y-.3,rev,fontsize=4.6,ha='center',va='center',color=HOT,weight='bold',zorder=6)


def load_sources_b(g):
    """Model build identity, init-XML parameters and asserted source snippets for rev B."""
    import xml.etree.ElementTree as ET
    build=Path(relocate(g['source_build']));xml=build/'runtime'/g['source_xml']
    if sha(xml)!=g['source_xml_sha256']:raise ValueError('init XML differs from the one the geometry was extracted from')
    man=json.loads((build/'manifest.json').read_text())
    if man['model']!=MODEL_B or not man.get('passed'):raise ValueError(f"build model {man['model']} is not {MODEL_B}")
    srcs={'CPSProcess.mo':man['source_sha256'],**man['extra_source_sha256']}
    mo={n:dict(zip(('repo_path','repo'),repo_mo(n)),build=h) for n,h in srcs.items()}
    differ=[n for n,v in mo.items() if v['repo']!=v['build']]
    for f,snip in SNIPPETS_B:
        if snip not in (build/f).read_text():raise ValueError(f'{f} in the build lacks: {snip}')
    want={'nLines'}
    for i in (1,2):
        want|={f'line[{i}].{n}' for n in ('mixLowHysteresis','isolatingRecirculation','inletHighHysteresis','enableProtection','fillFlow','fillDrop')}
        for v in ('waterFeed','stockFeed','toReactor','toBuffer','toReceiver','toWaste','fillA','fillB','recirculationIsolation'):
            want|={f'line[{i}].{v}.{a}' for a in ('drive.tau','drive.rate','nominalFlow','nominalDrop','valve.checkValve')}
    par={}
    for _,el in ET.iterparse(xml):
        if el.tag=='ScalarVariable':
            n=el.get('name')
            if n in want:
                c=next(iter(el),None);v=c.get('start') if c is not None else None
                par[n]=(v=='true') if c is not None and c.tag=='Boolean' else (float(v) if v is not None else None)
            el.clear()
    miss=want-set(par)
    if miss:raise ValueError(f'init XML lacks {sorted(miss)[:5]}')
    for i in (1,2):  # fillA/fillB.nominalFlow are bound to fillFlow (asserted snippet), so the XML carries no start value
        for h in ('fillA','fillB'):
            if par[f'line[{i}].{h}.nominalFlow'] is None:par[f'line[{i}].{h}.nominalFlow']=par[f'line[{i}].fillFlow']
    if None in par.values():raise ValueError(f'no start value for {[n for n,v in par.items() if v is None][:5]}')
    for n in ('mixLowHysteresis','isolatingRecirculation','inletHighHysteresis','enableProtection'):
        if not (par[f'line[1].{n}'] and par[f'line[2].{n}']):raise ValueError(f'{n} is not on in both lines')
    for n,v in par.items():
        if n.startswith('line[1].') and par['line[2].'+n[8:]]!=v:raise ValueError(f'line[2] differs from line[1] at {n[8:]}')
    if par['nLines']!=2:raise ValueError('not a dual build')
    return {'xml':xml,'manifest':build/'manifest.json','manifest_sha':sha(build/'manifest.json'),'mo':mo,'mo_differ':differ,'par':par,'build_manifest':man}


def load_configs_b():
    return {n:(json.loads((ROOT/f'configs/design/{n}.json').read_text()),sha(ROOT/f'configs/design/{n}.json')) for n in CONFIGS_B}


def floors_b(lay):return {n:v['floor_z_m'] for n,v in lay['vessels'].items()}


def zf(z):return '±0.000' if abs(z)<5e-4 else f'{z:+.3f}'


def sheet_index_b(S,g,spec,src,cfg):
    ax=S.new('Drawing index, revision record, status legend','Native wet line and dry cell — design drawing set, revision B')
    rows=[('01','Drawing index, revision record, status legend, basis'),('02','Whole-testbed block flow: dual wet line → filling heads → dry chain → boundary sink'),
          ('03','P&ID — supplies, mixing with HF1/HF2, reactor, buffer, receiver, filling heads, CIP (line[1] = line[2])'),
          ('04','P&ID — hot/cold utility skids and the jackets of both reactors'),('05','General arrangement of the dual plant — plan and elevation, to scale 1:30'),
          ('06','Equipment, piping and valve schedule'),('07','Control I/O list (28 commands), instruments, interlock matrix I-1…I-11, set points'),
          ('08','Control and simulation architecture with qualification status'),('09','Dry cell — conveyors, UR10, Q502, trays, outbound dock and boundary sink, 1:40')]
    table(ax,16,270,['Sheet','Title','Rev'],[(a,b,'B') for a,b in rows],[14,166,10],size=5.9,rh=6.6)
    ax.text(16,196,'Revision record',fontsize=8,weight='bold')
    table(ax,16,191,['Rev','Date','Description'],[('A','2026-11-02','First issue: single native line (ProductionLineInput); packaging and robot cell drawn as the legacy chain.'),
        ('B',S.meta['date'],'Dual H-fix plant (HF1 mix-low latch; HF2 isolating recirculation valve and inlet-high latch);'),
        ('','','filling heads A/B per line; coupled dry chain to the boundary sink (sheets 02, 09); new status legend.')],[10,20,160],size=5.6,rh=6.4)
    ax.text(16,155,'Status legend (sheets 02 and 08)',fontsize=8,weight='bold')
    for k,(key,(fc,ec,txt)) in enumerate(STATUS_B.items()):
        ax.add_patch(Rectangle((16,143-k*10),14,7,fc=fc,ec=ec,lw=1.2,ls='--' if key=='planned' else '-'));ax.text(34,146.5-k*10,txt,fontsize=6.3,va='center')
    revmark(ax,23,98,'B');ax.text(30,98,'marks an item that is new or changed in revision B.',fontsize=6,va='center')
    par=src['par']
    note_block(ax,220,270,'Basis and conventions',[
        f"Plant model: {spec['model']} (OpenModelica {src['build_manifest']['compiler'].split()[-1]}, MSL {src['build_manifest']['MSL']}),",
        f"nLines = {int(par['nLines'])}; both lines identical (checked parameter by parameter in the init XML).",
        'H-fix flags on in both lines: mixLowHysteresis, isolatingRecirculation, inletHighHysteresis',
        '(HF1/HF2 passed 30 Nov; wet gates requalified 8/8 on 1 Dec). Tags are model component names;',
        'XV-n / C-n = applied[n] of the native I/O receipt (28 commands, sheet 07). Line[2] repeats line[1]',
        'mirrored in -x on the shared water/stock headers and hot/cold skids; P&IDs draw line[1] only.',
        'Elevations: floor heights in the 3D layout frame (z = 0 at the filling-package floor). The filling',
        'build raises the cascade so the nozzle sits at +0.300 (a display choice of build.py); the declared',
        'drops are kept. The dry cell (sheet 09) is a separate Isaac Sim stage with its own frame (deck',
        '+0.800); the wet and dry frames are not yet one physical arrangement.',
        'Liquid: water with a passive tracer; recipes R1/R2 and CIP are synthetic (no chemistry claim).',
        'Local protection switches act inside the plant and cannot be bypassed by the controller (◇ I-n).'],size=5.7)
    mo_ok=f"all {len(src['mo'])} equal" if not src['mo_differ'] else 'DIFFER: '+', '.join(src['mo_differ'])
    note_block(ax,220,192,'Source identities (sha256 prefix)',[f"geometry  {S.meta['geometry']}  {S.meta['geometry_sha'][:16]}…",
        f"layout  {S.meta['layout']}",f"   {S.meta['layout_sha'][:16]}…   model build {rel(src['manifest'].parent)}",
        f"build manifest {src['manifest_sha'][:16]}…   init XML {S.meta['xml_sha'][:16]}…",
        f"build .mo sources vs repository (models/materialflow, vendor, processnet): {mo_ok}",
        f"generator {S.meta['generator_sha'][:16]}…  line_channels.py {S.meta['channels_sha'][:16]}…  recipe_plc.py {S.meta['plc_sha'][:16]}…"],size=4.9)
    note_block(ax,220,152,'Dry-cell configurations (configs/design/*.json, sha256 prefix)',
        [f"{n}   {h[:16]}…" for n,(_,h) in cfg.items()],size=4.8)


def sheet_bfd_b(S,g,cfg):
    ax=S.new('Block flow diagram and status','Whole testbed — block flow diagram and qualification status (rev B)')
    b=lambda x,y,w,h,t,st,size=5.4:box(ax,x,y,w,h,t,st,size,pal=STATUS_B)
    U=g['utilities'];W=g['supplies']['water']['raw']['initial_mass_kg'];St=g['supplies']['stock']['raw']['initial_mass_kg']
    b(14,224,34,24,f'Water supply\nraw tank {W:g} kg\npump + header','passed');b(14,160,34,24,f'Stock supply\nraw tank {St:g} kg\n(tracer)','passed')
    rows={1:232,2:168}
    for i,yy in rows.items():
        b(56,yy-12,34,30,f'Line {i}\nmix1 + mix2\nrecirculation\nHF1 / HF2 fixed','passed',5.2);revmark(ax,87,yy+15,'B')
        b(96,yy-12,26,30,'Reactor\njacketed\nheat/hold/cool','passed',5.2);b(128,yy-12,20,30,'Buffer','passed',5.2)
        b(154,yy-12,22,30,'Receiver','passed',5.2);b(182,yy-12,24,30,f'Filling\nheads\n{i}A, {i}B','passed',5.2);revmark(ax,203,yy+15,'B')
        b(96,yy-38,26,16,'CIP drain\n→ waste','passed',5.0)
        for a,c in [((90,yy+3),(96,yy+3)),((122,yy+3),(128,yy+3)),((148,yy+3),(154,yy+3)),((176,yy+3),(182,yy+3)),((109,yy-12),(109,yy-22))]:arrow(ax,a,c)
    arrow(ax,(48,236),(56,238));arrow(ax,(48,236),(56,176));arrow(ax,(48,172),(56,232));arrow(ax,(48,172),(56,170))
    b(128,104,48,22,f"Hot skid {U['hot']['maximum_power_W']/1000:g} kW\nCold skid {U['cold']['maximum_power_W']/1000:g} kW\nshared utilities",'passed',5.2)
    ax.plot([152,152],[126,144],c=HOT,lw=1.);ax.text(154,135,'HW / CW to both\nreactor jackets',fontsize=4.5,color=HOT,va='center')
    b(14,104,104,14,'Concentration route E (S0-5, after S1)   [G1]','planned',5.2)
    b(14,86,104,14,'STAG-OPEN (#4)   [G1]','planned',5.2)
    nl=cfg['robot_packaging_native_line_dual_v1'][0]['native_line']['lane_heads']
    pipe(ax,[(194,248),(194,256),(262,256),(262,248)],c=DRY,lw=1.3);pipe(ax,[(194,156),(194,148),(262,148),(262,156)],c=DRY,lw=1.3)
    ax.text(228,252,f"head {nl['A'][0]}{nl['A'][1]} → lane A (1B commanded 0)",fontsize=4.5,ha='center',color=DRY)
    ax.text(228,144,f"head {nl['B'][0]}{nl['B'][1]} → lane B (2A commanded 0)",fontsize=4.5,ha='center',color=DRY)
    b(196,260,90,9,'wet → dry coupling: Gate C, 19 Nov, on SLM-2b (before HF1/HF2)','pred',4.6)
    for L,yy in (('A',232),('B',168)):
        b(218,yy-12,26,30,f'EXT_{L} / IN_{L}\nstaged empty\nbodies\n[ingress, G2]','run',4.8)
        b(250,yy-12,24,30,f'FILL_{L}\nclamped\nfilling','passed',5.0);b(280,yy-12,26,30,f'CAP_{L}\nlid magazine\n6 lids, press','passed',4.9)
        b(312,yy-12,20,30,f'WEIGH_{L}','passed',4.9);b(338,yy-12,22,30,f'ACC1/2_{L}\nPICK_{L}','passed',4.9)
        for a,c in [((244,yy+3),(250,yy+3)),((274,yy+3),(280,yy+3)),((306,yy+3),(312,yy+3)),((332,yy+3),(338,yy+3))]:arrow(ax,a,c,DRY)
    b(366,176,42,42,'R501 UR10\nIsaac Sim 6.2\nROS 2 Jazzy\nros2_control\nledge grip\nhold lock','passed',4.9)
    arrow(ax,(360,235),(380,218),DRY);arrow(ax,(360,171),(370,176),DRY)
    q=cfg['q502_retention_v9'][0]
    b(366,124,42,40,f"Q502 retention\ncheck\nproof {q['proof_force_N']:g} N, {q['proof_hold_s']:g} s\n≤ {q['maximum_relative_displacement_m']*1000:g} mm\nPASS → GOOD\nFAIL → REJECT",'passed',4.7)
    arrow(ax,(387,176),(387,164),DRY)
    b(312,128,44,18,f"Q502 scrap tray\n{q['scrap_capacity_lids']} lids (loose-lid reject)",'passed',4.8);arrow(ax,(366,137),(356,137),DRY)
    b(312,100,44,20,'Drop tray under the\npick → Q502 corridor\n(forced-release case)','passed',4.8);arrow(ax,(368,176),(354,120),DRY,'--')
    ax.text(361,160,'drop',fontsize=4.2,color=DRY,ha='right');revmark(ax,353,144,'B');revmark(ax,353,118,'B')
    o=cfg['outbound_receiving_v4'][0];n=o['external_storage_slots_per_route']
    b(218,58,120,26,f"Outbound dock, GOOD and REJECT routes (deck {o['deck_z_m']:g} m, ≤ {o['speed_limit_m_s']:g} m/s)\n"
      f"{len(o['internal_zone_lengths_m'])} internal zones → export plane y {o['supported_export_plane_y_m']:g} m →\n1 export receiver + {n} storage zones of {o['zone_length_m']:g} m",'passed',4.8)
    b(346,58,62,26,f"Boundary sink, zone 07\nrest {o['boundary_collection']['rest_s']:g} s → collected,\nrecorded shipped\nfull → dock_full back-pressure",'passed',4.8)
    revmark(ax,335,82,'B');revmark(ax,405,82,'B')
    pipe(ax,[(376,124),(376,92),(300,92),(300,84)],c=DRY,lw=1.2);arrow(ax,(338,71),(346,71),DRY)
    ax.text(338,88.5,'R501 unloads Q502 onto zone 00 of the route',fontsize=4.4,ha='center',color=DRY)
    b(14,42,62,14,'Recipe soft-PLC (Python): wet\ngates RQ-HFIX 8/8 on this plant','passed',4.8)
    b(80,42,62,14,'OpenPLC PlantControl: W_ wet +\ndry cell (C1–C3, Gate C on SLM-2b)','pred',4.8)
    b(146,42,56,14,'S0-6P: FAULT_HELD\nreconciliation on the dry PLC','passed',4.8)
    b(206,42,52,14,'S0-1N / S0-2N under Python\ncell control (finite inventory)','passed',4.8)
    note_block(ax,14,78,'Status sources (3 Dec 2026)',[
        'HF0–HF2 PASS 30 Nov; RQ-HFIX 8/8 PASS 1 Dec; Gate C PASS 19 Nov on SLM-2b;',
        'S0-1N PASS 3 Dec (12 shipped, 6 per route); S0-2N PASS 3 Dec; S0-6P PASS 3 Dec.',
        'ROADMAP: G3 done; G0–G2 in progress; G4–G7 not started.',
        'No run yet couples this H-fix plant to the dry chain with sink and drop tray.'],size=4.6)


def sheet_pid_b(S,g,spec,lay,src):
    ax=S.new('P&ID — process line','P&ID — supplies, mixing (HF1/HF2), reactor, buffer, receiver, filling heads, CIP drain (line[1]; line[2] identical)')
    L=g['line']['1'];V=L['vessels'];P=L['pipes'];R=spec['receipt'];num=lambda k:R[k].split('[')[1].rstrip(']');par=src['par'];F=floors_b(lay)
    il={c:[i for i,_,_,cs in INTERLOCKS_B if c in cs] for c in VALVES_B}
    lab=lambda k:'/'.join(il[k]) if il.get(k) else None
    def vsub(v,extra=''):a=V[v]['cross_area_m2'];return f"A {a} m²  H {V[v]['height_m']} m\n{a*V[v]['height_m']*1000:.0f} L{extra}"
    for s,(y0,raw) in {'water':(222,'water/raw'),'stock':(132,'stock/raw')}.items():
        sp=g['supplies'][s];vessel(ax,22,y0,32,46,raw,f"A {sp['raw']['cross_area_m2']} m²  H {sp['raw']['height_m']} m\ninitial {sp['raw']['initial_mass_kg']:g} kg\nfloor {zf(F[raw])}")
        py=y0+8;pipe(ax,[(54,py),(76,py)],label=f"suction Ø{sp['suction']['diameter_m']*1000:.0f}",lpos=(65,py+3));pump(ax,80,py,f'{s}/pump',sub=f"C-{num(s+'_pump')}  {sp['pump']['nominal_volume_flow_m3_s']*1000:.2f} L/s, {sp['pump']['shutoff_head_m']} m")
        pipe(ax,[(85,py),(114,py)],label=f"header Ø{sp['header']['diameter_m']*1000:.0f} L{sp['header']['length_m']}",lpos=(100,py+3))
        ax.add_patch(Circle((116,py),1.6,fc=PROC,ec=PROC));ax.text(116,py-4.5,f'{s} node (→ line[2])',fontsize=4.3,ha='center')
        pipe(ax,[(116,py),(116,y0+52),(38,y0+52),(38,y0+46)],label=f"bypass Ø{sp['bypass']['diameter_m']*1000:.0f} L{sp['bypass']['length_m']} (recycle)",lpos=(77,y0+55))
    vessel(ax,158,212,24,50,'line[1].mix1',vsub('mix1',f"\ninit {V['mix1']['initial_mass_kg']} kg\nfloor {zf(F['line1/mix1'])}"))
    vessel(ax,158,128,24,50,'line[1].mix2',vsub('mix2',f"\ninit {V['mix2']['initial_mass_kg']} kg\nfloor {zf(F['line1/mix2'])}"))
    pipe(ax,[(117,230),(158,230)]);valve(ax,130,230,f"XV-{num('line1_water_inlet')}",interlock=lab('water_inlet'));flow_el(ax,146,230,'waterFeed')
    ax.text(146,237,f"Ø{P['waterFeed']['diameter_m']*1000:.0f} L{P['waterFeed']['length_m']} rise {P['waterFeed']['rise_m']}",fontsize=4.4,ha='center',color=PROC)
    pipe(ax,[(117,140),(158,140)]);valve(ax,130,140,f"XV-{num('line1_stock_inlet')}",interlock=lab('stock_inlet'));flow_el(ax,146,140,'stockFeed')
    ax.text(146,147,f"Ø{P['stockFeed']['diameter_m']*1000:.0f} L{P['stockFeed']['length_m']} rise {P['stockFeed']['rise_m']}",fontsize=4.4,ha='center',color=PROC)
    pipe(ax,[(158,174),(151,174),(151,216),(158,216)])
    ax.text(153.5,198,f"equalizer Ø{P['equalizer']['diameter_m']*1000:.0f} L{P['equalizer']['length_m']}",fontsize=4.4,rotation=90,ha='left',va='center',color=PROC)
    rp=L['recirculation_pump'];iso='line[1].recirculationIsolation.'
    pipe(ax,[(182,216),(205,216),(205,201)],label='suction',lpos=(196,219));pump(ax,205,196,'recirculation',sub=f"C-{num('line1_recirculate')} on/off  {rp['nominal_volume_flow_m3_s']*1000:.2f} L/s")
    diamond(ax,221,201,'I-1/I-2')
    pipe(ax,[(205,183),(205,166),(182,166)],label=f"circulation Ø{P['circulation']['diameter_m']*1000:.0f}",lpos=(213,175))
    valve(ax,193,166,f"XV-{num('line1_recirculate')}i")
    ax.text(184,160.6,f"recirculationIsolation (HF2), on command C-{num('line1_recirculate')}",fontsize=4.3,ha="left",color=HOT)
    ax.text(184,157.6,f"τ {par[iso+'drive.tau']:g} s, rate {par[iso+'drive.rate']:g}/s, check, {par[iso+'nominalFlow']:g} kg/s @ {par[iso+'nominalDrop']:g} Pa",fontsize=4.1,ha="left",color=HOT)
    revmark(ax,186,174,'B')
    bubble(ax,170,273,'LSH','inletHigh',(170,262));ax.text(176,275.5,'I-1 latch: > 0.85 m in either tank,',fontsize=4.3,color=HOT)
    ax.text(176,272.3,'release when both < 0.80 m (HF2 v3)',fontsize=4.3,color=HOT);revmark(ax,212,275,'B')
    bubble(ax,192,252,'AT','f1 τ0.5s',(182,250),field=False);bubble(ax,192,150,'AT','f2 τ0.5s',(182,150),field=False)
    bubble(ax,138,180,'WT','mix τ0.2s',(151,186),field=False);bubble(ax,145,256,'LSL','recircLow',(158,240))
    bubble(ax,170,118,'LSL','mixLow',(170,128))
    ax.text(176,119.5,'I-4 latch on (mix1 + mix2)/2:',fontsize=4.3,color=HOT);ax.text(176,116.3,'< 0.015 m, release > 0.040 m (HF1)',fontsize=4.3,color=HOT)
    ax.text(176,113.1,'reads both tank levels',fontsize=4.1,color=SIG);revmark(ax,163,125,'B')
    # reactor
    vessel(ax,240,80,34,62,'line[1].reactor',vsub('reactor',f"\ninit 1 kg (heel)\nfloor {zf(F['line1/reactor'])}"))
    ax.add_patch(Rectangle((236,84),42,46,fill=False,ec=HOT,lw=1.,ls='--'));ax.text(279,132,f"jacket h {g['jacket_height_m']} m",fontsize=4.6,color=HOT)
    pipe(ax,[(182,134),(240,134)],label=f"toReactor Ø{P['toReactor']['diameter_m']*1000:.0f} L{P['toReactor']['length_m']} drop {-P['toReactor']['rise_m']} m",lpos=(222,139))
    valve(ax,200,134,f"XV-{num('line1_to_reactor')}",interlock=lab('to_reactor'));flow_el(ax,214,134,'toReactor')
    for yy,c,t in [(90,HOT,'HWS/HWR'),(122,COLD,'CWS/CWR')]:
        pipe(ax,[(222,yy),(236,yy)],c=c,lw=1.1);ax.text(221,yy,f'{t}\nsheet 04 ◂',fontsize=4.3,ha='right',va='center',color=c)
    bubble(ax,288,146,'TT','τ 1 s',(274,140),field=False);bubble(ax,300,132,'TSH','70 °C',(274,128));bubble(ax,288,118,'LSH','>.85 m',(274,118))
    bubble(ax,300,104,'WT','τ0.2s',(274,104),field=False);bubble(ax,288,90,'LSL','<.015 m',(274,90))
    pipe(ax,[(262,80),(262,62),(306,62)],label=f"toBuffer Ø{P['toBuffer']['diameter_m']*1000:.0f} L{P['toBuffer']['length_m']} drop {-P['toBuffer']['rise_m']}",lpos=(290,67))
    valve(ax,276,62,f"XV-{num('line1_to_buffer')}",interlock=lab('to_buffer'));flow_el(ax,290,62,'toBuffer')
    pipe(ax,[(250,80),(250,58),(232,58),(232,52),(212,52)],label=f"toWaste Ø{P['toWaste']['diameter_m']*1000:.0f} L{P['toWaste']['length_m']} drop {-P['toWaste']['rise_m']}",lpos=(222,48))
    valve(ax,240,58,f"XV-{num('line1_to_waste')}",interlock=lab('to_waste'));flow_el(ax,222,52,'')
    vessel(ax,180,42,32,40,'line[1].waste',vsub('waste',f"\ninit {V['waste']['initial_mass_kg']} kg  floor {zf(F['line1/waste'])}"))
    bubble(ax,172,90,'LSH','wasteHigh',(186,82))
    vessel(ax,306,42,26,52,'line[1].buffer',vsub('buffer',f"\ninit {V['buffer']['initial_mass_kg']} kg\nfloor {zf(F['line1/buffer'])}"))
    bubble(ax,326,104,'LSH','>.68 m',(322,94));bubble(ax,338,112,'WT','τ0.2s',(330,94),field=False);bubble(ax,312,104,'LSL','<.015',(314,94))
    pipe(ax,[(332,48),(352,48)])
    ax.text(342,41.5,f"toReceiver Ø{P['toReceiver']['diameter_m']*1000:.0f} L{P['toReceiver']['length_m']} drop {-P['toReceiver']['rise_m']}",fontsize=4.2,ha='center',color=PROC)
    valve(ax,338,48,f"XV-{num('line1_to_receiver')}",interlock=lab('to_receiver'),il_xy=(344,64));flow_el(ax,347,48,'')
    vessel(ax,352,42,26,62,'line[1].receiver',vsub('receiver',f"\ninit {V['receiver']['initial_mass_kg']} kg\nfloor {zf(F['line1/receiver'])}"))
    bubble(ax,358,114,'LSH','>.85 m',(358,104));bubble(ax,371,116,'WT','τ0.2s',(370,104),field=False)
    bubble(ax,342,84,'LSL','<.015',(352,70));revmark(ax,342,92,'B')
    # filling heads (CPSWetThermal.FillingLine): receiver → dosing valve → retained hose dropping fillDrop → package
    pipe(ax,[(378,46),(384,46)],arrow=False);ax.plot([384,384],[46,150],c=PROC,lw=1.4)
    for yy,h in [(150,'A'),(112,'B')]:
        pipe(ax,[(384,yy),(406,yy),(406,yy-9)]);valve(ax,391,yy,f"XV-{num('line1_fill_'+h.lower())}",interlock=lab('fill_'+h.lower()),il_xy=(392,yy-9))
        flow_el(ax,400,yy,'');ax.add_patch(Polygon([(403.8,yy-9),(408.2,yy-9),(406,yy-12)],fc=PROC))
        ax.add_patch(Rectangle((401.5,yy-19),9,6,fc='white',ec=INK,lw=.8));ax.text(406,yy-16,'pkg',fontsize=3.6,ha='center',va='center')
        ax.text(395,yy+15,f'fill{h} (head 1{h})',fontsize=4.5,ha='center',weight='bold')
    fa='line[1].fillA.'
    ax.text(395,90,f"fillA/B: Ø{P['fillA']['diameter_m']*1000:.0f} L{P['fillA']['length_m']}",fontsize=4.2,ha='center',color=PROC)
    ax.text(395,86.8,f"drop {par['line[1].fillDrop']:g} m, {par['line[1].fillFlow']:g} kg/s nom.",fontsize=4.2,ha='center',color=PROC)
    ax.text(395,83.6,f"τ {par[fa+'drive.tau']:g} s, check valve",fontsize=4.2,ha='center',color=PROC)
    ax.text(395,80.4,'FQ: fillA/B.transferredMass',fontsize=4.2,ha='center',color=SIG);revmark(ax,407,172,'B')
    note_block(ax,226,268,'Notes',['1  XV-n: on/off command n of the native receipt (applied[n]); C-n: pump/heater command. Line[2]: sheet 07.',
        f"   Line valves: first order, τ {par['line[1].waterFeed.drive.tau']:g} s, rate {par['line[1].waterFeed.drive.rate']:g}/s; XV-5i: τ {par[iso+'drive.tau']:g} s, rate {par[iso+'drive.rate']:g}/s.",
        '2  ◇ I-n: local plant protection forcing the valve closed (matrix on sheet 07). H-fix items in red.',
        '3  FE / FQ: metered pipe (transferred mass and tracer integrated; fill FQ is a public channel).','4  Bubbles with a bar = public instrument read by the controller; plain = local switch.',
        f"5  Cascade (layout frame): mix {zf(F['line1/mix1'])} → reactor {zf(F['line1/reactor'])} → buffer {zf(F['line1/buffer'])} → receiver {zf(F['line1/receiver'])}",
        f"   → nozzle {zf(lay['fillers']['line1/fillA']['nozzle'][2])}; waste {zf(F['line1/waste'])}. Drops as declared in the model; absolute heights from build.py.",
        '6  Smooth check valves at the check sites of the source/line hardware are not drawn individually.',
        '7  XV-5i has no position in the 3D layout (build.py places no element for it); location here is schematic.'],size=4.9)


def sheet_utilities_b(S,g,spec,lay):
    ax=S.new('P&ID — utilities and jackets','P&ID — hot/cold utility skids and the jacket branches of both reactors')
    U=g['utilities'];R=spec['receipt'];num=lambda k:R[k].split('[')[1].rstrip(']');F=floors_b(lay)
    for c,(y0,col,band) in {'hot':(176,HOT,plc.HOT_RESERVOIR_K),'cold':(62,COLD,plc.COLD_RESERVOIR_K)}.items():
        u=U[c];vessel(ax,24,y0,40,60,f'{c}.reservoir',f"A {u['reservoir']['cross_area_m2']} m²  H {u['reservoir']['height_m']} m\ninit {u['reservoir']['initial_mass_kg']} kg water\nfloor {zf(F[c+'/reservoir'])}",ec=col)
        ax.add_patch(Rectangle((30,y0+4),28,5,fc=col,alpha=.35,ec=col));ax.text(44,y0+6.5,f"{'heater' if c=='hot' else 'chiller'} {u['maximum_power_W']/1000:.0f} kW  C-{num(c+'_source')}",fontsize=4.6,ha='center')
        bubble(ax,76,y0+52,'TT',f'{c} T',(64,y0+48),field=False)
        ax.text(68,y0+38,f"PLC thermostat {band[0]-273.15:.0f}–{band[1]-273.15:.0f} °C\n(hysteresis on C-{num(c+'_source')})",fontsize=5.2,color=col,va='center')
        pipe(ax,[(64,y0+12),(86,y0+12)],c=col);pump(ax,90,y0+12,f'{c}/pump',sub=f"C-{num(c+'_pump')} speed")
        pipe(ax,[(95,y0+12),(130,y0+12)],c=col,arrow=False,label=f"supply Ø{u['supply']['diameter_m']*1000:.0f} L{u['supply']['length_m']}",lpos=(112,y0+16))
        yr=y0+66 if c=='hot' else y0-4
        yb=y0-4 if c=='hot' else y0+62  # line[2] branch routed clear of jacket[1], on the side away from the return
        for i,jx in enumerate([170,262],1):
            pipe(ax,[(130,y0+12),(jx,y0+12)] if i==1 else [(130,y0+12),(130,yb),(246,yb),(246,y0+12),(jx,y0+12)],c=col)
            ax.add_patch(Circle((130,y0+12),1.3,fc=col,ec=col))
            valve(ax,jx-18 if i==1 else jx-8,y0+12,f"XV-{num(f'line{i}_{c}_jacket')}")
            ax.add_patch(Rectangle((jx,y0+2),36,52,fill=False,ec=col,lw=1.2,ls='--'));vessel(ax,jx+6,y0+6,24,44,'reactor',f'line[{i}]')
            ax.text(jx+18,y0+57,f"{c} jacket[{i}]  V {u['jacket_volume_m3']*1000:.1f} L",fontsize=4.8,ha='center',color=col)
            pipe(ax,[(jx+36,y0+44),(jx+44,y0+44),(jx+44,yr)],c=col,arrow=False)
        pipe(ax,[(306,yr),(44,yr),(44,y0+60 if c=='hot' else y0)],c=col,
             label=f"returns[1], returns[2] Ø{u['returns']['diameter_m']*1000:.0f} L{u['returns']['length_m']} each (drawn joined)",lpos=(150,yr+3 if c=='hot' else yr-3))
        ax.add_patch(Circle((214,yr),1.3,fc=col,ec=col))
    revmark(ax,300,215,'B');revmark(ax,300,101,'B')
    note_block(ax,318,250,'Notes',['1  Utility water: constant-property',
        '   CPSProcess.Water (declared after B1 v3).','2  Both jacket branches are identical in the',
        '   init XML (jacket V, returns L and Ø).','3  Split-range hold: hot jacket opens below',
        '   sp − 0.5 K, cold above sp + 0.5 K.','4  CIP rinse 1 is heated through the hot',
        '   jacket to ≥ 45 °C (sheet 07).','5  Shared skids: in C3 both reactors drew up',
        '   to 13.4 kW from the 9 kW heater (rev A',"   note; not re-measured on this plant).",
        '6  Rev B draws the line[2] branch (XV-21/22)','   in full instead of as a dashed stub.'],size=5.0)


def sheet_schedule_b(S,g,lay,src):
    ax=S.new('Equipment, piping and valve schedule','Equipment, piping and valve schedule (values from the compiled dual H-fix model)')
    L=g['line']['1'];F=floors_b(lay);par=src['par']
    func={'mix1':'mixing tank 1 (water side)','mix2':'mixing tank 2 (stock side)','reactor':'jacketed batch reactor','buffer':'product buffer',
          'receiver':'product receiver (filling heads)','waste':'CIP waste tank'}
    rows=[]
    for s in ('water','stock'):
        v=g['supplies'][s]['raw'];rows.append((f'{s}/raw',f'{s} supply tank (shared)',v['cross_area_m2'],f"{2*math.sqrt(v['cross_area_m2']/math.pi):.3f}",v['height_m'],f"{v['cross_area_m2']*v['height_m']*1000:.0f}",v['initial_mass_kg'],zf(F[f'{s}/raw'])))
    for n,v in L['vessels'].items():
        rows.append((f'line[1|2].{n}',func[n],v['cross_area_m2'],f"{2*math.sqrt(v['cross_area_m2']/math.pi):.3f}",v['height_m'],f"{v['cross_area_m2']*v['height_m']*1000:.0f}",fmt(v['initial_mass_kg']) if v['initial_mass_kg'] is not None else '1 (heel)',zf(F[f'line1/{n}'])))
    for c,u in g['utilities'].items():
        v=u['reservoir'];rows.append((f'{c}.reservoir',f"{c} utility reservoir, {u['maximum_power_W']/1000:.0f} kW",v['cross_area_m2'],f"{2*math.sqrt(v['cross_area_m2']/math.pi):.3f}",v['height_m'],f"{v['cross_area_m2']*v['height_m']*1000:.0f}",v['initial_mass_kg'],zf(F[f'{c}/reservoir'])))
    y=table(ax,14,272,['Tag (model name)','Function','Area m²','Eq. Ø m','Height m','Volume L','Initial kg','Floor m'],rows,[40,60,16,16,17,17,18,16],size=6.0,rh=6.6)
    pumps=[(f'{s}/pump','supply pump (shared)',g['supplies'][s]['pump']['nominal_volume_flow_m3_s']*1000,g['supplies'][s]['pump']['shutoff_head_m'],g['supplies'][s]['pump']['fluid_volume_m3']*1000) for s in ('water','stock')]
    rp=L['recirculation_pump'];pumps.append(('line[1|2].recirculation','mix recirculation pump',rp['nominal_volume_flow_m3_s']*1000,rp['shutoff_head_m'],rp['fluid_volume_m3']*1000))
    y=table(ax,14,y-6,['Pump','Function','Nominal L/s','Shut-off head m','Fluid vol L'],[(a,b,f'{c:.3f}',d,f'{e:.2f}') for a,b,c,d,e in pumps],[40,60,24,28,22],size=6.0,rh=6.6)
    fl=lay['fillers']['line1/fillA']
    ax.text(14,y-5,f"Jackets: height {g['jacket_height_m']} m; hot/cold jacket volume {g['utilities']['hot']['jacket_volume_m3']*1000:.1f} L per reactor. Filling: nozzle {zf(fl['nozzle'][2])}, package {fl['package_size_m']} m on floor {zf(fl['package_floor_z'])}.",fontsize=5.0)
    vt={'waterFeed':'XV-3/9','stockFeed':'XV-4/10','toReactor':'XV-6/12','toBuffer':'XV-7/13','toReceiver':'XV-8/14','toWaste':'XV-23/24',
        'fillA':'XV-25/26','fillB':'XV-27/28','recirculationIsolation':'XV-5i/11i (C-5/11)'}
    vrows=[]
    for v,t in vt.items():
        q=f'line[1].{v}.';vrows.append((f'line[1|2].{v}',t,f"{par[q+'nominalFlow']:g}",f"{par[q+'nominalDrop']:g}",f"{par[q+'drive.tau']:g}",f"{par[q+'drive.rate']:g}",'yes' if par[q+'valve.checkValve'] else '—'))
    yv=table(ax,14,y-12,['Valve (model name)','Command','Nom. kg/s','Nom. Δp Pa','τ s','Rate 1/s','Check'],vrows,[52,30,18,20,12,16,13],size=5.6,rh=6.2)
    revmark(ax,182,y-18,'B')
    ax.text(14,yv-5,'Valve parameters read from the init XML of the dual H-fix build; line[2] equals line[1]. The isolating valve is the only new',fontsize=5.0)
    ax.text(14,yv-9,'process valve of rev B; it opens and closes with the recirculation command (C-5 / C-11) and has no command of its own.',fontsize=5.0)
    ends={'waterFeed':'water node → mix1','stockFeed':'stock node → mix2','toReactor':'mix2 → reactor','toBuffer':'reactor → buffer','toReceiver':'buffer → receiver',
          'circulation':'recirc. pump → XV-5i → mix2','equalizer':'mix2 ↔ mix1','suction':'mix1 → recirc. pump','toWaste':'reactor → waste',
          'fillA':'receiver → package A','fillB':'receiver → package B'}
    prow=[]
    for s in ('water','stock'):
        for n,e in [('suction','raw → pump'),('header','pump → node'),('bypass','node → raw')]:
            p=g['supplies'][s][n];prow.append((f'{s}/{n}',e,p['length_m'],f"{p['diameter_m']*1000:.0f}",p.get('rise_m',0.),'—'))
    for n,p in L['pipes'].items():prow.append((f'line[1|2].{n}',ends[n],p['length_m'],f"{p['diameter_m']*1000:.0f}",p['rise_m'],'yes' if p['metered'] else '—'))
    for c,u in g['utilities'].items():
        for n,e in [('supply','pump → jacket[i]'),('returns','jacket[i] → reservoir')]:
            p=u[n];prow.append((f'{c}.{n}',e,p['length_m'],f"{p['diameter_m']*1000:.0f}",p['rise_m'],'—'))
    table(ax,236,272,['Pipe (model name)','From → to','Length m','DN mm','Rise m','Metered'],prow,[38,46,15,12,14,13],size=5.4,rh=6.2)


def sheet_io_b(S,g,spec,src):
    ax=S.new('I/O list, interlocks, set points','Control I/O list (dual H-fix plant), instruments, interlock matrix and controller set points')
    R=spec['receipt'];n=lambda k:R[k].split('[')[1].rstrip(']')
    base=[]
    for k in spec['payload']:
        b=k.split('_',1)[1] if k.startswith('line') else k
        if b not in base:base.append(b)
    rows=[]
    for b in base:
        shared=b in spec['payload']
        rows.append((b,n(b) if shared else n('line1_'+b),'shared' if shared else n('line2_'+b),CMD_TEXT_B.get(b,b),'0–1' if 'pump' in b else '0/1'))
    y=table(ax,14,272,['Command','line[1] / shared','line[2]','Meaning','Range'],rows,[22,22,14,82,10],size=5.0,rh=5.0)
    ax.text(14,y-4,f"{len(spec['payload'])} commands; number = applied[n] of the receipt. Transaction: epoch '{R['epoch']}', consume time '{R['time']}', rejects '{R['reject_count']}'.",fontsize=4.8)
    ax.text(14,y-8,'Tick 0.1 s; a change is consumed on its tick, observed 0.1 s later. Order from line_channels.thermal_line_spec(2, cip, filling, SLT-HFIX).',fontsize=4.8)
    revmark(ax,170,y-2,'B')
    lag={'measuredMixMass':'τ 0.2 s','measuredReactorMass':'τ 0.2 s','measuredBufferMass':'τ 0.2 s','measuredFraction1':'τ 0.5 s',
         'measuredReceiverMass':'τ 0.2 s','transferredMass':'integrated','measuredReactorTemperature':'τ 1 s'}
    inst=[('line[i].measuredMixMass','WT mix1 + mix2 mass'),('line[i].measuredReactorMass','WT reactor mass'),('line[i].measuredBufferMass','WT buffer mass'),
          ('line[i].measuredFraction1/2','AT mix tracer fractions'),('line[i].measuredReceiverMass','WT receiver mass'),
          ('line[i].fillA/fillB.transferredMass','FQ dosed mass per head'),('measuredReactorTemperature[i]','TT reactor temperature')]
    for a,_ in inst:
        probe=a.replace('[i]','[1]').replace('1/2','1').replace('fillA/fillB','fillA')
        if probe not in src['public']:raise ValueError(f'{probe} is not a public channel of the contract')
    irows=[(a,b,next(v for k,v in lag.items() if k in a.replace('1/2','1'))) for a,b in inst]+[('hot/cold.reservoirTemperature','TT utility reservoir','instant')]
    y2=table(ax,14,y-13,['Public channel (controller input), i = 1, 2','Instrument','Lag'],irows,[62,50,18],size=5.0,rh=5.0)
    ax.text(14,y2-4,f"{len(src['public'])} public line channels in the contract, plus the utility reservoir fields; {len(spec['read_channels'])} recorded read channels (truth + public).",fontsize=4.8)
    ax.text(14,y2-8,'Receiver mass and the filling FQ channels are new in rev B (filling plant).',fontsize=4.8)
    ab={'water_inlet':'water','stock_inlet':'stock','recirculate':'recirc','to_reactor':'→reac','to_buffer':'→buf','to_receiver':'→rec','to_waste':'→waste','fill_a':'fillA','fill_b':'fillB'}
    irows=[(i,sw,th,*['●' if v in cs else '' for v in VALVES_B]) for i,sw,th,cs in INTERLOCKS_B]
    y3=table(ax,180,272,['ID','Switch','Condition',*ab.values()],irows,[9,30,62,10,10,10,10,9,9,11,9,9],size=4.6,rh=5.2)
    ax.text(180,y3-4.5,'● forces the effective command to 0 while true (CPSNativeLine.CommandedLine with the CPSWetHFix flags; CPSWetThermal',fontsize=4.7)
    ax.text(180,y3-8,'ProductionLine and FillingLine). Rev B: I-1 latched and also stops recirculation (HF2); I-4 latched on the mean mix level (HF1);',fontsize=4.7)
    ax.text(180,y3-11.5,'I-11 new (filling heads). Cutting recirculation also closes the isolating valve XV-5i, which follows the same command.',fontsize=4.7);revmark(ax,176,y3+3,'B')
    rec=[(k,r['batch_kg'],r['stock_share'],f"{r['setpoint_K']-273.15:.0f}",r['hold_s'],f"{r['release_K']-273.15:.0f}") for k,r in plc.RECIPES.items()]
    y4=table(ax,180,y3-17,['Recipe','Batch kg','Stock share','Hold °C','Hold s','Release ≤ °C'],rec,[18,18,20,18,16,22],size=5.2)
    note_block(ax,180,y4-5,'Soft-PLC sequence and constants (sim/materialflow/recipe_plc.py)',[
        'Per line: wait → water → stock → mix → transfer → heat → hold → cool → release → done; programs such as R1,CIP,R2 run without state reset.',
        f'Mix ≥ {plc.MIX_MIN_S:.0f} s and |f1 − f2| ≤ {plc.MIX_FRACTION_GAP:g}; transfer to the {plc.TRANSFER_HEEL_KG} kg mix heel; stall close after {plc.TRANSFER_STALL_S:.0f} s.',
        f'Heat to sp − {plc.HEAT_ANTICIPATION_K} K, split-range hold ±{plc.HOLD_BAND_K} K (counted within ±1 K); release stops at {plc.RELEASE_HEEL_KG} kg reactor heel.',
        f'Buffer working inventory {plc.BUFFER_WORKING_KG} kg; buffer → receiver from {plc.DISCHARGE_START_KG} kg; stall test {plc.DISCHARGE_STALL_S:.0f} s only while not fed.',
        f'CIP: {plc.CIP_RINSES} rinses × {plc.CIP_RINSE_KG} kg water; rinse 1 ≥ {plc.CIP_TEMPERATURE_K-273.15:.0f} °C circulated {plc.CIP_CIRCULATE_S:.0f} s; each drained to {plc.CIP_DRAIN_HEEL_KG} kg.',
        f'Hot skid {plc.HOT_RESERVOIR_K[0]-273.15:.0f}–{plc.HOT_RESERVOIR_K[1]-273.15:.0f} °C, cold skid {plc.COLD_RESERVOIR_K[0]-273.15:.0f}–{plc.COLD_RESERVOIR_K[1]-273.15:.0f} °C (hysteresis).',
        'Filling heads are opened by the dry cell dosing requests (C2 request/grant); Gate C used heads 1A and 2B only.'],size=4.8)


def sheet_arch_b(S):
    ax=S.new('Control and simulation architecture','Control and simulation architecture with qualification status (rev B)')
    b=lambda x,y,w,h,t,st:box(ax,x,y,w,h,t,st,5.4,pal=STATUS_B)
    b(16,206,96,40,'Wet controller\nPython recipe soft-PLC (RQ-HFIX on this plant)\nor OpenPLC PlantControl W_ program,\nport 15206 (C1–C3, Gate C on SLM-2b)','pred')
    b(134,206,92,40,'NativeIOOwner\nepoch / receipt transactions\nstage → consume on tick → receipt\npublic subset; refuses a foreign model','passed')
    b(248,206,104,40,f'OpenModelica native plant\n{MODEL_B}\nDASSL, 0.1 s tick\nlocal protection I-1…I-11 inside','passed')
    for a,c in [((112,232),(134,232)),((226,232),(248,232))]:arrow(ax,a,c)
    for a,c in [((134,218),(112,218)),((248,218),(226,218))]:arrow(ax,a,c,SIG)
    ax.text(123,236,'commands',fontsize=5,ha='center');ax.text(123,214,'public',fontsize=5,ha='center')
    ax.text(237,236,'requested[]',fontsize=5,ha='center');ax.text(237,214,'applied[]',fontsize=5,ha='center')
    b(248,130,104,46,'Isaac Sim 6.2 dry cell (PhysX)\nconveyors, filler nests, capper, WEIGH,\nQ502, trays, outbound dock, boundary sink\none clock: wet tick 0.1 s = 12 frames\nat 1/120 s (C1)','passed')
    arrow(ax,(300,206),(300,176),DRY);ax.text(303,191,'filling: package fill mass from\nthe actual receiver inventory',fontsize=4.6,va='center',color=DRY)
    b(16,130,96,46,'Dry cell controller\nIEC PLC cell supervisor (R2–R4)\nS0-6P: FAULT_HELD reconciliation\n(Python decides, PLC applies)','passed')
    b(134,130,92,46,'ROS 2 Jazzy + external ros2_control\nUR10 JointTrajectoryController (R1)\nZenoh 7472, ROS domain 72','passed')
    for a,c in [((112,153),(134,153)),((226,153),(248,153))]:arrow(ax,a,c,DRY)
    b(362,130,46,46,'Python cell\ncontrol path\n(S0-1N, S0-2N\nevidence runs)','passed');arrow(ax,(362,153),(352,153),DRY,'--')
    b(16,66,96,34,'Recording\npublic stream, native result,\ntransactions, Isaac contact/zone logs','passed')
    b(134,66,92,34,'Independent readers\npreregistered; failures kept with\ndeclared revisions (tiered acceptance)','passed')
    b(248,66,104,34,'Blender 5.2 3D build + replay\n(read-only; dual H-fix layout = sheet 05)','passed')
    b(362,66,46,34,'Detector, threat\nand evaluator\ninterfaces [G6]','planned')
    arrow(ax,(64,130),(64,100),SIG);arrow(ax,(112,83),(134,83),SIG);arrow(ax,(226,83),(248,83),SIG)
    note_block(ax,16,272,'Principles',['The controller never sees truth channels; protection cannot be bypassed; visuals never feed back into physics.',
        'Every gate: preregistration → fresh run → independent reader → report; failures are kept beside their declared revisions.'],size=5.8)
    note_block(ax,16,56,'Not yet run on the rev-B (H-fix) plant',['PLC wet gates (P1/P2, CL1/CL2) and Isaac / ROS 2 coupling (WET_HFIX_REQUALIFY, Scope).',
        'The wet → dry coupling therefore stands on Gate C (SLM-2b plant, 19 Nov).'],size=5.0)


def sheet_dry_b(S,cfg):
    ax=S.new('Dry cell plan','Dry cell — lanes, UR10, Q502, trays, outbound dock and boundary sink (plan, to scale 1:40)',scale='SCALE 1:40 (A3)')
    mc,_=cfg['material_chain_v2'];o,_=cfg['outbound_receiving_v4'];q,_=cfg['q502_retention_v9'];dr,_=cfg['drop_recovery_v2'];rt,_=cfg['robot_transfer_v2']
    ru,_=cfg['robot_unloading_v3'];cap,_=cfg['capping_commissioning_v3'];bg,_=cfg['body_gripper_v4'];hl,_=cfg['grip_hold_lock_v2'];rp,_=cfg['reference_package_v3']
    pc,_=cfg['robot_packaging_commissioning_v3'];nl,_=cfg['robot_packaging_native_line_dual_v1']
    k=25.;ox=18+0.95*k;oy=60+1.40*k;P=lambda x,y:(ox+x*k,oy+y*k)
    def rect(x0,y0,x1,y1,**kw):
        (a,b),(c,d)=P(min(x0,x1),min(y0,y1)),P(max(x0,x1),max(y0,y1));ax.add_patch(Rectangle((a,b),c-a,d-b,**kw))
    for L in mc['lanes']:
        y=L['y_m'];w=L['segments'][0]['width_m']/2
        for s in L['segments']:
            x0,x1=s['out_port'][0],s['in_port'][0];rect(x0,y-w,x1,y+w,fc='#e8eef7',ec=DRY,lw=.7)
            cx,cy=P((x0+x1)/2,y);ax.text(cx,cy,s['id'].split('_')[0],fontsize=3.4 if x1-x0<.45 else 3.9,ha='center',va='center',rotation=90 if x1-x0<.45 else 0)
        es=L['external_source']['support_extent_x_m'];rect(es[0],y-w,es[1],y+w,fc='#fff1cc',ec='#b7791f',lw=.7)
        cx,cy=P(sum(es)/2,y);ax.text(cx,cy,'EXT',fontsize=3.4,ha='center',va='center',rotation=90)
        rect(es[1],y-w,es[1]+.8,y+w,fill=False,ec='#888888',lw=.6,ls='--');cx,cy=P(es[1]+.4,y);ax.text(cx,cy,'STAGE…',fontsize=3.6,ha='center',va='center',color='#666666')
        a=L['lid_supply']['anchor_cell_m'];rect(a[0]-.08,a[1]-.08,a[0]+.08,a[1]+.08,fc='white',ec=INK,lw=.6)
        cx,cy=P(a[0]+.12,a[1]);ax.text(cx,cy,f"lid magazine {L['id']} ({cap['lids_per_lane']} lids)",fontsize=3.8,va='center')
        ax.text(P(es[1]+.85,y)[0],P(0,y)[1],f"lane {L['id']}  y {y:+.2f}",fontsize=4.2,va='center',weight='bold',color=DRY)
    heads=nl['native_line']['lane_heads']
    for L in mc['lanes']:
        fs=next(s for s in L['segments'] if s['id'].startswith('FILL'));x,y=fs['stop_at_cell_m'][0],L['y_m'];h=heads[L['id']]
        cx,cy=P(x,y);ax.add_patch(Polygon([(cx-1.6,cy+3.6),(cx+1.6,cy+3.6),(cx,cy+1.4)],fc=PROC,zorder=4))
        ty=P(0,y+.21)[1] if L['id']=='A' else P(0,y-.21)[1]
        ax.text(cx,ty,f"head {h[0]}{h[1]} = line[{h[0]}].fill{h[1]}",fontsize=3.9,ha='center',va='center',color=PROC)
    ex=mc['lanes'][0]['external_source']['factory_entry_plane_x_m']
    ax.plot(*zip(P(ex,-1.0),P(ex,0.15)),c=INK,lw=.6,ls='-.');ax.text(*P(ex+.03,-1.02),f'entry plane x {ex:g}',fontsize=3.8,va='top')
    bx,by=P(*mc['robot']['base_cell_m'][:2]);ax.add_patch(Circle((bx,by),.11*k,fc='#dddddd',ec=INK,lw=.9));ax.text(bx,by,'R501',fontsize=4.0,ha='center',va='center',weight='bold')
    ax.text(bx-3.5,by-1,'UR10 base\n(0, 0)',fontsize=3.8,ha='right',va='center')
    for L,pp in rt['pickup_centers_m'].items():
        cx,cy=P(*pp[:2]);ax.plot([cx-1.5,cx+1.5],[cy,cy],c=HOT,lw=.7);ax.plot([cx,cx],[cy-1.5,cy+1.5],c=HOT,lw=.7)
    qc=rt['q502_body_center_m'];av=rt['q502_acceptance_volume_m'];rect(qc[0]-av[0]/2,qc[1]-av[1]/2,qc[0]+av[0]/2,qc[1]+av[1]/2,fc='#d5f0d5',ec='#2e7d32',lw=.9)
    cx,cy=P(*qc[:2]);ax.text(cx,cy,'Q502',fontsize=4.0,ha='center',va='center',weight='bold')
    sc=(qc[0],qc[1]+q['gantry_home_y_offset_m']);so=q['scrap_outer_size_m'];rect(sc[0]-so[0]/2,sc[1]-so[1]/2,sc[0]+so[0]/2,sc[1]+so[1]/2,fc='#f6e3e3',ec=HOT,lw=.8)
    cx,cy=P(sc[0]+so[0]/2+.03,sc[1]);ax.text(cx,cy,f"scrap tray ({q['scrap_capacity_lids']} lids)",fontsize=3.8,va='center')
    t=dr['drop_tray'];rect(*t['inner_min_xy_m'],*t['inner_max_xy_m'],fill=False,ec='#b7791f',lw=.9,ls='--',hatch='////')
    cx,cy=P(t['inner_max_xy_m'][0]+.03,t['inner_max_xy_m'][1]-.06);ax.text(cx,cy,'drop tray (under the\npick → Q502 carry)',fontsize=3.8,va='center',color='#b7791f')
    lengths=o['internal_zone_lengths_m']+[o['zone_length_m']]*(1+o['external_storage_slots_per_route']);hw=o['transport_width_m']/2
    for r,spec in o['routes'].items():
        x=spec['world_x_m'];y0=o['entry_y0_m']
        for i,l in enumerate(lengths):
            last=i==len(lengths)-1
            rect(x-hw,y0,x+hw,y0+l,fc='#f6e3e3' if last else ('#e8eef7' if y0<o['supported_export_plane_y_m']-1e-9 else '#eef5ea'),ec=DRY,lw=.6,hatch='xxx' if last else None)
            cx,cy=P(x,y0+l/2);ax.text(cx,cy,f'{i:02d}',fontsize=3.6,ha='center',va='center');y0+=l
        cx,cy=P(x,y0+.1);ax.text(cx,cy,r,fontsize=4.4,ha='center',weight='bold',color=DRY)
    ey=o['supported_export_plane_y_m'];ax.plot(*zip(P(-.85,ey),P(.45,ey)),c=INK,lw=.6,ls='-.');ax.text(*P(.48,ey),f'export plane y {ey:g} (factory boundary)',fontsize=3.8,va='center')
    top=o['entry_y0_m']+sum(lengths)
    cx,cy=P(.3,top-.3);ax.text(cx,cy,f"boundary sink: zone 07 of each route;\nrest {o['boundary_collection']['rest_s']:g} s → collected, recorded shipped",fontsize=3.9,va='center',color=HOT)
    ax.annotate('',xy=P(.3,4.6),xytext=P(.3,3.3),arrowprops=dict(arrowstyle='-|>',color=DRY,lw=.7));ax.text(*P(.36,3.95),f"≤ {o['speed_limit_m_s']:g} m/s",fontsize=3.8,va='center',color=DRY)
    ax.text(*P(.3,1.5),'internal zones 00–02\n03 export receiver\n04–07 external storage',fontsize=3.8,va='center',color=DRY)
    ax.annotate('',xy=(22,250),xytext=(34,250),arrowprops=dict(arrowstyle='<-',lw=.7));ax.text(35,250,'+x',fontsize=5,va='center')
    ax.annotate('',xy=(22,250),xytext=(22,262),arrowprops=dict(arrowstyle='<-',lw=.7));ax.text(22,264,'+y',fontsize=5,ha='center')
    x0,y0=P(2.2,4.8);ax.plot([x0,x0+k],[y0,y0],c=INK,lw=1.2);ax.plot([x0,x0],[y0-1,y0+1],c=INK,lw=.6);ax.plot([x0+k,x0+k],[y0-1,y0+1],c=INK,lw=.6)
    ax.text(x0+k/2,y0+2.5,'1 m',fontsize=4.5,ha='center')
    ax.text(16,272,'PLAN (Isaac Sim cell frame, world x / y in m; robot base at the origin)',fontsize=7,weight='bold')
    rows=[('Lanes A / B',f"y {mc['lanes'][0]['y_m']:+g} / {mc['lanes'][1]['y_m']:+g} m, width {mc['lanes'][0]['segments'][0]['width_m']:g} m",'material_chain_v2'),
          ('Lane stations','EXT 4.40–4.70, IN, FILL, CAP, WEIGH, ACC1, ACC2, PICK → 0.45','material_chain_v2; dry_chain.py'),
          ('Commissioning stock',f"{pc['bodies_per_lane']} bodies/lane staged; {pc['initial_accepted_buffer_kg_per_lane']:g} kg prepared fluid/lane",'robot_packaging_commissioning_v3'),
          ('Package',f"body {rp['body_size_m']} m, sealed gross {rp['nominal_sealed_gross_kg']:.3f} kg",'reference_package_v3'),
          ('Wet → lane heads',f"A ← line[{heads['A'][0]}] head {heads['A'][1]}, B ← line[{heads['B'][0]}] head {heads['B'][1]} (Gate C)",'robot_packaging_native_line_dual_v1'),
          ('Capping',f"{cap['lids_per_lane']} lids/lane; fastener break {cap['fastener_break_N']:g} N (weak {cap['weak_fastener_break_N']:g} N)",'capping_commissioning_v3'),
          ('Pickups A / B',f"{rt['pickup_centers_m']['A'][:2]} / {rt['pickup_centers_m']['B'][:2]}, z {rt['pickup_centers_m']['A'][2]:g}",'robot_transfer_v2'),
          ('Gripper',f"ledge grip, jaw limit {bg['jaw_force_limit_N']:g} N; hold lock ≤ {hl['lock_force_limit_N']:g} N, preload {hl['preload_N']:g} N",'body_gripper_v4; grip_hold_lock_v2'),
          ('Q502 body centre',f"{qc[:2]}, z {qc[2]:g}; receipt deadline {rt['q502_receipt_deadline_s']:g} s",'robot_transfer_v2'),
          ('Q502 proof',f"{q['proof_force_N']:g} ± {q['proof_force_tolerance_N']:g} N, {q['proof_hold_s']:g} s, ≤ {q['maximum_relative_displacement_m']*1000:g} mm",'q502_retention_v9'),
          ('Scrap tray',f"{so[0]:g} × {so[1]:g} m, floor z {q['scrap_floor_z_m']:g}, {q['scrap_capacity_lids']} lids, Q502 + {q['gantry_home_y_offset_m']:g} m in y",'q502_retention_v9; native_q502.py'),
          ('Drop tray',f"x {t['inner_min_xy_m'][0]:g}–{t['inner_max_xy_m'][0]:g}, y {t['inner_min_xy_m'][1]:g}–{t['inner_max_xy_m'][1]:g}; floor {t['floor_top_z_m']:g}, rim {t['floor_top_z_m']+t['wall_height_m']:g} m",'drop_recovery_v2'),
          ('Drop detection',f"grip load < {dr['detection']['grip_loss_weight_fraction']:g} W for {dr['detection']['grip_loss_stability_s']:g} s; locate ≤ {dr['tray_receipt']['locate_deadline_after_detection_s']:g} s",'drop_recovery_v2'),
          ('Routes GOOD / REJECT',f"x {o['routes']['GOOD']['world_x_m']:g} / {o['routes']['REJECT']['world_x_m']:g}; deck z {o['deck_z_m']:g}; ≤ {o['speed_limit_m_s']:g} m/s",'outbound_receiving_v4'),
          ('Route zones',f"00–02: {', '.join(f'{x:g}' for x in o['internal_zone_lengths_m'])} m; 03 receiver, 04–07 storage, {o['zone_length_m']:g} m",'outbound_receiving_v4; receiving.py'),
          ('Boundary sink',f"zone 07, rest {o['boundary_collection']['rest_s']:g} s; nothing removed earlier",'outbound_receiving_v4'),
          ('dock_full',f"retry every {ru['dock_full_retry_s']:g} s; fault after {ru['dock_full_max_hold_s']:g} s refused",'robot_unloading_v3')]
    yt=table(ax,206,272,['Item','Value','Source (configs/design/ unless .py)'],rows,[28,112,62],size=4.4,rh=5.4)
    note_block(ax,206,yt-4,'Sequence (one body)',[
        '1  Empty body admitted at EXT (x 4.40) from staging; stops at IN, then at the FILL nest.',
        f"2  FILL: the lane's head doses from the receiver to the {pc['target_contents_kg']:g} kg target (I-11 receiverLow stops it).",
        '3  CAP: a lid from the finite magazine is seated and pressed; WEIGH checks the gross mass.',
        '4  ACC1/ACC2 accumulate; PICK presents the body. R501 ledge-grips it, carries it over the',
        '   drop tray and sets it on Q502 (a dropped body is caught in the tray and located).',
        '5  Q502 pulls the lid at the proof force; a loose lid goes to the scrap tray, the body to REJECT.',
        '6  R501 reserves the route and unloads Q502 onto zone 00; a dock_full refusal holds and retries.',
        '7  Zones convey across the export plane into the external dock; the body rests on zone 07',
        f"   for {o['boundary_collection']['rest_s']:g} s, is collected and recorded shipped (ID, tick, route).",
        'Evidence: S0-1N PASS (12 shipped, 6 per route) and S0-2N PASS on finite prepared fluid under',
        'Python cell control. Native wet-line filling fed this chain only in Gate C (SLM-2b plant, before',
        'HF1/HF2, without the boundary sink and the drop tray).'],size=4.6)
    revmark(ax,404,yt+2,'B')


def main_b(a,g,lay):
    spec,hw=thermal_line_spec(2,cip=True,filling=True,steady_local='SLT-HFIX')
    if spec['model']!=MODEL_B:raise ValueError(f"I/O contract model {spec['model']} is not {MODEL_B}")
    src=load_sources_b(g);src['public']=hw['public_controller_channels'];cfg=load_configs_b()
    meta={'id':'CPS-WL-DWG','rev':a.rev,'date':a.date or datetime.date.today().isoformat(),'geometry':rel(a.geometry),'geometry_sha':sha(a.geometry),
          'layout':rel(a.layout),'layout_sha':sha(a.layout),'xml_sha':g['source_xml_sha256'],'generator_sha':sha(__file__),
          'channels_sha':sha(ROOT/'sim/materialflow/line_channels.py'),'plc_sha':sha(ROOT/'sim/materialflow/recipe_plc.py'),
          'banner':'CPS whole-factory testbed — native wet line and dry cell','revmark':True}
    S=Sheets(a.output,meta)
    sheet_index_b(S,g,spec,src,cfg);sheet_bfd_b(S,g,cfg);sheet_pid_b(S,g,spec,lay,src);sheet_utilities_b(S,g,spec,lay)
    F=floors_b(lay);nz=lay['fillers']['line1/fillA']['nozzle'][2]
    def ga_extra(ax,P,E):
        for n,f in lay['fillers'].items():
            (cx,cy),(sx,sy,sz)=P(*f['package_center'][:2]),f['package_size_m'];m=P(1,0)[0]-P(0,0)[0]
            ax.add_patch(Rectangle((cx-sx*m/2,cy-sy*m/2),sx*m,sy*m,fc='white',ec=INK,lw=.6))
            ex,ez=E(f['nozzle'][0],f['package_floor_z']);ax.add_patch(Rectangle((ex-sx*m/2,ez),sx*m,sz*m,fc='white',ec=INK,lw=.6))
        x,_=P(lay['fillers']['line1/fillA']['package_center'][0],0);_,y=P(0,min(f['package_center'][1] for f in lay['fillers'].values()))
        ax.text(x,y-5,'packages under\nfilling heads 1A/1B',fontsize=4.2,ha='center',va='top')
        x,_=P(lay['fillers']['line2/fillA']['package_center'][0],0);ax.text(x,y-5,'packages under\nfilling heads 2A/2B',fontsize=4.2,ha='center',va='top')
    notes=['1  Generated by models/wetplant/build.py from the dual H-fix geometry: each pipe joins its ports with exactly its declared length and rise;',
        '   line[2] is line[1] mirrored in -x on the shared headers. A violated length or rise aborts the build.',
        f"2  Floors (layout frame): raw {zf(F['water/raw'])}, mix {zf(F['line1/mix1'])}, reactor {zf(F['line1/reactor'])}, buffer/waste {zf(F['line1/buffer'])}, receiver {zf(F['line1/receiver'])},",
        f"   utility skids {zf(F['hot/reservoir'])}; filling nozzle {zf(nz)} over packages on {zf(lay['fillers']['line1/fillA']['package_floor_z'])} (build.py display choice; declared drops kept).",
        '3  □ valve, ● pump, small rectangles = 1 kg packages. The isolating valve XV-5i (HF2) has no layout element; supports and access are not designed.']
    sh=lambda n:n.replace('line1/','L1 ').replace('line2/','L2 ').replace('/reservoir',' reservoir').replace('/raw',' raw')
    sheet_ga(S,lay,den=30,ex0=230,notes=notes,short=sh,extra=ga_extra)
    sheet_schedule_b(S,g,lay,src);sheet_io_b(S,g,spec,src);sheet_arch_b(S);sheet_dry_b(S,cfg)
    pdf=S.save()
    man={**{k:v for k,v in meta.items() if k not in ('banner','revmark')},'model':MODEL_B,'model_build':rel(src['manifest'].parent),
         'build_manifest_sha':src['manifest_sha'],'init_xml':rel(src['xml']),'model_sources':src['mo'],'model_sources_differ':src['mo_differ'],
         'asserted_source_snippets':len(SNIPPETS_B),'configs':{f'configs/design/{n}.json':h for n,(_,h) in cfg.items()},
         'python':sys.version.split()[0],'matplotlib':matplotlib.__version__,'sheets':[t for _,t in S.pages],'pngs':S.png_names,'pdf':pdf.name}
    (a.output/f"{meta['id']}_rev{a.rev}.manifest.json").write_text(json.dumps(man,indent=2)+'\n');print(pdf)


def main():
    p=argparse.ArgumentParser();p.add_argument('--geometry',type=Path,required=True);p.add_argument('--layout',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--rev',default='A',choices=['A','B'])
    p.add_argument('--date',default=None,help='issue date printed on the sheets (default: today)');a=p.parse_args()
    g=json.loads(a.geometry.read_text());lay=json.loads(a.layout.read_text())
    if lay['geometry_source_xml_sha256']!=g['source_xml_sha256']:raise ValueError('layout was built from a different model')
    a.output.mkdir(parents=True,exist_ok=True)
    if a.rev=='B':return main_b(a,g,lay)
    spec,_=thermal_line_spec(len(g['lines']),cip='waste' in g['line']['1']['vessels'])
    meta={'id':'CPS-WL-DWG','rev':a.rev,'date':a.date or datetime.date.today().isoformat(),'geometry':a.geometry.as_posix(),'geometry_sha':sha(a.geometry),
          'layout':a.layout.as_posix(),'layout_sha':sha(a.layout),'xml_sha':g['source_xml_sha256'],'generator_sha':sha(__file__),
          'channels_sha':sha(ROOT/'sim/materialflow/line_channels.py'),'plc_sha':sha(ROOT/'sim/materialflow/recipe_plc.py')}
    S=Sheets(a.output,meta)
    sheet_index(S,g,spec);sheet_bfd(S,g);sheet_pid(S,g,spec);sheet_utilities(S,g,spec);sheet_ga(S,lay);sheet_schedule(S,g);sheet_io(S,g,spec);sheet_arch(S)
    sheet_robot(S,json.loads((ROOT/'configs/robot/native_factory_v1.json').read_text()),ROOT/'docs/evidence/original-body-loading-20261027/packaging.png')
    pdf=S.save();(a.output/f"{meta['id']}_rev{a.rev}.manifest.json").write_text(json.dumps({**meta,'sheets':[t for _,t in S.pages],'pdf':pdf.name},indent=2)+'\n')
    print(pdf)


if __name__=='__main__':main()
