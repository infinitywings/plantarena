# Goal 2 M1e-a (docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md): development (unadmitted, Tier B) single-batch coupled smoke of the
# frozen design on the S1 control path D1 (plc_plant, dose coupling, PLC job bridge, ROS 2 on the Isaac stack), before W3b.
# Template: setup/launch_gc_20261118.ps1. Run one step at a time, in order:
#   probe    the driver with a stub isaacsim package (exits at import): writes the run manifest the plant PLC generator reads
#   build    generate plc/plant_gc from that manifest (setup/gen_plant_gc_plc.py --manifest), snapshot it into the build folder,
#            compile (STruC++) and build (OpenPLC, WSL CPS-OpenModelica-1.27.1). plc/plant_gc stays regenerated in the working
#            tree for the run (DryPLCLoop reads the build receipt's files from the checkout); it is never committed
#   run      one attempt series (--max-attempts 1) of the smoke under setup/run_ros2_robot_cycle.py --ros2-stack isaac
#   audit    every declared reader on the final attempt
#   restore  restore the committed plc/plant_gc files (after the readers)
# -Series selects the attempt series (smoke_v1, smoke_v2, ...); a revision declared in the doc gets a new series.
# -Build selects the PLC build: v1 (smoke_v1..v3), v2 (smoke_v4..v7, from the W3b-merged templates) or v3 (smoke_v8..,
# from the W5-merged templates; W5 is opt-in by a plan key the dev1 plan does not carry).
# Revision 8: the run step holds the machine-wide runtime lock (setup/runtime_lock.ps1) for its whole duration, after
# waiting (Windows side only) for any launch_merge_v1 launcher that predates the lock to finish.
# Revision 13c: -Readers names the audit step's output folder (default <series>_readers), so a re-read under a reader
# revision does not overwrite an earlier reading; the audit step takes no lock and starts no run.
# Revision 14 admission (docs/scenarios/S1_M1EA_D3_FEEDFORWARD_20261205_EN.md section 9): -Feedforward, opt-in, appends
# --ros2-arm-velocity-feedforward (the dev1 plan is not an S1 plan; no plan key or PLC constant changes, PLC build v2 stays
# valid) and adds the D3 diagnostic reader to the audit step. Without it the arguments are the earlier ones. A series run
# with it is a new M1e-a revision, declared in the M1e-a smoke doc before it runs.
# Revision 15 (M1e-a smoke doc, "Fifth continuation"): -MaxSimS (default 3500, the earlier value) sets --maximum-sim-s
# for the short identity segments; -Profile appends the opt-in --profile-sections; step 'stage' copies the build's
# snapshot of plc/plant_gc (plc_build_<Build>/plant_gc_source) back into the checkout before a run (restore undoes it).
# Completion run (M1e-a smoke doc, "Sixth continuation"): -MaxWallS (default 36000, the earlier value) sets --maximum-wall-s;
# the series wrapper's --wall-timeout-s is MaxWallS + 3000 (39000 at the default, the earlier value). The driver admits more
# than 36,000 s only for a --development-unadmitted run of a plan that is not an S1 plan, up to 64,800 s. -MinFreeGB
# (default 0, no check) makes the run step refuse to start, after taking the lock, when drive C: has less free space.
# Revision 16 (M1e-a smoke doc, "Seventh continuation"): -Build v4 is the plant gate-C build from the revision-16 templates
# (the block-C gate's TokLeft); v1..v3 and the default are unchanged.
param([Parameter(Mandatory)][ValidateSet('probe','build','stage','run','audit','restore')][string]$Step,[string]$Series='smoke_v1',[int]$OrderCount=20,
  [ValidateSet('v1','v2','v3','v4')][string]$Build='v2',[string]$Readers='',[switch]$Feedforward,[double]$MaxSimS=3500,[switch]$Profile,
  [double]$MaxWallS=36000,[double]$MinFreeGB=0)
