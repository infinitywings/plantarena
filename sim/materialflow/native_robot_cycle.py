"""Fresh same-body fill/closure/inspection -> actual robot -> supported export.

Prepared inlet, native motor control and finite commissioning orders remain
explicit boundaries; this driver cannot qualify the full factory by itself.
A plan with a 'native_line' section replaces the prepared-inlet dosing FMU by the
native production-and-filling plant (plan F2): the fillers then dose actual product
from the wet line's receiver, admitted by a passed F1 native filling audit.
"""
import argparse
import collections
from dataclasses import asdict,replace
from datetime import datetime,timezone
import gc
import gzip
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import sys
import time
import traceback

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from sim.materialflow.dry_chain import BeltDrive,DryChainController,ZoneReading,topology
from sim.materialflow.transfers import PhysicalCustody
from sim.materialflow.filling import Contents,FillerControl,FillerReading,body_properties,protect_feed
from sim.materialflow.wet_bridge import WetBridge
from sim.materialflow.native_line_bridge import NativeLineBridge
from sim.materialflow import s1_campaign
from sim.materialflow import partial_result  # M1e-a process change B
from sim.materialflow import zone_visibility  # M1e-a revisions 6 and 12
from sim.materialflow.capping import CapControl
from sim.materialflow.weighing import WeighControl,WeighReading
from sim.materialflow.handling import HandlingControl,HandlingDryChain
from sim.materialflow.handling_observer import HandlingObserver
from sim.materialflow.cell_control import CellControl,CyclePathSweepControl,fixture_is_parked
from sim.materialflow.receiving import OutboundControl
from sim.materialflow.receiving_observer import ReceivingObserver
from sim.materialflow import frame_fastpath as fp  # M1e-a revision 15a
from sim.materialflow import section_profile  # M1e-a revision 15d
from sim.materialflow import json_splice  # M1e-a revision 17

parser=argparse.ArgumentParser()
parser.add_argument('--manifest-only',action='store_true',help='Validate and snapshot inputs without starting any simulator')
parser.add_argument('--output',type=Path,required=True)
parser.add_argument('--case',choices=['nominal','weak_closure'],required=True)
parser.add_argument('--s1-speed-mode', choices=['baseline','optimized'], help='paired S1 development trial only')
parser.add_argument('--s1-clock-guard',action='store_true',help='Require observed JTC state and applied-target evidence at each step of the S1 short rehearsal')
parser.add_argument('--s1-quality-hold',action='store_true',help='Development-only external QA segregation on the guarded S1 short profile')
parser.add_argument('--s1-collector-v3',action='store_true',help='Shared wet and dry V3 PLC with the physical startup collector')
parser.add_argument('--s1-rail-force',action='store_true',help='Use the registered discrete force rail in a V3 development rehearsal')
parser.add_argument('--s1-rail-band',action='store_true',help='Select the registered repeated-endpoint damping control for the force rail')
parser.add_argument('--weak-body',choices=['A000'],help='S1 mixed commissioning case, only the specified original package has weak retention')
parser.add_argument('--inspection-profile',type=Path,default=ROOT/'configs/design/q502_retention_v7.json',help='Optional actual-contact Q502 fixture profile; no payload-force boundary')
parser.add_argument('--fixture-preflight',action='store_true',help='Only qualify idle fixture encoders/contact readback; never a loading/proof result')
parser.add_argument('--robot-path-preflight',action='store_true',help='Unloaded actual motor sweep through all station poses; no production/proof credit')
parser.add_argument('--fixture-gate',type=Path,help='Source-matched independent idle-fixture audit required for full inspection runs')
parser.add_argument('--robot-path-gate',type=Path,help='Source-matched independent unloaded actual motor/contact path audit required for full inspection runs')
parser.add_argument('--plan',type=Path,default=ROOT/'configs/design/robot_packaging_commissioning_v2.json')
parser.add_argument('--wet-gate',type=Path,default=ROOT/'outputs/materialflow_filling_20261026/wet_coupling_v10/result.json')
parser.add_argument('--inlet-gate',type=Path,default=ROOT/'outputs/materialflow_filling_20261026/wet_dilution_v10/result.json')
parser.add_argument('--native-line-gate',type=Path,help='Passed F1 native filling audit readback; required by a native_line plan')
parser.add_argument('--unload-profile',type=Path,default=ROOT/'configs/design/robot_unloading_v2.json')
parser.add_argument('--order-count',type=int,default=2)
parser.add_argument('--maximum-sim-s',type=float,default=900.)
parser.add_argument('--maximum-wall-s',type=float,default=10800.)
parser.add_argument('--profile-sections',action='store_true',help='M1e-a revision 15d: opt-in wall-time section timers of the frame loop '
    '(profile_sections.json) and an app.update() render benchmark after every output is closed; off by default')
parser.add_argument('--record-period-s',type=float,default=0.,help='Optional actual viewport capture interval; zero disables recording')
parser.add_argument('--record-after-s',type=float,default=0.)
parser.add_argument('--record-before-s',type=float)
parser.add_argument('--robot-control',choices=['native_motor_targets','ros2_control'],default='native_motor_targets',
    help='Arm actuation: adapter-written joint targets, or the in-process ros2_control JointTrajectoryController fed by the external motion client (sub-phase R1b)')
parser.add_argument('--cell-control',choices=['python','plc_iec','plc_dry','plc_plant'],default='python',
    help='Cell supervisor: in-process Python controllers, or the IEC 61131-3 program on the official OpenPLC runtime (sub-phase R2d)')
parser.add_argument('--cell-plc-build',type=Path,help='Robot-cell PLC build folder (setup/build_cell_plc.py); required by --cell-control plc_iec')
parser.add_argument('--robot-jobs',choices=['adapter','plc_bridge'],default='adapter',
    help='Who turns the cell command into ROS2 goals: the in-process adapter, or the external robot job server fed the PLC words (R3)')
parser.add_argument('--dose-coupling',action='store_true',help='C2: the plant PLC build grants and meters the dry fillers\' dose requests (needs --cell-control plc_plant)')
parser.add_argument('--dry-trace',action='store_true',help='R4-0: record every dry-line controller call and glue input in call order (dry_call_trace.jsonl.gz)')
parser.add_argument('--c3-checkpoint-frame',type=int,help='C3 segment 1: coordinated checkpoint after block S of this macro frame (wet owner and worker state; the PLC by its journal)')
parser.add_argument('--c3-crash-frame',type=int,help='C3 segment 1: declared crash (hard exit, no cleanup) after this frame; needs --c3-checkpoint-frame')
parser.add_argument('--c3-resume',type=Path,help='C3 segment 2: restore every participant from this segment-1 attempt folder and re-execute Isaac to its checkpoint frame')
parser.add_argument('--boundary-backpressure-hold-s',type=float,help='S0-1N: boundary collection paused from the start until this long after the first dock_full refusal, then resumed')
parser.add_argument('--surface-rest-off',action='store_true',help='S0-1N v3: a deck whose commanded surface velocity is exactly zero has its PhysX surface-velocity API switched off (resting-creep fix)')
parser.add_argument('--boundary-supply',type=Path,help='Goal 2 M1 D4: boundary supply profile (container ingress and lid magazine refill by external suppliers); absent: pre-placed staging only')
parser.add_argument('--scrap-tray-exchange',action='store_true',help='S0-1N v4: a full Q502 scrap tray is exchanged (its lids leave the model) while Q502 is idle, parked and robot-clear')
parser.add_argument('--grip-hold-lock',type=Path,help='S0-2N Amendment 2: declared self-locking jaw hold (configs/design/grip_hold_lock_v1.json)')
parser.add_argument('--arm-velocity-feedforward',action='store_true',help='S0-2N Amendment 3: arm joint drives get the reference trajectory rate as velocity target')
parser.add_argument('--ros2-arm-velocity-feedforward',action='store_true',help='Goal 2 M1e-a revision 14 (development only): on the ROS 2 path, arm joint drives get the rate of the reference the JointTrajectoryController follows as velocity target; the controller keeps the position targets')
parser.add_argument('--drop-recovery',type=Path,help='S0-2N: declared drop tray, forced mid-carry release, grip-load instruments and controller drop recovery (configs/design/drop_recovery_v1.json)')
parser.add_argument('--grip-load-instruments',type=Path,help='Goal 2 M1e-a: the S0-2N grip-load instruments alone, record only (jaw contact points; lid contacts with the jaws, the tool carrier and the floor), without the drop tray or the forced release (configs/design/grip_load_instruments_v1.json)')
parser.add_argument('--development-unadmitted',action='store_true',help='Development diagnostic only: skip the source-matched Q502 preflight gates; the episode carries no qualification credit')
args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
design_path=ROOT/'configs/design/material_chain_v2.json';plan_path=args.plan.resolve()
design=json.loads(design_path.read_text());plan=json.loads(plan_path.read_text())
package_path=ROOT/plan['package_profile'];package=json.loads(package_path.read_text())
cap_plan_path=ROOT/plan['capper_plan'];cap_plan=json.loads(cap_plan_path.read_text())
transfer_path=ROOT/plan['robot_transfer_profile'];transfer_plan=json.loads(transfer_path.read_text())
proof_plan_path=args.inspection_profile.resolve() if args.inspection_profile else None
proof_plan=json.loads(proof_plan_path.read_text()) if proof_plan_path else None
if proof_plan is None:raise ValueError('Continuous cycle requires the actual Q502 fixture')
if args.case!='nominal' and not proof_plan.get('reject_recovery'):raise ValueError('Rejected-package recovery must be implemented and admitted before a full weak-closure cycle')
# S0-1N v3: wall cap 36,000 s, since 3600 s of simulation takes about 27,000 s of wall at the measured 7.5x (acceptance v2).
if args.drop_recovery and (args.cell_control!='python' or args.robot_jobs!='adapter'):raise ValueError('S0-2N drop recovery is declared for Python cell control only')
if args.drop_recovery and args.grip_load_instruments:raise ValueError('The drop recovery profile carries its own grip-load instruments')
# Goal 2 M1 W3a (D5): caps 3,600 s / 36,000 s for every plan; 10,800 s / 129,600 s only for a declared S1 campaign plan.
# M1e-a completion run: a --development-unadmitted run of a plan that is not an S1 plan may raise the wall cap to 64,800 s.
s1_caps=s1_campaign.check_horizon(args.maximum_sim_s,args.maximum_wall_s,args.order_count,plan,development_unadmitted=args.development_unadmitted)
s1_plan=s1_campaign.check_profiles(plan,args,ROOT)
# Goal 2 M1e-a revision 14 (docs/scenarios/S1_M1EA_D3_FEEDFORWARD_20261205_EN.md): opt-in, ROS 2 path only. Under an S1
# plan only when the plan pins s1_campaign.flags.ros2_arm_velocity_feedforward true (section 9; check_profiles pins it).
if args.ros2_arm_velocity_feedforward:
    if args.robot_control!='ros2_control':raise ValueError('The ROS 2 arm velocity feedforward needs --robot-control ros2_control')
    if args.arm_velocity_feedforward:raise ValueError('Choose one arm velocity feedforward: --arm-velocity-feedforward is the native path only')
    if s1_plan is not None and s1_plan['flags'].get('ros2_arm_velocity_feedforward') is not True:raise ValueError('The ROS 2 arm velocity feedforward runs under an S1 plan only when the plan pins s1_campaign.flags.ros2_arm_velocity_feedforward true')
if not math.isfinite(args.record_period_s) or args.record_period_s<0 or args.record_period_s and args.record_period_s<plan['control_period_s']:
    raise ValueError('Native recording interval must be zero or at least the macro scan period')
unload_path=args.unload_profile.resolve();unload_plan=json.loads(unload_path.read_text())
outbound_path=ROOT/unload_plan['outbound_profile'];outbound_plan=json.loads(outbound_path.read_text())
transfer_plan['motion_durations_s'].update(unload_plan['motion_durations_s'])
# S0-1N boundary sink (docs/scenarios/S0_1_BOUNDARY_SINK_20261201_EN.md): the native side removes collected bodies.
boundary_sink=outbound_plan.get('boundary_collection') is not None
# S1 W1: with the dry-line PLC (plc_dry/plc_plant) the PLC times the rest and issues the collection requests.
if boundary_sink and args.cell_control=='plc_iec':raise ValueError('The boundary sink is wired for Python and dry-line PLC cell control only')
if args.boundary_backpressure_hold_s is not None and (not boundary_sink or not math.isfinite(args.boundary_backpressure_hold_s) or args.boundary_backpressure_hold_s<0):
    raise ValueError('A back-pressure hold needs a boundary-collection profile and a finite non-negative hold')
ros2_control=args.robot_control=='ros2_control'
if ros2_control:transfer_plan['robot_control']='ros2_control'
cell_plc_mode=args.cell_control=='plc_iec'
plant_mode=args.cell_control=='plc_plant'  # C1: the plant program (dry line as R4c, wet line on its second channel)
dry_mode=args.cell_control in ('plc_dry','plc_plant')  # R4c: every dry-line controller on the PLC
if dry_mode and (args.robot_path_preflight or args.fixture_preflight or not args.cell_plc_build or args.case=='forged_press'):
    raise ValueError('The dry-line PLC needs a full cycle (no preflight, no forged case) and --cell-plc-build')
robot_jobs=args.robot_jobs=='plc_bridge'
if robot_jobs and not ((cell_plc_mode or dry_mode) and ros2_control):raise ValueError('The R3 job bridge needs --cell-control plc_iec and ROS2 control')
if cell_plc_mode and (args.robot_path_preflight or args.fixture_preflight or not args.cell_plc_build):
    raise ValueError('PLC cell control needs a full cycle (no preflight) and --cell-plc-build')
if plant_mode and 'native_line' not in plan:raise ValueError('The plant PLC needs the native production-and-filling line')
if args.dose_coupling and not plant_mode:raise ValueError('Dose coupling is a plant-PLC mode')
# C3 (coordinated restart): segment 1 checkpoints at a macro frame and crashes later; segment 2 resumes from it.
c3=None
if args.c3_checkpoint_frame or args.c3_crash_frame or args.c3_resume:
    if not (plant_mode and args.dose_coupling):raise ValueError('C3 restarts the C2/C3 plant configuration (plc_plant with dose coupling)')
    if args.c3_resume and (args.c3_checkpoint_frame or args.c3_crash_frame):raise ValueError('A resumed segment takes no new checkpoint')
    if not args.c3_resume:
        if not args.c3_checkpoint_frame or args.c3_checkpoint_frame%12 or not args.c3_crash_frame or args.c3_crash_frame<=args.c3_checkpoint_frame:
            raise ValueError('C3 segment 1 needs a macro checkpoint frame (multiple of 12) and a later crash frame')
        c3={'segment':1,'checkpoint_frame':args.c3_checkpoint_frame,'crash_frame':args.c3_crash_frame}
    else:
        ck=json.loads((args.c3_resume/'c3_checkpoint.json').read_text())
        if not (args.c3_resume/'c3_crash.json').exists():raise ValueError('The segment to resume did not end by its declared crash')
        c3={'segment':2,'resume_from':str(args.c3_resume),'checkpoint':ck,'checkpoint_frame':ck['frame']}
plan['maximum_simulation_s']=args.maximum_sim_s;plan['maximum_wall_s']=args.maximum_wall_s
scheduled=plan.get('planned_stop') is not None
if args.weak_body and not (scheduled and args.case=='weak_closure' and args.development_unadmitted):
    raise ValueError('A mixed retention case requires the development S1 stop plan and --case weak_closure')
if scheduled and (not s1_plan or c3 or not plant_mode or not args.dose_coupling):
    raise ValueError('S1 stop requires the coupled dual-line plant without a separate C3 segment')
if scheduled and plan['planned_stop']['hold_s']<1.:
    raise ValueError('STOPPED must cover at least one second for the in-place journal restart')
if args.fixture_preflight and not proof_plan:raise ValueError('Fixture preflight requires an inspection profile')
if args.robot_path_preflight and not proof_plan:raise ValueError('Unloaded sweep requires the actual inspection fixture')
if args.robot_path_preflight and args.fixture_preflight:raise ValueError('Choose one distinct hardware preflight')
if proof_plan and not (args.fixture_preflight or args.robot_path_preflight or args.development_unadmitted):
    for gate_path,scope in [(args.fixture_gate,'idle_Q502_fixture_only'),(args.robot_path_gate,'unloaded_actual_Q502_outbound_cycle_path_only')]:
        if gate_path is None:raise ValueError('Full Q502 inspection requires matching independent idle and actual robot-path gates')
        gate=json.loads(gate_path.read_text())
        if Path(__file__).relative_to(ROOT).as_posix() not in gate.get('source_sha256',{}):raise ValueError('Admission does not cover this new cycle producer/scene')
        if not gate.get('passed') or gate.get('scope')!=scope:raise ValueError('Invalid Q502 admission gate: '+scope)
        for name,expected in gate['source_sha256'].items():
            if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=expected:raise ValueError('Q502 admission source mismatch: '+name)
if args.case=='weak_closure' and not proof_plan:raise ValueError('Weak closure case requires the declared Q502 inspection fixture')
def expected_verdict(uid):
    weak=uid==args.weak_body if args.weak_body else uid.startswith('A')
    return 'REJECT' if args.case=='weak_closure' and weak else 'PASS'
if proof_plan:
    transfer_plan['robot_safe_tcp_m']=proof_plan['robot_safe_tcp_m']
    if proof_plan.get('robot_reset_joints'):transfer_plan['robot_reset_joints']=proof_plan['robot_reset_joints']
    transfer_plan['motion_durations_s']['Q_SAFE']=6.
    plan['scope']='Fresh original empty-body -> conservative fill/finite closure/checkweigh -> actual UR10/Q502 proof -> actual same-body re-pick/yaw90/supported receiving/conveyor/export; finite commissioning orders only; fullwet/CIP/actualPLC/ROS2/recovery/capacity NOTqualified.'
    if args.fixture_preflight:plan['scope']='Idle Q502 hardware encoder/contact-view preflight only; no loading or retention proof is claimed.'
    if args.robot_path_preflight:plan['scope']='Unloaded actual A/B loading and GOOD/REJECT unloading motor/contact sweep in the complete receiving scene; no product/proof/export credit.'
