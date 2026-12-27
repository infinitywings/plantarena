"""Reconstruct phase admission windows separately from the two mixed liquid origins."""
import math


class LotWitness:
    """Read every 100 ms observation and the raw 200 ms controller transition times.

    Lot numbers are assigned only to actual evaporator discharge. A later tank
    window may contain more than one extraction. The two are checked separately.
    """
    def __init__(self,plan):
        self.g=plan['gates']
        self.last=None
        self.windows=[]
        self.last_end=None
        self.failures={}
        self.total=0.
        self.drawn=[[0.,0.],[0.,0.]]
        self.first_draw=[[None,None],[None,None]]
        self.condensate=0.
        self.max_error=0.
        self.unknown=0.

    def check(self,ok,reason,t):
        if not ok:
            self.failures.setdefault(reason,t)

    def add(self,z):
        prev=self.last
        self.last=z
        t=z['time']
        self.check(700<min(z['rec.evapP'],z['rec.condP']) and
                   max(z['rec.evapP'],z['rec.condP'])<50000,'pressure',t)
        self.check(1e-5<z['rec.evapVol']<.005-1e-5 and 1e-5<z['rec.condVol']<.01-1e-5,'two_phase',t)
        self.check(0<=z['rec.condensateKg']<=5 and .005<z['rec.bKg']<4 and 0<=z['rec.rejectKg']<=4,
                   'finite_receivers',t)
        self.condensate=z['rec.condensateKg']
        if prev is None:
            return
        delta=lambda k:z[k]-prev[k]
        a=delta('rec.acceptedKg')
        tags=[delta(f'rec.acceptedOrigin[{j}]') for j in (1,2)]
        self.max_error=max(self.max_error,abs(a-delta('wet.admittedMass')))
        self.check(self.max_error<=self.g['mass_kg'],'S102_mismatch',t)
        self.check(a>=-self.g['reverse_kg'] and min(tags)>=-self.g['origin_kg'] and
                   sum(tags)<=a+self.g['origin_kg'],'increment_origin_range',t)
        if a>1e-9:
            # Crossing is assigned to the interval, never to a fictitious interpolated instant.
            if not self.windows or prev['time']-self.last_end>1e-7:
                self.windows.append(dict(start=prev['time'],end=t,mass=0.,marker=0.,origin=[0.,0.],
                                         samples=0,lowest_ppm=math.inf,highest_ppm=-math.inf))
            w=self.windows[-1]
            self.last_end=w['end']=t
            w['samples']+=1
            w['mass']+=a
            self.total+=a
            marker=delta('rec.acceptedT')
            w['marker']+=marker
            ppm=1e6*marker/a
            w['lowest_ppm']=min(w['lowest_ppm'],ppm)
            w['highest_ppm']=max(w['highest_ppm'],ppm)
            lo,hi=self.g['phase_ppm']
            self.check(lo*a*1e-6-self.g['marker_kg']<=marker<=hi*a*1e-6+self.g['marker_kg'],
                       'measured_quality',t)
            for j,val in enumerate(tags):
                w['origin'][j]+=val
            self.check(any(x['rec.accepted']>0 for x in (prev,z)),'unobserved_inlet',t)
        else:
            self.unknown+=abs(a)
        for lane in (1,2):
            for j in (1,2):
                origin=f'wet.line[{lane}].stockFeed.transferredOrigin[{j}]'
                self.drawn[lane-1][j-1]=z[origin]
                if z[origin]>self.g['origin_witness_kg'] and self.first_draw[lane-1][j-1] is None:
                    self.first_draw[lane-1][j-1]=t
                    self.check(z[f'wet.admittedOrigin[{j}]']>=z[origin]-self.g['origin_kg'],'early_origin',t)

    def report(self,phase):
        actual=[(x['lot'],x['state']) for x in phase['transitions']]
        expected=[(lot,state) for lot in (1,2) for state in range(1,8)]+[(2,8)]
        permission={t['lot']:t['time_s'] for t in phase['transitions'] if t['state']==6}
        close={t['lot']:t['time_s'] for t in phase['transitions'] if t['state']==7}
        coverage=actual==expected and len(self.windows)==2
        for i,w in enumerate(self.windows,1):
            w['ppm']=w['marker']*1e6/w['mass']
            if i not in permission or i not in close or i>2:
                coverage=False
                continue
            coverage=coverage and w['start']>=permission[i]-1e-7 and w['end']<=close[i]+1e-7 and (
                w['origin'][i-1]>self.g['origin_witness_kg'] and w['mass']>0 and
                self.g['phase_ppm'][0]<=w['ppm']<=self.g['phase_ppm'][1])
        checks=dict(complete_cycles=coverage,no_physical_errors=not self.failures,
                    all_received=abs(self.total-self.last['wet.admittedMass'])<=self.g['mass_kg'] and
                                 self.unknown<=self.g['mass_kg'],
                    both_origins_per_meter=min(map(min,self.drawn))>self.g['origin_witness_kg'],
                    condensate_recovered=self.condensate>0)
        return dict(checks=checks,passed=all(checks.values()),first_failures_s=self.failures,
                    measured_windows=self.windows,accepted_kg=self.total,
                    unassigned_abs_kg=self.unknown,peak_junction_delta_kg=self.max_error,
                    stock_meter_origins_kg=self.drawn,first_origin_meter_s=self.first_draw,
                    condensate_kg=self.condensate)
