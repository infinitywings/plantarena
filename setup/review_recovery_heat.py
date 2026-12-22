"""Independently witness phase-controller scans and instantaneous loading of shared utilities."""
from pathlib import Path
import csv
import math
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from audit_recovery_bench import control


def require(check, why):
    if not check:
        raise ValueError(why)


class PhaseScans:
    def __init__(self):
        self.expected=dict(state=0,lot=1,entered=0,since=0.,scanNumber=-1,trip=False,
                           integral=0.,steamDemand=0.,extracting=False,measuredCond=1.,divert=True)
        self.seen=-1
        self.last=-1.
        self.rows=0
        self.transitions=[]
        self.switches=[]
        self.peak_pi=0.
        self.peak_stamp=0.

    def add(self, row):
        self.rows+=1
        t=float(row['time'])
        n=float(row['rec.scanNumber'])
        require(math.isfinite(t) and math.isfinite(n) and n==int(n)
                and self.last-1e-8<=t and n in (self.seen,self.seen+1),'Missing or repeated control epoch')
        if self.rows==1:
            require(t==0 and n==-1,'Pre-initialization missing')
        self.last=t
        if n>self.seen:
            stamp=abs(t-n/5)
            self.peak_stamp=max(self.peak_stamp,stamp)
            require(stamp<1e-7,'Shifted scan')
            inp={k:float(row['rec.'+k]) for k in ('mP','mEv','mCond','mB','analyzer','mBT','bAnalyzer',
                                                   'pipeAnalyzer','mOutletT')}
            inp['levelSignal']=float(row['measuredStockKg'])
            require(all(math.isfinite(v) for v in inp.values()),'Invalid sensor')
            nxt=control(inp,n/5,self.expected,int(n))
            if nxt['state']!=self.expected['state']:
                self.transitions.append(dict(tick=int(n),time_s=t,state=nxt['state'],lot=nxt['lot']))
            if nxt['extracting']!=self.expected['extracting']:
                self.switches.append(int(n))
            self.expected=nxt
            self.seen=int(n)
        # PI integrator is a private controller state and is reconstructed from the raw pressure.
        for field,value in self.expected.items():
            if field=='integral':
                continue
            difference=abs(value-float(row['rec.'+field]))
            tol=1e-7 if field=='since' else 2e-8 if field in ('steamDemand','measuredCond') else 0.
            require(difference<=tol,f'Unexpected {field} at {t} with scan number {n}')
            if field=='steamDemand':
                self.peak_pi=max(self.peak_pi,difference)
        if float(row['rec.accepted'])>0:
            require(not self.expected['divert'] and self.expected['state']==6
                    and float(row['measuredStockKg'])<99.8,'Transfer without permission')

    def report(self, end):
        require(self.seen==end*5 and abs(self.last-end)<1e-7,'Incomplete phase horizon')
        return dict(raw_rows=self.rows,scans=self.seen+1,latest_s=self.last,transitions=self.transitions,
                    max_steam_command_error=self.peak_pi,max_clock_error_s=self.peak_stamp,
                    condensate_pump_switches=self.switches)


def review_scans(stream,end):
    rows=csv.DictReader(stream)
    require(len(set(rows.fieldnames))==len(rows.fieldnames),'Duplicate field')
    scan=PhaseScans()
    for row in rows:
        require(None not in row and None not in row.values(),'Incomplete row')
        scan.add(row)
    return scan.report(end)


class ThermalOverlap:
    """Record actual energy received on both branches in each common 100 ms interval."""
    def __init__(self):
        self.prev=None
        self.per_line=[0,0]
        self.simultaneous=0
        self.two_reactors=0
        self.heat=[0.,0.,0.]
        self.first=[None,None]
        self.condensing=0
        self.vapor=0.
        self.condensed=0.

    def add(self,z):
        a=self.prev
        self.prev=z
        if a is None:
            return
        dt=z['time']-a['time']
        require(abs(dt-.1)<1e-7,'Control step gap')
        def delta(k):
            return z[k]-a[k]
        hot=delta('wet.recoveryHeat[1]')
        reactors=[delta(f'wet.hot.deliveredHeat[{j}]') for j in (1,2)]
        moving=hot>1e-4 and min(a['wet.recoveryFlow[1]'],z['wet.recoveryFlow[1]'])>.001
        concurrent=[moving and reactors[i]>1e-4 and
                    min(a[f'wet.hot.branchFlow[{i+1}]'],z[f'wet.hot.branchFlow[{i+1}]'])>.001 for i in (0,1)]
        if any(concurrent):
            self.simultaneous+=1
            self.two_reactors+=int(all(concurrent))
            self.heat[2]+=hot
            for i,flag in enumerate(concurrent):
                if flag:
                    self.per_line[i]+=1
                    self.heat[i]+=reactors[i]
                    if self.first[i] is None:
                        self.first[i]=a['time']
            # Liquid gain plus actual extraction keeps the measurement valid during pumping.
            v=delta('rec.vaporKg')
            liquid=delta('rec.condKg')+delta('rec.condensateKg')
            if v>1e-8 and liquid>1e-8 and delta('wet.recoveryHeat[2]') < -1e-4:
                self.condensing+=1
                self.vapor+=v
                self.condensed+=liquid

    def report(self):
        return dict(intervals=self.simultaneous,with_each=self.per_line,with_both=self.two_reactors,
                    first_s=self.first,heating_J=self.heat,also_condensing=self.condensing,
                    concurrent_vapor_kg=self.vapor,concurrent_liquid_gain_kg=self.condensed,
                    passed=min(self.per_line)>0 and self.two_reactors>0 and self.condensing>0)
