param(
    [Parameter(Mandatory)][ValidatePattern('^live[0-9]{2,3}$')][string]$Trial,
    [Parameter(Mandatory)][ValidateSet('connection','shared','production')][string]$Stage,
    [ValidatePattern('^[0-9a-f]{64}$')][string]$Prerequisite
)
$ErrorActionPreference='Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $repo
$linux = '/mnt/'+$repo.Substring(0,1).ToLower()+($repo.Substring(2) -replace '\\','/')
. "$PSScriptRoot/runtime_lock.ps1"
$lock=Enter-RuntimeLock 'PlantArena-recovered-wet'
try {
    $params=@('-d','CPS-OpenModelica-1.27.1','--cd',$linux,'--','env','CPS_WET_EXCLUSIVE=1',
       'OPENBLAS_NUM_THREADS=1','OMP_NUM_THREADS=1','/opt/cps-modelica/opcua-client-2.1.0/bin/python',
       '-I','-B','setup/run_recovered_plant.py',$Trial,$Stage)
    if ($Prerequisite) { $params+=@('--prerequisite',$Prerequisite) }
    & wsl.exe @params
    if ($LASTEXITCODE) {throw 'Wet acquisition incomplete. Retain the original files.'}
} finally {
    Exit-RuntimeLock $lock
}
