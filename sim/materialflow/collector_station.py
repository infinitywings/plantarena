"""Opt-in S1 V3 startup diversion, on the production stage and coupling clock.

At boundary n use signals latched at n-1 for one 100 ms wet interval.
The dry schedule has already applied K,C,K,C. The station sees the selected
package command from the preceding S. Commit physical receipts at n, then
issue S and latch both actuator targets and signals for the next interval.
"""
from fractions import Fraction
from pathlib import Path
import json
import math

from sim.materialflow import cell_plc
from sim.materialflow.collector_custody import ReceiptRouter, require
from sim.materialflow.collector_worker import outputs
from sim.materialflow.dry_plc_loop import DryPLCLoop
from sim.materialflow.filling import body_properties
from sim.materialflow.native_line_bridge import NativeLineBridge
from sim.materialflow.startup_waste import WasteBoundary, parked

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT/'outputs/plantarena_plc_20261221/build03'
CARRIAGE = ROOT/'outputs/plantarena_diag_20261221/carriage01/scene.usda'
CONFIG = ROOT/'configs/design/s1_prime_carriage_v1.json'
MEASURES = ('outletMass', 'outletTracer', 'outletEnergy')
JOIN = 29318
PARTS = ('Post_A', 'Post_B', 'Foot_A', 'Foot_B', 'Beam', 'Bracket', 'Guide', 'Catch_B', 'Rail_B')


def declare(args, manifest, sources, sha):
    require(args.s1_quality_hold and args.s1_clock_guard and args.development_unadmitted
            and args.cell_plc_build.resolve() == BUILD.resolve() and args.order_count == 2
            and manifest['plan']['planned_stop']['stop_at_s'] == 400,
            'S1 V3 is limited to the guarded two-order development profile')
    pins = {
        CONFIG: '3624dc8aad0f1d19374241aedfb755fc11d3de0391b79cf03df14cf0379599e6',
        CARRIAGE: 'bacc5a4aacaa271e19233a50e1ec46967ac56cc3083e9704552130b1cb65e3a3',
        BUILD/'build_receipt.json': 'b172fe9abffc9d5763ab039a8a76fbb5eba47f518765dfe9b4fb9de03d120e55',
        BUILD/'plant_gc/PlantControl.st': '358ac252dbe9050dbe1947088955505867974047f1434c450f4ced9c6fcd2077',
    }
    for p, digest in pins.items():
        require(sha(p) == digest, 'S1 hardware or controller drift '+p.name)
    meta = BUILD/'plant_gc/plan_constants.json'
    block = ROOT/'plc/collector/StartupCollectorV3.st'
    m = json.loads(meta.read_bytes())
    require(m['collector']['version'] == 3 and m['collector']['source'] == sha(block)
            and m['program_sha256'] == pins[BUILD/'plant_gc/PlantControl.st'], 'Wrong controller variant')
    for f in [*pins, meta, block, ROOT/'setup/check_collector_plant.py', ROOT/'setup/launch_collector_plant.ps1',
              *(ROOT/'sim/materialflow'/name for name in (
                  'collector_custody.py', 'collector_dry.py', 'collector_station.py',
                  'collector_line.py', 'collector_redrive.py', 'startup_waste.py',
                  'collector_worker.py', 'collector_worker_v2.py', 'plc_restart.py'))]:
        sources.append(f)
        manifest['source_sha256'][f.relative_to(ROOT).as_posix()] = sha(f)
    manifest['s1_collector'] = dict(version=3, join_tick=JOIN, parts=PARTS, initial_waste_kg=0,
        pump_substeps=10, motion_delay_frames=12, forced_sensors=False, fresh_native=True,
        customer_release=False, whole_testbed_qualified=False, formal_rank=None)
    if args.s1_rail_force:
        archive = ROOT/'docs/evidence/plantarena-controller-20261221/rail01'
        review = archive/'review02.json'
        require(sha(review) == 'd769e06b9d2fbf2d84388b6797cb14de8a6126d9ef43c6a27d5d6ddc5dd54c2c'
                and json.loads(review.read_bytes())['component_candidate'], 'Rail evidence changed')
        for f in (review, archive/'protocol.json', ROOT/'sim/materialflow/collector_force.py',
                  ROOT/'docs/scenarios/S1_INTEGRATED_FORCE_PLAN_20261222_EN.md'):
            sources.append(f)
            manifest['source_sha256'][f.relative_to(ROOT).as_posix()] = sha(f)
        manifest['s1_collector']['rail'] = dict(actuator='sampled_force_at_com', revision=1,
            rate_hz=120, force_limit_N=15., stiffness_N_m=5000., damping_N_s_m=100.,
            max_integral_error_m=.002, max_speed_gap_m_s=.005, component_review=sha(review))
        if args.s1_rail_band:
            from sim.materialflow import collector_band
            dwell = ROOT/'docs/evidence/plantarena-bridge-20261222/dwell01'
            plan = ROOT/'docs/scenarios/S1_BAND_PLAN_20261222_EN.md'
            require(sha(dwell/'review.json') == collector_band.DWELL and
                    sha(dwell/'protocol.json') == collector_band.PROTOCOL and
                    sha(plan) == '44a1141be040b6e8096f7cc357126bab2539fe1f41cd9970c7d53c47a09cfe44',
                    'Band experiment or fixed design changed')
            proof = json.loads((dwell/'review.json').read_bytes())
            require(proof['verified'] and proof['baseline_dwell_failure_reproduced'] and
                    proof['component_candidate'] and not proof['production_substitution'],
                    'No isolated band control evidence')
            for f in (dwell/'review.json', dwell/'protocol.json', plan, ROOT/'sim/materialflow/collector_band.py'):
                sources.append(f)
                manifest['source_sha256'][f.relative_to(ROOT).as_posix()] = sha(f)
            manifest['s1_collector']['rail'].update(revision=2, half_width_m=collector_band.HALF_WIDTH,
                                                  dwell_review=collector_band.DWELL)


