param([Parameter(Mandatory)][string]$OutputDir)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location $root
if ($OutputDir -notmatch '^outputs/[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*$' -or
    (Test-Path -LiteralPath $OutputDir)) {throw 'Use a new folder under outputs/'}
$env:PYTHONDONTWRITEBYTECODE='1'
$runtime='C:/cps-envs/robot-platform'
. (Join-Path $PSScriptRoot 'runtime_lock.ps1')
$lock=Enter-RuntimeLock 'S1-B-prime-carriage-clocks'
try {
    New-Item -ItemType Directory -Path $OutputDir | Out-Null
    $failed=0
    foreach ($variant in 'import_PGS_position','fresh_PGS_position','fresh_TGS_position','fresh_TGS_feedforward') {
        $target="$OutputDir/$variant"
        $code=@('run','--manifest-path',"$runtime/pixi.toml",'python','-B',"$root/setup/run_s1_carriage_clock.py","$root/$target",$variant)
        & "$runtime/tools/pixi.exe" @code > "$target.log"
        $result=$LASTEXITCODE
        Write-Output "$variant exited $result"
        if ($result -ne 0) {
            $failed=1
            if ($variant -eq 'fresh_PGS_position') {break}
        }
    }
} finally {Exit-RuntimeLock $lock}
exit $failed
