param([Parameter(Mandatory)][string]$OutputDir)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location $root
if ($OutputDir -notmatch '^outputs/plantarena_plc_20261221/[A-Za-z0-9_-]+$' -or
    (Test-Path -LiteralPath $OutputDir)) {throw 'Use a fresh local restart directory'}
$wslRoot='/mnt/'+$root.Substring(0,1).ToLower()+($root.Substring(2) -replace '\\','/')
. (Join-Path $PSScriptRoot 'runtime_lock.ps1')
$lock=Enter-RuntimeLock 'S1-collector-restart'
try {
    & wsl.exe -d CPS-OpenModelica-1.27.1 --cd $wslRoot -- /opt/cps-modelica/opcua-client-2.1.0/bin/python -B setup/restart_collector_plc.py $OutputDir
    $result=$LASTEXITCODE
} finally {Exit-RuntimeLock $lock}
exit $result
