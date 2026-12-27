param([Parameter(Mandatory)][string]$OutputDir, [Parameter(Mandatory)][string]$Config, [string]$PythonExe)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$outputPath = [IO.Path]::GetFullPath($OutputDir)
if (Test-Path -LiteralPath $outputPath) { throw "Use a fresh native output directory: $outputPath" }
$lockPath = Join-Path $root 'outputs/.runtime.lock'
$lock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None')
try {
    Set-Location $root
    $env:PYTHONPATH = $root
    if (-not $PythonExe) { $PythonExe = 'python' }
    & $PythonExe setup/run_robotcell.py --task plantwide --plant-config $Config --output $outputPath
    exit $LASTEXITCODE
} finally {
    $lock.Dispose()
}
