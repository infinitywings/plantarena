param([Parameter(Mandatory)][ValidateSet('prepare','run')][string]$Step,
      [Parameter(Mandatory)][ValidatePattern('^plant[0-9]{2,3}$')][string]$Trial,
      [switch]$ForceRail,
      [switch]$BandRail)
$ErrorActionPreference='Stop'
if ($BandRail -and -not $ForceRail) {throw 'BandRail requires ForceRail'}
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location $root
$env:PYTHONPATH=$root
$env:PYTHONDONTWRITEBYTECODE='1'
$py='C:/cps-envs/robot-platform/.pixi/envs/default/python.exe'
$pool='outputs/plantarena_plc_20261221'
$ref='outputs/s1_release_20261221/trial01/short'
$folder="$pool/$Trial/short"
$series="$folder/run01"
$archive="$ref/run01/series.json"
if ((Get-FileHash -LiteralPath $archive).Hash -ne '59e442c9cc8a7bb2d1631e351b73a7302cd588749cee1b7b6135b8d23ce1bbee' -or
    (Get-FileHash -LiteralPath "$ref/rehearsal.json").Hash -ne '4b4cc34d786ee2aec465f4b6a6ae7edb4eb70073f3783f399954b216044adb8a') {
    throw 'S1 reference case has changed'
}
[string[]]$common=(Get-Content -Raw -LiteralPath $archive | ConvertFrom-Json).cycle_args
$common[[Array]::IndexOf($common,'--plan')+1]="$folder/rehearsal.json"
$common[[Array]::IndexOf($common,'--cell-plc-build')+1]="$pool/build03"
$common+='--s1-collector-v3'
if ($ForceRail) { $common+='--s1-rail-force' }
if ($BandRail) { $common+='--s1-rail-band' }
function Invoke-CollectorTrial([string[]]$Options,[string]$LogPath) {
    if (Test-Path -LiteralPath $LogPath) {throw "Existing log $LogPath"}
    $ErrorActionPreference='Continue'
    & $py @Options *> $LogPath
    $ErrorActionPreference='Stop'
    if ($LASTEXITCODE -ne 0) {
        Get-Content -LiteralPath $LogPath -Tail 12
        throw "Read the preserved failure at $LogPath"
    }
}
if ($Step -eq 'prepare') {
    if (Test-Path -LiteralPath "$pool/$Trial") {throw 'Choose a fresh trial name'}
    New-Item -ItemType Directory -Path $folder | Out-Null
    Copy-Item -LiteralPath "$ref/rehearsal.json" -Destination "$folder/rehearsal.json"
    Copy-Item -LiteralPath "$pool/build03" -Destination "$folder/build" -Recurse
    Invoke-CollectorTrial (@('-B','sim/materialflow/native_robot_cycle.py','--manifest-only','--output',"$folder/preflight",'--robot-control','ros2_control')+$common) "$folder/probe.log"
    Invoke-CollectorTrial @('-B','setup/check_s1_coupled.py','preflight',$folder) "$folder/check.log"
    Invoke-CollectorTrial @('-B','setup/check_collector_plant.py',$folder) "$folder/approval.log"
    Get-Content -LiteralPath "$folder/approval.log" -Tail 3
} else {
    if (Test-Path -LiteralPath $series) {throw 'Keep every existing attempt'}
    $manifest=Get-Content -Raw -LiteralPath "$folder/preflight/manifest.json" | ConvertFrom-Json
    if ([bool]$manifest.s1_collector.rail -ne [bool]$ForceRail) {throw 'Preflight and launch drive differ'}
    if (($manifest.s1_collector.rail.revision -eq 2) -ne [bool]$BandRail) {throw 'Preflight and launch endpoint mode differ'}
    . (Join-Path $PSScriptRoot 'runtime_lock.ps1')
    $lock=Enter-RuntimeLock 'S1-collector-V3'
    try {
        Invoke-CollectorTrial @('-B','setup/check_s1_coupled.py','preflight',$folder) "$folder/check_run.log"
        Invoke-CollectorTrial @('-B','setup/check_collector_plant.py',$folder) "$folder/approval_run.log"
        Invoke-CollectorTrial (@('-B','setup/run_ros2_robot_cycle.py','--series',$series,'--ros2-stack','isaac',
            '--max-attempts','1','--wall-timeout-s','17400','--')+$common) "$folder/run.log"
        Get-Content -LiteralPath "$folder/run.log" -Tail 3
        if ((Test-Path -LiteralPath "$series/attempt_1/failure.json") -or
            -not (Test-Path -LiteralPath "$series/attempt_1/result.json")) {throw 'Incomplete collector rehearsal'}
        $outcome=Get-Content -Raw -LiteralPath "$series/attempt_1/result.json" | ConvertFrom-Json
        if ($outcome.component_expectation_met -ne $true) {throw 'Coupled rehearsal requires review'}
    } finally {Exit-RuntimeLock $lock}
}
