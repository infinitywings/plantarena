# Checkout relocation acceptance 3 (docs/scenarios/CHECKOUT_RELOCATION_20261208_EN.md): the old-path junction removed
# for the duration, under the runtime lock; recreated in finally.
$ErrorActionPreference='Continue'  # r2: native stderr must not abort (PowerShell 5.1); the junction check below throws explicitly
$Root='<checkout>'; Set-Location $Root
$Out='outputs/checkout_relocation_20261208'
$Old=Join-Path $env:USERPROFILE 'OneDrive\Desktop\workspace\CPS'
$Pixi='C:\cps-envs\robot-platform\.pixi\envs\default\python.exe'
$Reader='C:\cps-envs\gdn\Scripts\python.exe'
. (Join-Path $Root 'setup/runtime_lock.ps1')
$lock=Enter-RuntimeLock 'relocation_check'
$item=Get-Item -Force $Old -ErrorAction Stop
if (-not ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or "$($item.Target)" -ne '<checkout>') { throw "old path is not the junction to <checkout>" }
try {
  cmd /c rmdir "$Old"
  "junction removed: $(-not (Test-Path $Old))"
  # a. full test suite
  & uv run --offline --with pytest python -m pytest tests -q -p no:cacheprovider --continue-on-collection-errors *> "$Out/a_tests_r2.log"
  "a tests exit $LASTEXITCODE"
  # b. M1e-a probe (build v4, 2 orders, short-check arguments) into a fresh folder
  $B='outputs/s1_m1ea_20261204/plc_build_v4_o2'
  $Common=@('--case','nominal','--plan','configs/design/robot_packaging_native_line_hfix_s1_dev1.json',
    '--inspection-profile','configs/design/q502_retention_v9.json','--unload-profile','configs/design/robot_unloading_v3.json',
    '--native-line-gate','outputs/rq_hfix_20261130/dc1_audit_v1/readback.json',
    '--order-count','2','--cell-control','plc_plant','--dose-coupling','--robot-jobs','plc_bridge',
    '--boundary-supply','configs/design/boundary_supply_s1_v1.json','--grip-hold-lock','configs/design/grip_hold_lock_v2.json',
    '--surface-rest-off','--scrap-tray-exchange','--grip-load-instruments','configs/design/grip_load_instruments_v1.json',
    '--development-unadmitted','--maximum-sim-s','900','--maximum-wall-s','14400','--record-period-s','2.0',
    '--cell-plc-build',$B,'--ros2-arm-velocity-feedforward')
  $saved=$env:PYTHONPATH; $env:PYTHONPATH="$Root\$Out\isaacsim_stub;$Root"
  & $Pixi sim/materialflow/native_robot_cycle.py --output "$Out/manifest_probe_v4_o2_r2" --robot-control ros2_control @Common *> "$Out/b_probe_r2.log"
  "b probe exit $LASTEXITCODE (97 expected)"
  $env:PYTHONPATH=$saved
  # c/d. inside WSL, from the root the plant adapter derives
  $Wsl=& $Reader -c "import sys;sys.path.insert(0,r'$Root');from sim.runner.adapters import plant_native as p;from sim.repo_paths import wsl_path;print(wsl_path(p.ROOT))"
  "d plant adapter WSL root: $Wsl"
  & wsl.exe -d CPS-OpenModelica-1.27.1 --cd $Wsl -- env PYTHONPATH=$Wsl /opt/cps-modelica/venv/bin/python "$Out/wsl_check.py" *> "$Out/c_wsl_check_r2.log"
  "c wsl exit $LASTEXITCODE"
  # e. stored-run reader re-read
  & $Reader setup/audit_dose_coupling.py outputs/s1_m1ea_20261204/short_v1/attempt_1 --output "$Out/dose_readback_r2.json" *> "$Out/e_dose_r2.log"
  "e dose exit $LASTEXITCODE"
} finally {
  if (-not (Test-Path $Old)) { cmd /c mklink /J "$Old" "<checkout>" | Out-Null }
  "junction restored: $((Get-Item -Force $Old).Target)"
  Exit-RuntimeLock $lock
}
