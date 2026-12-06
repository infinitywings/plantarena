# M1e-a revision 16 acceptance (docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md, "Seventh continuation", "Acceptance"), run on
# the committed implementation. Items: 1 unit tests; 2 parity build for W1's declared variant manifest, the four
# revision-16 token variants, the seven W4 identity-slot variants and W1's six parity variants; 3 regenerate every program
# from its recorded manifest (must equal the committed ones), compile + build the default dry program; 4 R4-P1 identity
# (replay, gap, repeat), S0-6P end to end (received, diverted, refused), plant C2 compile + build, C2-P1 replay (+ both
# denials), C3-P1 restart re-drive with six restarts, and the row/chain hashes compared with W5's recorded ones;
# 5 plant gate C (default program) compile + build. (The M1e-a probe and -Build v4 build of item 5 run after this
# script, through setup/launch_m1ea_20261204.ps1.)
# Template: docs/evidence/s1-w5-20261204/launch_w5_v3.ps1 (coordination) and docs/evidence/s1-w4-20261204/launch_w4_v1.ps1
# (variant steps). The parity build runs first: the runtime verifies the build receipt against the working-tree
# plc/dry_line files, so the variant program must be in place while its variants run; step 3 regenerates the default.
# Every distro step runs under the machine-wide runtime lock. Every step writes its own log; a nonzero exit is recorded
# and the script continues so each verdict is preserved.
$ErrorActionPreference = 'Continue'
Set-Location (Resolve-Path "$PSScriptRoot/../../../..")
. "$PSScriptRoot/../../../../setup/runtime_lock.ps1"
$Root = (Get-Location).Path
$O = 'outputs/s1_m1ea_20261204/rev16/acc_v1'
$Py = Join-Path (Split-Path (git rev-parse --path-format=absolute --git-common-dir)) '.venv/Scripts/python.exe'
$Mnt = '/mnt/' + $Root.Substring(0, 1).ToLower() + ($Root.Substring(2) -replace '\\', '/')
$Distro = 'CPS-OpenModelica-1.27.1'
$Build = '/opt/cps-modelica/python/cpython-3.13.13-linux-x86_64-gnu/bin/python3'
$Venv = '/opt/cps-modelica/venv/bin/python'
$Opc = '/opt/cps-modelica/opcua-client-2.1.0/bin/python'
$R4 = 'outputs/dry_plc_r4_20261116/trace_v1/attempt_1'
$C1 = 'outputs/plant_plc_c1_20261117/c1_v1/attempt_1'
$C2 = 'outputs/plant_plc_c2_20261117/c2_v1/attempt_2'
$R4Man = 'outputs\dry_plc_r4_20261116\trace_v1\attempt_1\manifest.json'
$CellMan = 'outputs\ros2_robot_cycle_20261109\r1c_v2\attempt_2\manifest.json'
$GcMan = 'outputs\plant_gc_20261118\dev_gc_smoke_v1\attempt_1\manifest.json'
$VarMan = "$O/s1_w1_variant_manifest.json"
New-Item -ItemType Directory -Force $O | Out-Null
function Wait-Runtime([string]$Step) {
  # Free = no plc_main and no lock-less merge-check launcher on three consecutive checks 20 s apart (inside the lock).
  $free = 0
  for ($i = 0; $i -lt 540; $i++) {
    $busy = & wsl.exe -d $Distro -- sh -c "pgrep -f '[p]lc_main' || true" 2>$null
    $other = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'launch_merge_v1' }
    if ($busy -or $other) { $free = 0 } else { $free++ }
    if ($free -ge 3) { if ($i -gt 2) { "$Step waited $($i * 20) s for another plc_main or merge-check launcher" }; return }
    Start-Sleep -Seconds 20
  }
  "$Step proceeding after 10800 s: another plc_main or launcher is still running (the runtime will refuse if it holds the socket)"
}
function Wsl([string]$Log, [string[]]$Cmd) {
  & wsl.exe -d $Distro --cd $Mnt -- env "PYTHONPATH=$Mnt" @Cmd *> "$O/$Log.log"
  "$Log exit $LASTEXITCODE"
}
function Wsl-Runtime([string]$Log, [string]$Out, [string[]]$Cmd) {
  # A runtime step. If the runtime refused because another job's runtime owned the socket (nothing was run), the
  # refused attempt's log is kept, its empty output folder removed, and the step retried after the wait (at most 5 times).
  for ($a = 1; $a -le 5; $a++) {
    Wait-Runtime $Log
    Wsl $Log $Cmd
    if (-not (Select-String -Quiet -Path "$O/$Log.log" -Pattern 'Another OpenPLC runtime owns this distro')) { return }
    Move-Item -Force "$O/$Log.log" "$O/$Log.refused_$a.log"
    if (Test-Path $Out) { Remove-Item -Recurse -Force $Out }
    "$Log refused by another job's runtime (attempt $a); retrying"
  }
}
"== M1e-a revision 16 acceptance $(Get-Date -Format o) at $(git rev-parse HEAD)"

