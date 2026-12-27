"""Physical and archived sources. Both emit timed public observations and private boundary ledgers."""
import csv
from contextlib import chdir
import math
from pathlib import Path

from .pilot_profile import PACK, ROBOT_DELAY_S, ROBOT_GRACE_S, load, put, sha

ROOT=PACK.parents[2]
ROBOT_ROOT=ROOT/"docs/evidence/s1-m1ea-20261204/short_v1/readers"
ON, OFF = 360, 1800


def hydraulic_network(profile, maintenance):
    import wntr
    from wntr.network.controls import SimTimeCondition, Control, ControlAction
    o=profile['objects']
    params={c['id']:c['parameters'] for c in o['testbed']['components']}
    capacity=params['receiver']['capacity']['value']
    demand=params['customer']['demand']['value']
    end=o['scenario']['end_tick']
    wn=wntr.network.WaterNetworkModel()
    wn.options.time.duration=end
    wn.options.time.hydraulic_timestep=1
    wn.options.time.report_timestep=1
    wn.options.time.rule_timestep=1
    h=wn.options.hydraulic
    h.demand_model='PDD'; h.required_pressure=8.; h.minimum_pressure=0.; h.pressure_exponent=.5
    h.inpfile_units='LPS';h.accuracy=.0001
    wn.add_reservoir('SOURCE',base_head=params['source']['head']['value'])
    wn.add_junction('PUMP_OUT', elevation=0.)
    wn.add_junction('MANIFOLD', elevation=0.)
    wn.add_junction('CUSTOMER',base_demand=demand,elevation=0.)
    wn.add_tank('BUFFER',elevation=6.,init_level=4.*params['receiver']['initial_fraction']['value'],min_level=0.,max_level=4.,
                diameter=math.sqrt(capacity/math.pi),min_vol=0.)
    # A checked low-head reserve makes degraded pressure/service measurable even at minimum tank level.
    wn.add_reservoir('RESERVE',base_head=params['reserve']['head']['value'])
    wn.add_curve('PUMP_CURVE','HEAD',[(0.,11.3),(.004,9.4),(.009,3.)])
    wn.add_pump('PUMP','SOURCE','PUMP_OUT',pump_type='HEAD',pump_parameter='PUMP_CURVE')
    wn.add_pipe('FILTER','PUMP_OUT','MANIFOLD',length=15.,diameter=.12,roughness=120,minor_loss=params['stage']['minor_loss']['value'])
    wn.add_pipe('BUFFER_PIPE','MANIFOLD','BUFFER',length=4.,diameter=.15,roughness=120)
    wn.add_pipe('OUTLET','MANIFOLD','CUSTOMER',length=12.,diameter=.12,roughness=120)
    wn.add_pipe('RESERVE_PIPE','RESERVE','MANIFOLD',length=80.,diameter=.08,roughness=120,check_valve=True)
    if maintenance:
        pump=wn.get_link('PUMP')
        for t,status in ((ON,wntr.network.LinkStatus.Closed),(OFF,wntr.network.LinkStatus.Open)):
            wn.add_control('pump_'+str(t),Control(SimTimeCondition(wn,'=',t),ControlAction(pump,'status',status)))
    return wn


