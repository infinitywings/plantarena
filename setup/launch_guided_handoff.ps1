param(
    [Parameter(Mandatory)][string]$Plan,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-f]{64}$')][string]$PlanSha256,
    [Parameter(Mandatory)][string]$Output,
    [Parameter(Mandatory)][string]$PythonExe
)
$ErrorActionPreference='Stop'
$planPath=(Resolve-Path -LiteralPath $Plan).Path
$py=(Resolve-Path -LiteralPath $PythonExe).Path
$dest=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output)
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
if ((Get-FileHash -LiteralPath $planPath).Hash.ToLowerInvariant() -ne $PlanSha256) {throw 'Reviewed digest required'}
if (Test-Path -LiteralPath $dest) {throw 'Use a fresh output directory'}
$body=Get-Content -Raw -Encoding UTF8 -LiteralPath $planPath | ConvertFrom-Json
if ($body.domain -ne 'robot' -or $body.source -ne 'new_isaac_ros2') {throw 'Expected a new handoff request'}
. "$PSScriptRoot/runtime_lock.ps1"
$prior=$env:PLANTARENA_GUIDED_LOCK
Push-Location -LiteralPath $root
try {
    $lock=Enter-RuntimeLock 'PlantArena-guided-handoff'
    try {
        $env:PLANTARENA_GUIDED_LOCK='held'
        & $py -I -B setup/plantarena.py run --plan $planPath --plan-sha256 $PlanSha256 --output $dest
        if ($LASTEXITCODE) { throw 'Retain the incomplete native attempt and its failure record.' }
    } finally {
        $env:PLANTARENA_GUIDED_LOCK=$prior
        Exit-RuntimeLock $lock
    }
} finally {
    Pop-Location
}