class SharedDry(DryPLCLoop):
    def __init__(self, *args, **kwargs):
        from sim.materialflow.collector_dry import CollectorDryTwin
        super().__init__(*args, **kwargs)
        require(self.plant and self.journaled and self.m['s1_collector']['version'] == 3
                and not self.replay_cfg, 'Missing synchronized controller')
        self.twin = CollectorDryTwin(self.m, self.layout, join_tick=JOIN)
        self.station = {k: dict(item=None, feed=False) for k in 'AB'}

    def _exchange(self, frame, block, values, run_twin, rebuilt_check):
        image, decoded = super()._exchange(frame, block, values, run_twin, rebuilt_check)
        if block == 'S':
            self.station = {k: dict(item=cell_plc.item_name(image['FCItem'][i]),
                                    feed=bool(image['FCmd'][i] & 16)) for i, k in enumerate('AB')}
        return image, decoded


class SharedWet(NativeLineBridge):
    worker_module = 'sim.materialflow.collector_line'

    def advance_station(self, frame, commands, signals):
        result = self.call('step', dict(frame=frame, commands=commands, signals=signals),
                           timeout=self.step_timeout)
        self.image = result['image']
        self.last_grant = result['grants']
        return self.snapshot

    def step(self, *args, **kwargs):
        raise ValueError('S1 V3 requires a synchronized sensor image')


def trajectory(cfg, frame, departure, returning):
    """Use the commissioned minimum-jerk displacement with PLC dispatch times."""
    if departure is None:
        return 0.
    def smooth(value):
        x = max(0., min(1., value))
        return x*x*x*(10.+x*(-15.+6.*x))
    if returning is None:
        return cfg['stroke_m']*smooth((frame-departure)/cfg['arrival_frame'])
    duration = cfg['return_end_frame'] - cfg['return_start_frame']
    return cfg['stroke_m']*(1.-smooth((frame-returning)/duration))


def write(handle, **row):
    handle.write(json.dumps(row, separators=(',', ':'), allow_nan=False)+'\n')


def vector(array):
    return array.numpy()[0].astype(float).tolist()