def water_arm(folder, profile, maintenance):
    import wntr
    from wntr.epanet.toolkit import ENepanet
    o=profile['objects'];vol=o['testbed']['components'][3]['parameters']['capacity']['value']
    demand=o['testbed']['components'][4]['parameters']['demand']['value'];end=o['scenario']['end_tick']
    wn=hydraulic_network(profile,maintenance)
    folder.mkdir();prefix=folder/'hydraulic'
    # EPANET embeds its input filename in the binary header. The CLI owns one
    # solver per Python process. Keep the native filename stable across runs.
    with chdir(folder):
        result=wntr.sim.EpanetSimulator(wn).run_sim(file_prefix='hydraulic',version=2.2,convergence_error=True)
    if result.error_code is not None:raise RuntimeError(f'EPANET solver status {result.error_code}')
    if list(result.node['pressure'].index)!=list(range(end+1)):raise ValueError('Incomplete hydraulic report schedule')
    pressure=result.node['pressure']; out=result.node['demand']['CUSTOMER'];rates=result.link['flowrate'];status=result.link['status']['PUMP']
    # EPANET stores tank level as pressure head above tank bottom. Cylinder area is capacity/4.
    volume=pressure['BUFFER']*float(vol/4)
    rows=[];frames=[]
    with (folder/'boundary.csv').open('x',newline='',encoding='utf8') as f:
        writer=csv.writer(f);writer.writerow(['t_s','tank_m3','next_tank_m3','demand_m3_s','delivered_m3_s',
            'pump_m3_s','reserve_m3_s','into_tank_m3_s','customer_pressure_m','pump_open'])
        for t in range(end):
            vals=[float(volume.iloc[t]),float(volume.iloc[t+1]),demand,float(out.iloc[t]),float(rates['PUMP'].iloc[t]),
                  float(rates['RESERVE_PIPE'].iloc[t]),float(rates['BUFFER_PIPE'].iloc[t]),float(pressure['CUSTOMER'].iloc[t])]
            if not all(math.isfinite(v) for v in vals):raise RuntimeError('Non-finite native output')
            writer.writerow([t,*vals,int(status.iloc[t]>0)])
            rows.append([t,*vals,int(status.iloc[t]>0)])
            frames.append(float(volume.iloc[t]))
    native=ENepanet(version=2.2)
    dll=Path(native.ENlib._name)
    return frames,rows,{'backend':'WNTR EpanetSimulator / EPANET 2.2','wntr_version':wntr.__version__,
         'engine_library':dll.name,'engine_sha256':sha(dll),'native_report_rows':end+1,'maintenance':maintenance,
         'inp_sha256':sha(prefix.with_suffix('.inp')),'binary_sha256':sha(prefix.with_suffix('.bin'))}


def robot_arm(folder,profile,delayed):
    cycle=load(ROBOT_ROOT/'cycle_audit_readback.json');boundary=load(ROBOT_ROOT/'boundary_readback.json')
    shipped=sorted([i for route in boundary['shipped_per_route'].values() for i in route])
    if not boundary['passed'] or sorted(cycle['physically_exported_ids'])!=shipped or len(shipped)!=len(set(shipped)):
        raise ValueError('Native custody readers disagree')
    end=profile['objects']['scenario']['end_tick']
    components=profile['objects']['testbed']['components']
    grace=components[4]['parameters'].get('deadline_grace_s',{'value':ROBOT_GRACE_S})['value']
    case_delay=components[3]['parameters'].get('case_delay_s',{'value':ROBOT_DELAY_S})['value'] if delayed else 0
    intervals=[];receipts=[]
    for n,item in enumerate(shipped):
        times=cycle['event_derived_stage_times'][item]
        start=times['Q502_supported_receipt_s'];finish=times['Q502_departure_s']
        export=times['actual_supported_export_s']
        # Explicit illustrative delay applied to the first part's departure and export during replay.
        delay=case_delay if n==0 else 0
        intervals.append([start,finish+delay])
        receipts.append({'body':item,'due':math.ceil(export)+grace,'observed_export':math.ceil(export+delay)})
    frames=[sum(lo<=t<hi for lo,hi in intervals) for t in range(end)]
    folder.mkdir()
    put(folder/'robot-witness.json',{'receipts':receipts,'occupancy_intervals':intervals,'synthetic_delay_s':case_delay,
                                    'source_files':{n:sha(ROBOT_ROOT/n) for n in ('cycle_audit_readback.json','boundary_readback.json')}})
    return frames,receipts,{'backend':'archived short_v1 event replay','synthetic_case':delayed,
                            'observed_source':'archived supported receipt and departure timestamps','new_native_run':False}
