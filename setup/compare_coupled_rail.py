"""Offline, fixed-cut S1 comparison of plant01 (joint) and plant02 (point force).

An open prefix has no release authority. The closed comparison also needs
the two independent campaign reports. No simulator, actuator or PLC is started.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'setup'), str(ROOT/'tests'), str(ROOT)]
import audit_collector_plant as plant
import test_collector_dry as twin
from sim.materialflow import collector_force as force
from sim.materialflow.controller_clock import check_observation

POOL = ROOT/'outputs/plantarena_plc_20261221'
NAMES = ('joint','point')
PATHS = {key:POOL/f'plant0{i}/short/run01/attempt_1' for i,key in enumerate(NAMES,1)}
PINS = {'joint':'76fea51b6e27a55b4ef2fa03499a9f8bf33c5498b98fee135747e0a52f2087b6',
        'point':'10823eb5f8a8bc2c5db2234abdd6440f642722cbf782a56d75b633edac1359ef'}
READERS = {
    'setup/s1_readback_v2.py':'b4ddfdb8dc4b3dda865e8d7dd9b46b4913bbb73f087e9ae62260b3336392a6db',
    'setup/audit_s1_startup_prime.py':'c5ebea0e2ebdb9374b70bf5a284493b3c033766927f1e19810b94ad313a7c132',
    'setup/audit_collector_plc.py':'beaa8e04051c83edcf71210aa642157399399c929112e277b1a9a31319b3d09d',
    'sim/materialflow/s1_delta.py':'fc219484d4dfd0bb84474c51777ec744e95c6617ae41c5131acfaef2d58820da',
    'setup/audit_collector_plant.py':'9de4e302b94bfb94799bdba5fa6e5f4ef8842098905f96d3dd9c4581eadb64a3',
    'setup/audit_carriage_variants.py':'65ec7eda50e8ed30f8e2b0dd874dd4012e245418a27b6d085d2614c3d79ce40c',
    'sim/materialflow/collector_force.py':'1aaa28573f925e3200b8cc57ea2858e16db43d1149e40688f76d957ee56074bd',
    'sim/materialflow/controller_clock.py':'399915a91b685db03320c57f1ddd2c905f823f1fd75f26546518dfa0978bf28f',
    'tests/test_collector_dry.py':'1d869ffee5bec4bf2be1dacef630762bcebb1befb1785a6601e2d7160380821b',
}
check, read, sha = plant.require, plant.read, plant.digest
JOIN = plant.JOIN
FAILURES = ('failure.json','result_partial.json','identity_refusal.json','dry_plc_close_error.txt',
            'wet_close_error.txt','failure_traceback.txt','ros2_close_error.txt')


def bind():
    for k,pin in READERS.items():
        check(sha(ROOT/k)==pin, 'Review code changed '+k)
    manifests = []
    for key,folder in PATHS.items():
        probe = folder.parent.parent/'preflight'
        check(sha(folder/'manifest.json')==sha(probe/'manifest.json')==
              read(probe/'preflight_only.json')['manifest_sha256']==PINS[key], 'Unknown coupled acquisition')
        m = read(folder/'manifest.json')
        check(all(sha(folder/'source'/name)==value for name,value in m['source_sha256'].items()),
              'Changed acquisition snapshot')
        check(m['s1_collector']['version']==3 and not m['s1_collector']['forced_sensors'] and
              m['s1_clock_guard']==dict(revision=1,frequency_hz=120,target_rad=1e-6,deadline_s=2.)
              and m['order_count']==2 and m['plan']['planned_stop']['stop_at_s']==400
              and m['plan']['planned_stop']['hold_s']==10, 'Changed production scope')
        manifests.append(m)
    old,new = manifests
    reference,measurement = [hardware(f) for f in PATHS.values()]
    check(reference==measurement,'Changed robot hardware or linked asset')
    for name,expected in {
            'mechanisms.json':'44cb2fd54f1a609a0ece1331dbf571230b6f4660f738b57f9d97dd09266a0ad0',
            'native_line/join.json':'057fd015e5eef80312a2c55b56bac996ad5ad247abb98ca3ef557c1ed29860d5',
            'wet_initial.json':'5f43450d7fae9d8541bf85f3459d9159e7e511425da9bedf6b9a8a9db1e34b0a',
            'q502_hardware.json':'1170cec9d120d34cb710e2e5cca16412686411d69074686084740b6cd0af4cd5',
    }.items():
        check(all(sha(f/name)==expected for f in PATHS.values()),'Changed shared hardware or wet state')
    check({k for k in old.keys()|new.keys() if old.get(k)!=new.get(k)}=={'s1_collector','source_sha256'}
          and dict(old['s1_collector'],rail=new['s1_collector']['rail'])==new['s1_collector'],
          'Changed study controls')
    for key in ('outputs/plantarena_plc_20261221/build03/plant_gc/PlantControl.st',
                'outputs/plantarena_plc_20261221/build03/build_receipt.json',
                'sim/materialflow/collector_dry.py','sim/materialflow/collector_redrive.py',
                'configs/design/s1_quality_release_v1.json'):
        check(old['source_sha256'][key]==new['source_sha256'][key], 'Controller or custody drift')
    return dict(zip(NAMES,manifests))


def hardware(folder):
    robot = read(folder/'robot_hardware.json')
    # USD anonymous layer handles contain process-local pointer values.
    # Preserve the names and content digests of every layer.
    topology = []
    for layer in robot['asset_layers']:
        identifier = layer['identifier']
        if identifier.startswith('anon:'):
            identifier = identifier.split(':',2)[-1]
        topology.append((identifier,layer['sha256']))
    robot['asset_layers'] = sorted(topology)
    return robot


def stream_row(f, name):
    raw = f.readline()
    check(raw.endswith(b'\n'), 'Missing or unfinished '+name)
    return json.loads(raw)


def observer(stream, gate, origin, frame):
    """Read exactly through the credited byte, including repeated camera clocks."""
    state,clock = None,None
    repeated = 0
    step = origin+frame
    end = gate['offset']
    check(type(end) is int and stream.tell()<end, 'Replayed observer offset')
    while stream.tell()<end:
        msg = stream_row(stream,'observer')
        check(stream.tell()<=end, 'Receipt offset inside a record')
        if 'state_ns' in msg:
            k = round(msg['state_ns']*120/1e9)
            if frame==1 and k<origin:
                continue
            check(k==step-1 and state is None, 'Unexpected controller clock')
            state = msg
        elif 'clock_ns' in msg:
            stamp = msg['clock_ns']
            k = round(stamp*120/1e9)
            if frame==1 and k<=origin:
                continue
            if k==step-1 and (frame-1)%240==12:
                check(abs(stamp*120-k*10**9)<240 and clock is None, 'Changed camera step')
                repeated += 1
            else:
                check(k==step and clock is None, 'Repeated, missing or stale clock')
                clock = stamp
        else:
            check(frame==1 and msg.get('ready') is True, 'Unexpected observer message')
    check(state is not None and state['state_ns']==gate['state_ns'] and
          clock is not None and clock==gate['clock_ns'],'Clock and observer disagreement')
    return state,clock,repeated


def guard(folder, frames, *, closed=False):
    timing = folder.with_name(folder.name+'_timing')
    start = read(timing/'origin.json')
    origin = start['origin_step']
    check(type(origin) is int and abs(start['origin_s']-origin/120)<1e-7,'Bad ROS2 origin')
    steps = read(folder/'clock_driver_checks.json')
    check(len(steps)==3 and all(abs(x['manual_dt_s']-1/120)<1e-8 and x['manual_steps']==1
          and not x['render_extra_steps'] for x in steps),'Manual clock failed')
    prior = start['initial_target']
    macro_targets = []
    repeats = worst = wait = 0
    count = 0
    buffered = False
    digest = hashlib.sha256()
    with ((timing/'observer.jsonl').open('rb') as log, (timing/'guard.jsonl').open('rb') as guards,
          gzip.open(timing/'clock_samples.jsonl.gz','rb') as samples,
          gzip.open(folder/'ros2_control_trace.jsonl.gz','rb') as commands):
        for n in range(1,frames+1):
            gate = stream_row(guards,'controller guard')
            sample = stream_row(samples,'joint sample')
            # The command gzip stream can be far behind a motionless arm.
            # A prefix can establish fresh guard and physical states, never
            # credit any missing command or count it as a closed campaign.
            if not buffered:
                try:
                    command = stream_row(commands,'applied robot command')
                except EOFError:
                    if closed:
                        raise
                    buffered = True
                else:
                    check(n==command['frame'] and command['sim_s']==sample['sim_s']
                          and command['target']==sample['after'] and command['reference']==sample['reference']
                          and command['token']==sample['token'], f'Robot command disagreement at {n}')
                    count += 1
            check(n==gate['frame']==sample['frame']
                  and gate['step']==sample['step']==origin+n
                  and gate['sim_s']==sample['sim_s'] and 0<=gate['wait_ns']<=2e9,
                  f'Robot command or deadline at {n}')
            msg,stamp,duplicates = observer(log,gate,origin,n)
            if duplicates:
                check((folder/'native_frames'/f'{(n-13)//240:06d}.png').is_file(),
                      'Repeated clock without matching captured frame')
            repeats += duplicates
            errors = check_observation(sample,msg,stamp,start['joints'],origin,n,prior)
            check(errors==gate['error_rad'],'Stale error vector')
            digest.update(json.dumps([n,sample['after'],sample['reference']],separators=(',',':')).encode())
            worst = max(worst,*errors.values())
            wait = max(wait,gate['wait_ns'])
            prior = sample['after']
            if n%12==0:
                macro_targets.append([sample['after'],sample['q'],sample['reference']])
        if closed:
            check(count==frames and not any(f.read(1) for f in (samples,commands,guards)),
                  'Inconsistent completed control horizon')
    return dict(credited=frames,dispatch_sha256=digest.hexdigest(),peak_rad=worst,max_wait_ms=wait/1e6,
                origin_step=origin,repeated_at_camera_steps=repeats,macro_targets=macro_targets,
                command_rows_checked=count,unconfirmed_command_rows=frames-count)


def grant_contact(macro,lane,tare,mechanics,plan,hi):
    """A protected feed request requires the indexed contact witness on that scan."""
    s = macro['station_images'][lane]
    cmd = macro['station_commands'][lane]
    lane_index = 1 if lane=='A' else 2
    density = hi[f'line[{lane_index}].productDensity']
    check(math.isfinite(density) and density>0 and density==macro['wet'][lane]['nozzleDensity'],
          'Wet density differs from native endpoint')
    request = macro['feed_commands_next'][lane]
    check(request in (0.,1.) and request==float(bool(cmd['valve'] and s['indexed'] and s['stopped']
          and s['item_id'] and s['clamp_closed'] and s['nozzle_down'] and s['load_kg']<1.1)),
          'Protected request disagreement')
    if not request:
        return None
    uid = s['item_id']
    zone = 'FILL_'+lane
    image = macro['instrument_image'][zone]
    check(uid.startswith(lane) and image['present']==[uid] and uid in image['seated'] and uid in image['stopped'],
          'Unbound active station')
    item = macro['items'][uid]
    force_z = sum(v[2] for group in ('support_forces_N','mechanism_contact_forces_N',
                  'handling_contact_forces_N','friction_forces_N') for v in item[group].values())
    support = item['support_forces_N'][zone][2]
    check(abs(force_z/9.81-tare-s['load_kg'])<1e-9 and support>0,
          'Unconfirmed support or load signal')
    minimum = math.inf
    for jaw,sign in [('Minus',1),('Plus',-1)]:
        name = 'Jaw'+jaw+'_'+lane
        reaction = sign*item['mechanism_contact_forces_N'][name][1]
        shift = sign*(macro['mechanism_positions_m'][name][1]-mechanics[name]['reference_m'][1])
        check(reaction>0 and shift>=plan['jaw_closed_indication_m'],'Unconfirmed jaw contact')
        minimum = min(minimum,reaction)
    head = 'Nozzle_'+lane
    check(mechanics[head]['reference_m'][2]-macro['mechanism_positions_m'][head][2] >
          plan['nozzle_stroke_m']-.003,'Unconfirmed nozzle stroke')
    return uid, support, minimum, density


def save_digest(data):
    return hashlib.sha256(json.dumps(data,separators=(',',':'),allow_nan=False).encode()).digest()


def request_target(frame,start,back):
    if start is None:
        return 0.
    def shape(n,d):
        x = min(1.,max(0.,n/d))
        return x*x*x*(10.+x*(-15.+6.*x))
    return force.f32(.27*shape(frame-start,216) if back is None else .27*(1-shape(frame-back,312)))


class Cut(plant.Reader):
    def __init__(self, folder, m, full, targets):
        super().__init__(folder,full)
        self.robot_targets = targets
        self.plan = m['plan']
        self.mechanics = read(folder/'mechanisms.json')
        self.contact = {}
        self.registers = {k:[] for k in ('dry_input','dry_output','dry_command','wet_input','wet_output',
                                         'wet_command','product_endpoint','package_station','rail_target')}
        self.grant_edges = []
        self.held = self.stop_samples = 0
        self.boundary = None
        self.dry_last = None
        self.prior_feed = [0.,0.]
        self.peak_gap = 0.
        self.peak_speed = 0.
        self.peak_drift = 0.
        self.parked = None
        self.prev_frame = self.left
        self.physical = self.macros(self.physical)
        self.dry = self.dry_images(self.dry)
        self.frames = self.measured(self.frames)

    def measured(self, source):
        for frame in source:
            n = frame['frame']
            check(frame['pre']==frame['post']==[force.f32(force.DT)],'Wrong physical callbacks')
            target = request_target(n,self.dispatch,self.retract)
            check(frame['target']==target,f'Unscheduled motion at {n}')
            self.registers['rail_target'].append(target)
            prior = self.prev_frame
            if self.permit is not None:
                if self.parked is None:
                    check(n==self.permit+1, 'Unobserved beginning of parked dwell')
                    self.parked=Parked(prior)
                self.parked.observe(frame)
            speed = (frame['p'][1]-prior['p'][1])*120
            pose_speed = math.dist(frame['p'],prior['p'])*120
            require_stationary = (self.dispatch is None or
                (n>=self.dispatch+240 and self.retract is None) or
                (self.retract is not None and n>=self.retract+360))
            if require_stationary:
                seat = -.75 if self.dispatch is not None and self.retract is None else -1.02
                drift = math.dist(frame['p'],(3.15,seat,.92))
                self.peak_drift = max(self.peak_drift,drift)
                check(drift<=.002 and math.hypot(*frame['v'])<=.005 and pose_speed<=.005,
                      'Stationary allowance exceeded')
            self.peak_speed = max(self.peak_speed,pose_speed,math.hypot(*frame['v']))
            check(self.peak_speed<=.35,'Excessive pose-derived or reported speed')
            self.peak_gap = max(self.peak_gap,abs(speed-frame['v'][1]))
            self.prev_frame = frame
            yield frame

    def macros(self, source):
        for i,macro in enumerate(source):
            robot = macro['robot']
            check(robot['frame']==12*(i+1) and self.robot_targets[i]==[
                robot['joint_targets'],robot['joints'],robot['ros2_reference_targets']],
                'Physical state and controller image disagree')
            self.macro = macro
            yield macro

    def dry_images(self, source):
        for row in source:
            self.dry_last = row
            self.registers['dry_input'].append(save_digest(row['written']))
            self.registers['dry_output'].append(save_digest([row['qw'],row['ql']]))
            self.registers['dry_command'].append(save_digest(row['decoded']))
            yield row

    def interval(self,t,tx,signal,delta,lo,hi):
        f = 12*(t-JOIN+1)
        q = tx['qw']
        self.registers['wet_input'].append(save_digest(tx['written']))
        self.registers['wet_output'].append(save_digest([q,tx['ql']]))
        self.registers['wet_command'].append(save_digest([q[k] for k in plant.OUTPUTS]))
        self.registers['product_endpoint'].append(save_digest([[hi[name+'.'+field] for field in plant.TOTAL]
                                                              for name in plant.HEADS]))
        prior = set(self.granted)
        super().interval(t,tx,signal,delta,lo,hi)
        for uid in sorted(self.granted.keys()-prior):
            self.grant_edges.append(dict(item=uid,interval=t-JOIN+1,batch=self.granted[uid][1]))
        scan = self.dry_last
        check(scan['block']=='S' and scan['frame']==f and self.macro['tick']==5*f,
              'Macro alignment')
        check(tx['req']==[self.prior_feed[0],float(q[28] or (q[30] and self.prior_feed[1]))],
              'Wet action lacks previous request')
        state = scan['qw'][366]
        check(q[121]==int(state in (1,2)),'Hold and wet control disagree')
        if state in (1,2):
            self.stop_samples += 1
            if self.boundary is None:
                self.boundary = f
            check(f>=48000 and (q[50],q[74])==(1,1),'Unsanctioned hold or release')
        if state==2:
            self.held += 1
            check(not scan['qw'][369] and q[15]==6 and not any(q[k] for k in (28,29,43))
                  and q[30]==1 and tx['written'][5]==5 and tx['written'][11]==tx['written'][13]==1,
                  'Unsafe stopped image')
        for i,k in enumerate('AB'):
            reading = grant_contact(self.macro,k,self.tare,self.mechanics,self.plan,hi)
            self.prior_feed[i] = self.macro['feed_commands_next'][k]
            check(self.prior_feed[i]==float(bool(scan['qw'][173+i]&16))
                  and self.macro['station_commands'][k]==scan['decoded']['fill'][k],
                  'Physical command differs from PLC')
            if reading:
                uid,support,jaw,rho = reading
                witness = self.contact.setdefault(uid,dict(first_frame=f,last_frame=f,samples=0,
                    min_support_N=support,min_jaw_N=jaw,min_density_kg_m3=rho,max_density_kg_m3=rho))
                witness['samples'] += 1
                witness['last_frame'] = f
                witness['min_support_N'] = min(witness['min_support_N'],support)
                witness['min_jaw_N'] = min(witness['min_jaw_N'],jaw)
                witness['min_density_kg_m3'] = min(witness['min_density_kg_m3'],rho)
                witness['max_density_kg_m3'] = max(witness['max_density_kg_m3'],rho)
        self.registers['package_station'].append(save_digest([self.macro[k] for k in
            ('station_commands','feed_commands_next','commands_m_s','mechanism_positions_m')]))

    def finished(self,complete):
        if complete:
            for source in (self.dry,self.routes,self.frames,self.waste,self.physical):
                check(next(source,None) is None,'Extra physical records')
        motion = plant.motion(self.history,self.dispatch,self.retract,self.permit,
                              commissioned=True) if self.permit else None
        packages = {}
        for uid in sorted(self.departed):
            if self.by_item[uid][0]>0:
                summary = plant.candidate(self.by_item[uid],uid[0],self.limits)
                packages[uid] = dict(summary,grant_frame=self.granted[uid][0]*12,
                                     station_exit_frame=self.exit[uid],after_grant_kg=self.tails[uid])
        check(abs(self.unassigned[0]) < self.limits['unassigned_kg'],'Unassigned liquid')
        return dict(steps=self.left['frame'],motion=motion,peak_gap_m_s=self.peak_gap,
                    post_clearance=self.parked.summary() if self.parked else None,
                    peak_speed_m_s=self.peak_speed,peak_stationary_error_m=self.peak_drift,
                    first_b=dict(dispatch_frame=self.b_command,motion_frame=self.b_motion,
                                 max_shift_before_clearance_m=self.max_preclearance_displacement,
                                 min_support_N=self.min_support),
                    dispatch=self.dispatch,returning=self.retract,permit=self.permit,
                    first=self.first,grants=self.grant_edges,feed_contacts=self.contact,
                    products=packages,volume_ledgers=dict(cup=self.cup,line=self.line,
                    receiver=self.receiver,opening_cup=self.cup_total,unassigned=self.unassigned),
                    held_intervals=self.held,hold_request_frame=self.boundary,
                    strokes=self.strokes, mass_com_inertia_max=self.errors,
                    dry_sha256=self.dry_digest.hexdigest(),wet_sha256=self.wet_digest.hexdigest())


def campaign(folder,key,path):
    check(path.name=='report.json','Supply a campaign report')
    report = read(path)
    check(report['manifest']==PINS[key] and report['result']==sha(folder/'result.json') and
          report['verified'] is True and report['failures']=={} and report['formal_rank'] is None and
          report['customer_release'] is False and report['physical_qualification'] is False,
          'Failed, missing, or mismatched campaign result')
    series = read(folder.parent/'series.json')
    attempt, = series['attempts']
    check(series['final_attempt']==series['max_attempts']==1 and series['ros2_stack']=='isaac'
          and attempt['activated'] is True and attempt['exit_code']==0
          and attempt['classification']=='final' and attempt['outputs_written']==['result.json']
          and attempt['timed_out'] is False and attempt['last_startup_stage']=='closed',
          'Censored or failed launch')
    layers = {}
    for layer in ('hold','clock','qa','product','physical','twin'):
        file = path.parent/(layer+'.json')
        check(sha(file)==report['evidence'][layer]['result'],'Different '+layer+' receipt')
        layers[layer] = read(file)
    stages = report['chain']
    result = read(folder/'result.json')
    qa = layers['qa']
    n = result['samples']
    check(n==stages['samples']==qa['samples']==layers['physical']['intervals']==layers['hold']['coupled']
          ==layers['twin']['through_s_scans'] and n*12==layers['clock']['credited']==
          layers['clock']['controller_updates']==stages['robot_updates']
          and n*5==qa['dry_transactions']==layers['twin']['dry_transactions']
          and 0<n<=9000 and abs(result['final_sim_s']-n/10)<1e-7,'Wrong closed horizon')
    check(result['component_endpoint'] and result['component_expectation_met'] and not result['whole_testbed_qualified']
          and qa['passed'] and qa['customer_released']==[] and not qa['grade_certified']
          and not qa['assay_performed'] and qa['mechanical_exits']==2
          and layers['hold']['held_wet']==100 and layers['hold']['held_dry']==200
          and layers['twin']['verified'] and not layers['twin']['prefix_only']
          and layers['physical']['manifest_sha256']==PINS[key] and layers['twin']['manifest_sha256']==PINS[key],
          'Missing independent scope')
    restart = read(folder/'planned_stop_restart.json')
    check(restart==result['planned_stop']['restart'] and restart['tick']==5*restart['frame']
          and restart['tick']==qa['controller_restart']['tick']
          and restart['restored']['redrive']['verified_images_sha256']==qa['controller_restart']['image_digest']
          and restart['restored']['redrive']['mismatches']==restart['restored']['redrive']['physical_events_issued']==0,
          'Unverified restart')
    check(set(qa['receipts'])=={'A000','B000'} and qa['receipts']['A000']['destination']=='REJECT'
          and qa['receipts']['B000']['destination']=='QA' and qa['receipts']==result['quality_release']['receipts'],
          'Wrong terminal identity')
    return dict(samples=n,identifier=sha(path),receipts=qa['receipts'],restart_tick=restart['tick'],
                stop_ticks=qa['stop_ticks'],products=layers['product']['products'],
                process=layers['physical']['receipts'], motion=layers['physical']['physical_motion_accepted'],
                stock_in_process=layers['product']['wip_kg'],package_count=layers['product']['filled'])


def review(key,m,intervals,report=None):
    folder = PATHS[key]
    complete = intervals is None
    timing = folder.with_name(folder.name+'_timing')
    check(not any((folder/k).exists() for k in FAILURES) and not (timing/'rejected_step.json').exists(),
          'Failed, rejected or interrupted acquisition')
    check((folder/force.LOG).is_file()==(key=='point'),'Unexpected actuator log')
    authority = campaign(folder,key,report) if complete else None
    n = authority['samples'] if complete else intervals
    check(type(n) is int and 0<n<=9000,'Invalid interval cut')
    clock = guard(folder,12*n,closed=complete)
    witness = twin.replay(folder,None if complete else n)
    check(witness['manifest_sha256']==PINS[key] and witness['verified'] and
          witness['dry_transactions']==5*n and witness['through_s_scans']==n and
          witness['prefix_only']==(not complete),'Incomplete controller replay')
    consumer = Cut(folder,m,complete,clock.pop('macro_targets'))
    measured = plant.native(folder,JOIN+n,complete,consumer)
    physical = consumer.finished(complete)
    check(physical['steps']==12*n and witness['pump_strokes']==physical['strokes']
          and witness['clearance_dry_tick']==(physical['permit']*5 if physical['permit'] else None),
          'Clearance handshake')
    if n>=4000:
        check(physical['hold_request_frame']==48000, 'Planned stop timing')
    if complete:
        verify_closure(authority,physical)
    motion = physical['motion']
    rail_ok = bool(motion and motion['velocity_consistent'] and physical['peak_gap_m_s']<=.005)
    applied = None
    if key=='point':
        applied = force.audit(folder,None if complete else n*12)
        check(applied['frames']==12*n and applied['departure']==physical['dispatch']
              and applied['returning']==physical['returning'] and applied['complete']==complete,
              'Mismatched force time')
    return dict(manifest=PINS[key],samples=n,clock=clock,twin=witness,hydraulics=measured,
                physical=physical,motion_passed=rail_ok,force=applied,closure=authority),consumer.registers


def verify_closure(authority,physical):
    full = authority['process']
    check(full['coupled_wet_images']==physical['wet_sha256'] and full['coupled_dry_images']==physical['dry_sha256']
          and full['measured_after_station_exit']==physical['products'] and
          full['clearance_frame']==physical['permit'] and full['motion']==physical['motion'] and
          full['grants']==len(physical['grants'])==authority['package_count'] and
          authority['motion']==physical['motion']['velocity_consistent'] and physical['held_intervals']==100,
          'Campaign crosscheck failed')


class Parked:
    """Additional diagnostic, deliberately separate from the frozen travel windows.

    Compare net pose with integrated signed Y velocity over the *entire*
    period at home. An early disagreement cannot disappear on a later return.
    """
    def __init__(self, first):
        self.start=self.previous=first
        self.right=self.trap=self.worst=self.travel=0.
        self.breach=None
        self.nonzero=0

    def observe(self, row):
        n=row['frame']
        v=row['v'][1]
        prior=self.previous
        check(n==prior['frame']+1 and math.isfinite(v) and math.isfinite(row['p'][1])
              and row['target']==0., 'Unbound or non-stationary rail sample')
        self.right+=v/120
        self.trap+=(v+prior['v'][1])/240
        self.travel=row['p'][1]-self.start['p'][1]
        self.worst=max(self.worst,abs(self.right-self.travel),abs(self.trap-self.travel))
        if self.worst>.002 and self.breach is None:
            self.breach=n
        self.nonzero+=int(v!=0.)
        self.previous=row

    def summary(self):
        return dict(first_frame=self.start['frame'],last_frame=self.previous['frame'],
                    nonzero_velocity_steps=self.nonzero,displacement_m=self.travel,
                    right_integral_m=self.right,trapezoid_integral_m=self.trap,
                    peak_error_m=self.worst,first_over_2mm_frame=self.breach,
                    diagnostic_passed=self.breach is None)


def differences(x,y,dry=False,frames=False):
    count = 0
    first = last = None
    for i,(a,b) in enumerate(zip(x,y)):
        if a==b:
            continue
        count += 1
        moment = dict(index=i+1, frame=i+1 if frames else 12*(i+1))
        if dry:
            moment.update(frame=(i//5)*12+(6 if i%5<2 else 12),block='KCKCS'[i%5])
        if first is None:
            first = moment
        last = moment
    return dict(shared=min(len(x),len(y)),different=count,first=first,last=last,
                joint_only=max(0,len(x)-len(y)),point_only=max(0,len(y)-len(x)))


def compare_products(x,y):
    changed = []
    for uid in sorted(x.keys()|y.keys()):
        if x.get(uid)!=y.get(uid):
            changed.append(dict(item=uid,joint=x.get(uid),point=y.get(uid)))
    return changed


def outcome(arms,streams,complete):
    a,b = [arms[k] for k in NAMES]
    old,new = [r['physical'] for r in (a,b)]
    measured = {}
    for k in streams['joint']:
        measured[k] = differences(streams['joint'][k],streams['point'][k],dry=k.startswith('dry_'),
                                  frames=k=='rail_target')
    check(all(v['shared']==min(a['samples'],b['samples'])*(5 if k.startswith('dry_') else
              12 if k=='rail_target' else 1) for k,v in measured.items()), 'Truncated comparison')
    changed = compare_products(old['products'],new['products'])
    keys = ('dispatch','returning','permit','hold_request_frame','held_intervals','grants',
            'strokes','volume_ledgers','first')
    process = [k for k in keys if old[k]!=new[k]]
    for k in ('dispatch_frame','motion_frame'):
        if old['first_b'][k]!=new['first_b'][k]:
            process.append('first_b.'+k)
    if changed:
        process.append('products')
    if a['samples']!=b['samples']:
        process.append('horizon')
    if complete:
        for k in ('receipts','stop_ticks','restart_tick','stock_in_process','package_count','products'):
            if a['closure'][k]!=b['closure'][k]:
                process.append('closure.'+k)
    prior = bool(old['motion'] and not old['motion']['velocity_consistent'] and
                 old['motion']['legs']['index']['trapezoid_error_m']>.002)
    improved = prior and b['motion_passed'] and b['force']['impulse_passed']
    rest=new.get('post_clearance')
    consistent=bool(rest and rest['last_frame']==b['samples']*12 and rest['diagnostic_passed'])
    divergence=any(x['different'] or x['joint_only'] or x['point_only'] for x in measured.values())
    same_target=a['clock']['dispatch_sha256']==b['clock']['dispatch_sha256']
    if improved and complete:
        check(a['closure'] and b['closure'],'Missing campaign layer')
    return dict(matched_registers_and_targets=measured,changed_packages=changed,
                changed_process_fields=process,controller_targets_identical=
                a['clock']['dispatch_sha256']==b['clock']['dispatch_sha256'],
                historical_discrepancy_reproduced=prior,force_motion_checks_passed=bool(improved),
                component_candidate=bool(complete and improved),
                additional_dwell_consistent=consistent,
                requires_explanation=bool(process or divergence or not same_target or not consistent),
                replacement_supported=bool(complete and improved and consistent and not process
                                           and not divergence and same_target))


def evaluate(intervals, reports, result):
    manifests = bind()
    arms = result['arms']
    streams = {}
    for key in NAMES:
        try:
            arms[key],streams[key] = review(key,manifests[key],intervals,reports[key])
        except Exception as exc:
            result['failures'][key] = dict(type=type(exc).__name__,error=str(exc))
    if result['failures']:
        return
    pending = {k:a['clock']['unconfirmed_command_rows'] for k,a in arms.items()
               if a['clock']['unconfirmed_command_rows']}
    result.update(outcome(arms,streams,intervals is None),verified=not pending,
                  pending_command_rows=pending,controller_commands_complete=not pending,
                  evidence_status='pending_command_replay' if pending else
                                  'closed_comparison' if intervals is None else 'verified_prefix')
    if pending:
        check(intervals is not None,'Missing closed command stream')
        result.update(component_candidate=False,replacement_supported=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cut = parser.add_mutually_exclusive_group(required=True)
    cut.add_argument('--intervals',type=int)
    cut.add_argument('--frames',type=int)
    cut.add_argument('--closed',action='store_true')
    for i,k in enumerate(NAMES,1):
        parser.add_argument('--'+k+'-report',type=Path,default=POOL/f'plant0{i}/closed01/report.json')
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    if args.frames is not None:
        check(args.frames>0 and args.frames%12==0,'Use whole 12-frame intervals')
    n = None if args.closed else (args.frames//12 if args.frames is not None else args.intervals)
    check(all(not args.output.resolve().is_relative_to(folder.parent) for folder in PATHS.values()),
          'Preserve acquisition evidence')
    reports = dict(joint=args.joint_report,point=args.point_report)
    result = dict(verified=False,failures={},arms={},reader=sha(Path(__file__)),dependencies=READERS,
                  intervals=n,scope='closed comparison' if args.closed else 'fixed prefix only',
                  customer_release=False,formal_rank=None,whole_testbed_qualified=False,physical_pairs_added=0,
                  replacement_supported=False,component_candidate=False)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        try:
            evaluate(n,reports,result)
        except Exception as exc:
            result['failures']['joint_review'] = dict(type=type(exc).__name__,error=str(exc))
        json.dump(result,f,allow_nan=False,indent=2)
        f.write('\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ('arms','dependencies','changed_packages')}))
    if not result['verified']:
        raise SystemExit(2 if not result['failures'] and result.get('pending_command_rows') else 1)


if __name__=='__main__':
    main()
