param(
    [Parameter(Mandatory)][string]$Run,
    [Parameter(Mandatory)][string]$OutputDir,
    [string]$Runtime = 'C:/cps-envs/robot-platform',
    [switch]$StillsOnly
)
$ErrorActionPreference = 'Stop'
$base = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$source = (Resolve-Path -LiteralPath $Run).Path
$dest = [IO.Path]::GetFullPath($OutputDir)
if (Test-Path -LiteralPath $dest) { throw "Use a new output directory $dest" }
$lock = [IO.File]::Open((Join-Path $base 'outputs/.runtime.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
$prior = $env:OMNI_KIT_ACCEPT_EULA
try {
    $env:OMNI_KIT_ACCEPT_EULA = 'YES'
    $pixi = Join-Path $Runtime 'tools/pixi.exe'
    $manifest = Join-Path $Runtime 'pixi.toml'
    $python = Join-Path $Runtime '.pixi/envs/default/python.exe'
    $options = @()
    if (-not $StillsOnly) { $options += '--movie' }
    & $pixi run --manifest-path $manifest python -B -u (Join-Path $PSScriptRoot 'render_s1_wet.py') --run $source --output $dest @options
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $dest 'replay.json'))) {
        throw "Incomplete Isaac capture in $dest. Inspect error.txt and the console."
    }
    if (-not $StillsOnly) {
        & $python -B (Join-Path $PSScriptRoot 'audit_s1_wet.py') $dest
        if ($LASTEXITCODE -ne 0) { throw 'S1 state verification failed' }
        $encoder = Join-Path $base 'outputs/media_tools/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe'
        & $python -B (Join-Path $PSScriptRoot 's1_wet_captions.py') $dest --ffmpeg $encoder
        if ($LASTEXITCODE -ne 0) { throw 'FFmpeg verification failed' }
    }
} finally {
    $env:OMNI_KIT_ACCEPT_EULA = $prior
    $lock.Dispose()
}
