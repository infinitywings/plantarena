# Isolated S1 (HFix, dual production, cross-batch hold, stop & restart).
param([Parameter(Mandatory)][ValidateSet('prepare','run','audit')][string]$Step,
      [Parameter(Mandatory)][string]$OutputDir,
      [ValidateSet('short','campaign')][string]$Profile='short',[string]$Series='run01',
      [string]$Readers='readers01',[switch]$Mixed,[switch]$ClockGuard,[switch]$QualityHold,
      [ValidateSet('baseline','optimized')][string]$SpeedMode)
$ErrorActionPreference='Stop'
$Root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root
$env:PYTHONPATH=$Root
$env:PYTHONDONTWRITEBYTECODE='1'
$Py='C:/cps-envs/robot-platform/.pixi/envs/default/python.exe'
$Reader='C:/cps-envs/gdn/Scripts/python.exe'
if ($OutputDir -notmatch '^outputs/[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*$' -or
    $Series -notmatch '^[A-Za-z0-9_-]+$' -or $Readers -notmatch '^[A-Za-z0-9_-]+$') {throw 'Fresh relative output under outputs/ required'}
$base='configs/design/robot_packaging_native_line_hfix_s1_v4.json'
$gate='outputs/s1_f1rh_20261204/f1rh_gate_v2/gate.json'
$O="$OutputDir/$Profile"
$B="$O/build"
$C="$O/$Series"
$probe="$O/preflight"
$Wsl='/mnt/'+$Root.Substring(0,1).ToLower()+($Root.Substring(2) -replace '\\','/')
function Invoke-S1Step([string]$Binary,[string[]]$Options,[string]$LogFile){
    $ErrorActionPreference='Continue'
    & $Binary @Options *> $LogFile
    $ErrorActionPreference='Stop'
    if ($LASTEXITCODE -ne 0) {
        Get-Content -LiteralPath $LogFile -Tail 10
        throw "Failed with exit $LASTEXITCODE, see $LogFile"
    }
}
if ($Profile -eq 'short'){
    $count=2; $duration=900; $wall=14400; $plan="$O/rehearsal.json"
} else {
    $count=56; $duration=10800; $wall=129600; $plan=$base
}
$Common=@('--case','nominal','--plan',$plan,'--inspection-profile','configs/design/q502_retention_v9.json',
    '--unload-profile','configs/design/robot_unloading_v3.json','--native-line-gate',$gate,
    '--order-count',[string]$count,'--cell-control','plc_plant','--dose-coupling','--robot-jobs','plc_bridge',
    '--boundary-supply','configs/design/boundary_supply_s1_v1.json','--grip-hold-lock','configs/design/grip_hold_lock_v2.json',
    '--surface-rest-off','--scrap-tray-exchange','--grip-load-instruments','configs/design/grip_load_instruments_v1.json',
    '--ros2-arm-velocity-feedforward','--development-unadmitted','--maximum-sim-s',[string]$duration,
    '--maximum-wall-s',[string]$wall,'--record-period-s','2.0','--cell-plc-build',$B)
