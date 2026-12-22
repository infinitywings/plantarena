# Serialize the independent wet-only slice with the other native acquisitions.
param([Parameter(Mandatory)][string]$OutputDir)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location $root
if ($OutputDir -notmatch '^outputs/[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*$' -or (Test-Path -LiteralPath $OutputDir)) {
    throw 'Use a new relative path under outputs/'
}
$wslRoot='/mnt/'+$root.Substring(0,1).ToLower()+($root.Substring(2) -replace '\\','/')
$lock=[IO.File]::Open((Join-Path $root 'outputs/.runtime.lock'),'OpenOrCreate','ReadWrite','None')
try {
    & wsl.exe -d CPS-OpenModelica-1.27.1 --cd $wslRoot -- /opt/cps-modelica/opcua-client-2.1.0/bin/python -B setup/run_s1_wet_prime.py $OutputDir
    $result=$LASTEXITCODE
} finally {
    $lock.Dispose()
}
exit $result
