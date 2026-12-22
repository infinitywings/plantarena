param(
    [Parameter(Mandatory)][ValidatePattern('^trial[0-9]{2,3}$')][string]$Trial,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-f]{64}$')][string]$Protocol
)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$root = "outputs/plantarena_epoch_20261222/$Trial"
$py = 'outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$driver = 'setup/run_handoff_epochs.py'
$env:PYTHONDONTWRITEBYTECODE='1'
& $py -I -B $driver check $root --protocol $Protocol
if ($LASTEXITCODE) {throw 'Rejected setup'}
if (Test-Path -LiteralPath "$root/begun.json") {throw 'This trial already began'}
. "$PSScriptRoot/runtime_lock.ps1"
$lock=Enter-RuntimeLock 'PlantArena-HOME-timing'
$prior=$env:PLANTARENA_EPOCH_LOCK
try {
    $env:PLANTARENA_EPOCH_LOCK='held'
    & $py -I -B $driver acquire $root --protocol $Protocol
    if ($LASTEXITCODE) {throw 'Acquisition stopped. Retain all recorded attempts.'}
} finally {
    $env:PLANTARENA_EPOCH_LOCK=$prior
    Exit-RuntimeLock $lock
}
$receipt=(Get-FileHash -LiteralPath "$root/receipt.json" -Algorithm SHA256).Hash.ToLowerInvariant()
& $py -I -B $driver verify $root --protocol $Protocol --receipt $receipt
if ($LASTEXITCODE) {throw 'Readback failed'}
Write-Output "Verified $receipt"
