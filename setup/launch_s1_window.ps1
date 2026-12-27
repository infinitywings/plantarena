# Local unloaded UR10 diagnostic. Each arm owns a fresh ROS router and native process.
param(
    [Parameter(Mandatory)][string]$Cases,
    [Parameter(Mandatory)][string]$OutputDir,
    [Parameter(Mandatory)][ValidateSet('reference','optimized')][string]$Arm,
    [switch]$TimingTest
)
$ErrorActionPreference='Stop'
$Root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$Py='C:/cps-envs/robot-platform/.pixi/envs/default/python.exe'
Push-Location $Root
try {
    if ($OutputDir -notmatch '^outputs/[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*$' -or
        (Test-Path -LiteralPath $OutputDir)) {throw 'Select an unused output under outputs/'}
    $Options=@('-B','setup/launch_s1_local.py',$Cases,$OutputDir,$Arm)
    if ($TimingTest) {$Options+='--timing-test'}
    . (Join-Path $PSScriptRoot 'runtime_lock.ps1')
    $Lock=Enter-RuntimeLock 'S1-isolated-JTC'
    try {
        & $Py @Options
        if ($LASTEXITCODE -ne 0) {throw "Probe failed. Preserve $OutputDir for diagnosis."}
    } finally {Exit-RuntimeLock $Lock}
} finally {Pop-Location}