$Root=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root
$env:PYTHONPATH=$Root
$O='outputs/s1_m1ea_20261204'
# Short check (docs/scenarios/S1_M1EA_PROCESS_20261207_EN.md section 4): -OrderCount other than 20 gets its own probe and build
$Sfx=if($OrderCount -ne 20){"_o$OrderCount"}else{''}
$B="$O/plc_build_$Build$Sfx"
$Probe="$O/manifest_probe_$Build$Sfx"
$Stack=@('--ros2-stack','isaac')
$Pixi='C:\cps-envs\robot-platform\.pixi\envs\default\python.exe'
$Py=$Pixi  # the worktree has no .venv; the generator and the series wrapper need only the standard library
$Reader='C:\cps-envs\gdn\Scripts\python.exe'
$Wsl='/mnt/'+$Root.Substring(0,1).ToLower()+($Root.Substring(2) -replace '\\','/')
$Common=@('--case','nominal','--plan','configs/design/robot_packaging_native_line_hfix_s1_dev1.json',
  '--inspection-profile','configs/design/q502_retention_v9.json','--unload-profile','configs/design/robot_unloading_v3.json',
  '--native-line-gate','outputs/rq_hfix_20261130/dc1_audit_v1/readback.json',
  '--order-count',[string]$OrderCount,'--cell-control','plc_plant','--dose-coupling','--robot-jobs','plc_bridge',
  '--boundary-supply','configs/design/boundary_supply_s1_v1.json','--grip-hold-lock','configs/design/grip_hold_lock_v2.json',
  '--surface-rest-off','--scrap-tray-exchange','--grip-load-instruments','configs/design/grip_load_instruments_v1.json',
  '--development-unadmitted','--maximum-sim-s',[string]$MaxSimS,'--maximum-wall-s',[string]$MaxWallS,'--record-period-s','2.0',
  '--cell-plc-build',$B)
