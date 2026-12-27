# PlantArena | From a short water request to an audited study

This kit supports elevated water delivery, the earlier split-storage water family and recorded UR10 handoff. Use `setup/service_study.py` as the entry point. It selects a service from your brief and recognizes earlier reviewed plans. Evidence verification alone needs only Python 3.12 and its standard library. Keep the original hashes and work outside the extracted code folder.

## Review an existing result first

Check the source ZIP against its release digest and extract it. Open PowerShell in that directory. If you have the separate `elevated01.zip` study, verify its SHA-256 against `fad4f019661e4e3a9b1cdf5bb0b705f58e4b654a371af4be714bff2702b1551f` and unpack to `../elevated`.

```powershell
$python = 'C:\Path\To\Python312\python.exe'
$tool = 'setup/service_study.py'
$plan = '6f6ed33c223ce075b331f09582196fc6ee837e55e1cf22aec741a0aa70748356'
$receipt = '13c47fbc98d49dd926b16c8be18087867d4946dda8fd5fd51871210ea2c59aa9'
& $python -I -S -B $tool verify --folder ../elevated --plan-sha256 $plan --receipt-sha256 $receipt
```

Open `../elevated/report.html`. A verified result means that the retained native evidence and decisions agree. Always inspect the counts of failed and withheld cases and the recovery column. This development kit cannot establish field safety, contaminant removal or a formal ranking.

## Run a fresh experiment

New hydraulic acquisition requires Windows x64, CPython 3.12 x64, uv, the 24 offline wheels listed in `wheels-win-py312.json` and a separately supplied local EPANET 2.3 research DLL. The library is modified and has SHA-256 `2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343`. Replace example paths with actual local paths. Choose fresh output names for all commands.

```powershell
& $python -I -B install_dependencies.py --wheels ../wheels --venv ../env
if ($LASTEXITCODE) { throw 'Check uv, Python and wheels' }
$copy = & $python -I -B provision_engine.py --source 'C:\Path\To\diagnostic.dll' --output ../engine | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Verify the supplied diagnostic and destination' }
$env:PLANTARENA_EPANET23_DLL = $copy.engine
$py = '../env/Scripts/python.exe'
$brief = 'Monitor water delivery from an elevated tank to two taps.'
& $py -I -B $tool run --brief $brief --alternatives --output ../first
```

The two requested taps receive equal shares of total demand. With no routing specified, `--alternatives` compares separate direct branches with a shared distribution main. A single unspecified tap count defaults to one. The operating assumptions are 12 m³ of tank capacity and 4 L/s total requested flow. A Chinese example is `监测高位水箱供水，容积12立方米，两个用水点，总需求每秒4升。`

All useful paths in this family pass through elevated storage. The source pump delivers through a resistance. Gravity supplies the outlets. The tank bottom is 6 m above the service boundary. The initial water depth is 3 m of a possible 4 m. Screened depth is 0.15–3.90 m. Crossing that limit rejects the evidence. No level regulator is simulated. There is no reserve feed. The shared main adds 45 m of 90 mm pipe before both 12 m branches. This deliberately changes resistance. These are design assumptions for a controlled demonstration.

Use an exact total demand from 3.75 through 5 L/s and a capacity of 10–16 m³. You may provide `--demand-lps`, `--capacity-m3`, `--outlets 1` or `--outlets 2`, and `--layout direct`, `--layout trunk` or `--layout both`. The trunk needs two outlets. An explicit layout also selects the elevated family. If unspecified in a brief without an elevation cue, water delivery uses the earlier split-storage service. See GUIDE.md for that service and robot replay.

## Supply a detector and inspect the plan

Generate an editable JSON detector using `example --output ../my-rule.json`. Edit its `stored_volume` condition and keep both sensor keys. See GUIDE.md for the expression language. Four built-in controls are always present on the elevated track. Choose a water expression distinct from the two baselines and two constant controls. Only the scalar volume once per second and the public instrument header are available to the monitor. The trusted interpreter starts separately for each monitor and pair, resetting between arms. No participant Python module, physical action or model call runs.

```powershell
& $py -I -B $tool example --output ../my-rule.json
```

One possible replacement for `stored_volume` is `{"op":"drop_fraction","lag":18,"fraction":0.004}`. Save UTF-8 without a BOM.

```powershell
& $py -I -B $tool plan --brief $brief --alternatives --candidate ../my-rule.json --output ../plan.json
```

Inspect `panels[0].request`, `assumptions`, `parsed` and `cells`. Each cell includes the typed network, service profile and lowered parameter selection. Use the printed value from your own command.

```powershell
$chosen = 'paste the printed plan_sha256'
& $py -I -B $tool run --plan ../plan.json --plan-sha256 $chosen --output ../mine
```

The last JSON line supplies both pins. Store them separately. The output folder contains the original study plan, one directory per reference and case pair, the receipt and an English report. Use the independent check above with your result directory and pins. Use the installed `$py` without `-S` and add `--rebuild-plan` to reproduce the language and profile checks as well.

## Interpret the outcome

For a water-only run, edit only the active `stored_volume` expression. Keep the other sensor key in the document. The example command also supports cross-domain use, in which both expressions matter.

Read the requested total flow from `plan.json`. Divide it equally by the number of taps. In each arm's `observed.csv`, `ideal_lps` is the predicted **pressure-dependent** flow at that tap. The model multiplies requested flow by the square root of the pressure head divided by 8 m, clamped to [0,1] before taking the square root. The measured `delivery_lps` can differ from that prediction by a small solver residual. Only the original binary outlet readings converted to m³/s define the scored volume. A CSV-only calculation can differ slightly. Integrate all ten seconds per tap before taking the positive shortfall. The final row at 3,600 s closes the horizon and adds no new delivery.

When the case has not recovered by the last observation, the study cannot check whether an alarm persists after recovery. The clean-time gate can pass even if a longer observation would have exposed a lingering alarm. Check the recovery count and follow-up duration before interpreting eligibility.

The one-hour normal arm supplies the counterfactual for a scheduled pump standby from 360 to 1,800 s. A detector receives 7,200 readings per pair with a 60 s warm-up per arm. The 7,080 scored seconds and 300-second host limit apply equally to every rule. Positive shortages are integrated separately for each customer over 10-second bins. At least 0.1 L incremental loss qualifies a bin. Recovery needs two consecutive clear bins after restart. A missing recovery time at the horizon remains unresolved. A warning, the fraction of time under alarm, and sustained coverage during shortages answer separate questions.

The independent readback checks input equipment, pressure-driven service, tank balance, controls, pump power, hydraulic losses, receipt identity, all score values and the report. Verification can preserve numerical vetoes. Exit 2 means input or evidence could not be validated, and exit 3 indicates that an attempted case failed. Preserve the folder before attempting a new run. WNTR can issue a deprecation warning on stderr.

For the registered sensitivity study, use `study --output ../study`. To compare it with the earlier family, unpack the registered split-storage evidence as `../split` and use `python -I -S -B setup/compare_networks.py --gravity ../elevated --split ../split --output ../contrast.json`. This last command is specific to the two original pinned experiments.

## Check a second physical calculation

For the registered elevated archive, the following command independently solves a reduced water balance at three integration steps and rechecks customer service, timing, alarm decisions and eligibility. It uses only the standard library and the original archive.

```powershell
& $python -I -S -B setup/compare_gravity_reference.py ../elevated --output ../reference.json
```

Inspect `summary.outside` and `summary.comparisons`. A changed sample can reflect a one-second shift in alarm clearance even when onset and eligibility agree. The comparison describes numerical stability of the selected model. It cannot establish conditions at a real site.
