param(
    [Parameter(Mandatory)][ValidatePattern('^screen[0-9]{2}$')][string]$Trial,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-f]{64}$')][string]$Pin
)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $repo
$folder=Join-Path $repo "outputs/plantarena_recovery_20261222/monitor/$Trial"
if ((Get-FileHash -LiteralPath "$folder/screen.json").Hash.ToLowerInvariant() -ne $Pin) {throw 'Changed setup'}
if (Test-Path -LiteralPath "$folder/started.json") {throw 'Use a new screen directory'}
$linux='/mnt/'+$repo.Substring(0,1).ToLower()+($repo.Substring(2) -replace '\\','/')
. "$PSScriptRoot/runtime_lock.ps1"
$lock=Enter-RuntimeLock 'PlantArena-wet-sensitivity'
try {
    $params=@('-d','CPS-OpenModelica-1.27.1','--cd',$linux,'--','env','CPS_WET_EXCLUSIVE=1',
           'PLANTARENA_WET_SCREEN=held','OPENBLAS_NUM_THREADS=1','OMP_NUM_THREADS=1',
           '/opt/cps-modelica/opcua-client-2.1.0/bin/python','-I','-B',
           'setup/wet_numerical_screen.py','run',$Trial,'--pin',$Pin)
    & wsl.exe @params
    if ($LASTEXITCODE) { throw 'Numerical screen incomplete. Preserve all trial directories.' }
} finally {
    Exit-RuntimeLock $lock
}
