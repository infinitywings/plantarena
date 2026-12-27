"""Independent inventory arithmetic for the 618-channel recovered wet pilot.

No numerical quadrature of sampled flow. All crossings are original solver
integrals. A filled head crosses into a test receiver. No downstream package,
customer delivery, dry process or off-grid temperature inference is available.
"""
import hashlib
import math

RAW_H = 104928.0675118963  # IF97 specific enthalpy at 100 kPa and 298.15 K, J/kg
EV0 = .9836679803220729
CO0 = .9870626590572882
PHASE0 = 8 + EV0 + CO0 + .025 + 2*.010
HEAT0 = 8*RAW_H + 308485.5181872741 + 278963.1803629891 + .025*RAW_H + .020*104920
WET0 = (262.12392551217846, .000201411457098091, 27477866.290331118)
UTIL0 = {'hot':(41.5,13089975.), 'cold':(32.5,3398225.)}
LANES = ('wet.line[1].','wet.line[2].')
FEEDS = ('wet.water.', 'wet.stock.')
BASE = tuple(p+k for p in FEEDS for k in ('raw','pump','header','bypass','suction'))
LOOP = ('mix1','mix2','recirculation','circulation','equalizer','toReactor','toBuffer','toReceiver',
        'reactor','buffer','receiver','suction','waste','toWaste','fillA','fillB')
HEADS = tuple(p+k for p in LANES for k in ('fillA','fillB'))
STORES = BASE + tuple(p+k for p in LANES for k in LOOP+('waterFeed','stockFeed'))
PUMPS = tuple(p+'pump' for p in FEEDS)+tuple(p+'recirculation' for p in LANES)
PASSIVE = tuple(p for p in STORES if p not in PUMPS)
ORIGINS = ('[1]','[2]')
SCHEMA = 'd2aedfddbcf679435f16f7a332f93f7584b3bffe2c3e764a68f0b642278d44cf'
FLAGS = {p+k for p in LANES for k in ('inletHigh','recirculationLow','reactorHigh','bufferHigh',
         'receiverHigh','temperatureHigh','wasteHigh','receiverLow')} | {'rec.divert','rec.trip','rec.extracting'}


def _keys(paths, suffix):
    return tuple(k+'.'+suffix for k in paths)


def _total(row, keys):
    return math.fsum(map(row.__getitem__,keys))


WET = [_keys(STORES,k) for k in ('mass','tracerMass','energy','originMass[1]','originMass[2]')]
OUT = [_keys(HEADS,'transferred'+k) for k in ('Mass','Tracer','Enthalpy','Origin[1]','Origin[2]')]
MECHANICAL = _keys(PASSIVE,'mechanicalExchange')
WORK = _keys(PUMPS,'work')
THERMAL = {kind:tuple('wet.'+kind+'.deliveredHeat'+j for j in ORIGINS) for kind in UTIL0}
ORIGIN_LANES = {(p,j):_keys([p+k for k in LOOP],'originMass'+j) +
                _keys([p+'fillA',p+'fillB'],'transferredOrigin'+j) for p in LANES for j in ORIGINS}
BOUNDARY = {}
for medium in ('stock','water'):
    pipes = [a for a in BASE if a.startswith('wet.'+medium+'.')] + [p+medium+'Feed' for p in LANES]
    for prop, meter in (('mass','Mass'),('tracerMass','Tracer'),('originMass[1]','Origin[1]'),
                        ('originMass[2]','Origin[2]')):
        BOUNDARY[medium,prop] = _keys(pipes,prop)+_keys([p+medium+'Feed' for p in LANES],'transferred'+meter)


