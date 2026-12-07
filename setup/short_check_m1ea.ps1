# M1e-a short check before every long Isaac run (process change A, docs/scenarios/S1_M1EA_PROCESS_20261207_EN.md section 4).
# complete_v1's arguments with 2 orders, --maximum-sim-s 900 and --maximum-wall-s 14400, through
# setup/launch_m1ea_20261204.ps1, then one PASS/FAIL line per reader (setup/short_check_verdict.py).
#   prepare: probe and PLC build for the order count (offline; needs M1EA_ISAACSIM_STUB like the launcher's probe step)
#   run:     stage, run (takes the runtime lock in the launcher), audit, restore, verdict
# Expected wall time of the run step: about 7,600 to 8,100 s for 2 orders (estimated from complete_v1's frame rates).
param([Parameter(Mandatory)][ValidateSet('prepare','run')][string]$Step,[string]$Series='short_v1',[string]$Build='v3',
  [int]$OrderCount=2,[double]$MaxSimS=900,[double]$MaxWallS=14400,[switch]$NoFeedforward)
$ErrorActionPreference='Stop'
$Root=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root
$L=Join-Path $PSScriptRoot 'launch_m1ea_20261204.ps1'
$O='outputs/s1_m1ea_20261204'
$Reader='C:\cps-envs\gdn\Scripts\python.exe'
$Common=@{Build=$Build;OrderCount=$OrderCount;MaxSimS=$MaxSimS;MaxWallS=$MaxWallS}
if (-not $NoFeedforward) { $Common.Feedforward=$true }  # complete_v1 ran with --ros2-arm-velocity-feedforward
switch ($Step) {
  'prepare' {
    & $L -Step probe @Common
    & $L -Step build @Common
  }
  'run' {
    if (Test-Path "$O/$Series") { throw "$O/$Series exists; a short check goes into a fresh series" }
    & $L -Step stage @Common
    try {
      & $L -Step run -Series $Series @Common
      & $L -Step audit -Series $Series @Common
    } finally { & $L -Step restore @Common }
    $A=(Get-Content "$O/$Series/series.json" -Raw | ConvertFrom-Json).final_attempt
    $V=@("$O/$Series/attempt_$A","$O/${Series}_readers",'--output',"$O/${Series}_verdict.json")
    if (-not $NoFeedforward) { $V += '--feedforward' }
    & $Reader setup/short_check_verdict.py @V
    "short check exit $LASTEXITCODE (0 = PASS)"
  }
}