if ($Feedforward) { $Common += '--ros2-arm-velocity-feedforward' }
if ($Profile) { $Common += '--profile-sections' }
function Final($S){ $A=(Get-Content "$S/series.json" -Raw | ConvertFrom-Json).final_attempt; if(-not $A){throw "no final attempt in $S"}; $A }
New-Item -ItemType Directory -Force $O | Out-Null
switch ($Step) {
  'probe' {
    # The stub package (outside the repository) stands in for isaacsim; the driver writes manifest.json before that import.
    $Stub=$env:M1EA_ISAACSIM_STUB; if(-not $Stub){throw 'set M1EA_ISAACSIM_STUB to a folder holding isaacsim/__init__.py that exits'}
    $env:PYTHONPATH="$Stub;$Root"
    & $Pixi sim/materialflow/native_robot_cycle.py --output $Probe --robot-control ros2_control @Common *> "$Probe.log"
    "probe exit $LASTEXITCODE (97 = stub reached, manifest written)"
  }
  'build' {
    & $Py setup/gen_plant_gc_plc.py --manifest "$Probe/manifest.json" *> "${B}_gen.log"
    "gen exit $LASTEXITCODE"
    New-Item -ItemType Directory -Force "$B/plant_gc_source" | Out-Null
    Copy-Item plc/plant_gc/PlantControl.st,plc/plant_gc/plan_constants.json "$B/plant_gc_source/"
    & node setup/compile_plant_plc.mjs "$B/generated" plc/plant_gc *> "${B}_compile.log"
    "compile exit $LASTEXITCODE"
    & wsl.exe -d CPS-OpenModelica-1.27.1 --cd $Wsl -- /opt/cps-modelica/python/cpython-3.13.13-linux-x86_64-gnu/bin/python3 setup/build_plant_plc.py --output $B --source-dir plc/plant_gc *> "${B}_build.log"
    "build exit $LASTEXITCODE"
  }
  'stage' {
    Copy-Item "$B/plant_gc_source/PlantControl.st","$B/plant_gc_source/plan_constants.json" plc/plant_gc/
    "stage done"
  }
  'run' {
    . (Join-Path $PSScriptRoot 'runtime_lock.ps1')
    while (Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'launch_merge_v1' }) {
      Write-Host "waiting for launch_merge_v1 (predates the runtime lock)"; Start-Sleep -Seconds 60 }
    $lock = Enter-RuntimeLock 'm1ea'
    try {
      $FreeGB=(Get-PSDrive C).Free/1GB; "free on C: {0:N1} GB" -f $FreeGB
      if ($MinFreeGB -gt 0 -and $FreeGB -lt $MinFreeGB) { throw ("free space on C: {0:N1} GB is under {1} GB; the run is not started" -f $FreeGB,$MinFreeGB) }
      & $Py setup/run_ros2_robot_cycle.py --series "$O/$Series" @Stack --max-attempts 1 --wall-timeout-s ([string]($MaxWallS+3000)) -- @Common *> "$O/$Series.log"
      "run exit $LASTEXITCODE"
    } finally { Exit-RuntimeLock $lock }
  }
  'audit' {
    $S="$O/$Series"; $A=Final $S; $C="$S/attempt_$A"; $T="$S/attempt_${A}_motion_client_trace.jsonl"; $R="$O/${Series}_readers"
    if($Readers){ $R="$O/$Readers"; if(Test-Path $R){throw "$R exists; a re-read goes into a fresh folder"} }
    New-Item -ItemType Directory -Force $R | Out-Null
    # Gate C's reader set (setup/launch_gc_20261118.ps1 gate_audit)
    & $Reader setup/run_frozen_audit.py setup.audit_robot_cycle $C --output "$R/cycle_audit" *> "$R/cycle_audit.log"
    & $Reader setup/run_frozen_audit.py setup.audit_native_recording $C --output "$R/recording_audit" *> "$R/recording_audit.log"
    & $Reader setup/audit_ros2_robot_trace.py $C --client-trace $T --output "$R/ros2_readback.json" *> "$R/ros2_readback.log"
    & $Reader setup/audit_dry_plc_trace.py $C --output "$R/dry_plc_readback.json" *> "$R/dry_plc_readback.log"
    & $Pixi setup/audit_robot_job_trace.py $C --client-trace $T --output "$R/job_readback.json" *> "$R/job_readback.log"
    & $Reader setup/audit_plant_wet_trace.py $C --output "$R/wet_readback.json" *> "$R/wet_readback.log"
    & $Reader setup/audit_dose_coupling.py $C --output "$R/dose_readback.json" *> "$R/dose_readback.log"
    & $Reader setup/gate_c_evidence.py $C --client-trace $T --output "$R/evidence" *> "$R/evidence.log"
    & $Reader setup/audit_gate_c.py $C --client-trace $T --evidence "$R/evidence" --output "$R/gate_c_readback.json" *> "$R/gate_c_readback.log"
    # W1/W2 additions, the boundary reader, the M1a fill-time reader and the S0-2N load-path reader (D3)
    # Revision 13c: no standalone audit_native_filling / audit_native_packaging here. Their command lines cannot declare
    # the robot cycle, so they refuse the first robot transfer; setup.audit_robot_cycle above runs both audits with
    # robot_cycle=True and reports them under packaging / packaging.filling.
    & $Pixi setup/audit_boundary_sink.py $C --scope s02n --output "$R/boundary_readback.json" *> "$R/boundary_readback.log"
    & $Reader setup/diag_filler_head.py $C --output "$R/filler_head.json" *> "$R/filler_head.log"
    & $Pixi setup/audit_filled_grip.py $C --output "$R/filled_grip_readback.json" *> "$R/filled_grip_readback.log"
    if ($Feedforward) {  # revision 14: criteria 1 to 3 and 4' per carry (D3 doc sections 4 and 8)
      & $Pixi setup/diag_d3_feedforward.py $C --readback "$R/filled_grip_readback.json" --output "$R/diag_d3_feedforward.json" *> "$R/diag_d3_feedforward.log" }
    "audit done"
  }
  'restore' {
    & git checkout -- plc/plant_gc/PlantControl.st plc/plant_gc/plan_constants.json
    "restore exit $LASTEXITCODE"
  }
}