# 1 unit tests (Windows side)
& $Py -m unittest tests.test_s1_w4_slots tests.test_s1_w1_parity tests.test_s1_w5_planned_stop tests.test_s1_w3b_join tests.test_s1_w3a_runner tests.test_s06p_registers tests.test_frame_fastpath *> "$O/unit_tests.log"
"unit tests exit $LASTEXITCODE"
$m1ea = Get-ChildItem tests -Filter 'test_m1ea_*.py' | ForEach-Object { 'tests.' + $_.BaseName }
& $Py -m unittest @m1ea *> "$O/unit_tests_m1ea.log"
"m1ea unit tests exit $LASTEXITCODE"
$mf = Get-ChildItem tests -Filter 'test_materialflow_*.py' | ForEach-Object { 'tests.' + $_.BaseName }
& $Py -m unittest @mf *> "$O/unit_tests_materialflow.log"
"materialflow unit tests exit $LASTEXITCODE"

$lock = Enter-RuntimeLock 'rev16'
try {
  # 2 parity build (W1's declared variant manifest), the four token variants, the seven W4 variants and W1's six
  & $Py setup/check_s1_w1_parity.py $R4 --write-manifest $VarMan *> "$O/write_variant_manifest.log"
  "variant manifest exit $LASTEXITCODE"
  & $Py setup/gen_dry_plc.py --manifest $VarMan *> "$O/gen_dry_variant.log"
  "gen dry variant exit $LASTEXITCODE"
  Copy-Item plc/dry_line/plan_constants.json "$O/variant_plan_constants.json"
  node setup/compile_dry_plc.mjs "$O/plc_build_variant/generated" *> "$O/compile_dry_variant.log"
  "compile dry variant exit $LASTEXITCODE"
  Wsl 'build_dry_variant' @($Build, 'setup/build_dry_plc.py', '--output', "$O/plc_build_variant")
  foreach ($v in 'token_shipped', 'token_exited', 'token_unknown', 'token_returns',
                 'stream', 'unknown', 'exhaust', 'double_bind', 'zone_overflow', 'unbound_bit', 'exit_located') {
    Wsl-Runtime "slots_$v" "$O/slots_$v" @($Venv, 'setup/check_s1_w4_slots.py', $R4, '--manifest', $VarMan, '--build', "$O/plc_build_variant",
      '--output', "$O/slots_$v", '--variant', $v)
  }
  foreach ($v in 'collect', 'pause', 'dock_full', 'dock_full_timeout', 'loose_lid', 'loose_lid_far') {
    Wsl-Runtime "w1_parity_$v" "$O/w1_parity_$v" @($Venv, 'setup/check_s1_w1_parity.py', $R4, '--manifest', $VarMan, '--build', "$O/plc_build_variant",
      '--output', "$O/w1_parity_$v", '--variant', $v)
  }

  # 3 regenerate every program from its recorded manifest; they must equal the committed ones
  & $Py setup/gen_cell_plc.py --manifest $CellMan *> "$O/gen_cell.log"
  & $Py setup/gen_dry_plc.py --manifest $R4Man *> "$O/gen_dry.log"
  & $Py setup/gen_plant_plc.py --manifest $R4Man *> "$O/gen_plant.log"
  & $Py setup/gen_plant_c2_plc.py --manifest $R4Man *> "$O/gen_plant_c2.log"
  & $Py setup/gen_plant_gc_plc.py --manifest $GcMan *> "$O/gen_plant_gc.log"
  git diff --ignore-cr-at-eol --exit-code --quiet -- plc 2>$null
  "regenerated programs equal the committed ones: $($LASTEXITCODE -eq 0)"
  git diff --ignore-cr-at-eol --stat -- plc *> "$O/regenerated_diff_stat.log"
  node setup/compile_dry_plc.mjs "$O/plc_build_acc/generated" *> "$O/compile_dry.log"
  "compile dry exit $LASTEXITCODE"
  Wsl 'build_dry' @($Build, 'setup/build_dry_plc.py', '--output', "$O/plc_build_acc")

  # 4 R4-P1 identity and S0-6P end to end on the default program; plant C2, C2-P1 and C3-P1
  Wsl-Runtime 'r4p1_replay' "$O/r4p1_replay" @($Venv, 'setup/check_dry_plc_replay.py', $R4, '--build', "$O/plc_build_acc", '--output', "$O/r4p1_replay")
  Wsl-Runtime 'r4p1_gap' "$O/r4p1_gap" @($Venv, 'setup/check_dry_plc_replay.py', $R4, '--build', "$O/plc_build_acc", '--output', "$O/r4p1_gap", '--fault', 'gap')
  Wsl-Runtime 'r4p1_repeat' "$O/r4p1_repeat" @($Venv, 'setup/check_dry_plc_replay.py', $R4, '--build', "$O/plc_build_acc", '--output', "$O/r4p1_repeat", '--fault', 'repeat')
  foreach ($v in 'received', 'diverted', 'refused') {
    Wsl-Runtime "e2e_$v" "$O/e2e_$v" @($Venv, 'setup/check_s06p_reconcile.py', $R4, '--build', "$O/plc_build_acc", '--output', "$O/e2e_$v", '--variant', $v)
  }
  node setup/compile_plant_plc.mjs "$O/plant_c2_build_acc/generated" plc/plant_c2 *> "$O/compile_plant_c2.log"
  "compile plant C2 exit $LASTEXITCODE"
  Wsl 'build_plant_c2' @($Build, 'setup/build_plant_plc.py', '--output', "$O/plant_c2_build_acc", '--source-dir', 'plc/plant_c2')
  Wsl-Runtime 'c2p1_replay' "$O/c2p1_replay" @($Opc, 'setup/check_plant_c2_replay.py', $C1, '--build', "$O/plant_c2_build_acc", '--output', "$O/c2p1_replay")
  Wsl-Runtime 'c2p1d_deny' "$O/c2p1d_deny" @($Opc, 'setup/check_plant_c2_replay.py', $C1, '--build', "$O/plant_c2_build_acc", '--output', "$O/c2p1d_deny", '--deny-kg', '1.5')
  Wsl-Runtime 'c2p1d2_deny' "$O/c2p1d2_deny" @($Opc, 'setup/check_plant_c2_replay.py', $C1, '--build', "$O/plant_c2_build_acc", '--output', "$O/c2p1d2_deny", '--deny-kg', '2.5', '--expect-wait', 'B')
  Wsl-Runtime 'c3p1_replay' "$O/c3p1_replay" @($Opc, 'setup/check_plant_c3_restart_replay.py', $C2, '--build', "$O/plant_c2_build_acc", '--output', "$O/c3p1_replay",
    '--restart', '5000:stop', '--restart', '12000:kill', '--restart', '20000:inflight', '--restart', '30000:kill', '--restart', '40000:inflight', '--restart', '50000:stop')

  # 5 plant gate C (default program, build only)
  node setup/compile_plant_plc.mjs "$O/plant_gc_build_acc/generated" plc/plant_gc *> "$O/compile_plant_gc.log"
  "compile plant gate C exit $LASTEXITCODE"
  Wsl 'build_plant_gc' @($Build, 'setup/build_plant_plc.py', '--output', "$O/plant_gc_build_acc", '--source-dir', 'plc/plant_gc')
} finally {
  Exit-RuntimeLock $lock
}
& $Py docs/evidence/s1-m1ea-20261204/rev16/compare_w5_hashes.py $O --output "$O/compare_w5_hashes.json" *> "$O/compare_w5_hashes.log"
"compare with W5 exit $LASTEXITCODE"
"== done $(Get-Date -Format o)"
