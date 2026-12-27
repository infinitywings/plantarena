param([Parameter(Mandatory)][string]$OutputDir)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location $root
if ($OutputDir -notmatch '^outputs/[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*$' -or
    (Test-Path -LiteralPath $OutputDir) -or (Test-Path -LiteralPath "$OutputDir.log")) {throw 'Use a new folder under outputs/'}
$env:PYTHONDONTWRITEBYTECODE='1'
$runtime='C:/cps-envs/robot-platform'
. (Join-Path $PSScriptRoot 'runtime_lock.ps1')
$lock=Enter-RuntimeLock 'S1-live-prime-high-resolution'
try {
    $code=@('run','--manifest-path',"$runtime/pixi.toml",'python','-B',"$root/setup/run_s1_live_prime_hr.py","$root/$OutputDir")
    & "$runtime/tools/pixi.exe" @code > "$OutputDir.log"
    $result=$LASTEXITCODE
    Get-Content "$OutputDir.log" -Tail 5
} finally {Exit-RuntimeLock $lock}
exit $result
