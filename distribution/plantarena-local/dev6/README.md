# PlantArena Local dev6

**Water delivery estimates from the original EPANET 2.2 configuration can be physically invalid even when detector verification succeeds.** The model represents filtration by hydraulic resistance. It cannot assess water chemistry, contamination or treatment quality. Dev6 checks recorded pressure against customer delivery before allowing further interpretation. This single numerical check can withhold a comparison. It cannot qualify a real plant or assign a formal rank.

## Install offline on Windows x64

Check the ZIP and wheel against release hashes supplied separately. Extract to a fresh folder and open PowerShell there. Use a working absolute path to 64-bit CPython 3.12. For example, py -0p lists paths when the Python launcher is installed. A shortcut called python3.12.exe can be stale. Install uv and populate its offline cache with the 24 packages in requirements-win-py312.lock before using the helper. Python, uv, dependencies and Node.js are external. The kit includes no replacement EPANET library.

~~~powershell
$python = 'C:\Path\To\Python312\python.exe'   # replace with a working absolute path
& $python -I -B -c "import sys,struct; print(sys.executable,sys.version_info[:3],struct.calcsize('P')*8)"
& $python -I -B .\install.py --venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -I -m plantarena_local doctor
& $py -I -m plantarena_local example --rolling monitor.py
~~~

Doctor checks the installed files, WNTR 1.3.2, EPANET 2.2, Python runtime and Node.js 22+. If needed, set PLANTARENA_NODE to the full path of a supported node.exe. WNTR may print a pkg_resources warning to stderr. The application returns JSON on stdout. Only run trusted Python detectors. The detector has your local OS permissions.

## First study

~~~powershell
$brief = 'Monitor water delivery from a 10,000 L tank with demand 3.97 L/s'
$run = & $py -I -m plantarena_local decimal evaluate --brief $brief --layout level-guard --detector monitor.py --output trial | ConvertFrom-Json
$code = $LASTEXITCODE
$run.warning
$run.physical_comparison_status
$run.guard
$run.receipt_sha256
~~~

**Expect a numerical refusal in this example.** An exit code of 5 with a verified detector report and withheld_numerical means a completed study failed the pressure check. Do not present its shortfall as a validated physical effect. The case directory trial retains the original result and receipt. A separate file trial.demand.json records every failed interval and the worst discrepancy for each arm. Keep the printed study receipt SHA-256 in a trusted location outside the evidence directory. Use a fresh study path and a fresh report path each time.

For a clean control, repeat the evaluate command with --normal-control and --output clean. If the numerical criterion passes without a service event, physical_comparison_status is undefined_no_event. The alarm recall for that event remains undefined.

## Review a brief before running

~~~powershell
$text = 'I want to test an anomaly detector for water delivery. There is a pump and one storage tank, and customer demand is 14.292 m³/h. I have no tank size yet.'
$review = & $py -I -m plantarena_local decimal plan --brief $text --layout level-guard --alternatives --output plan.json | ConvertFrom-Json
$review.explicit_unknowns
$review.candidates
~~~

Review plan.json. The 12 m³ template default and the 8 and 16 m³ limits are alternative storage assumptions. Each study uses the same constant demand of 3.97 L/s. Capacity must be between 8 and 16 m³. The exact input accepts 2 through 6 L/s with up to 11 significant digits in L/s. Use separate explicit statements for missing quantities. Contradictory known and unknown declarations require clarification.

~~~powershell
& $py -I -m plantarena_local decimal evaluate --plan plan.json --plan-sha256 $review.file_sha256 --detector monitor.py --output reviewed
~~~

The detector receives tank inventory once per second. The original example uses a one-hour reference and a matched standby arm, a 60 s warmup and a ten-second service accounting grid. The numerical screen checks the original customer pressure and delivery in hydraulic.bin at every scored second, using the 0 m minimum pressure, 8 m required pressure and 0.5 pressure exponent. An absolute discrepancy above 0.001 L/s in either arm withholds that pair. Formula values never replace the recorded data or change the historical grade.

## Verify and screen independently

Use the trusted digest of the original study root, not the digest of the sidecar. The following commands work offline without Node or detector execution.

~~~powershell
$pin = $run.receipt_sha256
& $py -I -m plantarena_local decimal verify trial --receipt-sha256 $pin
& $py -I -m plantarena_local guard trial --receipt-sha256 $pin --output guard-check.json
~~~

The historical verify command deliberately reproduces the original detector response. It gives no physical admission. Guard requires an external receipt hash and a new output path outside the source study. For supported inputs the guard file includes the original detector report unchanged, its file digest, per-arm witnesses and a separate numerical status. The automatic check uses the new run's local digest. An independently held pin is needed for later verification.

| Result | Meaning |
| --- | --- |
| within_tolerance, exit 0 | The numerical screen passed. Physical review is still required. |
| withheld, exit 5 | At least one scored sample exceeded tolerance. No physical comparison. |
| unsupported, exit 4 | This profile is outside the numerical reader's scope. No physical comparison. |
| invalid_evidence, exit 2 | Evidence mismatch or a failed check. No physical comparison. |

An evaluation can also exit 3 for clarification or 5 for an incomplete acquisition. Check the original status, warning and guard fields separately. A valid historical software result can accompany a refused physical comparison.

The automatic screen applies to decimal evaluate for plantarena.intake.water.v3, the 0.2.1 level-guard adapter water.epanet_level_guard@0.3.0 and its pinned Windows engine. The original hydraulic layout and older decimal formats are outside this guard. The unprefixed evaluate command retains its legacy exit behavior and displays an unsupported comparison notice for water. Use the unprefixed historical commands in LEGACY.md only for earlier water studies, their guarded service coverage, or previously captured and separately pinned robot evidence. Use this README for installation. The robot path never launches Isaac Sim, ROS2 or a PLC.