arm_path=ROOT/transfer_plan['arm_profile'];arm_plan=json.loads(arm_path.read_text())
grip_path=ROOT/transfer_plan['gripper_plan'];grip_plan=json.loads(grip_path.read_text())
design['package'].update(body_size_m=package['body_size_m'],body_tare_kg=package['body_tare_kg'],lid_size_m=package['lid_size_m'],lid_tare_kg=package['lid_tare_kg'])
zones,initial,paths=topology(design,plan['bodies_per_lane'],tuple(plan['lanes']))
zones=[replace(z,speed_limit=.04) for z in zones]
by_name={z.id:z for z in zones};zone_index={z.id:i for i,z in enumerate(zones)}
dt=plan['physics_dt_s'];scan_frames=round(plan['control_period_s']/dt)
if abs(scan_frames*dt-plan['control_period_s'])>1e-10:raise ValueError('Fixed scan must align with physics')
start_tick=plan['command_override_start_tick'];end_tick=plan['command_override_end_tick'];fault_lane=plan['command_override_lane']
scan_ticks=round(plan['control_period_s']*600)
if (type(start_tick) is not int or type(end_tick) is not int or not 0<=start_tick<end_tick
        or start_tick%scan_ticks or end_tick%scan_ticks or fault_lane not in plan['lanes']
        or not 0<=plan['command_override_value']<=1):raise ValueError('Invalid exact-clock valve replacement profile')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
native_line='native_line' in plan
if native_line:
    # F2 admission: the same native plant build must have passed the preregistered F1 audit with today's sources.
    if args.native_line_gate is None:raise ValueError('A native_line plan requires the passed F1 native filling audit')
    line_gate=json.loads(args.native_line_gate.read_text())
    if line_gate.get('filling_gate_passed') is not True or not line_gate.get('inputs_unchanged'):raise ValueError('F1 native filling audit has not passed')
    f1_case=next(Path(k).parent for k in line_gate['input_sha256'] if k.endswith('result.json'))
    f1_case=f1_case if f1_case.is_absolute() else ROOT/f1_case;f1_plan=json.loads((f1_case/'plan.json').read_text())
    # W3a: an S1 campaign build is a horizon-only rebuild; the F1 audit names its qualified build (s1_campaign.admitted_build).
    if not f1_plan['build'].replace('\\','/').endswith(s1_campaign.admitted_build(plan,ROOT,f1_plan['build'])):raise ValueError('Native plant build differs from the F1-qualified build')
    s1_campaign.check_f1_mode(plan,f1_plan,line_gate)  # F1-RH: the F1 run must have run the plan's controller mode
    for name in ('sim/materialflow/line_channels.py','sim/materialflow/recipe_plc.py','sim/processnet/native_io.py'):
        if not s1_campaign.f1_source_matches(plan,ROOT/name,name,f1_plan['source_sha256'][name]):raise ValueError('Native line source changed since F1: '+name)  # M1e-a revision 9
    built=json.loads((ROOT/(plan['native_line']['build']+'_bounded_receipt.json')).read_text())
    s1_campaign.check_build_sources(plan,ROOT,built)
    if s1_plan and built['horizon_s']<s1_campaign.required_join_s(plan,args.maximum_sim_s):raise ValueError('The native build horizon does not cover the latest join plus the Isaac horizon')
wet_gate=json.loads(args.wet_gate.read_text())
qualified_path=args.wet_gate.parent/wet_gate.get('plan_snapshot','filling_commissioning_v1.json.snapshot');qualified=json.loads(qualified_path.read_text())
wet_keys=['fmu_sha256','initial_accepted_buffer_kg_per_lane','mass_residual_tolerance_kg','tracer_residual_tolerance_kg',
          'energy_residual_tolerance_J','fmi_reference_steps_s','fmi_reference_step_difference_kg',
          'fmi_reference_open_interval_s','fmi_reference_end_s','minimum_tail_after_close_kg','coupling_period_s']
if not native_line and (not wet_gate['passed'] or wet_gate['plan_sha256']!=sha(qualified_path)
        or any(plan[k]!=qualified[k] for k in wet_keys)):raise ValueError('Matching predeclared wet component checks must pass first')
if not native_line and plan['coupling_period_s'] not in [r['dt_s'] for r in wet_gate['runs']]:raise ValueError('Actual wet coupling interval was not checked')
inlet_gate=json.loads(args.inlet_gate.read_text())
inlet_qualified_path=args.inlet_gate.parent/inlet_gate['plan_snapshot'];inlet_qualified=json.loads(inlet_qualified_path.read_text())
if not native_line and (not inlet_gate['passed'] or inlet_gate.get('input_profile')!='finite_carrier_dilution5..10s'
        or inlet_gate['plan_sha256']!=sha(inlet_qualified_path) or any(plan[k]!=inlet_qualified[k] for k in wet_keys)):
    raise ValueError('Conservative finite-inlet tracer-dilution check must pass first')
cap_gate_path=ROOT/plan['capper_validation'];cap_gate=json.loads(cap_gate_path.read_text())
required_cap_cases={'nominal','weak_fastener','forged_press','empty_lid_supply'}
if (not cap_gate['passed'] or not cap_gate['same_declared_sources']
        or required_cap_cases-set(r['case'] for r in cap_gate['runs'])
        or not any(abs(r['physics_dt_s']-cap_plan['reference_physics_dt_s'])<1e-12 for r in cap_gate['runs'])):
    raise ValueError('Matching capper physical, failure and resolution checks must pass first')
rear_gap=cap_plan['pusher_home_s_m']-.005-cap_plan['source_first_s_m']-package['lid_size_m'][1]/2
if rear_gap<.003+2*cap_plan['contact_offset_m']+.005:raise ValueError('Known pusher descent-clearance weakness; use a qualified repaired plan')
for lane,offset in [('A',0.),('B',0.),('B',.0025)]:
    if not any(r['case']=='nominal' and r.get('lane','A')==lane and abs(r.get('initial_first_lid_offset_s_m',0.)-offset)<1e-12
            and abs(r['physics_dt_s']-dt)<1e-12 for r in cap_gate['runs']):
        raise ValueError('Capper mirror/source-tolerance condition not qualified: '+str((lane,offset)))
for name in ('sim/materialflow/capping.py','sim/materialflow/native_capping.py',plan['package_profile'],plan['capper_plan']):
    if cap_gate['runs'][0]['source_sha256'][name]!=sha(ROOT/name):raise ValueError('Capper reference source/profile changed: '+name)
wet_sources=([ROOT/'sim/materialflow/native_line_bridge.py',ROOT/'sim/materialflow/native_line_worker.py',ROOT/'sim/processnet/native_io.py',
    ROOT/'sim/materialflow/line_channels.py',ROOT/'sim/materialflow/recipe_plc.py',*[ROOT/n for n in s1_campaign.wet_model_sources(plan)]] if native_line else
    [ROOT/'sim/materialflow/wet_bridge.py',ROOT/'sim/materialflow/wet_worker.py',ROOT/'sim/processnet/model_exchange.py',ROOT/'sim/processnet/fmi.py',
    ROOT/'sim/processnet/state_domains.py',ROOT/'setup/check_filling_wet.py',ROOT/plan.get('modelica_source','models/materialflow/CPSDosing.mo')])
sources=[Path(__file__),ROOT/'sim/materialflow/dry_chain.py',ROOT/'sim/materialflow/transfers.py',
    ROOT/'sim/materialflow/filling.py',ROOT/'sim/processnet/bridge.py',*wet_sources,design_path,plan_path,package_path,cap_plan_path,
    ROOT/'sim/materialflow/native_capping.py',ROOT/'sim/materialflow/capping.py',ROOT/'sim/materialflow/weighing.py']
if native_line:
    sources += [ROOT/'sim/materialflow/wet_display.py',ROOT/'models/wetplant/geometry_hfix_dual.json']
sources += [transfer_path,arm_path,grip_path,ROOT/arm_plan['robot_spec'],ROOT/'sim/materialflow/handling.py',ROOT/'sim/materialflow/handling_observer.py',
    ROOT/'sim/materialflow/native_robot_loading.py',ROOT/'sim/materialflow/ros2_arm.py',ROOT/'sim/materialflow/robot_motion_client.py',ROOT/'sim/materialflow/native_body_gripper.py',ROOT/'sim/robotcell/kinematics.py',ROOT/'setup/audit_capping.py']
if proof_plan:sources += [proof_plan_path,ROOT/'sim/materialflow/q502.py',ROOT/'sim/materialflow/native_q502.py',ROOT/'sim/materialflow/contact_filters.py']
sources += [unload_path,outbound_path,ROOT/'sim/materialflow/unloading.py',ROOT/'sim/materialflow/path_planning.py',ROOT/'sim/materialflow/native_cycle_robot.py',ROOT/'sim/materialflow/native_cycle_scene.py',ROOT/'sim/materialflow/native_receiving.py',ROOT/'sim/materialflow/receiving.py',ROOT/'sim/materialflow/receiving_observer.py',ROOT/'sim/materialflow/cell_control.py',ROOT/'sim/materialflow/native_recording.py',ROOT/'sim/materialflow/joint_encoder.py']
sources.append(ROOT/'sim/materialflow/zone_visibility.py')  # M1e-a revisions 6 and 12: snapshotted with the driver
sources += [ROOT/'sim/materialflow/frame_fastpath.py',ROOT/'sim/materialflow/section_profile.py']  # M1e-a revision 15: snapshotted with the driver
sources.append(ROOT/'sim/materialflow/json_splice.py')  # M1e-a revision 17: snapshotted with the driver
accelerated=args.s1_speed_mode=='optimized'
if args.s1_speed_mode:
    if not (scheduled and args.weak_body=='A000' and args.profile_sections and ros2_control and robot_jobs
            and args.order_count in (2,56) and (accelerated or args.order_count==2)):
        raise ValueError('Paired S1 mixed development profile required')
    from sim.materialflow import s1_delta,s1_fast_read
    for name,pin in {
        'native_capping.py':'cb1b3aceedaae185c8a050ec4343021ea4d51ff5393a9849ae64a6f8cec99eab',
        'frame_fastpath.py':'c5ad7290dc0ca390dc2fe5d2f36666cf02cf1cb83862db91f7dacd1b67cd8d41',
        's1_fast_read.py':'3ae61aa4407df62b191a118c580fe387f27303f7ab72c53c83def513976d7f54',
        's1_delta.py':'fc219484d4dfd0bb84474c51777ec744e95c6617ae41c5131acfaef2d58820da',
    }.items():
        p=ROOT/'sim/materialflow'/name
        if sha(p)!=pin:raise ValueError('Paired S1 source changed: '+name)
        if p not in sources:sources.append(p)
sources += [ROOT/'sim/materialflow/inspect_handling.py',ROOT/'sim/materialflow/cell_plc.py',ROOT/'sim/materialflow/cell_plc_loop.py',
    ROOT/'sim/materialflow/wsl_stdio_relay.py',ROOT/'setup/own_cell_plc.py',ROOT/'plc/robot_cell/RobotCellControl.st',
    ROOT/'plc/robot_cell/modbus_io.c',ROOT/'plc/robot_cell/plan_constants.json',
    ROOT/'sim/materialflow/robot_jobs.py',ROOT/'sim/materialflow/robot_job_server.py',ROOT/'sim/materialflow/call_trace.py',
    ROOT/'sim/materialflow/dry_io.py',ROOT/'sim/materialflow/dry_plc.py',ROOT/'sim/materialflow/dry_plc_loop.py',ROOT/'setup/own_dry_plc.py',
    ROOT/'plc/dry_line/DryLineControl.st',ROOT/'plc/dry_line/modbus_io.c',ROOT/'plc/dry_line/plan_constants.json']
if plant_mode:sources += [ROOT/'plc/plant/PlantControl.st',ROOT/'plc/plant/modbus_io.c',ROOT/'plc/plant/plan_constants.json',
    ROOT/'plc/wet_line/WetLineControl.st',ROOT/'sim/materialflow/wet_plc.py',ROOT/'sim/materialflow/recipe_plc.py',
    ROOT/'sim/materialflow/native_line_worker.py',ROOT/'sim/materialflow/native_line_bridge.py']
if args.dose_coupling:sources += [ROOT/'plc/plant_c2/PlantControl.st',ROOT/'plc/plant_c2/plan_constants.json',ROOT/'sim/materialflow/dose_grant.py',ROOT/'setup/gen_plant_c2_plc.py']
if c3:sources += [ROOT/'sim/materialflow/plc_restart.py',ROOT/'sim/processnet/native_checkpoint.py',ROOT/'setup/own_dry_plc.py',ROOT/'sim/materialflow/dry_plc_loop.py']
if scheduled:
    sources += [ROOT/'sim/materialflow/plc_restart.py',ROOT/'sim/materialflow/planned_stop.py',
                ROOT/'sim/materialflow/release_hold.py',ROOT/'setup/gen_plant_gc_plc.py']
manifest={'case':args.case,'scope':plan['scope'],'source_sha256':{p.relative_to(ROOT).as_posix():sha(p) for p in sources},
    'plan':plan,'zones':[asdict(z) for z in zones],'lane_paths':paths,'initial_locations':initial,
    'body_tare_kg':design['package']['body_tare_kg'],'body_size_m':design['package']['body_size_m'],
    'physics':'PhysX CPU','surface_velocity_frame':'world, explicitly localSpace=false',
    'controller_sensor_profile':'ideal geometric zone/marker/tag scanners, support instrument and belt encoder; no camera-perception claim',
    'handling_sensor_profile':'fixed fixture datums, joint encoders/FK, jaw encoders and summed contact load-cell image, source beam, Q502 tag/scale; no private custody/retainer control input',
    'source_inventory':'all bodies placed on declared external staging supports at reset',
    'requested_operations':['fill','finite_lid_feed','reference_closure','weigh_precheck','actual_UR10_contact_pick','supported_Q502_receive'],
    'robot_transfer_plan':transfer_plan,'actual_ROS2_control':ros2_control,'cell_control':args.cell_control,'actual_PLC_cell_control':cell_plc_mode or dry_mode,'actual_PLC_dry_control':dry_mode,'actual_PLC_wet_control':plant_mode,'actual_PLC_dose_coupling':args.dose_coupling,'robot_job_bridge':robot_jobs,'Q502_inspection_performed':False,'prescribed_payload_force_boundaries':[],
    'production_or_robot_export_performed':False,'whole_testbed_qualified':False,
    'post_start_payload_pose_velocity_assignments':0,
    'mass_properties':'shell plus actual received liquid; quasi-static liquid block, no resolved slosh/jet',
    'centering_fixture':plan['centering_fixture'],'weight_instrument':plan['weight_instrument'],
    'wet_coupling':('0.1 s native transaction tick of the production-and-filling plant (one clock, recorded join offset) then actual geometric receiving and mass-property update; force sensor reflects previous interval'
        if native_line else '0.1s held-input FMI interval then actual geometric receiving and mass-property update; force sensor reflects previous interval'),
    'fmu_sha256':None if native_line else plan['fmu_sha256'],'native_line':plan.get('native_line'),'package':package,'capper_plan':cap_plan,
    'model_lineage':'fresh coupled robot/PICK support/dogleg tool geometry; previous packaging and solid/unloaded precursors retain their own versions and scope'}
manifest['wet_component_readback_sha256']=None if native_line else sha(args.wet_gate)
manifest['wet_inlet_readback_sha256']=None if native_line else sha(args.inlet_gate)
manifest['native_line_readback_sha256']=sha(args.native_line_gate) if native_line else None
if s1_plan:
    # W3a: the S1 admission module and the declared caps/build are part of an S1 run's provenance.
    p=ROOT/'sim/materialflow/s1_campaign.py';sources.append(p);manifest['source_sha256'][p.relative_to(ROOT).as_posix()]=sha(p)
    manifest['s1_campaign']={'declaration':s1_plan['declaration'],'maximum_simulation_s_cap':s1_caps[0],'maximum_wall_s_cap':s1_caps[1],
        'native_build':plan['native_line']['build'],'qualified_build':plan['native_line']['qualified_build'],'native_build_horizon_s':built['horizon_s']}
manifest['development_unadmitted']=args.development_unadmitted
if args.s1_speed_mode:manifest['s1_speed_mode']=args.s1_speed_mode
if args.s1_clock_guard:
    if not (accelerated and scheduled and robot_jobs and args.order_count==2 and args.record_period_s==2.
            and args.development_unadmitted and args.weak_body=='A000'):
        raise ValueError('Clock guard requires the short mixed development rehearsal')
    for name in ('sim/materialflow/controller_clock.py','sim/materialflow/coupled_clock.py',
                 'setup/s1_topic_observer.py','setup/run_ros2_robot_cycle.py','setup/ros2_stack_wrapper.py',
                 'setup/launch_s1_coupled.ps1'):
        sources.append(ROOT/name)
        manifest['source_sha256'][name]=sha(ROOT/name)
    manifest['s1_clock_guard']={'revision':1,'target_rad':1e-6,'deadline_s':2.,'frequency_hz':120}
if args.s1_quality_hold:
    from sim.materialflow.quality_release import Segregation,checked_config
    if not args.s1_clock_guard or not boundary_sink or args.boundary_backpressure_hold_s is not None:
        raise ValueError('Separate quality rehearsal requires the guarded short profile and ordinary dock requests')
    policy_path=ROOT/'configs/design/s1_quality_release_v1.json'
    if sha(policy_path)!='220606d6836b7b68f4fc9e1d67d9fd8856ce8dfc3d536b4ad0d25d5e4ec82beb':
        raise ValueError('Frozen QA policy changed')
    manifest['s1_quality_release']=checked_config(json.loads(policy_path.read_bytes()),plan['native_line'])
    for f in (policy_path,ROOT/'sim/materialflow/quality_release.py'):
        sources.append(f)
        manifest['source_sha256'][f.relative_to(ROOT).as_posix()]=sha(f)
manifest['expected_q502_verdict_rule']='REJECT for lane-A bodies under weak_closure, otherwise PASS'
manifest['capper_reference_readback_sha256']=sha(cap_gate_path)


def write(name,value):
    (args.output/name).write_text(json.dumps(value,indent=2,allow_nan=False),encoding='utf-8')


if proof_plan:
    manifest.update(q502_proof_plan=proof_plan,q502_retention_scope='2N actual hook contact proof; not commercial seal certification',physical_fault_profile='all A reference fasteners weakened to0.5N at formation' if args.case=='weak_closure' else 'none')
    if args.fixture_gate:manifest['fixture_idle_readback_sha256']=sha(args.fixture_gate)
    if args.robot_path_gate:manifest['robot_path_readback_sha256']=sha(args.robot_path_gate)
    manifest['requested_operations'].append('actual_Q502_contact_proof')