class Balance:
    """Streaming residual maxima and first failure of every independent check."""
    def __init__(self,cfg):
        self.g = cfg['gates']
        self.dt = cfg['clock']['wet_s']
        self.channels = cfg['clock']['native_read_channels']
        self.n = 0
        self.peaks = {}
        self.errors = {}
        self.opening = self.end = None
        self.previous = {}
        self.names = None

    def check(self, name, value, gate):
        bound = self.g[gate] if isinstance(gate,str) else gate
        if not math.isfinite(value):
            raise ValueError('Nonfinite residual '+name)
        v = abs(value)
        if v > self.peaks.get(name,-1):
            self.peaks[name] = v
        if v > bound and name not in self.errors:
            self.errors[name] = dict(sample=self.n,time_s=self.time,check=name,residual=value,limit=bound)

    def add(self,z):
        if not self.n:
            if (len(z) != self.channels or {k for k in z if k.endswith('.mass')} != set(WET[0])
                    or hashlib.sha256('\n'.join(sorted(z)).encode()).hexdigest() != SCHEMA):
                raise ValueError('Expected the full recovered wet contract with 46 stores')
            self.names = frozenset(z)
        if z.keys()!=self.names or not all((type(x) in (int,float) and math.isfinite(x)) or
                                           (type(x) is bool and k in FLAGS) for k,x in z.items()):
            raise ValueError('Missing, nonnumeric or nonfinite observation')
        self.time = z['time']
        check = self.check
        check('clock_s',self.time-self.n*self.dt,'clock_s')
        wet = [_total(z,a) for a in WET]
        out = [_total(z,a) for a in OUT]
        M,T,E,O = 'mass_kg','marker_kg','energy_J','origin_kg'
        mech, pumps = _total(z,MECHANICAL),_total(z,WORK)
        loads = {k:_total(z,group) for k,group in THERMAL.items()}
        meters = [z['wet.recoveryHeat['+str(k)+']'] for k in (1,2,3)]
        rec = lambda name: z['rec.'+name]
        heat = [rec(k) for k in ('hotJ','coldJ','bColdJ')]
        for k, a,b in zip(('evap','cond','receiver'),meters,heat):
            check(k+'_meter_J',a-b,E)
        utility = {}
        for i,(kind,(water,energy)) in enumerate(UTIL0.items()):
            p = 'wet.'+kind+'.'
            kg = z[p+'waterMass']
            external = math.fsum(z[p+k] for k in ('ambientHeat','sourceHeat','pumpWork','mechanicalExchange'))
            utility[kind] = dict(water_kg=kg,stored_J=z[p+'storedEnergy'],external_J=external,reactor_J=loads[kind])
            check(kind+'_water_kg',kg-water,'utility_water_kg')
            check(kind+'_energy_J',z[p+'storedEnergy']-external+loads[kind]+
                  (meters[0] if i==0 else meters[1]+meters[2])-energy,E)
        check('utility_water_kg',sum(u['water_kg'] for u in utility.values())-74,'utility_water_kg')
        utility_net = math.fsum(u['stored_J']-u['external_J'] for u in utility.values())
        check('utility_energy_J',utility_net+sum(loads.values())+sum(heat)-16488200,E)

        # Wet stores include the two waste tanks and all four nozzle holdups.
        admitted = [z['wet.admitted'+k] for k in ('Mass','Tracer','Enthalpy')]
        accepted = [rec(k) for k in ('acceptedKg','acceptedT','acceptedJ')]
        for i,(gate,channel) in enumerate(((M,'junctionKg'),(T,'junctionT'),(E,'junctionJ'))):
            delta = admitted[i]-accepted[i]
            check('junction_'+gate,delta,gate)
            check('junction_alias_'+gate,z[channel]-delta,gate)
            check('wet_'+gate,wet[i]+out[i]-admitted[i]-WET0[i]-
                  (pumps+mech+sum(loads.values()) if i==2 else 0),gate)
        # Each feed crossing is downstream of the branch holdup. Do not count
        # the same stock meter a second time in the whole-plant equations.
        for medium,kg,marker in (('water',150.75584584195465,0.),('stock',100.7558455814454,WET0[1])):
            check(medium+'_supply_kg',_total(z,BOUNDARY[medium,'mass'])-kg-(admitted[0] if medium=='stock' else 0),M)
            check(medium+'_supply_marker_kg',_total(z,BOUNDARY[medium,'tracerMass'])-marker-
                  (admitted[1] if medium=='stock' else 0),T)
        check('minimum_store_kg',min(0.,min(map(z.__getitem__,WET[0]))),M)
        check('stock_overfill_kg',max(0.,z['wet.stock.raw.mass']-100),M)
        check('reverse_kg',z['wet.reverseMass'],'reverse_kg')
        check('acceptance_kg_s',z['wet.admissionFlow']-rec('accepted'),1e-9)
        check('routing_kg_s',rec('transfer')-rec('accepted')-rec('rejected'),1e-9)
        check('negative_flow_kg_s',min(0.,*(rec(k) for k in ('feed','product','purge','transfer','accepted','rejected'))),1e-9)
        if rec('accepted') > 0:
            lo,hi = self.g['phase_ppm']
            check('return_ppm_outside',max(0.,lo-rec('outPPM'),rec('outPPM')-hi),0)
            check('return_K_above',max(0.,rec('outT')-self.g['return_K']),0)
            check('bridge_K',z['bridgeTemperatureError'],'pump_temperature_error_K')

        # Two steam drums use total liquid plus vapour inventory, including
        # their recorded thermal mass. Boundary tanks and constant-pressure
        # mixed lines carry enthalpy. Their two 10 g heels remain present.
        phase_m = math.fsum(rec(k) for k in ('rawKg','evapTotal','condTotal','bKg','rejectKg','condensateKg'))+.020
        phase_t = math.fsum(rec(k) for k in ('rawMarker','evMarker','bMarker','lineMarker','rejectT'))
        phase_e = rec('rawKg')*RAW_H+math.fsum(rec(k) for k in
                   ('evapJ','condJ','lineJ','bJ','condensateJ','rejectJ'))
        pumped = sum(rec('pumped'+j) for j in ORIGINS)
        check('evaporator_kg',rec('evapTotal')+rec('vaporKg')+pumped-EV0-(8-rec('rawKg')),M)
        check('condenser_kg',rec('condTotal')+rec('condensateKg')-CO0-rec('vaporKg'),M)
        check('product_path_kg',rec('bKg')+rec('rejectKg')+accepted[0]-.025-pumped,M)
        check('raw_marker_kg',rec('rawMarker')-1e-6*rec('rawKg'),T)
        for key,k in (('ev','evapKg'),('b','bKg')):
            check(key+'_marker_kg',rec(key+'PPM')*1e-6*rec(k)-rec(key+'Marker'),T)
        for drum,volume in (('evap',.005),('cond',.010)):
            check(drum+'_invalid_state',int(not (0 < rec(drum+'Vol') < volume and rec(drum+'P') > 0 and
                  0 < rec(drum+'Kg') <= rec(drum+'Total')+self.g[M])),0)
        check('phase_mass_kg',phase_m+accepted[0]-PHASE0,M)
        check('phase_marker_kg',phase_t+accepted[1]-8e-6,T)
        check('phase_energy_J',phase_e+accepted[2]-rec('shaftJ')-sum(heat)-HEAT0,E)
        # Internal heat and the S102 admission drop out entirely here.
        total_m = wet[0]+out[0]+phase_m
        total_t = wet[1]+out[1]+phase_t
        total_e = wet[2]+out[2]+phase_e+utility_net-mech-pumps-rec('shaftJ')
        check('whole_mass_kg',total_m-WET0[0]-PHASE0,M)
        check('whole_marker_kg',total_t-WET0[1]-8e-6,T)
        check('whole_energy_J',total_e-WET0[2]-HEAT0-16488200,E)
        origins = []
        for i,j in enumerate(ORIGINS):
            exported,stored = out[3+i],wet[3+i]
            produced = rec('pumped'+j)
            inside = rec('bOrigin'+j)+rec('lineOrigin'+j)+rec('rejectOrigin'+j)
            entered = z['wet.admittedOrigin'+j]
            bridge = entered-rec('acceptedOrigin'+j)
            residual = stored+exported-entered
            net = stored+exported+inside-produced
            for key,x in (
                    ('upstream',inside+rec('acceptedOrigin'+j)-produced),
                    ('junction',bridge),('junction_alias',z['junctionOrigin'+j]-bridge),
                    ('wet',residual),('reported',z['wet.originResidual'+j]-residual),
                    ('held',z['wet.storedOrigin'+j]-stored),('exported',z['wet.exportedOrigin'+j]-exported),
                    ('whole',net),('net_alias',z['netOrigin'+j]-net),
                    ('stock',_total(z,BOUNDARY['stock','originMass'+j])-entered),
                    ('water',_total(z,BOUNDARY['water','originMass'+j])),
                    ('negative',min(0.,min(map(z.__getitem__,WET[i+3])),min(map(z.__getitem__,OUT[i+3])),
                                    produced,inside,rec('acceptedOrigin'+j),rec('rejectOrigin'+j)))):
                check('origin'+j+'_'+key+'_kg',x,O)
            draws = [z[p+'stockFeed.transferredOrigin'+j] for p in LANES]
            for lane,p in enumerate(LANES):
                check('origin'+j+'_lane'+str(lane+1)+'_kg',_total(z,ORIGIN_LANES[p,j])-draws[lane]-
                      z[p+'waterFeed.transferredOrigin'+j],O)
            origins.append(dict(pumped_kg=produced,accepted_kg=entered,retained_wet_kg=stored,
                                exported_kg=exported,stock_draw_kg=draws,
                                heads_kg=[z[k] for k in OUT[i+3]]))
        for name,size in [('lineOrigin',.020),('bOrigin',rec('bKg')),('acceptedOrigin',rec('acceptedKg')),
                          ('rejectOrigin',rec('rejectKg')),('outOrigin',1.)]:
            one,two = (rec(name+j) for j in ORIGINS)
            check('origin_range_'+name, max(0.,-one,-two,one+two-size),O)
        check('origin_overfill_kg', max(0.,max(z[x]+z[y]-z[m] for x,y,m in zip(WET[3],WET[4],WET[0])),
              max(z[x]+z[y]-z[m] for x,y,m in zip(OUT[3],OUT[4],OUT[0])),
              rec('lineOrigin[1]')+rec('lineOrigin[2]')-.020,
              rec('bOrigin[1]')+rec('bOrigin[2]')-rec('bKg')),O)
        for key in (*OUT[0],'rec.condensateKg','rec.rejectKg','rec.acceptedKg','rec.vaporKg',
                    'rec.pumped[1]','rec.pumped[2]','wet.reverseMass'):
            check('backward_cumulative_kg',min(0.,z[key]-self.previous.get(key,0.)),'reverse_kg')
            self.previous[key] = z[key]
        if not self.n:
            for key,expected,gate in (
                ('rec.rawKg',8,M),('rec.rawMarker',8e-6,T),('rec.bKg',.025,M),('rec.bJ',.025*RAW_H,E),
                ('rec.lineJ',.02*104920,E),('rec.evapTotal',EV0,M),('rec.condTotal',CO0,M),
                ('rec.evapJ',308485.5181872741,E),('rec.condJ',278963.1803629891,E),
                ('wet.stock.raw.mass',100,M),('wet.water.raw.mass',150,M)):
                check('initial_'+gate,z[key]-expected,gate)
            for key in (*OUT[0],*OUT[3],*OUT[4],*self.previous,'wet.admittedMass'):
                check('initial_crossing_kg',z[key],O)
        self.end = dict(time_s=self.time,wet_kg=wet[0],wet_marker_kg=wet[1],wet_J=wet[2],heads_kg=out[0],
                        heads_marker_kg=out[1],heads_J=out[2],admitted_kg=admitted[0],
                        phase_kg=phase_m,phase_marker_kg=phase_t,phase_J=phase_e,shaft_J=rec('shaftJ'),
                        wet_pumps_J=pumps,wet_mechanical_J=mech,utility=utility,origin=origins,
                        whole_kg=total_m,whole_marker_kg=total_t,net_energy_J=total_e)
        if not self.n:
            self.opening = self.end
        self.n += 1

    def report(self):
        return dict(passed=bool(self.n) and not self.errors, samples=self.n, opening=self.opening,
                    end=self.end, peaks=dict(self.peaks), failures=list(self.errors.values()))