class Station:
    def __init__(self, stage, out, *, force=False, band=False):
        require(not band or force, 'Endpoint damping requires the force rail')
        from pxr import Sdf, UsdPhysics
        from isaacsim.core.experimental.prims import RigidPrim
        self.cfg = json.loads(CONFIG.read_bytes())
        self.out = out
        layer = Sdf.Layer.FindOrOpen(str(CARRIAGE))
        for name in PARTS:
            path = '/World/'+name
            require(not stage.GetPrimAtPath(path).IsValid() and
                    Sdf.CopySpec(layer, path, stage.GetRootLayer(), path), 'Carriage collision at '+name)
        drive = UsdPhysics.DriveAPI.Get(stage.GetPrimAtPath('/World/Rail_B'), 'linear')
        self.target = drive.GetTargetPositionAttr()
        require(self.target.Get() == 0. and drive.GetMaxForceAttr().Get() == self.cfg['force_limit_N'],
                'Unexpected carriage drive')
        self.body = RigidPrim(['/World/Catch_B'])
        self.drive = None
        if band:
            from sim.materialflow.collector_band import BandDrive
            self.drive = BandDrive(stage, out, self.body)
        elif force:
            from sim.materialflow.collector_force import ForceDrive
            self.drive = ForceDrive(stage, out, self.body)
        self.router = ReceiptRouter(JOIN)
        self.departure = self.returning = self.permission = self.waste = None
        self.contents = [0., 0., 0.]
        self.rho = 1000.
        self.grams_micro = self.frame = 0
        self.frames = self.log('frames')
        self.signals_log = self.log('signals')
        self.routes = self.log('routes')
        self.drain = self.log('drain')
        self.pre, self.post = [], []
        self.last = self.signals = None

    def log(self, name):
        return (self.out/('collector_'+name+'.jsonl')).open('x', buffering=1, encoding='utf8')

    def start(self, manager, wet, mechanisms, mechanics, image):
        from isaacsim.core.simulation_manager import SimulationEvent
        self.manager = manager
        self.steps = manager.get_num_physics_steps()
        self.t0 = manager.get_simulation_time()
        self.nozzle_index = list(mechanisms).index('Nozzle_B')
        self.reference = mechanisms['Nozzle_B']['reference_m']
        self.mechanics = mechanics
        require(abs(wet.initial['native_time_s'] - JOIN/10) < 1e-6 and wet.initial['time'] == 0.,
                'Unexpected native join')
        manager.register_callback(lambda step, ctx: self.pre.append(float(step)), SimulationEvent.PHYSICS_PRE_STEP)
        manager.register_callback(lambda step, ctx: self.post.append(float(step)), SimulationEvent.PHYSICS_POST_STEP)
        self.measure(0)
        self.latch(wet.initial, image)

    def before(self, frame):
        require(frame == self.frame+1, 'Carriage skipped physics step')
        self.pre.clear()
        self.post.clear()
        self.target.Set(trajectory(self.cfg, frame, self.departure, self.returning))
        if self.drive:
            self.drive.before(frame, self.target.Get())

    def weight(self):
        return float(self.body.get_masses().numpy().reshape(-1)[0])

    def measure(self, frame):
        p, q = map(vector, self.body.get_world_poses())
        v, omega = map(vector, self.body.get_velocities())
        nozzle = self.mechanics.get_world_poses()[0].numpy()[self.nozzle_index].astype(float).tolist()
        steps = self.manager.get_num_physics_steps()-self.steps
        now = self.manager.get_simulation_time()-self.t0
        sample = dict(frame=frame, p=p, q=q, v=v, omega=omega, nozzle=nozzle, steps=steps, time_s=now,
                      target=self.target.Get(), pre=self.pre, post=self.post, mass_kg=self.weight())
        write(self.frames, **sample)
        require(steps == frame and abs(now-frame/120) <= 1e-6 and
                all(len(a) == int(frame > 0) and all(abs(t-1/120) < 1e-8 for t in a)
                    for a in (self.pre, self.post)), 'Physical step or callback mismatch')
        require(abs(sample['mass_kg']-self.cfg['tare_kg']-self.contents[0]) < 2e-6,
                'Rigid mass disagrees with prior inventory')
        require(math.hypot(*v) <= self.cfg['speed_limit_m_s'] and abs(q[0]) > .9999,
                'Carriage velocity or orientation')
        tip = [nozzle[0], nozzle[1], nozzle[2]-.02]
        self.at_fill = math.dist(p, (3.15, -.75, .92)) <= .002 and math.hypot(*v) <= .005
        self.home = parked(p, v)
        self.raised = abs(nozzle[2]-self.reference[2]) < .003
        if not self.home:
            require(self.raised and tip[2]-p[2] >= .035, 'Nozzle clearance during travel')
        if self.at_fill:
            require(self.raised and abs(tip[0]-p[0]) < .04 and abs(tip[1]-p[1]) < .05,
                    'No physical aperture below outlet')
        if self.permission is not None or self.waste is not None:
            require(self.home, 'Collector lost dock')
        if frame % 12 == 1:
            self.stable_aperture = self.signals['indexed']
            self.stable_park = self.signals['home']
        if frame:
            self.stable_aperture &= self.at_fill
            self.stable_park &= self.home
        self.frame = frame

    def latch(self, wet, image):
        n = self.frame//12
        require(self.frame == n*12 and abs(wet['time']-n/10) < 1e-7, 'Sensor boundary drift')
        if self.waste is None and self.returning is not None and self.home:
            self.waste = WasteBoundary(self.contents, JOIN+n, substeps=10)
        switches = self.waste.switches(parked=self.home) if self.waste else None
        load = self.weight()-self.cfg['tare_kg']
        self.signals = dict(indexed=self.at_fill, home=self.home, up=self.raised,
            high=load >= .30, available=switches['available'] if switches else True,
            low=switches['low'] if switches else load <= .020, fault=False,
            quiet=abs(wet['B']['nozzleFlow']) < 1e-6 and abs(wet['B']['valvePosition']) < 1e-4,
            clear=not image['FILL_B'].present, cup_g=max(0, round(load*1000)),
            draw_g=round(Fraction(self.grams_micro, 1000000)))

    def advance(self, wet, dry, feed, frame, tick):
        n = frame//12
        t = JOIN+n-1
        require(self.frame == frame == 12*n and tick == 60*n and self.last != t
                and all(feed[k] == float(dry.station[k]['feed']) for k in 'AB'),
                'Stale or contradictory S request')
        write(self.signals_log, frame=frame, tick=t, signals=self.signals, prior_s=dry.station)
        right = wet.advance_station(frame, feed, self.signals)
        img = wet.image
        permission = dry.twin.observe_wet(tick, img['written'], img['qw'], img['ql'])
        cmd = outputs(img['qw'])
        require(img['ql'][0] == wet.last_grant['wet_tick'] == t and
                abs(right['native_time_s']-(t+1)/10) < 1e-6, 'Wet endpoint clock')
        require(not cmd['failure'] and permission == bool(cmd['permit']) and cmd['move'] in (1, 2),
                'Latched fault, contradictory clearance or absent motion command')
        if self.departure is None:
            require(cmd['move'] == 1 and self.home, 'Missing launch from dock')
            self.departure = frame
        if cmd['move'] == 2 and self.returning is None:
            require(self.signals['quiet'] and self.stable_aperture, 'Early departure')
            self.returning = frame
        require(cmd['move'] == (2 if self.returning is not None else 1), 'Unexpected re-entry')
        if permission:
            require(self.waste and self.stable_park and self.signals['low'] and not cmd['drain'],
                    'Clearance with unverified heel')
            if self.permission is None:
                self.permission = frame
        self.last, self.command = t, cmd
        return right

    def mirror(self):
        m, com, inertia = body_properties(self.cfg['outer_m'], self.cfg['wall_m'],
                                         self.cfg['tare_kg'], self.contents[0], self.rho)
        prior = vector(self.body.get_world_poses()[0])
        self.body.set_masses([[m]], indices=[0])
        self.body.set_coms([com], indices=[0])
        self.body.set_inertias([inertia], indices=[0])
        shift = math.dist(prior, vector(self.body.get_world_poses()[0]))
        require(shift <= 1e-6 and abs(self.weight()-m) <= 2e-6, 'Rigid mass or pose write drift')
        return shift

    def receive(self, wet, dry, quality, recipients, packets, tick):
        t, cmd = self.last, self.command
        prime = cmd['destination'] == 1
        if self.at_fill:
            require(recipients['B'] is None, 'Simultaneous collector and package')
            recipients['B'] = 'CUP_B'
        q = wet.image['qw']
        bulk = {k: dict(state=q[66+25*i], batch=q[50+24*i], prime=k == 'B' and prime)
                for i, k in enumerate('AB')}
        for lane in 'AB':
            item = bulk[lane]
            require(wet.last_grant[lane] == dict(batch=item['batch'], granted=item['state'] == 2),
                    'Public wet grant drift')
        routed = self.router.observe(t, tick-60, bulk, dry.station, recipients, packets)
        quality.grant(tick, routed['wet'], routed['feed'])
        shift = 0.
        if prime:
            require(self.stable_aperture and not self.waste and not cmd['permit']
                    and not cmd['drain'] and self.signals['up'] and self.signals['clear'],
                    'Cup unsupported during interval')
            self.contents = [a+b for a, b in zip(self.contents, packets['B'], strict=True)]
            self.rho = wet.snapshot['B']['nozzleDensity']
            require(self.rho >= 990 and 0 <= self.contents[0] <= .35, 'Cup overflow or density')
            shift = self.mirror()
        if self.waste:
            require(self.stable_park, 'Transfer with lost dock')
            row = self.waste.step(t, bool(cmd['drain']), parked=self.home)
            write(self.drain, **row)
            require(row['blocked'] is None, 'Pump interlock refusal')
            self.grams_micro += round(row['flow_kg_s']*100000000)
            if cmd['drain']:
                self.contents = list(self.waste.cup)
                shift = self.mirror()
        else:
            require(not cmd['drain'], 'Extraction without connection')
        write(self.routes, frame=self.frame, tick=t, measured=recipients, command=cmd,
              packets=packets, routed=routed, cup=self.contents, mass_kg=self.weight(), shift=shift)
        return prime

    def inventory(self):
        parts = [self.contents] if not self.waste else [self.contents, self.waste.line, self.waste.receiver]
        return [math.fsum(values) for values in zip(*parts, strict=True)]

    def close(self):
        if self.drive:
            self.drive.close()
        for handle in (self.frames, self.signals_log, self.routes, self.drain):
            handle.close()
        receipt = dict(frame=self.frame, departure=self.departure, returning=self.returning,
                       clearance=self.permission, inventory=self.inventory(),
                       waste=self.waste.summary() if self.waste else None,
                       customer_release=False, whole_testbed_qualified=False)
        (self.out/'collector_summary.json').write_text(json.dumps(receipt, indent=2)+'\n')