manifest.update(unload_plan=unload_plan,outbound_plan=outbound_plan,order_count=args.order_count,continuous_same_body_cycle_requested=True,export_or_proof_result_location='result.json; requested operations are not a success claim')
manifest.pop('Q502_inspection_performed',None);manifest.pop('production_or_robot_export_performed',None)
manifest['Q502_inspection_requested']=not(args.fixture_preflight or args.robot_path_preflight)
manifest['supported_export_requested']=not(args.fixture_preflight or args.robot_path_preflight)
manifest['native_recording']={'period_s':args.record_period_s,'after_s':args.record_after_s,'before_s':args.record_before_s,'actual_viewport':True}
manifest['joint_velocity_settling_sensor']=arm_plan.get('settling_velocity_sensor','solver_dof_velocity')
manifest['requested_operations'] += ['same_body_Q_repick','actual_upright_yaw90','supported_GOOD_REJECT_receiving','supported_external_export']
manifest['c3']=c3
if args.weak_body:
    manifest['weak_body']=args.weak_body
    manifest['expected_q502_verdict_rule']='REJECT only for the declared weak_body, otherwise PASS'
    manifest['physical_fault_profile']='Single original body, weak reference retainer at formation'
if args.surface_rest_off:
    sources.append(ROOT/'sim/materialflow/surface_rest.py');manifest['source_sha256']['sim/materialflow/surface_rest.py']=sha(ROOT/'sim/materialflow/surface_rest.py')
    manifest['surface_rest_off']=True
if args.scrap_tray_exchange:manifest['scrap_tray_exchange']=True
drop_plan=None
if args.drop_recovery:
    # S0-2N (docs/scenarios/S0_2_FILLED_GRIP_20261203_EN.md)
    drop_path=args.drop_recovery.resolve();drop_plan=json.loads(drop_path.read_text())
    sources.append(drop_path);manifest['source_sha256'][drop_path.relative_to(ROOT).as_posix()]=sha(drop_path)
    manifest['drop_recovery']={'path':drop_path.relative_to(ROOT).as_posix(),'plan':drop_plan}
if args.arm_velocity_feedforward:manifest['arm_velocity_feedforward']=True
if args.ros2_arm_velocity_feedforward:
    ff_path=ROOT/'sim/materialflow/arm_feedforward.py';sources.append(ff_path);manifest['source_sha256'][ff_path.relative_to(ROOT).as_posix()]=sha(ff_path)
    manifest['ros2_arm_velocity_feedforward']=True
hold_lock=None
if args.grip_hold_lock:
    lock_path=args.grip_hold_lock.resolve();hold_lock=json.loads(lock_path.read_text())
    sources.append(lock_path);manifest['source_sha256'][lock_path.relative_to(ROOT).as_posix()]=sha(lock_path)
    manifest['grip_hold_lock']={'path':lock_path.relative_to(ROOT).as_posix(),'plan':hold_lock}
load_instruments=None
if args.grip_load_instruments:
    # Goal 2 M1e-a (docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md): the S0-2N instruments, record only, for decision D3.
    gli_path=args.grip_load_instruments.resolve();load_instruments=json.loads(gli_path.read_text())
    sources.append(gli_path);manifest['source_sha256'][gli_path.relative_to(ROOT).as_posix()]=sha(gli_path)
    manifest['grip_load_instruments']={'path':gli_path.relative_to(ROOT).as_posix(),'plan':load_instruments}
supply=None
if args.boundary_supply:
    # Goal 2 M1 D4 boundary supply actors (docs/scenarios/S1_W2_BOUNDARY_SUPPLY_20261203_EN.md).
    from sim.materialflow import boundary_supply as bsup
    if args.robot_path_preflight or args.fixture_preflight:raise ValueError('Boundary supply needs a full cycle (no preflight)')
    supply_path=args.boundary_supply.resolve();supply_profile=bsup.load_profile(supply_path,tuple(plan['lanes']))
    stock={L:supply_profile['container_ingress']['external_stock_per_lane'][L] for L in plan['lanes']}
    # S1 W4: under the dry-line PLC modes a supplied body is bound to a recycled identity slot (IdBind) on the first
    # block S after its hand-over (docs/scenarios/S1_W4_PLC_IDENTITY_SLOTS_20261204_EN.md).
    for path in (supply_path,ROOT/'sim/materialflow/boundary_supply.py'):
        sources.append(path);manifest['source_sha256'][path.relative_to(ROOT).as_posix()]=sha(path)
    supply={'path':supply_path.relative_to(ROOT).as_posix(),'plan':supply_profile,'supplier':bsup.SUPPLIER,
        'entry_zones':{L:bsup.infeed_zone_id(plan['bodies_per_lane'],L) for L in plan['lanes']},
        'body_pool_ids':{L:bsup.body_pool_ids(L,plan['bodies_per_lane'],stock[L]) for L in plan['lanes']},
        'lid_pool_ids':{L:bsup.lid_pool_ids(L,cap_plan['lids_per_lane'],supply_profile['lid_refill']['pool_per_lane'][L]) for L in plan['lanes']},
        'lid_capacity_per_lane':cap_plan['lids_per_lane'],'transfer_id_prefix':'supply_'}
    manifest['boundary_supply']=supply
if args.s1_rail_force and not args.s1_collector_v3:
    raise ValueError('The force-driven rail requires the V3 startup collector')
if args.s1_rail_band and not args.s1_rail_force:
    raise ValueError('Endpoint damping requires the V3 sampled force actuator')
if args.s1_collector_v3:
    from sim.materialflow import collector_station
    collector_station.declare(args,manifest,sources,sha)
write('manifest.json',manifest)
write('runtime_identity.json',{'pid':os.getpid(),'executable':sys.executable,
    'started_utc':datetime.now(timezone.utc).isoformat(),'case':args.case,'output':str(args.output.resolve())})
for p in sources:
    target=args.output/'source'/p.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(p.read_bytes())
# W3a: refused after the manifest is written (a plant-PLC generator reads it) and before Isaac starts.
if native_line:s1_campaign.check_batch_coupling(plan)
if args.manifest_only:
    write('preflight_only.json',{'manifest_sha256':sha(args.output/'manifest.json'),'simulation_started':False})
    raise SystemExit(0)
os.environ.update(OMNI_KIT_ACCEPT_EULA='YES',KMP_DUPLICATE_LIB_OK='TRUE',ROS_DISTRO='jazzy',RMW_IMPLEMENTATION='rmw_zenoh_cpp')
from isaacsim import SimulationApp
app=SimulationApp({'headless':True,'renderer':'RayTracedLighting','width':1280,'height':720,
                  'enable_crashreporter':False,'fast_shutdown':True})
import numpy as np
import omni.timeline
import isaacsim.core.experimental.utils.stage as stage_utils
from isaacsim.core.experimental.prims import RigidPrim
from isaacsim.core.simulation_manager import SimulationManager
from pxr import Gf,UsdGeom,UsdPhysics,UsdLux,UsdShade,PhysxSchema
import carb.settings
from sim.materialflow.native_capping import CapperScene,seat_geometry,rotation as part_rotation


class MixedCapper(CapperScene):
    """Select the existing qualified formation mode for one original body."""
    def create_fastener(self,body,lid,b,l):
        previous=self.weak
        self.weak=body==args.weak_body
        try:
            path=super().create_fastener(body,lid,b,l)
            force=UsdPhysics.FixedJoint.Get(self.stage,path).GetBreakForceAttr().Get()
            self.formation_log.append(dict(body=body,lid=lid,frame=self.frame,force_N=float(force),path=path))
            return path
        finally:
            self.weak=previous
from sim.materialflow.native_robot_loading import NativeRobotLoading
from sim.materialflow.native_cycle_robot import CycleRobot
from sim.materialflow.native_cycle_scene import CycleProofScene
from sim.materialflow.native_receiving import OutboundScene
if proof_plan:
    from sim.materialflow.native_q502 import ProofScene,InspectRobot,InspectHandlingControl,PathSweepControl
    from sim.materialflow.q502 import ProofControl