if ($Mixed) { $Common[1]='weak_closure'; $Common+=@('--weak-body','A000') }
if ($ClockGuard) {
    if (-not $Mixed -or $Profile -ne 'short' -or $SpeedMode -ne 'optimized') {
        throw 'The clock guard is declared for the optimized two-order rehearsal only'
    }
    $Common+='--s1-clock-guard'
}
if ($QualityHold) {
    if (-not $ClockGuard) {throw 'The initial quality hold needs the guarded short profile'}
    $Common+='--s1-quality-hold'
}
if ($SpeedMode) {
    if (-not $Mixed) {throw 'Speed pair requires mixed rehearsal'}
    $Common+=@('--profile-sections','--s1-speed-mode',$SpeedMode)
}
if ($Profile -eq 'campaign' -and $Step -eq 'run' -and $SpeedMode -ne 'optimized') {
    throw 'New S1 campaigns require the verified speed pair'
}
if ($Step -eq 'prepare'){
    if (Test-Path -LiteralPath $O) {throw "Retain existing trial $O"}
    New-Item -ItemType Directory -Path $O | Out-Null
    if ($Profile -eq 'short'){
        $p=Get-Content -Raw -LiteralPath $base | ConvertFrom-Json
        $p.id='s1_v4_stop_rehearsal'
        $p.planned_stop.stop_at_s=400.0
        $p.planned_stop.hold_s=10.0
        $p.lineage='S1 v4 two-order rehearsal only. Early stop at 400 s and 10 s hold. Campaign gate stays open.'
        [IO.File]::WriteAllText((Join-Path $Root $plan),($p | ConvertTo-Json -Depth 80),[Text.UTF8Encoding]::new($false))
    }
    Invoke-S1Step $Py (@('-B','sim/materialflow/native_robot_cycle.py','--manifest-only','--output',$probe,'--robot-control','ros2_control')+$Common) "$O/probe.log"
    if (-not (Test-Path -LiteralPath "$probe/preflight_only.json")) {throw 'Missing preflight receipt'}
    Invoke-S1Step $Py @('-B','setup/gen_plant_gc_plc.py','--manifest',"$probe/manifest.json",'--source-dir',"$B/plant_gc") "$O/generate.log"
    Invoke-S1Step 'node.exe' @('setup/compile_plant_plc.mjs',"$B/generated","$B/plant_gc") "$O/compile.log"
    Invoke-S1Step 'wsl.exe' @('-d','CPS-OpenModelica-1.27.1','--cd',$Wsl,'--','/opt/cps-modelica/python/cpython-3.13.13-linux-x86_64-gnu/bin/python3',
        '-B','setup/build_plant_plc.py','--output',$B,'--source-dir',"$B/plant_gc") "$O/build.log"
    Invoke-S1Step $Py @('-B','setup/check_s1_coupled.py','preflight',$O) "$O/preflight.log"
    Get-Content -LiteralPath "$O/preflight.log" -Tail 4
}
if ($Step -eq 'run'){
    if (Test-Path -LiteralPath $C) {throw "Existing trial $C"}
    $manifest=Get-Content "$probe/manifest.json" -Raw | ConvertFrom-Json
    if ([bool]$Mixed -ne ($manifest.weak_body -eq 'A000')) {throw 'Mixed setting differs from prepared run'}
    if ($SpeedMode -ne [string]$manifest.s1_speed_mode) {throw 'Speed setting differs from prepared run'}
    if ([bool]$ClockGuard -ne [bool]$manifest.s1_clock_guard) {throw 'Clock guard setting differs from preflight'}
    if ([bool]$QualityHold -ne [bool]$manifest.s1_quality_release) {throw 'Quality setting differs from preflight'}
    Invoke-S1Step $Py @('-B','setup/check_s1_coupled.py','preflight',$O) "$O/check_$Series.log"
    if ($Profile -eq 'campaign') {
        if (-not $Mixed) {throw 'A campaign requires the single declared weak closure'}
        if ($Series -eq 'run01') {
            Invoke-S1Step $Py @('-B','setup/s1_speed_gate.py','authorize',(Split-Path -Parent $OutputDir)) "$O/speed_$Series.log"
        } else {
            Invoke-S1Step $Py @('-B','setup/s1_speed_retry.py',(Split-Path -Parent $OutputDir),$Series) "$O/speed_$Series.log"
        }
        $prior=Get-Content "$OutputDir/short/$Readers/verdict.json" -Raw | ConvertFrom-Json
        if ($prior.passed -ne $true -or $prior.mixed_checked -ne $true) {throw 'No passed mixed short check'}
        Invoke-S1Step $Py @('-B','setup/check_s1_coupled.py','authorize',$O,'--readers',"$OutputDir/short/$Readers") "$O/binding_$Series.log"
    }
    . (Join-Path $PSScriptRoot 'runtime_lock.ps1')
    $lock=Enter-RuntimeLock 'S1-native-coupled'
    try {
        Invoke-S1Step $Py (@('-B','setup/run_ros2_robot_cycle.py','--series',$C,'--ros2-stack','isaac',
            '--max-attempts','1','--wall-timeout-s',[string]($wall+3000),'--')+$Common) "$C.log"
        Get-Content -LiteralPath "$C.log" -Tail 3
    } finally {Exit-RuntimeLock $lock}
}
if ($Step -eq 'audit'){
    $r="$O/$Readers"
    if (Test-Path -LiteralPath $r) {throw "Existing readback $r"}
    New-Item -ItemType Directory -Path $r | Out-Null
    Invoke-S1Step $Reader @('-B','setup/check_s1_coupled.py','audit',$C,'--readers',$r,'--pixi',$Py) "$r.log"
    Get-Content "$r/verdict.json" -Raw
}