def main():
    collector=None
    timeline=omni.timeline.get_timeline_interface();result={'component_expectation_met':False,'case':args.case,'whole_testbed_qualified':False,'development_unadmitted':args.development_unadmitted}
    observer=None;controller=None;stream=None;wet=None;contents=None;fillers={};fault_events=[];cappers={};cap_controls={};weighers={};cap_stream=None
    robot=None;handling=None;handling_observer=None;handling_stream=None;handling_images={};handling_command=None
    proof_scene=None;proof_control=None;proof_stream=None;proof_raw=None;proof_image=None
    fixture_home_checks={'at_least_one_sample':False,'encoders_within_tolerance':True,'relative_fine_axis_stopped':True}
    maximum_robot_fixture_contact=0.
    outbound_scene=None;outbound_control=None;outbound_observer=None;outbound_stream=None
    outbound_images={};entry_images={};outbound_commands={};receiver_replies=[];inspection_histories={};outbound_messages=[]
    cell_loop=None;inbound_replies=[];dry_trace=None;dry_loop=None
    boundary_removals={};first_dock_full_tick=None;rest_surfaces=None
    splice_stats=None  # M1e-a revision 17 (stdout only)
    scrap_exchange=args.scrap_tray_exchange;scrap_exchanges=[];scrap_parking_m=(5.,-5.,1.)  # S0-1N v4: beyond the cell, clear of every zone
    scrap_rest_history=collections.deque(maxlen=round(1./transfer_plan['control_period_s'])+1)  # last 1 s of tray-lid positions, one per scan
    profile=None;snapshot_rows=[]  # M1e-a revision 15d: defined before the try, read in the finally
    credit=None
    quality=None;quality_log=None
    wet_view=None;wet_sample_s=None
    recorder=None;supply_events=[]  # M1e-a revision 4: defined before the try, so a failure before the supply setup is not masked in the finally
    def result_fields():
        # M1e-a process change B (docs/scenarios/S1_M1EA_PROCESS_20261207_EN.md section 2): the result.json field table, in
        # result.json's order, shared with the fault path's result_partial.json. Each value is computed when it is called.
        F={'final_sim_s':lambda:now,'samples':lambda:samples,'first_cap_s':lambda:first_cap,'body_count':lambda:len(item_ids),
            'factory_ingress_ids':lambda:sorted(entered),'falls':lambda:falls,'overlaps':lambda:overlaps,
            'actual_body_masses_kg':lambda:bodies.get_masses().numpy().astype(float).reshape(-1).tolist(),
            'component_endpoint':lambda:full,'full_stability_s':lambda:now-full_since if full_since is not None else 0.,
            'first_pick_s':lambda:first_pick,'capper_claims':lambda:{L:c.claims for L,c in cap_controls.items()},'capper_states':lambda:{L:c.state for L,c in cap_controls.items()},
            'physical_retainers':lambda:{L:cap.law.records for L,cap in cappers.items()},'weigh_claims':lambda:{L:w.claims for L,w in weighers.items()},'pick_proofs':lambda:pick_proofs,
            'lid_ids':lambda:{L:cap.lid_ids for L,cap in cappers.items()},'actual_lid_masses_kg':lambda:{L:cap.lids.get_masses().numpy().astype(float).reshape(-1).tolist() for L,cap in cappers.items()},
            'controller':lambda:controller.summary(),'physical_items':lambda:observer.items,'scope':lambda:plan['scope'],'wet':lambda:wet_previous,
            'handling':lambda:handling.summary(),'robot':lambda:robot.current,'actual_robot_handling_observed':lambda:any(tx['receiver']=='ROBOT' and tx['received_tick'] is not None for tx in observer.transfers.values()),
            'original_assembly_seated_and_retained':lambda:assembly_valid,
            'actual_ROS2_control':lambda:ros2_control,'actual_PLC_cell_control':lambda:cell_plc_mode or dry_mode,'actual_PLC_dry_control':lambda:dry_mode,'actual_PLC_wet_control':lambda:plant_mode,'actual_PLC_dose_coupling':lambda:args.dose_coupling,
            'Q502_inspection_performed':lambda:bool(proof_control and proof_control.proof_since is not None or any(v['summary']['verdict'] is not None for v in inspection_histories.values())),'q502_proof':lambda:proof_control.summary() if proof_control else None,
            'maximum_robot_fixture_contact_N':lambda:maximum_robot_fixture_contact,'unloaded_robot_path_preflight':lambda:args.robot_path_preflight,
            'outbound':lambda:outbound_control.summary(),'supported_exports':lambda:outbound_observer.exported,'inspection_history':lambda:inspection_histories,
            'inspection_records':lambda:{**{uid:v['summary'] for uid,v in inspection_histories.items()},**({proof_control.item:proof_control.summary()} if proof_control.item else {})},
            'actual_supported_export_observed':lambda:bool(outbound_observer.exported),'whole_testbed_qualified':lambda:False,
            'boundary_sink':lambda:boundary_sink,'boundary_removals':lambda:boundary_removals,'boundary_backpressure_hold_s':lambda:args.boundary_backpressure_hold_s,
            'boundary_first_dock_full_tick':lambda:first_dock_full_tick,
            'contents':lambda:contents.snapshot(),'fillers':lambda:{L:{'state':f.state,'completed':f.completed} for L,f in fillers.items()},
            'maximum_balance_kg_kg_J':lambda:maximum_balance,'maximum_mass_mirror_pose_change_m':lambda:maximum_mirror_pose_change,'mass_updates':lambda:mass_update_count}
        groups=(('surface_rest',lambda:rest_surfaces,{'surface_rest_off':lambda:True,'surface_rest_switches':lambda:rest_surfaces.switches}),
            ('boundary_supply',lambda:supply,{'boundary_supply':lambda:True,'boundary_supply_entries':lambda:supply_entries,'boundary_supply_pending':lambda:sorted(supply_pending),
                'boundary_supply_bodies':lambda:{L:s.summary() for L,s in supply_bodies.items()},'boundary_supply_lids':lambda:{L:s.summary() for L,s in supply_lids.items()},
                'boundary_supply_lids_parked':lambda:{L:sorted(v) for L,v in lid_pooled.items()}}),
            ('scrap_tray_exchange',lambda:scrap_exchange,{'scrap_tray_exchange':lambda:True,'scrap_tray_exchanges':lambda:scrap_exchanges}),
            ('drop_recovery',lambda:drop_plan,{'drop_recovery':lambda:True,'forced_release_events':lambda:forced_events,'tray_descents':lambda:tray_descents,'dropped_orders':lambda:list(getattr(handling,'dropped',[])),
                'maximum_tool_lid_contact_N':lambda:maximum_tool_lid_contact,'maximum_robot_tray_contact_N':lambda:maximum_robot_tray_contact,'lid_floor_contacts':lambda:lid_floor_contacts,
                'drop_tray_custody':lambda:{uid:row['owner'] for uid,row in observer.items.items() if row['owner']==drop_plan['drop_tray']['zone']},
                'drop_tray_paths':lambda:tray_paths}),
            ('grip_load_instruments',lambda:load_instruments,{'grip_load_instruments':lambda:True,'maximum_tool_lid_contact_N':lambda:maximum_tool_lid_contact,'lid_floor_contacts':lambda:lid_floor_contacts}),
            ('arm_velocity_feedforward',lambda:args.arm_velocity_feedforward,{'arm_velocity_feedforward':lambda:True}),
            ('ros2_arm_velocity_feedforward',lambda:args.ros2_arm_velocity_feedforward,{'ros2_arm_velocity_feedforward':lambda:True}),
            ('grip_hold_lock',lambda:hold_lock,{'grip_hold_lock':lambda:True,'grip_hold_lock_events':lambda:robot.tool.lock_events}))
        for name,switch,group in groups:
            try:on=switch()
            except Exception as exc:
                def unknown(exc=exc):raise exc
                F['group:'+name]=unknown;continue
            if on:F.update(group)
        return F

    def write_side_files():
        if args.weak_body:
            write('closure_formation.json',[e for cp in cappers.values() for e in cp.formation_log])
        # the side files the success path writes with the result fields (the same in-memory lists the run writes as it goes)
        if scrap_exchange:write('scrap_tray_exchanges.json',scrap_exchanges)
        if drop_plan:write('forced_release_events.json',forced_events)
        # S0-1N v3: the removals file exists even when nothing was removed (v2's boundary reader found no file).
        if boundary_sink:write('boundary_removals.json',boundary_removals)

    def at_fault(read):
        try:return read()
        except Exception:return None

    try:
        NativeRobotLoading.prepare_runtime(app,ros2_control=ros2_control)
        stage=stage_utils.create_new_stage();stage_utils.set_stage_units(meters_per_unit=1)
        UsdGeom.SetStageUpAxis(stage,UsdGeom.Tokens.z)
        UsdLux.DomeLight.Define(stage,'/World/Light').CreateIntensityAttr(700)
        mat=UsdShade.Material.Define(stage,'/World/ContactMaterial')
        api=UsdPhysics.MaterialAPI.Apply(mat.GetPrim());api.CreateStaticFrictionAttr(.6);api.CreateDynamicFrictionAttr(.5);api.CreateRestitutionAttr(0)
        def box(path,center,size,color):
            g=UsdGeom.Cube.Define(stage,path);g.CreateSizeAttr(1)
            g.AddTranslateOp().Set(Gf.Vec3d(*map(float,center)));g.AddScaleOp().Set(Gf.Vec3d(*map(float,size)))
            g.CreateDisplayColorAttr([Gf.Vec3f(*color)]);UsdPhysics.CollisionAPI.Apply(g.GetPrim())
            UsdShade.MaterialBindingAPI.Apply(g.GetPrim()).Bind(mat,UsdShade.Tokens.weakerThanDescendants,'physics')
            ca=PhysxSchema.PhysxCollisionAPI.Apply(g.GetPrim());ca.CreateContactOffsetAttr(cap_plan['contact_offset_m']);ca.CreateRestOffsetAttr(cap_plan['rest_offset_m'])
            return g.GetPrim()
        offset=np.array(design['frame']['world_translation_m'],float)
        box('/World/Floor',plan['factory_floor_center_m'],plan['factory_floor_size_m'],[.20,.23,.27])
        attrs={};drives={};belt_paths=[]
        for z in zones:
            path=('/World/Capper_'+z.lane+'/BodySupport') if z.id.startswith('CAP_') else '/World/Belts/'+z.id
            belt_paths.append(path);drives[z.id]=BeltDrive(design['mechanical_rules']['acceleration_limit_m_s2'])
            if z.id.startswith('CAP_'):continue
            center=np.array([(z.inlet_x+z.outlet_x)/2,z.y,z.deck_z-.025])+offset
            color=[.15,.40,.55] if z.lane=='B' else [.60,.40,.15]
            width=transfer_plan['pickup_deck_width_m'] if z.id.startswith('PICK_') else z.width
            prim=box(path,center,[z.inlet_x-z.outlet_x,width,.05],color)
            UsdPhysics.RigidBodyAPI.Apply(prim).CreateKinematicEnabledAttr(True)
            surface=PhysxSchema.PhysxSurfaceVelocityAPI.Apply(prim);surface.CreateSurfaceVelocityLocalSpaceAttr(False)
            attrs[z.id]=surface.CreateSurfaceVelocityAttr(Gf.Vec3f(0,0,0))
        for L in plan['lanes']:
            lane=next(l for l in design['lanes'] if l['id']==L)
            for name,plane in [('Index',lane['pickup']['index_stopper_x_m']),('Retainer',lane['pickup']['independent_retainer_x_m'])]:
                center=np.array([plane-.005,lane['y_m'],design['frame']['deck_z_m']+.02])+offset
                box('/World/'+name+'_'+L,center,[.01,.20,.04],[.65,.15,.15])
        item_ids=list(initial);body_paths=[];mass=design['package']['body_tare_kg'];liquid_visuals={}
        sx,sy,sz=design['package']['body_size_m'];thickness=plan['body_wall_m']
        pool_cells={}
        if supply:
            # D4: the supplier's stock - the same rigid bodies, parked on an external rack beyond the boundary (in line
            # with each lane, past the floor end); simulation off after start, handed in only onto the free infeed zone.
            for L in plan['lanes']:
                zone=by_name[supply['entry_zones'][L]];cells=[]
                for k,uid in enumerate(supply['body_pool_ids'][L]):
                    item_ids.append(uid);pool_cells[uid]=bsup.body_parking_cell(supply['plan'],zone.y,k,design['frame']['package_root_z_m']);cells.append(pool_cells[uid])
                if cells:
                    half=supply['plan']['container_ingress']['pool_rack']['spacing_m']/2;x0=cells[0][0]-half;x1=cells[-1][0]+half
                    box('/World/BoundarySupply/BodyRack_'+L,np.array([(x0+x1)/2,zone.y,zone.deck_z-.025])+offset,[x1-x0,zone.width,.05],[.35,.3,.25])
        for item in item_ids:
            path='/World/Bodies/'+item;body_paths.append(path)
            root=UsdGeom.Xform.Define(stage,path)
            if item in initial:z=by_name[initial[item]];cell=[z.stop_x,z.y,design['frame']['package_root_z_m']]
            else:cell=pool_cells[item]
            root.AddTranslateOp().Set(Gf.Vec3d(*map(float,np.array(cell)+offset)))
            UsdPhysics.RigidBodyAPI.Apply(root.GetPrim());UsdPhysics.MassAPI.Apply(root.GetPrim()).CreateMassAttr(mass)
            PhysxSchema.PhysxContactReportAPI.Apply(root.GetPrim()).CreateThresholdAttr(0.)
            PhysxSchema.PhysxRigidBodyAPI.Apply(root.GetPrim()).CreateSleepThresholdAttr(0.)
            box(path+'/Floor',[0,0,-sz/2+thickness/2],[sx,sy,thickness],[.85,.65,.20])
            for sign in (-1,1):
                name='Minus' if sign<0 else 'Plus'
                box(path+'/SideX'+name,[sign*(sx/2-thickness/2),0,thickness/2],[thickness,sy,sz-thickness],[.85,.65,.20])
                box(path+'/SideY'+name,[0,sign*(sy/2-thickness/2),thickness/2],[sx-2*thickness,thickness,sz-thickness],[.85,.65,.20])
            _,com,inertia=body_properties([sx,sy,sz],thickness,mass,0)
            ma=UsdPhysics.MassAPI(root.GetPrim());ma.CreateCenterOfMassAttr(Gf.Vec3f(*com));ma.CreateDiagonalInertiaAttr(Gf.Vec3f(inertia[0],inertia[4],inertia[8]))
            visual=UsdGeom.Cube.Define(stage,path+'/LiquidVisual');visual.CreateSizeAttr(1)
            tr=visual.AddTranslateOp();sc=visual.AddScaleOp();sc.Set(Gf.Vec3d(sx-2*thickness,sy-2*thickness,1e-6))
            visual.CreateDisplayColorAttr([Gf.Vec3f(.05,.35,.65)]);visual.CreateDisplayOpacityAttr([.7]);visual.CreateVisibilityAttr('invisible')
            liquid_visuals[item]=(visual,tr,sc)
        mechanisms={};joint_targets={};joint_goals={};joint_attrs={};mechanism_paths=[];roller_paths=[]
        for L in plan['lanes']:
            z=by_name['FILL_'+L]
            for kind,sign in [('JawMinus',-1),('JawPlus',1),('Nozzle',0)]:
                key=kind+'_'+L;path='/World/Mechanisms/'+key
                center=np.array([z.stop_x,z.y+sign*plan['jaw_open_center_offset_m'],.15 if sign else .30])+offset
                if sign:
                    holder=UsdGeom.Xform.Define(stage,path);holder.AddTranslateOp().Set(Gf.Vec3d(*map(float,center)));prim=holder.GetPrim()
                    contact_path='/World/Mechanisms/'+kind+'Roller_'+L;roller_paths.append(contact_path)
                    roller=UsdGeom.Cylinder.Define(stage,contact_path);roller.CreateAxisAttr('X');roller.CreateRadiusAttr(plan['roller_radius_m']);roller.CreateHeightAttr(plan['roller_length_m'])
                    roller.AddTranslateOp().Set(Gf.Vec3d(*map(float,center)));roller.CreateDisplayColorAttr([Gf.Vec3f(.45,.5,.6)])
                    rp=roller.GetPrim();UsdPhysics.CollisionAPI.Apply(rp);UsdPhysics.RigidBodyAPI.Apply(rp);UsdPhysics.MassAPI.Apply(rp).CreateMassAttr(plan['roller_mass_kg'])
                    PhysxSchema.PhysxRigidBodyAPI.Apply(rp).CreateSleepThresholdAttr(0.)
                    UsdShade.MaterialBindingAPI.Apply(rp).Bind(mat,UsdShade.Tokens.weakerThanDescendants,'physics')
                    bearing=UsdPhysics.RevoluteJoint.Define(stage,'/World/Joints/'+kind+'Bearing_'+L)
                    bearing.CreateBody0Rel().SetTargets([path]);bearing.CreateBody1Rel().SetTargets([contact_path]);bearing.CreateAxisAttr('X')
                    bearing.CreateLocalPos0Attr(Gf.Vec3f(0,0,0));bearing.CreateLocalPos1Attr(Gf.Vec3f(0,0,0))
                else:
                    contact_path=path;prim=box(path,center,[.008,.008,.04],[.15,.65,.6])
                UsdPhysics.RigidBodyAPI.Apply(prim)
                UsdPhysics.MassAPI.Apply(prim).CreateMassAttr(.2)
                joint=UsdPhysics.PrismaticJoint.Define(stage,'/World/Joints/'+key)
                joint.CreateBody1Rel().SetTargets([path]);joint.CreateAxisAttr('Y' if sign else 'Z')
                joint.CreateLocalPos0Attr(Gf.Vec3f(*map(float,center)));joint.CreateLocalPos1Attr(Gf.Vec3f(0,0,0))
                lower=-plan['jaw_stroke_m'] if sign>0 else (0. if sign else -plan['nozzle_stroke_m'])
                upper=plan['jaw_stroke_m'] if sign<0 else 0.
                joint.CreateLowerLimitAttr(lower);joint.CreateUpperLimitAttr(upper)
                drive=UsdPhysics.DriveAPI.Apply(joint.GetPrim(),'linear');drive.CreateTypeAttr('force')
                drive.CreateStiffnessAttr(plan['drive_stiffness_N_m']);drive.CreateDampingAttr(plan['drive_damping_N_s_m'])
                drive.CreateMaxForceAttr(plan['drive_force_limit_N']);joint_attrs[key]=drive.CreateTargetPositionAttr(0.)
                mechanisms[key]={'reference_m':center.tolist(),'sign':sign,'path':path,'contact_path':contact_path};joint_targets[key]=0.;joint_goals[key]=0.;mechanism_paths.append(path)
        mechanics=RigidPrim(mechanism_paths)
        rollers=RigidPrim(roller_paths)
        capper_type=MixedCapper if args.weak_body else CapperScene
        for L in plan['lanes']:
            z=by_name['CAP_'+L];cappers[L]=capper_type(stage,cap_plan,package,dict(zip(item_ids,body_paths)),lane=L,x=z.stop_x,y=z.y,weak=args.case=='weak_closure' and L=='A' and not args.weak_body,
                **({'lids':cap_plan['lids_per_lane']+len(supply['lid_pool_ids'][L])} if supply else {}))
            if args.weak_body:cappers[L].formation_log=[]
            if supply and supply['lid_pool_ids'][L]:
                # D4: the refill's lids (CapperScene names them L<lane>006, ...) are re-authored, before any physics, onto an
                # external rack in line with the source rails beyond their end; simulation off after start.
                cap=cappers[L];top=cap_plan['source_top_z_m'];lz=package['lid_size_m'][2];ss=[]
                for k,uid in enumerate(supply['lid_pool_ids'][L]):
                    if cap.lid_ids.index(uid)!=cap_plan['lids_per_lane']+k:raise ValueError('Lid pool identity order')
                    s=bsup.lid_parking_s(supply['plan'],cap_plan,k);ss.append(s)
                    UsdGeom.Xformable(stage.GetPrimAtPath(cap.lid_paths[uid])).GetOrderedXformOps()[0].Set(Gf.Vec3d(cap.x,cap.y_at(s),top+lz/2))
                half=supply['plan']['lid_refill']['pool_rack']['pitch_m']/2;s0=ss[0]-half;s1=ss[-1]+half
                box('/World/BoundarySupply/LidRack_'+L,[cap.x,cap.y_at((s0+s1)/2),top-.01],[.2,s1-s0,.02],[.35,.3,.25])
            attrs['CAP_'+L]=cappers[L].body_belt_attr;cap_controls[L]=CapControl(cap_plan)
            weighers[L]=WeighControl(package['nominal_sealed_gross_kg'],plan['weigh_gross_tolerance_kg'],plan['weigh_settle_s'])
        outbound_scene=OutboundScene(stage,outbound_plan);outbound_control=OutboundControl(outbound_plan)
        if args.boundary_backpressure_hold_s is not None:outbound_control.set_collection(False)
        outbound_commands={z.id:0. for z in outbound_scene.zones}
        robot=CycleRobot(stage,app,ROOT,transfer_plan,package,dict(zip(item_ids,body_paths)),args.output,unload_plan=unload_plan,outbound_plan=outbound_plan)
        robot.job_bridge=robot_jobs
        if hold_lock:robot.tool.set_hold_lock(hold_lock)
        if args.arm_velocity_feedforward:robot.velocity_feedforward=True
        if args.ros2_arm_velocity_feedforward:robot.ros2_velocity_feedforward=True
        handling=CellControl(InspectHandlingControl({**transfer_plan,**({'_drop_recovery':drop_plan} if drop_plan else {})}),unload_plan,order_count=args.order_count)
        if args.robot_path_preflight:handling=CyclePathSweepControl(transfer_plan,unload_plan)
        proof_control=ProofControl(proof_plan)
        if cell_plc_mode:
            # R2d: the PLC commands the cell; the twin witness's controllers serve the Python-format logs.
            from sim.materialflow.cell_plc_loop import CellPLCLoop
            cell_loop=CellPLCLoop(args.cell_plc_build,args.output,transfer_plan,unload_plan,proof_plan,args.order_count)
            write('cell_plc_ready.json',cell_loop.start())
            handling=cell_loop.twin.cell;proof_control=cell_loop.twin.proof;inspection_histories=cell_loop.twin.inspection_histories
        proof_scene=CycleProofScene(stage,proof_plan,package,transfer_plan['q502_body_center_m'],dict(zip(item_ids,body_paths)),{uid:path for cap in cappers.values() for uid,path in cap.lid_paths.items()},robot,args.output,outbound_scene=outbound_scene)
        robot.contact_names += proof_scene.contact_names+outbound_scene.contact_names
        robot.contact_paths += proof_scene.contact_paths+outbound_scene.contact_paths
        other=list(dict.fromkeys(path for path in outbound_scene.all_geometry_paths+proof_scene.fixed_paths if path not in robot.contact_paths))
        robot.contact_names += ['FIXTURE_MISC:'+path for path in other];robot.contact_paths += other
        tray_paths=[];tray_sensor=None;lid_sensor=None;lid_sensor_ids=[];lid_filter_names=[]
        if drop_plan:
            # S0-2N: a static catch tray under the pickup-to-Q502 corridor; its parts join every body's contact filters.
            t=drop_plan['drop_tray'];(x0,y0),(x1,y1)=t['inner_min_xy_m'],t['inner_max_xy_m'];top=t['floor_top_z_m'];th=t['wall_thickness_m'];hw=t['wall_height_m']
            cx,cy=(x0+x1)/2,(y0+y1)/2;wx,wy=x1-x0,y1-y0;color=[.3,.55,.3]
            parts={'Floor':([cx,cy,top-t['floor_thickness_m']/2],[wx+2*th,wy+2*th,t['floor_thickness_m']]),
                'WallXMinus':([x0-th/2,cy,top+hw/2],[th,wy+2*th,hw]),'WallXPlus':([x1+th/2,cy,top+hw/2],[th,wy+2*th,hw]),
                'WallYMinus':([cx,y0-th/2,top+hw/2],[wx,th,hw]),'WallYPlus':([cx,y1+th/2,top+hw/2],[wx,th,hw])}
            for name,(center,size) in parts.items():
                path='/World/DropTray/'+name;box(path,center,size,color);tray_paths.append(path)
            sup=t['support_size_xy_m'];base=top-t['floor_thickness_m']
            box('/World/DropTray/Support',[cx,cy,base/2],[sup[0],sup[1],base],[.25,.3,.25])
            robot.contact_names += ['DROP_TRAY:'+p.rsplit('/',1)[-1] for p in tray_paths];robot.contact_paths += tray_paths
            # The collider-checked robot/tool links that already carry contact reports (the Q502 fixture-contact set).
            if not proof_scene:raise ValueError('--drop-recovery needs the Q502 scene for collider-checked robot links')
            tray_sensor=RigidPrim(list(proof_scene.robot_paths),contact_filter_paths=tray_paths,max_contact_count=4096)
            lid_map={uid:path for cap in cappers.values() for uid,path in cap.lid_paths.items()};lid_sensor_ids=list(lid_map)
            lid_filter_names=['ROBOT_JAW_MINUS','ROBOT_JAW_PLUS','ROBOT_CARRIER']+['DROP_TRAY:'+v.rsplit('/',1)[-1] for v in tray_paths]+['FLOOR']
            lid_sensor=RigidPrim(list(lid_map.values()),contact_filter_paths=robot.tool.jaw_paths+[robot.tool.tool_path]+tray_paths+['/World/Floor'],max_contact_count=8192)
            robot.record_contact_points=True
        elif load_instruments:
            # M1e-a: the same jaw point and lid contact instruments, record only; no tray, no forced release.
            lid_map={uid:path for cap in cappers.values() for uid,path in cap.lid_paths.items()};lid_sensor_ids=list(lid_map)
            lid_filter_names=['ROBOT_JAW_MINUS','ROBOT_JAW_PLUS','ROBOT_CARRIER','FLOOR']
            lid_sensor=RigidPrim(list(lid_map.values()),contact_filter_paths=robot.tool.jaw_paths+[robot.tool.tool_path]+['/World/Floor'],max_contact_count=8192)
            robot.record_contact_points=True
        bodies=RigidPrim(body_paths,contact_filter_paths=belt_paths+[v['contact_path'] for v in mechanisms.values()]+robot.contact_paths,max_contact_count=16384)
        write('mechanisms.json',mechanisms)
        if args.s1_collector_v3:
            collector=collector_station.Station(stage,args.output,force=args.s1_rail_force,band=args.s1_rail_band)
        SimulationManager.setup_simulation(dt=dt,device='cpu')
        for prim in stage.Traverse():
            if prim.IsA(UsdPhysics.Scene):
                scene_api=PhysxSchema.PhysxSceneAPI.Apply(prim);scene_api.CreateEnableCCDAttr(True);scene_api.CreateTimeStepsPerSecondAttr(round(1/dt))
        if SimulationManager.get_active_physics_engine()!='physx':raise ValueError('PhysX required')
        controller=HandlingDryChain(zones,paths,body_length=sx,
            acceleration=design['mechanical_rules']['acceleration_limit_m_s2'],scan_s=plan['control_period_s'],
            anchor_distance=plan['encoder_anchor_distance_m'])
        observer=PhysicalCustody(set(initial.values())|({bsup.SUPPLIER} if supply else set()),{'native.pose_contact','native.robot_contact','native.outbound_contact'})
        handling_observer=HandlingObserver(observer,{**transfer_plan,'_gripper_geometry':grip_plan,**({'_drop_recovery':drop_plan} if drop_plan else {})},package)
        outbound_observer=ReceivingObserver(observer,transfer_plan,package,outbound_plan,grip_plan)
        for item,path in zip(item_ids,body_paths):observer.admit(item,path,initial[item] if item in initial else bsup.SUPPLIER,now=0)
        if plant_mode:
            # C1: the plant PLC must serve its wet channel before the native line runs production.
            from sim.materialflow.dry_plc_loop import DryPLCLoop
            c3_dry={'journal':True} if scheduled else {}
            if c3 and c3['segment']==1:c3_dry=dict(journal=True)
            if c3 and c3['segment']==2:
                c3_dry=dict(journal=True,redrive={'attempt':args.c3_resume,'frame':c3['checkpoint_frame']},
                    replay={'journal':args.c3_resume/'dry_plc_journal.jsonl','until_frame':c3['checkpoint_frame']})
            dry_type=collector_station.SharedDry if collector else DryPLCLoop
            dry_loop=dry_type(args.cell_plc_build,args.output,json.loads((args.output/'manifest.json').read_text()),plant=True,**c3_dry)
            write('dry_plc_ready.json',dry_loop.start())
            wet_resume=None
            if c3 and c3['segment']==2:
                wet_resume={'journal':args.c3_resume/'wet_transactions.jsonl','until_step':c3['checkpoint_frame']//12,'checkpoint':c3['checkpoint']['wet']}
            wet_type=collector_station.SharedWet if collector else NativeLineBridge
            wet=wet_type(plan,args.output,wet_plc_port=15206,dose_grant=args.dose_coupling,resume=wet_resume,
                                 report_grants=args.s1_quality_hold)
            if args.s1_quality_hold:
                quality_log=(args.output/'quality_events.jsonl').open('x',encoding='utf8',buffering=1)
                quality=Segregation(manifest['s1_quality_release'],round(wet.initial['native_time_s']*10),
                                    lambda row:quality_log.write(json.dumps(row,allow_nan=False)+'\n'))
            if wet_resume:write('c3_restore.json',{'plc':dry_loop.ready,'wet':wet.restored if isinstance(wet.restored,dict) else None,
                'wet_restore':json.loads((args.output/'native_line'/'restore.json').read_text())})
        else:wet=(NativeLineBridge if native_line else WetBridge)(plan,args.output)
        write('wet_initial.json',wet.initial);wet_previous=wet.initial
        contents=Contents(item_ids,plan['cavity_volume_m3']*min(wet.initial[L]['nozzleDensity'] for L in plan['lanes']),
            numerical_packet_limits=plan['numerical_packet_limits_kg_kg_J'],numerical_total_limits=plan['numerical_total_limits_kg_kg_J'])
        fillers={L:FillerControl(plan) for L in plan['lanes']};feed_commands={'A':0.,'B':0.}
        if dry_mode:
            # R4c: the dry-line PLC commands every dry controller; the twin witness's controllers serve the logs.
            if not plant_mode:
                from sim.materialflow.dry_plc_loop import DryPLCLoop
                dry_loop=DryPLCLoop(args.cell_plc_build,args.output,json.loads((args.output/'manifest.json').read_text()))
                write('dry_plc_ready.json',dry_loop.start())
            tw=dry_loop.twin
            cap_controls=tw.caps;weighers=tw.weighs;fillers=tw.fills;controller=tw.inbound;outbound_control=tw.outbound
            handling=tw.cell.cell;proof_control=tw.cell.proof;inspection_histories=tw.cell.inspection_histories
            if args.boundary_backpressure_hold_s is not None:dry_loop.collection_paused=True  # S1 W1: as set_collection(False)
        if args.dry_trace:
            # R4-0: call-ordered trace of every dry controller; recording only, never fed back.
            from sim.materialflow.call_trace import CallTrace
            dry_trace=CallTrace(args.output/'dry_call_trace.jsonl.gz')
            for L in plan['lanes']:
                dry_trace.wrap(cap_controls[L],'cap_'+L,['step']);dry_trace.wrap(weighers[L],'weigh_'+L,['step']);dry_trace.wrap(fillers[L],'fill_'+L,['step'])
            dry_trace.wrap(controller,'inbound',['step']);dry_trace.wrap(controller.external_endpoint,'inbound_endpoint',['handle'])
            dry_trace.wrap(outbound_control,'outbound',['step']);dry_trace.wrap(outbound_control.endpoint,'outbound_endpoint',['handle'])
        maximum_balance=[0.,0.,0.];maximum_mirror_pose_change=0.;mass_update_count=0
        corners=np.array(list(itertools.product(*[(-s/2,s/2) for s in (sx,sy,sz)])))
        rest_surfaces=None
        if args.surface_rest_off:
            from sim.materialflow.surface_rest import RestOffSurfaces
            rest_surfaces=RestOffSurfaces(stage);rest_surfaces.apply()
            write('surface_rest_decks.json',{'paths':rest_surfaces.paths,'initial_enabled':rest_surfaces.state})
        timeline.play()
        for _ in range(8):app.update()
        carb.settings.get_settings().set_bool('/app/player/playSimulations',False)
        # R1b: the ControllerManager comes up before the plant clock; the plant origin is taken after it.
        if ros2_control:robot.start_ros2_control(app,timeline,dt)
        clock_checks=[]
        for _ in range(3):
            t0=SimulationManager.get_simulation_time();n0=SimulationManager.get_num_physics_steps();SimulationManager.step()
            t1=SimulationManager.get_simulation_time();n1=SimulationManager.get_num_physics_steps();app.update();n2=SimulationManager.get_num_physics_steps()
            clock_checks.append({'manual_dt_s':t1-t0,'manual_steps':n1-n0,'render_extra_steps':n2-n1})
        write('clock_driver_checks.json',clock_checks)
        if any(abs(v['manual_dt_s']-dt)>1e-8 or v['manual_steps']!=1 or v['render_extra_steps']!=0 for v in clock_checks):raise ValueError('Manual clock contract failed')
        supply_bodies={};supply_lids={};supply_pending={};supply_entries={};supply_events=[];lid_pooled={}
        if supply:
            # D4: the pools leave the simulation where they rest on their racks (zero velocity, simulation off, invisible).
            disable=supply['plan']['pool_simulation_disabled'];ci=supply['plan']['container_ingress'];lr=supply['plan']['lid_refill']
            pool=[uid for L in plan['lanes'] for uid in supply['body_pool_ids'][L]]
            bsup.deactivate(bodies,[item_ids.index(uid) for uid in pool],lambda i:UsdGeom.Imageable(stage.GetPrimAtPath(body_paths[i])).MakeInvisible(),disable=disable)
            for L,cap in cappers.items():
                lid_pooled[L]=set(supply['lid_pool_ids'][L])
                bsup.deactivate(cap.lids,[cap.lid_ids.index(uid) for uid in supply['lid_pool_ids'][L]],
                    lambda i,cap=cap:UsdGeom.Imageable(stage.GetPrimAtPath(cap.lid_paths[cap.lid_ids[i]])).MakeInvisible(),disable=disable)
            supply_bodies={L:bsup.BodySupplier(L,supply['entry_zones'][L],supply['body_pool_ids'][L],ci['minimum_interval_s'],
                require_belt_stopped=ci['require_belt_stopped']) for L in plan['lanes']}
            supply_lids={L:bsup.LidRefill(L,supply['lid_pool_ids'][L],cap_plan['lids_per_lane'],lr['low_count'],lr['minimum_interval_s']) for L in plan['lanes']}
            supply_events.append({'event':'pools_parked','tick':0,'body_pool':pool,'lid_pool':{L:sorted(v) for L,v in lid_pooled.items()},'simulation_disabled':disable})
        origin=SimulationManager.get_simulation_time();deadline=time.monotonic()+plan['maximum_wall_s']
        robot.initialize(dt)
        if args.s1_clock_guard:
            from sim.materialflow.coupled_clock import CoupledClock
            credit=CoupledClock(args.output.with_name(args.output.name+'_timing'),robot,SimulationManager)
        if args.record_period_s>0:
            from sim.materialflow.native_recording import NativeRecorder
            if native_line:
                from sim.materialflow.wet_display import NativeWetView
                wet_view=NativeWetView.attach(stage,args.output)
            recorder=NativeRecorder(app,args.output,args.record_period_s,after_s=args.record_after_s,before_s=args.record_before_s,wet_view=wet_view)
        targets={z.id:0. for z in zones};pending_observations={};registered=set();entered=set()
        forced_release={'state':'armed'};forced_events=[];tray_descents=[];maximum_tool_lid_contact=0.;maximum_robot_tray_contact=0.;lid_floor_contacts=[]
        first_cap={};first_pick={};full_since=None;frames=0;samples=0;falls=[];overlaps=[];cap_raw={};cap_images={};cap_commands={};forged_scans=0
        cap_scan_frames=round(cap_plan['control_period_s']/dt);pick_proofs={};weigh_images={};dry_event_counts={L:0 for L in cappers}
        def history_stream(name):
            path=args.output/name
            if accelerated:return s1_delta.Writer(path)
            return gzip.open(path,'wt',encoding='utf-8',compresslevel=1)
        stream=history_stream('trace.jsonl.gz')
        cap_stream=gzip.open(args.output/'capper_physics_witnesses.jsonl.gz','wt',encoding='utf-8',compresslevel=1)
        handling_stream=history_stream('handling_physics_witnesses.jsonl.gz')
        handling_scan_frames=round(transfer_plan['control_period_s']/dt)
        if proof_scene:proof_stream=gzip.open(args.output/'q502_physics_witnesses.jsonl.gz','wt',encoding='utf-8',compresslevel=1)
        outbound_stream=gzip.open(args.output/'outbound_physics_witnesses.jsonl.gz','wt',encoding='utf-8',compresslevel=1)
        # M1e-a revision 17: the append-only order history is serialised once per entry and spliced into the handling
        # witness and trace rows; the bytes written equal json.dumps(row, allow_nan=False).
        history_json=json_splice.CachedListJSON();splice_stats=json_splice.SpliceStats()
        def record_history(target,row,parent):
            if accelerated:
                target.write_row(row)
            else:
                target.write(json_splice.dumps_with_list(row,(parent,'order_history'),history_json,splice_stats)+'\n')
        lid_bounds={L:fp.LidBoundsCache() for L in cappers} if accelerated else {}
        out_zones=outbound_observer.zones;terminal_zones={path[-1] for path in outbound_control.paths.values()}
        def boundary_step(tick,items):
            """S0-1N: pause/resume schedule, then remove each collected body (and a GOOD body's seated lid) from the model.
            S1 W1: in dry-line PLC mode the switch is the PLC's OColPause word and the requests are the PLC's OColReq."""
            nonlocal first_dock_full_tick
            enabled=not dry_loop.collection_paused if dry_loop else outbound_control.collection_enabled
            if args.boundary_backpressure_hold_s is not None and not enabled:
                refusals=[e['tick'] for e in outbound_control.events if e['operation']=='dock_full_refusal']
                if refusals and first_dock_full_tick is None:first_dock_full_tick=refusals[0]
                if first_dock_full_tick is not None and tick-first_dock_full_tick>=round(args.boundary_backpressure_hold_s*600):
                    if dry_loop:dry_loop.collection_paused=False
                    else:outbound_control.set_collection(True)
            requests=dry_loop.collection_requests() if dry_loop else outbound_control.collection_requests()
            if quality:
                permitted=quality.collect(tick,requests,outbound_images,dry_loop.confirmed_exits)
            for req in requests:
                uid=req['item_id']
                if quality and uid not in permitted:continue
                if uid in boundary_removals:continue
                zone=out_zones[req['zone']];row=items[uid];i=item_ids.index(uid);owner=observer.items[uid]
                mass=float(bodies.get_masses(indices=[i]).numpy().reshape(-1)[0]);weight=mass*transfer_plan['gravity_m_s2']
                support=outbound_observer._support(row,'OUTBOUND:'+zone.id);inside=outbound_observer._inside_zone(row,zone)
                if owner['owner']!=zone.id or owner['in_transit'] is not None or not inside or zone.id not in terminal_zones:
                    return 'boundary_removal_precondition:'+uid
                witness={'observer':'native.outbound_contact','tick':tick,'body_path':row['body_path'],'zone':zone.id,'kind':'boundary_exit',
                    'checks':{'last_zone':True,'collection_requested':True,'fully_inside':inside},
                    'metrics':{'actual_body_weight_N':weight,'receiving_support_N':support,'position_world_m':row['position_world_m'],
                        'aabb_min_world_m':row['aabb_min_world_m'],'aabb_max_world_m':row['aabb_max_world_m']}}
                if not observer.observe_boundary_exit(uid,zone.id,witness,now=tick,terminal_zones=terminal_zones):return 'boundary_exit_witness_rejected:'+uid
                # Leave the model: a pure translation beyond the dock end (1 m spacing), then PhysX simulation off and invisible.
                shift=np.array([0.,(-zone.outlet_x)+1.+len(boundary_removals)-row['position_world_m'][1],0.])
                pos,quat=bodies.get_world_poses(indices=[i]);pos=pos.numpy().astype(float);quat=quat.numpy().astype(float)
                bodies.set_world_poses(positions=pos+shift,orientations=quat,indices=[i])
                bodies.set_velocities(np.zeros((1,3)),np.zeros((1,3)),indices=[i]);bodies.set_enabled_rigid_bodies([False],indices=[i])
                UsdGeom.Imageable(stage.GetPrimAtPath(body_paths[i])).MakeInvisible()
                lid_record=None;lane=uid[0];lidid=cap_controls[lane].claims.get(uid,{}).get('lid_id')
                rec=cappers[lane].law.records.get(lidid,{}) if lidid else {}
                if lidid and rec.get('body_id')==uid and not rec.get('broken',True):
                    cap=cappers[lane];j=cap.lid_ids.index(lidid)
                    lp,lq=cap.lids.get_world_poses(indices=[j]);lp=lp.numpy().astype(float);lq=lq.numpy().astype(float)
                    cap.lids.set_world_poses(positions=lp+shift,orientations=lq,indices=[j])
                    cap.lids.set_velocities(np.zeros((1,3)),np.zeros((1,3)),indices=[j]);cap.lids.set_enabled_rigid_bodies([False],indices=[j])
                    UsdGeom.Imageable(stage.GetPrimAtPath(cap.lid_paths[lidid])).MakeInvisible()
                    lid_record={'lid_id':lidid,'position_before_m':lp.reshape(-1).tolist(),'position_after_m':(lp+shift).reshape(-1).tolist()}
                boundary_removals[uid]={'tick':tick,'item_id':uid,'route':req['route'],'zone':zone.id,'request':req,
                    'custody_owner_before':zone.id,'fully_inside':inside,'receiving_support_N':support,'actual_body_weight_N':weight,
                    'position_before_m':pos.reshape(-1).tolist(),'position_after_m':(pos+shift).reshape(-1).tolist(),
                    'dock_end_y_m':-zone.outlet_x,'lid':lid_record,'simulation_disabled':True}
                if quality:
                    boundary_removals[uid].update(destination=permitted[uid]['destination'],
                        qa_slot=permitted[uid]['slot'],pre_removal_body=row)
                write('boundary_removals.json',boundary_removals)
            return None
        def scrap_exchange_step(tick):
            """S0-1N v4: a full scrap tray is exchanged while Q502 is idle, parked and robot-clear. Every lid the tray
            instrument counts, each at rest, leaves the model by a pure translation to a parking row beyond the cell
            (0.25 m spacing), then PhysX simulation off and invisible - the boundary-sink mechanism, applied to the tray.
            At rest means displacement, not solver velocity (smoke_v4: a stacked lid reported ~0.02 m/s while its position
            stayed within 0.1 mm for seconds): each counted lid was counted at every scan of the last 1 s and moved less
            than 0.5 mm over it. Until then the exchange waits."""
            lids=list(proof_raw['scrap_lid_ids']);states=proof_raw['lid_states'];moved=[]
            if len(scrap_rest_history)<scrap_rest_history.maxlen or any(lidid not in snap for snap in scrap_rest_history for lidid in lids):return 'wait'
            rest={lidid:max(math.dist(snap[lidid],states[lidid]['p']) for snap in scrap_rest_history) for lidid in lids}
            if max(rest.values())>=5e-4:return 'wait'
            for lidid in lids:
                lane=lidid[1];cap=cappers[lane];j=cap.lid_ids.index(lidid)
                lp,lq=cap.lids.get_world_poses(indices=[j]);lp=lp.numpy().astype(float);lq=lq.numpy().astype(float)
                slot=sum(len(e['lids']) for e in scrap_exchanges)+len(moved)
                target=np.array([[scrap_parking_m[0]+.25*slot,scrap_parking_m[1],scrap_parking_m[2]]]);shift=target-lp
                cap.lids.set_world_poses(positions=lp+shift,orientations=lq,indices=[j])
                cap.lids.set_velocities(np.zeros((1,3)),np.zeros((1,3)),indices=[j]);cap.lids.set_enabled_rigid_bodies([False],indices=[j])
                UsdGeom.Imageable(stage.GetPrimAtPath(cap.lid_paths[lidid])).MakeInvisible()
                moved.append({'lid_id':lidid,'position_before_m':lp.reshape(-1).tolist(),'position_after_m':(lp+shift).reshape(-1).tolist(),
                    'solver_speed_before_m_s':math.dist(states[lidid]['v'],[0.,0.,0.]),'displacement_last_1s_m':rest[lidid]})
            scrap_exchanges.append({'tick':tick,'q502_state':proof_control.state,'q502_item':proof_control.item,'robot_clear':True,
                'fixture_parked':True,'tray_count_before':len(lids),'capacity':proof_plan['scrap_capacity_lids'],'lids':moved,'simulation_disabled':True})
            write('scrap_tray_exchanges.json',scrap_exchanges);scrap_rest_history.clear()
            return None
        def supply_step(tick,items):
            """Goal 2 M1 D4: the boundary suppliers act on native state only - body AABBs and support forces, the infeed
            belt's actual drive speed, the capper's native mechanism and lid states - never on a controller's state."""
            ci=supply['plan']['container_ingress'];lr=supply['plan']['lid_refill'];entry_zones=set(supply['entry_zones'].values())
            for uid,entry in list(supply_pending.items()):
                # The hand-over's arrival: the body rests fully inside the infeed zone, on its deck and supported.
                zone=by_name[entry['zone']];row=items[uid];force=row['support_forces_N'].get(zone.id,[0,0,0])[2]
                if bsup.placement_inside(asdict(zone),row) and force>.25*mass*9.81:
                    if not observer.observe_arrival(entry['transfer_id'],witness(row,zone.id,'arrival',tick,{'fully_inside':True,'supported':True,'released':True}),now=tick):
                        return 'boundary_entry_arrival_rejected:'+uid
                    supply_entries[uid].update(confirmed_tick=tick,confirm_support_N=force)
                    supply_events.append({'event':'body_entry_confirmed','tick':tick,'item_id':uid,'zone':zone.id,'support_N':force,'position_cell_m':row['position_cell_m']})
                    supply_pending.pop(uid)
                elif tick-entry['tick']>round(ci['confirm_timeout_s']*600):return 'boundary_supply_unconfirmed:'+uid
            for L,sup in supply_bodies.items():
                zone=by_name[sup.zone_id]
                inside={u:r for u,r in items.items() if observer.items[u]['owner']!=bsup.SUPPLIER}
                free,blocking=bsup.zone_footprint_free(asdict(zone),inside,ci['free_clearance_m']);speed=drives[zone.id].speed
                n=len(sup.events);uid=sup.step(tick,free=free,belt_speed_m_s=speed,blocking=blocking);supply_events.extend(sup.events[n:])  # M1e-a revision 10: nested function; += made it local
                if uid is None:continue
                if observer.items[uid]['owner']!=bsup.SUPPLIER:return 'boundary_supply_not_in_stock:'+uid
                i=item_ids.index(uid);position=(np.array([zone.stop_x,zone.y,design['frame']['package_root_z_m']])+offset).tolist()
                tid=supply['transfer_id_prefix']+uid;row=items[uid]
                w={'observer':'native.pose_contact','tick':tick,'body_path':body_paths[i],'zone':bsup.SUPPLIER,'kind':'departure',
                    'checks':{'crossed_source_boundary':True,'infeed_zone':True,'position_free':bool(free and (speed==0. or not ci['require_belt_stopped'])),'supplier_stock':True},
                    'receiver':zone.id,'placement_position_world_m':position,'placement_orientation_wxyz':[1.,0.,0.,0.],
                    'position_world_m':row['position_world_m'],'orientation_wxyz':row['orientation_wxyz'],
                    'aabb_min_world_m':row['aabb_min_world_m'],'aabb_max_world_m':row['aabb_max_world_m'],
                    'infeed_belt_speed_m_s':speed,'free_clearance_m':ci['free_clearance_m'],'blocking':blocking,
                    'stock_remaining':sup.remaining,'supplied_count':len(sup.supplied)}
                if not observer.observe_boundary_entry(tid,uid,zone.id,w,now=tick,entry_zones=entry_zones,supplier=bsup.SUPPLIER):
                    return 'boundary_entry_witness_rejected:'+uid
                bsup.activate(bodies,i,position,[1.,0.,0.,0.],lambda k:UsdGeom.Imageable(stage.GetPrimAtPath(body_paths[k])).MakeVisible(),
                    enable=supply['plan']['pool_simulation_disabled'])
                supply_pending[uid]={'tick':tick,'zone':zone.id,'transfer_id':tid}
                if dry_loop is not None:dry_loop.bind_entry(L,uid)  # S1 W4: the PLC binds a slot on the next block S
                supply_entries[uid]={'tick':tick,'lane':L,'zone':zone.id,'transfer_id':tid,'placement_position_world_m':position,'parked_position_world_m':row['position_world_m']}
            for L,ref in supply_lids.items():
                cap=cappers[L];raw=cap_raw[L];custody=raw['lid_source_custody']
                magazine=[lid for lid in cap.lid_ids if lid not in lid_pooled[L] and custody[lid]=='EXTERNAL_LID_SOURCE']
                transit=[lid for lid in cap.lid_ids if custody[lid]=='TRANSIT']
                idle=bsup.capper_idle_native(cap.instruments(raw),transit);slots=bsup.lid_slots_s(cap_plan)
                free=bsup.free_lid_slots(slots,[cap.sign*(raw['lids'][lid]['p'][1]-cap.y) for lid in magazine],package['lid_size_m'][1],lr['slot_clearance_m'])
                n=len(ref.events);placed=ref.step(tick,magazine_count=len(magazine),capper_idle=idle,free_slots=free);supply_events.extend(ref.events[n:])  # M1e-a revision 10
                for lid,slot in placed:
                    j=cap.lid_ids.index(lid);position=[cap.x,cap.y_at(slots[slot]),cap_plan['source_top_z_m']+package['lid_size_m'][2]/2]
                    bsup.activate(cap.lids,j,position,[1.,0.,0.,0.],lambda k,cap=cap:UsdGeom.Imageable(stage.GetPrimAtPath(cap.lid_paths[cap.lid_ids[k]])).MakeVisible(),
                        enable=supply['plan']['pool_simulation_disabled'])
                    lid_pooled[L].discard(lid)
                    # The lid ledger (lid_events.json): the lid enters the magazine from the external refill.
                    cap._dry_events.append({'event':'lid_boundary_supply','frame':frames,'tick':tick,'lid_id':lid,'sender':bsup.SUPPLIER,
                        'slot':slot,'s_m':slots[slot],'placement_position_world_m':position,'parked_position_world_m':raw['lids'][lid]['p'],
                        'magazine_count_before':len(magazine),'capper_idle':idle})
            return None
        def snapshot():
            # M1e-a revision 15a items 1 to 3 (frame_fastpath): friction sums over nonzero patch counts, all-zero contact
            # rows skipped before the exact norm test, rotation and AABB reused while a body's pose bits are unchanged.
            pos,quat=bodies.get_world_poses();linear,angular=bodies.get_velocities()
            positions=pos.numpy();quats=quat.numpy();vel=np.concatenate([linear.numpy(),angular.numpy()],axis=1)
            contacts=bodies.get_contact_force_matrix(dt=dt).numpy()
            ff,_,counts,starts=bodies.get_friction_data(dt=dt);ff=ff.numpy();counts=counts.numpy();starts=starts.numpy()
            friction=fp.friction_sums(contacts,ff,counts,starts,len(item_ids),contacts.shape[1])
            if not snapshot_rows:
                snapshot_rows.append(fp.SnapshotRows(item_ids,body_paths,corners,offset,[z.id for z in zones],list(mechanisms),robot.contact_names,
                    lambda q:np.array(Gf.Matrix3d(Gf.Quatd(float(q[0]),Gf.Vec3d(*q[1:]))))))
            return snapshot_rows[0].build(positions,quats,vel,contacts,friction)
        def instrument_image(items,tick):
            image={}
            # M1e-a revisions 6 and 12: no zone sensor sees the supplier's parked stock or a body collected at the boundary
            seen=zone_visibility.sensed(items,observer.items if supply else None,supplier=bsup.SUPPLIER if supply else None,removed=boundary_removals)
            for z in zones:
                present=[];full=[];approach=[];seated=[];stopped=[]
                for item,row in seen.items():
                    lo,hi=row['aabb_min_cell_m'],row['aabb_max_cell_m'];p=row['position_cell_m']
                    force=row['support_forces_N'].get(z.id,[0,0,0])[2]
                    in_lane=lo[1]>=z.y-z.width/2 and hi[1]<=z.y+z.width/2
                    on_deck=abs(lo[2]-z.deck_z)<.01
                    if not in_lane or not on_deck:continue
                    local=zone_visibility.overlaps_zone(lo[0],hi[0],z.outlet_x,z.inlet_x)
                    if local:present.append(item)
                    margin=plan['full_receipt_boundary_margin_m']
                    if hi[0]<z.inlet_x-margin and lo[0]>z.outlet_x+margin and force>.25*mass*9.81:full.append(item)
                    if abs(p[0]-(z.stop_x+plan['approach_beam_distance_m']))<=plan['approach_beam_half_width_m']:approach.append(item)
                    optical_index=(hi[0]<z.inlet_x-margin and lo[0]>z.outlet_x+margin) if z.id.startswith('FILL_') else item in full
                    if optical_index and abs(p[0]-z.stop_x)<=plan['nest_sensor_tolerance_m']:seated.append(item)
                    if local and math.sqrt(sum(v*v for v in row['velocity'][:3]))<plan['body_stopped_tolerance_m_s']:stopped.append(item)
                image[z.id]=ZoneReading(tuple(sorted(present)),tuple(sorted(full)),tuple(sorted(approach)),
                    tuple(sorted(seated)),tuple(sorted(stopped)),drives[z.id].encoder,drives[z.id].speed,True)
            return image
        def witness(row,zone,kind,tick,checks):
            return {'observer':'native.pose_contact','tick':tick,'body_path':row['body_path'],'zone':zone,'kind':kind,
                'checks':checks,'position_world_m':row['position_world_m'],'orientation_wxyz':row['orientation_wxyz'],
                'aabb_min_world_m':row['aabb_min_world_m'],'aabb_max_world_m':row['aabb_max_world_m'],
                'support_forces_N':row['support_forces_N']}
        # M1e-a revision 15d: opt-in section timers; without --profile-sections `lap` does nothing and nothing is written
        if args.profile_sections:
            profile=section_profile.SectionProfile(args.output/'profile_sections.json');lap=profile.lap
        else:lap=section_profile.no_lap
        # M1e-a revision 15c: setup objects leave the collector's generations; generation 2 is collected 10x less often
        if collector:
            collector.start(SimulationManager,wet,mechanisms,mechanics,instrument_image(snapshot(),0))
        gc.collect();gc.freeze();gc.set_threshold(700,10,100)
        while app.is_running() and time.monotonic()<deadline:
            if profile:lap('loop_tail');profile.frame(frames,frames*dt)
            for name,drive in drives.items():
                requested=.01 if name.startswith('CAP_') and cap_commands.get(name[-1],{}).get('creep') else targets[name]
                speed=drive.step(requested,dt);attrs[name].Set(Gf.Vec3f(-speed,0,0))
            for key in joint_targets:
                speed=plan['jaw_speed_m_s'] if mechanisms[key]['sign'] else plan['nozzle_speed_m_s']
                joint_targets[key]+=max(-speed*dt,min(speed*dt,joint_goals[key]-joint_targets[key]))
                joint_attrs[key].Set(joint_targets[key])
            for L,cap in cappers.items():
                cap.before_physics(dt,drives['CAP_'+L].speed)
                # The parent owns this shared actuator and its actual encoder;
                # merge the station's public creep request before applying it.
                cap.body_belt_attr.Set(Gf.Vec3f(-drives['CAP_'+L].speed,0,0))
            outbound_scene.before_physics(outbound_commands,dt)
            robot.before_physics(frames+1)
            if proof_scene:proof_scene.before_physics(dt)
            if rest_surfaces:rest_surfaces.apply()
            if collector:collector.before(frames+1)
            if credit:pre_target=credit.target()
            lap('pre_physics');SimulationManager.step();lap('physics_step')
            if credit:post_target=credit.target()
            app.update();lap('app_update')
            frames+=1;now=SimulationManager.get_simulation_time()-origin;tick=round(now*600)
            if collector:collector.measure(frames)
            if dry_trace:dry_trace.frame=frames
            if abs(now-frames*dt)>1e-7:raise ValueError('Manual physics frame/time mismatch')
            items=snapshot();lap('snapshot')
            robot_raw=robot.read(frames);lap('robot_read')
            if credit:
                credit.sample(frames,pre_target,post_target,robot_raw)
                lap('controller_clock')
            drop_row={}
            if drop_plan or load_instruments:
                if drop_plan:
                    tn=tray_sensor.get_contact_force_matrix(dt=dt).numpy()
                    if not np.isfinite(tn).all():raise ValueError('Non-finite robot/tray contact reading')
                    robot_tray=float(np.max(np.linalg.norm(tn,axis=2))) if tn.size else 0.;maximum_robot_tray_contact=max(maximum_robot_tray_contact,robot_tray)
                ln=lid_sensor.get_contact_force_matrix(dt=dt).numpy();lfr=np.zeros_like(ln)
                if not np.isfinite(ln).all():raise ValueError('Non-finite lid contact reading')
                ff,_,counts,starts=lid_sensor.get_friction_data(dt=dt);ff=ff.numpy();counts=counts.numpy();starts=starts.numpy()
                lid_contacts={};lid_hits=[]
                # M1e-a revision 15a item 7: cells with a zero patch count and an all-zero normal row (total exactly 0) are skipped
                lfr=fp.lid_sensor_contacts(ln,ff,counts,starts,lid_sensor_ids,lid_filter_names,lambda *hit:lid_hits.append(hit))
                for lidid,name,normal,fric,total in lid_hits:
                    lid_contacts.setdefault(lidid,{})[name]={'normal_N':normal.astype(float).tolist(),'friction_N':fric.astype(float).tolist()}
                    if name.startswith('ROBOT_'):maximum_tool_lid_contact=max(maximum_tool_lid_contact,float(np.linalg.norm(total)))
                    if name=='FLOOR' and lidid not in lid_floor_contacts:lid_floor_contacts.append(lidid)
                drop_row={'lid_contacts_N':lid_contacts,'robot_tray_contact_max_N':robot_tray,'forced_release':forced_release['state']} if drop_plan else {'lid_contacts_N':lid_contacts}
            lap('lid_sensors')
            if proof_scene:proof_raw=proof_scene.read(frames,dt,items)
            if proof_scene:
                n=np.array(proof_raw['robot_fixture_normal_forces_N']);f=np.array(proof_raw['robot_fixture_friction_forces_N'])
                maximum_robot_fixture_contact=max(maximum_robot_fixture_contact,float(np.max(np.linalg.norm(n+f,axis=2))))
            if args.fixture_preflight and proof_plan['fixture_home_check_s']-proof_plan['fixture_home_stability_s']<=now<=proof_plan['fixture_home_check_s']:
                fixture_home_checks['at_least_one_sample']=True
                fixture_home_checks['encoders_within_tolerance'] &= all(abs(v)<=proof_plan['axis_position_tolerance_m'] for v in proof_raw['encoders_m'].values())
                fixture_home_checks['relative_fine_axis_stopped'] &= abs(proof_raw['fine_velocity_m_s'])<=proof_plan['maximum_idle_axis_speed_m_s']
            dry_k_raw={};dry_k_exit={};lap('q502_read')
            for L,cap in cappers.items():
                raw=(s1_fast_read.read_capper(cap,frames,dt,seat_geometry,part_rotation,lid_bounds[L])
                     if accelerated else cap.read(frames,dt))
                cap_raw[L]=raw;lap('capper_read')
                pair_witnesses={}
                for key,geo in raw['geometries'].items():
                    body,lid=key.split(':');pair_witnesses[key]={'body':raw['bodies'][body],'lid':raw['lids'][lid],'geometry':geo,
                        'normal_force_N':raw['lid_normal_forces_N'][cap.lid_ids.index(lid)][cap.body_ids.index(body)]}
                dry_events=cap._dry_events[dry_event_counts[L]:];dry_event_counts[L]=len(cap._dry_events)
                pull={uid:{'body':raw['bodies'][uid],'lid':raw['lids'][proof['lid_id']],
                    'lid_id':proof['lid_id'],'applied_N':proof['applied_N'],'start_frame':proof['start_frame'],'reference_z':proof['reference_z']}
                    for uid,proof in pick_proofs.items() if proof['lane']==L}
                cap_stream.write(json.dumps({'frame':frames,'sim_s':now,'lane':L,'pairs':pair_witnesses,'retainers':raw['retainers'],
                    'lid_states':raw['lids'],'diagnostic_pull':pull,'dry_events':dry_events,
                    'dry_support':{'pusher':raw['mechanisms']['ShuttleZ'],'normal':raw['lid_normal_forces_N'],'friction':raw['lid_friction_forces_N']} if dry_events else None},allow_nan=False)+'\n')
                lap('capper_witness')
                if frames%cap_scan_frames==0:
                    image=cap.instruments(raw);exit_plane=cap.x-.08
                    exit_blocked=any(v['aabb_min_world_m'][0]<exit_plane+.002 and v['aabb_max_world_m'][0]>exit_plane-.002
                        and abs(v['position_world_m'][1]-cap.y)<.12 for v in items.values())
                    # A station tag reader retains the transaction tag while its
                    # trailing-edge beam remains blocked. No bond/evaluator input.
                    if dry_trace:dry_trace.note('cap_glue',lane=L,tick=tick,raw_image=image,exit_blocked=exit_blocked)
                    if dry_loop:
                        dry_k_raw[L]=image;dry_k_exit[L]=exit_blocked;lap('capper_scan');continue
                    if cap_controls[L].state=='DONE' and exit_blocked:image=replace(image,body_id=cap_controls[L].body,body_present=True)
                    cap_images[L]=asdict(image)
                    if (args.case=='forged_press' and L=='A' and cap_controls[L].body==plan['packaging_forged_target_body']
                            and cap_controls[L].state=='PRESS' and forged_scans<plan['packaging_forged_max_scans']):
                        forged_scans+=1;reported=replace(image,head_down=True,press_force_N=6.)
                        fault_events.append({'tick':tick,'surface':'CAP_A feedback replacement','raw':asdict(image),'reported':asdict(reported),'visible_state':'PRESS'})
                        image=reported
                    command=cap_controls[L].step(tick,image);cap_commands[L]=command;cap.command(command)
            lap('capper_scan')
            if dry_loop and frames%cap_scan_frames==0:
                for L,command in dry_loop.scan_k(frames,tick,dry_k_raw,dry_k_exit).items():
                    cap_commands[L]=command;cappers[L].command(command);cap_images[L]=asdict(dry_loop.twin.cap_image[L])
            lap('dry_scan_k')
            for tid,tx in list(pending_observations.items()):
                row=items[tx['item_id']];sender=by_name[tx['sender']];receiver=by_name[tx['receiver']]
                lo,hi=row['aabb_min_cell_m'],row['aabb_max_cell_m']
                if tid not in observer.transfers:
                    if observer.items[tx['item_id']]['owner']==sender.id and lo[0]<sender.outlet_x:
                        observer.observe_departure(tid,tx['item_id'],sender.id,receiver.id,
                            witness(row,sender.id,'departure',tick,{'crossed_source_boundary':True}),now=tick)
                if tid in observer.transfers and observer.transfers[tid]['received_tick'] is None:
                    force=row['support_forces_N'].get(receiver.id,[0,0,0])[2]
                    if hi[0]<receiver.inlet_x and lo[0]>receiver.outlet_x and abs(lo[2]-receiver.deck_z)<.005 and force>.25*mass*9.81:
                        observer.observe_arrival(tid,witness(row,receiver.id,'arrival',tick,{'fully_inside':True,'supported':True,'released':True}),now=tick)
                if tid in observer.transfers and observer.transfers[tid]['received_tick'] is not None:
                    if receiver.id.startswith('CAP_') and receiver.lane not in first_cap:first_cap[receiver.lane]=now
                    if receiver.id.startswith('PICK_') and receiver.lane not in first_pick:first_pick[receiver.lane]=now
                    pending_observations.pop(tid)
            lap('transfer_observations')
            actual_masses=bodies.get_masses().numpy().astype(float).reshape(-1).tolist();lap('masses')
            handling_observer.step(items,robot_raw,dict(zip(item_ids,actual_masses)),tick);lap('handling_observer')
            outbound_observer.step(items,robot_raw,dict(zip(item_ids,actual_masses)),tick,outbound_control.transport.declarations);lap('outbound_observer')
            if frames%handling_scan_frames==0:
                hi=robot.image(items,{L:w.claims for L,w in weighers.items()},cell_loop.lane_view if cell_loop else dry_loop.lane_view if dry_loop else handling);handling_images=asdict(hi)
                if drop_plan and handling.item in handling_observer.tray_witnesses:
                    hi=replace(hi,drop_tray_witness=handling_observer.tray_witnesses[handling.item]);handling_images=asdict(hi)
                proof_image=proof_scene.image(items,hi,cap_plan)
                parked=fixture_is_parked(proof_image,proof_plan)
            lap('handling_images')
            if frames%handling_scan_frames==0 and dry_loop:
                # M1e-a revision 12b: the outbound zone sensors do not see bodies collected at the boundary either
                outbound_images,entry_images=outbound_scene.instruments(zone_visibility.sensed(items,None,removed=boundary_removals),proof_raw['robot_bounds'],robot_raw)
                lap('outbound_instruments')
                d=dry_loop.scan_c(frames,tick,hi,proof_image,entry_images,outbound_images,robot.pick_candidates(items));lap('dry_scan_c')
                outbound_commands=d['belts'];handling_command=d['command']
                handling=dry_loop.twin.cell.cell;proof_control=dry_loop.twin.cell.proof
                if boundary_sink and not args.robot_path_preflight:
                    boundary_failure=boundary_step(tick,items)
                    if boundary_failure:result['failure_reason']=boundary_failure;break
                lap('boundary_step')
                if robot_jobs:robot.job_scan(frames,dry_loop.last_qw)
                lap('job_scan')
                proof_scene.command(d['proof'])
                for message,reply in zip(d['outbound'],dry_loop.twin.out_replies):
                    outbound_messages.append({'tick':tick,'request':message,'reply':reply,'layer':'reported_control_bus_not_physical_custody'})
                robot.apply(handling_command,frames)
            elif frames%handling_scan_frames==0 and cell_loop:
                outbound_images,entry_images=outbound_scene.instruments(items,proof_raw['robot_bounds'],robot_raw)
                outbound_commands=outbound_control.step(tick,outbound_images,entry_images)
                claimed_items={row['item_id'] for row in outbound_control.pending.values() if row['reported_received_tick'] is not None}
                handling_command,proof_command,inbound,outbound=cell_loop.scan(frames,tick,hi,proof_image,entry_images,claimed_items,receiver_replies,inbound_replies)
                handling=cell_loop.twin.cell;proof_control=cell_loop.twin.proof
                if robot_jobs:robot.job_scan(frames,cell_loop.last_qw)
                proof_scene.command(proof_command)
                receiver_replies=[];inbound_replies=[]
                for message in inbound:inbound_replies.append(controller.external_endpoint.handle(message))
                for message in outbound:
                    reply=outbound_control.endpoint.handle(message)
                    receiver_replies.append(reply);outbound_messages.append({'tick':tick,'request':message,'reply':reply,'layer':'reported_control_bus_not_physical_custody'})
                robot.apply(handling_command,frames)
            elif frames%handling_scan_frames==0:
                if not args.robot_path_preflight and handling.inspection_reset_needed and proof_image.body_tag is None and parked and proof_control.state=='READY_UNLOAD':
                    inspection_histories[proof_control.item]={'summary':proof_control.summary(),'events':list(proof_control.events),'reset_tick':tick}
                    proof_control=ProofControl(proof_plan)
                if scrap_exchange:scrap_rest_history.append({lidid:list(proof_raw['lid_states'][lidid]['p']) for lidid in proof_raw['scrap_lid_ids']})
                if scrap_exchange and not args.robot_path_preflight and proof_control.state=='IDLE' and proof_control.item is None and parked \
                        and proof_raw['robot_clear'] and len(proof_raw['scrap_lid_ids'])>=proof_plan['scrap_capacity_lids']:
                    scrap_exchange_step(tick)
                request=handling.item if handling.state=='WAIT_PROOF' else None
                proof_command=proof_control.step(tick,proof_image,request_body=request,reported_gross_kg=handling.mass)
                proof_scene.command(proof_command)
                outbound_images,entry_images=outbound_scene.instruments(items,proof_raw['robot_bounds'],robot_raw)
                candidate_commands=outbound_control.step(tick,outbound_images,entry_images)
                outbound_commands={key:0. for key in candidate_commands} if args.robot_path_preflight else candidate_commands
                if boundary_sink and not args.robot_path_preflight:
                    boundary_failure=boundary_step(tick,items)
                    if boundary_failure:result['failure_reason']=boundary_failure;break
                if args.robot_path_preflight:handling_command=handling.step(tick,hi)
                else:
                    claimed=None
                    if handling.unloading:
                        row=outbound_control.pending.get(handling.unloading.tid,{})
                        if row.get('reported_received_tick') is not None:claimed=row['item_id']
                    handling_command=handling.step(tick,hi,inspection=proof_control.summary(),fixture_clear=parked,entries=entry_images,receiver_claimed_item=claimed,replies=receiver_replies)
                    receiver_replies=[]
                for message in handling.drain_messages():
                    reply=controller.external_endpoint.handle(message)
                    if not reply['accepted']:handling.fault('transport_receipt_denied:'+reply.get('reason','unknown'),tick);handling_command={**handling_command,'fault':handling.fault_reason}
                if not args.robot_path_preflight:
                    for message in handling.drain_outbound_requests():
                        reply=outbound_control.endpoint.handle(message)
                        receiver_replies.append(reply);outbound_messages.append({'tick':tick,'request':message,'reply':reply,'layer':'reported_control_bus_not_physical_custody'})
                robot.apply(handling_command,frames)
            if drop_plan and frames%handling_scan_frames==0:
                # S0-2N forced release at the actuator (air/power loss): the controller still commands HOLD and is not told.
                fr=drop_plan['forced_release'];G=robot_raw['predicted_grasp_world']
                if (forced_release['state']=='armed' and handling_command.get('item_id')==fr['item_id'] and handling_command.get('state')==fr['controller_state']
                        and handling_command.get('grip_mode')=='HOLD' and G is not None and G[1][3]>=fr['trigger_predicted_grasp_y_m']):
                    forced_release['state']='active'
                    body_p=np.array(items[fr['item_id']]['position_world_m']);lids_now={lid:v for raw in cap_raw.values() for lid,v in raw['lids'].items()}
                    forced_release['lid_id']=min(lids_now,key=lambda k:float(np.linalg.norm(np.array(lids_now[k]['p'])-body_p))) if lids_now else None
                    forced_events.append({'event':'forced_release_start','frame':frames,'tick':tick,'item_id':fr['item_id'],'controller_state':handling_command.get('state'),
                        'controller_grip_mode':handling_command.get('grip_mode'),'predicted_grasp_world':G,'carrier':robot_raw['tool']['carrier'],'grip_load_kg':robot_raw['grip_load_kg'],
                        'lid_id':forced_release['lid_id'],'body':items[fr['item_id']]})
                if forced_release['state']=='active':
                    if handling_command.get('grip_mode')=='OPEN':
                        forced_release['state']='ended';forced_events.append({'event':'forced_release_end_controller_commands_open','frame':frames,'tick':tick,'controller_state':handling_command.get('state')})
                    else:robot.mode='OPEN'
                write('forced_release_events.json',forced_events) if forced_events and forced_events[-1]['frame']==frames else None
            lap('handling_control')
            if proof_stream:
                proof_stream.write(json.dumps({'frame':frames,'tick':tick,'sim_s':now,'raw':proof_raw,'image':asdict(proof_image) if proof_image else None,'control':proof_control.summary(),'body':items.get(proof_control.item or handling.item or transfer_plan['target_body_id'])},allow_nan=False)+'\n')
            lap('q502_witness')
            outbound_stream.write(json.dumps({'frame':frames,'tick':tick,'sim_s':now,'body_ids':item_ids,
                'items':{uid:row for uid,row in items.items() if uid not in boundary_removals and (uid in outbound_control.transport.locations or uid in outbound_observer.exported or observer.items[uid]['owner']=='ROBOT' or observer.items[uid]['owner'].startswith(('GOOD_','REJECT_','transit:physical_outbound_','transit:physical_robot_q_')))},
                'images':{k:asdict(v) for k,v in outbound_images.items()},'entry_images':{k:asdict(v) for k,v in entry_images.items()},'commands':outbound_commands,'control':outbound_control.summary(),
                'physical_items':observer.items,'supported_exports':outbound_observer.exported},allow_nan=False)+'\n')
            lap('outbound_witness')
            tracked={uid:row for uid,row in items.items() if uid==handling.item or observer.items[uid]['owner']=='ROBOT' or observer.items[uid]['in_transit'] and observer.items[uid]['in_transit'].startswith('physical_robot_')}
            record_history(handling_stream,{'frame':frames,'sim_s':now,'body_ids':item_ids,'robot':robot_raw,'control':handling.summary(),
                'instrument_image':handling_images,'command':handling_command,'bodies':tracked,'body_masses_kg':dict(zip(item_ids,actual_masses)),
                'physical_owners':{uid:observer.items[uid] for uid in tracked},**drop_row,
                **({'drop_item':{'item_id':drop_plan['forced_release']['item_id'],'body':items[drop_plan['forced_release']['item_id']],
                    'owner':observer.items[drop_plan['forced_release']['item_id']],'lid_id':forced_release.get('lid_id'),
                    'lid':next((raw['lids'][forced_release['lid_id']] for raw in cap_raw.values() if forced_release.get('lid_id') in raw['lids']),None)}}
                   if drop_plan and forced_release['state']!='armed' else {})},'control')
            lap('handling_witness')
            for item,row in items.items():
                if row['aabb_max_cell_m'][0]<4.4 and item not in entered:
                    entered.add(item)
                if row['position_cell_m'][2]<design['frame']['deck_z_m']-.04 and item not in falls and item not in tray_descents:
                    t=drop_plan['drop_tray'] if drop_plan else None
                    # S0-2N: a descent inside the tray footprint is recorded apart; any other fall still stops the run.
                    if t and all(t['inner_min_xy_m'][k]-.05<=row['position_world_m'][k]<=t['inner_max_xy_m'][k]+.05 for k in range(2)):tray_descents.append(item)
                    else:falls.append(item)
            lap('falls')
            if frames%scan_frames:continue
            if collector:
                wet_now=collector.advance(wet,dry_loop,feed_commands,frames,tick)
            else:
                wet_now=wet.step(feed_commands)
                if quality:quality.grant(tick,wet.last_grant,dry_loop.fill_requests)
            wet_sample_s=now;lap('wet_step')
            if scheduled:
                from sim.materialflow import planned_stop as ps
                if wet_now['planned_stop']['hold']!=int(ps.wet_hold(dry_loop.last_stop_state)):
                    raise RuntimeError('Wet hold did not match the preceding block C state')
            if abs(wet_now['time']-now)>1e-7:raise ValueError('Wet/native clocks diverged')
            mp,_=mechanics.get_world_poses();positions=mp.numpy()
            actual_mechanics={key:positions[j].astype(float).tolist() for j,key in enumerate(mechanisms)}
            recipients={};packets={}
            for L in plan['lanes']:
                packet=[wet_now[L][n]-wet_previous[L][n] for n in ('outletMass','outletTracer','outletEnergy')]
                tip=np.array(actual_mechanics['Nozzle_'+L])-[0,0,.02];receiver_id=None
                for item,row in items.items():
                    p=np.array(row['position_world_m']);q=row['orientation_wxyz']
                    rotation=np.array(Gf.Matrix3d(Gf.Quatd(float(q[0]),Gf.Vec3d(*q[1:]))))
                    local=(tip-p)@rotation.T
                    if (abs(local[0])<(sx-2*thickness)/2-.004 and abs(local[1])<(sy-2*thickness)/2-.004
                            and sz/2<=local[2]<sz/2+.15 and 1-2*(q[1]**2+q[2]**2)>.999):
                        if receiver_id is not None:raise ValueError('Ambiguous physical liquid recipient')
                        receiver_id=item
                recipients[L]=receiver_id
                packets[L]=packet
            prime=collector and collector.receive(wet,dry_loop,quality,recipients,packets,tick)
            for L in plan['lanes']:
                if prime and L=='B':continue  # separate physical cup, line and waste inventory
                packet=packets[L];receiver_id=recipients[L]
                if receiver_id=='CUP_B':receiver_id=None  # residual roundoff outside a grant
                classification=contents.receive(f'{tick}:{L}',packet,receiver_id,tick)
                if classification=='physical' and packet[0]>1e-10 and receiver_id:
                    i=item_ids.index(receiver_id);m,com,inertia=body_properties([sx,sy,sz],thickness,mass,contents.items[receiver_id][0],wet_now[L]['nozzleDensity'])
                    before,_=bodies.get_world_poses(indices=[i]);before=before.numpy().copy()
                    bodies.set_masses([[m]],indices=[i]);bodies.set_coms([com],indices=[i]);bodies.set_inertias([inertia],indices=[i])
                    visual,tr,sc=liquid_visuals[receiver_id];height=contents.items[receiver_id][0]/(wet_now[L]['nozzleDensity']*(sx-2*thickness)*(sy-2*thickness))
                    tr.Set(Gf.Vec3d(0,0,-sz/2+thickness+height/2));sc.Set(Gf.Vec3d(sx-2*thickness,sy-2*thickness,height));visual.GetVisibilityAttr().Set('inherited')
                    after,_=bodies.get_world_poses(indices=[i]);change=float(np.max(np.abs(after.numpy()-before)))
                    maximum_mirror_pose_change=max(maximum_mirror_pose_change,change);mass_update_count+=1
                    if change>1e-6:raise ValueError('Mass-property coupling moved body pose')
            wet_previous=wet_now;lap('liquid_recipients')
            ledger_total=contents.totals()
            if collector:ledger_total=[a+b for a,b in zip(ledger_total,collector.inventory(),strict=True)]
            for j,(stock,inflow,extra) in enumerate([('storedMass','inletMass',None),('storedTracer','inletTracer',None),('storedEnergy','inletEnergy','mechanicalExchange')]):
                residual=ledger_total[j]+sum(wet_now[L][stock]-wet_now[L][inflow]-wet.initial[L][stock]-(wet_now[L][extra] if extra else 0.) for L in plan['lanes'])
                maximum_balance[j]=max(maximum_balance[j],abs(residual))
            image=instrument_image(items,tick);permits={};station_images={};station_commands={};dry_weigh={};dry_fill={}
            if collector:collector.latch(wet_now,image)
            all_lids={lid:v for raw in cap_raw.values() for lid,v in raw['lids'].items()}
            for L,cap in cappers.items():
                ci=cap_images[L];permits['CAP_'+L]=cap_commands[L]['departure']
                available=bool(cap_controls[L].state=='IDLE' and ci['head_up'] and ci['body_stop_up'] and ci['pusher_up'] and ci['pusher_home'] and ci['fingers_in'] and ci['source_ready'])
                image['CAP_'+L]=replace(image['CAP_'+L],available=available)
                wi=image['WEIGH_'+L];uid=wi.present[0] if len(wi.present)==1 else None
                gross=items[uid]['support_forces_N'].get('WEIGH_'+L,[0,0,0])[2]/9.81 if uid else 0.
                lid_seen=bool(uid and any(seat_geometry({'p':items[uid]['position_world_m'],'q':items[uid]['orientation_wxyz']},v,package,cap_plan)['seated'] for v in all_lids.values()))
                wr=WeighReading(uid,uid in wi.seated,uid in wi.stopped,gross,lid_seen);weigh_images[L]=asdict(wr)
                if dry_loop:dry_weigh[L]=wr
                else:permits['WEIGH_'+L]=weighers[L].step(tick,wr)
                image['PICK_'+L]=replace(image['PICK_'+L],available=bool(robot_raw['source_workspace_clear'][L]))
                if dry_trace:dry_trace.note('macro_glue',lane=L,tick=tick,cap_image=ci,pick_clear=bool(robot_raw['source_workspace_clear'][L]))
            for L in plan['lanes']:
                zi=image['FILL_'+L];item=zi.present[0] if len(zi.present)==1 else None
                strokes=[abs(actual_mechanics[k+'_'+L][1]-mechanisms[k+'_'+L]['reference_m'][1]) for k in ('JawMinus','JawPlus')]
                nozzle_stroke=mechanisms['Nozzle_'+L]['reference_m'][2]-actual_mechanics['Nozzle_'+L][2]
                force=sum(f[2] for group in ('support_forces_N','mechanism_contact_forces_N','handling_contact_forces_N','friction_forces_N') for f in items[item][group].values()) if item else 0.
                reading=FillerReading(item,item in zi.seated,item in zi.stopped,min(strokes)>=plan['jaw_closed_indication_m'],
                    max(strokes)<.003,nozzle_stroke>plan['nozzle_stroke_m']-.003,nozzle_stroke<.003,
                    force/9.81-mass,wet_now[L]['nozzleFlow'],wet_now[L]['valvePosition'])
                station_images[L]=asdict(reading)
                if dry_loop:
                    dry_fill[L]=reading;continue
                cmd=fillers[L].step(tick,reading);station_commands[L]=cmd
                permits['FILL_'+L]=cmd['departure'];feed_commands[L]=protect_feed(cmd['valve'],reading)
                for k in ('JawMinus','JawPlus'):
                    key=k+'_'+L;joint_goals[key]=-mechanisms[key]['sign']*plan['jaw_stroke_m']*cmd['clamp_close']
                joint_goals['Nozzle_'+L]=-plan['nozzle_stroke_m']*cmd['nozzle_lower']
            lap('macro_images')
            if dry_loop:
                d=dry_loop.scan_s(frames,tick,image,dry_fill,dry_weigh,{L:bool(robot_raw['source_workspace_clear'][L]) for L in plan['lanes']})
                targets=d['belts']
                for L in plan['lanes']:
                    cmd=d['fill'][L];station_commands[L]=cmd;feed_commands[L]=d['feed'][L]
                    for k in ('JawMinus','JawPlus'):
                        key=k+'_'+L;joint_goals[key]=-mechanisms[key]['sign']*plan['jaw_stroke_m']*cmd['clamp_close']
                    joint_goals['Nozzle_'+L]=-plan['nozzle_stroke_m']*cmd['nozzle_lower']
            else:targets={name:0. for name in targets} if args.robot_path_preflight else controller.step(tick,image,permits)
            for tid,tx in controller.declarations.items():
                if tid not in registered:registered.add(tid);pending_observations[tid]=copy_tx=dict(tx)
            lap('dry_scan_s')
            if supply:
                supply_failure=supply_step(tick,items)
                if supply_failure:result['failure_reason']=supply_failure;break
            lap('supply')
            for i,left in enumerate(item_ids):
                for right in item_ids[i+1:]:
                    a,b=items[left],items[right]
                    depth=[min(a['aabb_max_world_m'][k],b['aabb_max_world_m'][k])-max(a['aabb_min_world_m'][k],b['aabb_min_world_m'][k]) for k in range(3)]
                    if min(depth)>.005 and [left,right] not in overlaps:overlaps.append([left,right])
            lap('overlap_check')
            selected=transfer_plan['target_body_id'];selected_lane=selected[0];lid_claim=cap_controls[selected_lane].claims.get(selected,{})
            selected_lid=lid_claim.get('lid_id');record=cappers[selected_lane].law.records.get(selected_lid,{})
            assembly_valid=bool(selected_lid and record.get('body_id')==selected and not record.get('broken',True)
                and seat_geometry(cap_raw[selected_lane]['bodies'][selected],cap_raw[selected_lane]['lids'][selected_lid],package,cap_plan)['seated'])
            prefix_ready=all(L+'000' in fillers[L].completed and L+'000' in cap_controls[L].claims and L+'000' in weighers[L].claims for L in plan['lanes']) and observer.items[selected]['owner']=='Q502' and abs(contents.items[selected][0]-plan['target_contents_kg'])<=plan['accepted_contents_error_kg']
            if proof_control:
                expected=(proof_control.state=='READY_UNLOAD' and proof_control.verdict=='PASS' and assembly_valid) if args.case=='nominal' else (proof_control.state=='FAULT_HELD' and proof_control.verdict=='REJECT' and record.get('broken') is True)
                full=bool(prefix_ready and expected and handling.state=='WAIT_PROOF')
            else:full=bool(prefix_ready and handling.state=='HOLD_Q' and assembly_valid)
            if args.fixture_preflight:
                full=bool(now>=proof_plan['fixture_home_check_s'] and all(fixture_home_checks.values()))
                if now>=proof_plan['fixture_home_check_s']:
                    result['fixture_home_checks']=fixture_home_checks;result['component_expectation_met']=full
                    if not full:result['failure_reason']='fixture_idle_home_preflight_failed'
                    break
            if args.robot_path_preflight:
                full=bool(handling.state=='SWEEP_DONE' and proof_raw['robot_clear'] and maximum_robot_fixture_contact<=proof_plan['maximum_unintended_robot_fixture_contact_N'])
                if handling.state=='SWEEP_DONE':
                    result['component_expectation_met']=full
                    if not full:result['failure_reason']='unloaded_sweep_contact_or_uncleared_envelope'
                    break
            if not (args.fixture_preflight or args.robot_path_preflight):
                delivered=set(handling.completed);actual_exported=set(outbound_observer.exported)
                all_assemblies=True
                for uid in actual_exported:
                    lidid=cap_controls[uid[0]].claims.get(uid,{}).get('lid_id');rec=cappers[uid[0]].law.records.get(lidid,{})
                    if expected_verdict(uid)=='PASS':
                        all_assemblies &= bool(outbound_observer.exported[uid]['route']=='GOOD' and lidid and not rec.get('broken',True)
                            and seat_geometry(cap_raw[uid[0]]['bodies'][uid],cap_raw[uid[0]]['lids'][lidid],package,cap_plan)['seated'])
                    else:
                        # A rejected original body leaves on the REJECT route without its separated lid, which must be in the scrap tray.
                        # S0-1N v5: or it left the model in a scrap-tray exchange (acceptance_v4b never met its endpoint otherwise).
                        all_assemblies &= bool(outbound_observer.exported[uid]['route']=='REJECT' and lidid and rec.get('broken') is True
                            and (lidid in proof_raw['scrap_lid_ids'] or any(l['lid_id']==lidid for e in scrap_exchanges for l in e['lids'])))
                dropped=set(getattr(handling,'dropped',[]));exports_due=args.order_count-len(dropped)
                in_tray=all(observer.items[uid]['owner']==drop_plan['drop_tray']['zone'] for uid in dropped) if drop_plan else not dropped
                full=bool(len(delivered)+len(dropped)>=args.order_count and len(actual_exported)>=exports_due and delivered<=actual_exported and all_assemblies and all(L+'000' in fillers[L].completed for L in plan['lanes'])
                    and in_tray and (not boundary_sink or len(outbound_control.shipped)>=exports_due))
            if scheduled:
                full=bool(full and dry_loop.pstop_schedule.done and dry_loop.stop_restart is not None)
            if args.weak_body:
                full=bool(full and args.weak_body in actual_exported)
            if quality:
                full=bool(full and not quality.pending and not quality.waiting and
                          len(quality.receipts)==args.order_count and not quality.failed)
            complete=full
            full_since=(now if full_since is None else full_since) if complete else None
            lap('endpoint_checks')
            record_history(stream,{'tick':tick,'sim_s':now,'items':items,'instrument_image':{n:asdict(v) for n,v in image.items()},
                'commands_m_s':targets,'drive_speed_m_s':{n:v.speed for n,v in drives.items()},
                'controller_locations':controller.locations,'active_transfers':controller.active,
                'reservation_states':{tid:controller.book.records[tid].state for tid in controller.active},
                'physical_owners':{i:r['owner'] for i,r in observer.items.items()},'wet':wet_now,'contents':contents.snapshot(),
                'station_images':station_images,'station_commands':station_commands,'mechanism_positions_m':actual_mechanics,
                'roller_angular_velocity_rad_s':rollers.get_velocities()[1].numpy().astype(float).tolist(),
                'joint_targets_m':joint_targets.copy(),'joint_goals_m':joint_goals.copy(),'feed_commands_next':feed_commands,
                'body_masses_kg':bodies.get_masses().numpy().astype(float).reshape(-1).tolist(),
                'body_com_m':bodies.get_coms()[0].numpy().astype(float).tolist(),
                'body_inertias_kg_m2':bodies.get_inertias().numpy().astype(float).tolist(),'component_endpoint':full,
                'capper':cap_raw,'capper_images':cap_images,'capper_commands':cap_commands,
                'capper_claims':{L:c.claims for L,c in cap_controls.items()},'weigh_images':weigh_images,'weigh_claims':{L:w.claims for L,w in weighers.items()},
                'pick_proofs':pick_proofs,'actual_lid_masses_kg':{L:cap.lids.get_masses().numpy().astype(float).reshape(-1).tolist() for L,cap in cappers.items()},
                'robot':robot_raw,'handling':handling.summary(),'handling_image':handling_images,'handling_command':handling_command,
                'q502_proof':proof_control.summary() if proof_control else None,'outbound':outbound_control.summary(),'supported_exports':outbound_observer.exported,'inspection_history':inspection_histories,
                'global_control_locations':{**controller.locations,**handling.reported_owner,**outbound_control.transport.locations}},'handling')
            samples+=1;lap('trace_write')
            if recorder:recorder.capture(now,tick,{'cell_state':handling.state,'item_id':handling.item,'proof_state':proof_control.state,'supported_exports':list(outbound_observer.exported)},
                wet_frame=lambda:dict(sim_s=now,wet=wet_now,mechanism_positions_m=actual_mechanics,items=items,contents=contents.snapshot()))
            if credit:credit.recorder_step(recorder)
            lap('recorder')
            if scheduled:
                dry_loop.restart_at_stop(wet,frames,tick)
            if c3 and frames==c3['checkpoint_frame']:
                if c3['segment']==1:
                    # C3 coordinated checkpoint at this macro boundary (after block S): the wet owner and worker state; the
                    # PLC's half is its journal up to here (a restored runtime is re-driven with this run's transactions).
                    stream.flush();folder=args.output/'c3_checkpoint';folder.mkdir()
                    t0=time.monotonic();wet_ck=wet.checkpoint(folder/'wet');plc_ck=dry_loop.checkpoint()
                    write('c3_checkpoint.json',{'frame':frames,'tick':tick,'sim_s':now,'wet':wet_ck,'plc':plc_ck,
                        'wet_bridge_sequence':wet.sequence,'dry_sequence':dry_loop.client.sequence,'dry_transactions':dry_loop.stats['transactions'],
                        'wall_s':time.monotonic()-t0})
                else:
                    # C3 resume: every input up to this frame came from the journals; from here on the restored peers are live.
                    if dry_loop.replayed!=len(dry_loop.replay_rows) or wet.replayed!=len(wet.replay):
                        raise RuntimeError('C3 re-execution reached the checkpoint frame with journal entries left')
                    write('c3_resumed_live.json',{'frame':frames,'tick':tick,'sim_s':now,'dry_replayed':dry_loop.replayed,'wet_replayed':wet.replayed})
            if c3 and c3['segment']==1 and frames==c3['crash_frame']:
                # C3 declared crash: no cleanup; the peers lose their owner, everything after the checkpoint is rolled back.
                write('c3_crash.json',{'frame':frames,'tick':tick,'sim_s':now,'dry_sequence':dry_loop.client.sequence,'wet_bridge_sequence':wet.sequence})
                stream.flush();os._exit(17)
            if samples%10==0:
                stream.flush();write('progress.json',{'sim_s':now,'samples':samples,'first_cap_s':first_cap,
                    'filler_states':{L:f.state for L,f in fillers.items()},'completed_fills':{L:len(f.completed) for L,f in fillers.items()},
                    'contents_kg':{i:p[0] for i,p in contents.items.items() if p[0]>1e-8},'tray_kg':contents.tray[0],
                    'capper_states':{L:c.state for L,c in cap_controls.items()},'closed_claim_counts':{L:len(c.claims) for L,c in cap_controls.items()},
                    'weigh_counts':{L:len(w.claims) for L,w in weighers.items()},'first_pick_s':first_pick,'pick_proofs':pick_proofs,
                    'q502_proof':proof_control.summary() if proof_control else None,'proof_image':asdict(proof_image) if proof_image else None,'handling':handling.summary(),'outbound':outbound_control.summary(),'supported_exports':outbound_observer.exported,'robot_motion_token':robot_raw['motion_token'],'robot_motion_done':robot_raw['motion_done'],
                    'maximum_balance_kg_kg_J':maximum_balance,'numerical_roundoff_kg_kg_J':contents.numerical,
                    'wet_solver_events':wet_now.get('solver_events'),'active_transfers':len(controller.active),'falls':falls,'overlaps':overlaps})
            lap('progress')
            if falls or overlaps or handling.state in ('FAULT','FAULT_HELD') or handling.fault_reason is not None or any(f.state=='FAULT' for f in fillers.values()) or any(c.state=='FAULT' for c in cap_controls.values()):
                result['failure_reason']='fall_overlap_or_absorbing_station_fault';break
            if (args.output/'stop_requested.json').exists():
                result['failure_reason']='privileged_harness_stop';result['experiment_censored']=True;break
            if proof_control and (proof_control.verdict=='INDETERMINATE' or proof_control.item and proof_control.verdict not in (None,expected_verdict(proof_control.item))):
                result['failure_reason']='unexpected_or_indeterminate_Q502_proof';break
            if full_since is not None and now-full_since>=plan['endpoint_stability_s']:
                result['component_expectation_met']=True;break
            if now>=plan['maximum_simulation_s']:break
        # M1e-a process change B (docs/scenarios/S1_M1EA_PROCESS_20261207_EN.md): one field table for result.json and the
        # fault path's result_partial.json; on this path every field is evaluated in order and an exception goes to the fault path
        if scheduled:
            result['planned_stop']={**dry_loop.pstop_schedule.record(),'restart':dry_loop.stop_restart}
            if not dry_loop.pstop_schedule.done or dry_loop.stop_restart is None:
                result.setdefault('failure_reason','missing_planned_stop_or_restart')
                result['component_expectation_met']=False
        result.update(partial_result.evaluate_fields(result_fields(),strict=True)[0]);write_side_files()
        if quality:
            result['quality_release']=quality.summary()
        timeline.pause()
        if native_line and wet_sample_s is not None and abs(now-wet_sample_s)<1e-7:
            from sim.materialflow.wet_display import NativeWetView,EYE,TARGET
            if wet_view is None:wet_view=NativeWetView.attach(stage,args.output)
            if wet_view:
                wet_view.refresh(dict(sim_s=now,wet=wet_now,mechanism_positions_m=actual_mechanics,items=items,contents=contents.snapshot()))
        elif wet_view:
            # A transport fault can end the run between wet scans. Do not
            # represent a previous wet sample as simultaneous with this stop.
            wet_view.view.root.MakeInvisible()
            wet_view.close();wet_view=None
            result['wet_display_omitted']='stop_between_native_scans'
        stage.GetRootLayer().Export(str(args.output/'packaging.usda'))
        try:
            from isaacsim.core.rendering_manager import ViewportManager
            from omni.kit.viewport.utility import capture_viewport_to_file,get_active_viewport
            ViewportManager.set_camera_view('/OmniverseKit_Persp',eye=EYE if wet_view else [3.6,-4.,3.2],target=TARGET if wet_view else [1.8,-.35,.9])
            for _ in range(15):app.update()
            viewport=get_active_viewport()
            if viewport is not None:app.run_coroutine(capture_viewport_to_file(viewport,str(args.output/'packaging.png')).wait_for_result(completion_frames=5))
        except Exception as exc:result['capture_error']=repr(exc)
        write('result.json',result)
    except Exception as exc:
        result['error']=repr(exc);write('failure.json',result)
        (args.output/'failure_traceback.txt').write_text(traceback.format_exc(),encoding='utf-8')
        # M1e-a process change B: after failure.json, the partial result (never result.json); each field on its own
        try:
            values,unavailable=partial_result.evaluate_fields(result_fields(),strict=False)
            try:write_side_files()
            except Exception as side:unavailable['side_files']=repr(side)
            partial_result.write_partial(args.output,partial_result.build_partial(result,values,unavailable,error=exc,
                frame=at_fault(lambda:frames),tick=at_fault(lambda:tick),sim_s=at_fault(lambda:now)))
        except Exception as part:(args.output/'partial_result_error.txt').write_text(repr(part)+chr(10)+traceback.format_exc(),encoding='utf-8')
    finally:
        if collector:collector.close()
        if quality_log:quality_log.close()
        if quality:write('quality_summary.json',quality.summary())
        if credit:credit.close()
        if dry_loop:
            try:result['dry_plc']=dry_loop.close()
            except Exception as exc:(args.output/'dry_plc_close_error.txt').write_text(repr(exc),encoding='utf-8')
        if cell_loop:
            try:result['cell_plc']=cell_loop.close()
            except Exception as exc:(args.output/'cell_plc_close_error.txt').write_text(repr(exc),encoding='utf-8')
        if stream:stream.close()
        if recorder:recorder.close()
        if cap_stream:cap_stream.close()
        if handling_stream:handling_stream.close()
        if proof_stream:proof_stream.close()
        if outbound_stream:outbound_stream.close()
        if outbound_control:
            write('outbound_control_checkpoint.json',outbound_control.summary());write('outbound_control_events.json',outbound_control.events);write('outbound_transport_events.json',outbound_control.transport.events)
            write('outbound_message_events.json',outbound_messages)
        if outbound_observer:write('outbound_physical_events.json',outbound_observer.events)
        if not args.robot_path_preflight and handling:write('cell_order_events.json',handling.events)
        if not args.robot_path_preflight and handling:
            write('loading_controller_events.json',handling.loading.events)
            write('unloading_controller_histories.json',handling.history)
        write('inspection_history.json',inspection_histories)
        if proof_control:
            write('q502_controller_events.json',proof_control.events);write('q502_control_checkpoint.json',proof_control.summary())
        if controller:
            write('controller_events.json',controller.events);write('reservation_events.json',controller.book.events)
            write('controller_checkpoint.json',controller.summary())
        if observer:
            write('physical_events.json',observer.events);write('physical_transfers.json',observer.transfers)
        if supply:write('boundary_supply_events.json',supply_events)
        if contents:write('liquid_transfer_events.json',contents.events)
        if fillers:write('filler_events.json',{L:f.events for L,f in fillers.items()})
        if cappers:
            write('retainer_events.json',{L:cap.law.events for L,cap in cappers.items()});write('lid_events.json',{L:cap._dry_events for L,cap in cappers.items()})
            write('capper_controller_events.json',{L:c.events for L,c in cap_controls.items()})
        if handling:
            write('handling_controller_events.json',handling.events)
            write('handling_reservation_events.json',{'grip':handling.grip.events,'q502':handling.receiver.events})
            write('handling_control_checkpoint.json',handling.summary())
        if controller:write('handling_transport_messages.json',controller.external_events)
        if handling_observer:write('handling_physical_events.json',handling_observer.events)
        if robot:write('robot_motion_events.json',robot.events)
        if robot and ros2_control:
            try:robot.close_ros2_control()
            except Exception as exc:(args.output/'ros2_close_error.txt').write_text(repr(exc),encoding='utf-8')
        write('command_override_events.json',fault_events)
        if wet_view:wet_view.close()
        if wet:wet.close()
        if dry_trace:dry_trace.close()
        if profile:
            # M1e-a revision 15d: after every other output is written and closed; the timeline is paused, physics is not stepped
            if 'error' not in result:
                try:profile.extra['render_benchmark']=section_profile.render_benchmark(app)
                except Exception as exc:profile.extra['render_benchmark_error']=repr(exc)
            profile.extra['gc_after_freeze']={'threshold':list(gc.get_threshold()),'frozen_objects':gc.get_freeze_count()}
            profile.extra['snapshot_rows']={'aabb_reused':snapshot_rows[0].reused,'aabb_computed':snapshot_rows[0].computed} if snapshot_rows else None
            profile.close()
        if splice_stats:print(json.dumps(splice_stats.summary()),flush=True)  # M1e-a revision 17: stdout only, no output file
        if ros2_control:
            # R1a: Ros2ControlManager.teardown and the app shutdown corrupted the heap; every output is written and closed.
            print(json.dumps({k:v for k,v in result.items() if k not in ('controller','physical_items')},allow_nan=False),flush=True)
            sys.stdout.flush();sys.stderr.flush();os._exit(0 if result['component_expectation_met'] else 1)
        timeline.stop()
        for _ in range(3):app.update()
        print(json.dumps({k:v for k,v in result.items() if k not in ('controller','physical_items')},allow_nan=False),flush=True)
        app.close(exit_code=0 if result['component_expectation_met'] else 1)


if __name__=='__main__':main()
