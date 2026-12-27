# PlantArena | First study

Run a local water delivery experiment or review a recorded robot handoff. Use the same passive JSON detector in both. This is a development kit for studying service and alarms. It does not control physical equipment or certify field performance.

## What you need

Extract the verified source archive into a new directory. Run PowerShell from that directory and keep outputs outside it. Source verification uses the digest from the accompanying release record. Use Windows x64, base CPython 3.12 x64, uv and the 24 listed wheels. Raw evidence review works with Python 3.12 and the standard library alone. For a new water simulation, supply the separate research DLL. For robot replay supply a recording. Neither solver binaries nor test results are in the source kit.

```powershell
$python = 'C:\Path\To\Python312\python.exe'
& $python -I -B install_dependencies.py --wheels ..\wheels --venv ..\env
if ($LASTEXITCODE) { throw 'Check the wheels, uv and Python installation' }
$py = '..\env\Scripts\python.exe'
$tool = 'setup/plantarena.py'
```

Use a new destination each time. The two illustrated detector branches use different physical measurements. You can supply your own JSON or omit `--candidate` to try the two built-in monitors. To create a starter file, run the next command and edit its `rules` object. Only UTF-8 JSON without a BOM is accepted.

```powershell
& $py -I -B $tool example --output ..\detector.json
```

Example of a complete submission

```json
{
  "version":"plantarena.passive_rules.v1",
  "rules":{
    "stored_volume":{"op":"drop_fraction","lag":25,"fraction":0.006},
    "inspection_fixture_occupancy":{"op":"occupied_for","samples":17}
  }
}
```

A detector sees one scalar every second. The water instrument releases stored m³ and capacity. The robot instrument reports whether a package rests on the inspection fixture. `occupied_for` needs consecutive occupied samples including the latest one. `drop_fraction` compares the present volume with the sample `lag` seconds earlier. `below_fraction` compares stored volume to a fraction of capacity. Fractions are in [0,1]. Use integer `lag` or `samples` values from 1 to 120. `any` and `all` take 2 to 4 children in `args`. A `constant` has integer `value` 0 or 1. Max depth is four and at most 15 nodes per instrument. A fresh detector starts each arm. The rule has no access to the clock, truth labels, the planned outage, files or actuators. A submitted expression for the active sensor must differ from both built-ins.

## Water delivery

Prepare the diagnostic library once. The approved modified EPANET 2.3 DLL has SHA-256 `2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343`.

```powershell
$copy = & $python -I -B provision_engine.py --source 'C:\Path\To\diagnostic.dll' --output ..\engine | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Check the diagnostic DLL and destination' }
$env:PLANTARENA_EPANET23_DLL = $copy.engine
$brief = 'Monitor water delivery through a pump, filter and tank.'
& $py -I -B $tool run --brief $brief --candidate ..\detector.json --output ..\water
```

Read the assumptions emitted before the summary. Open `..\water\report.html` in a browser. It shows the original request and flags inferred counts and unknown connections. Inside `study`, the frozen water engine describes its translated request. A dependency deprecation warning may appear on stderr. The final JSON lists the two outer pins you need for verification.

Describe **delivered quantity**, since this model only represents hydraulic resistance. English and Chinese intake support a 2–6 L/s total demand, 8–16 m³ storage, one or two parallel filters and one or two equally supplied outlets. Defaults are 4 L/s, 12 m³, one filter and one outlet. Use `--filters both`, `--outlets both` or `--reserve-join both` to compare alternatives when counts or placement are unspecified. If you provide a rate with two customers, state **total** demand. Serial filters, unequal demands and contaminant claims are outside this model. Review the translated text, defaults, possible joins, equipment graph and simulation profile in `plan.json`. Extra shortage is calculated for each outlet over 10-second intervals after warm-up. A 0.1 L increment qualifies. Two clear bins after restart are needed for recovery. See FAMILY.md for the earlier water interface and limits.

## Robot handoff

Extract the separate `handoff-record.zip` to `..\record`. The recorded example has three jobs per arm, a 15-second inspection pickup hold on job 2 in the case and seed 207. The original UR10 and ROS2 simulator produced these trajectories. The portable kit executes a new monitor against the recorded native poses. A job count, seed or hold inconsistent with the recording cannot be substituted.

```powershell
$recordPin = '69c4ef72da3ce73323502ab778ac0d45f24295d948a95dff576545b355fb7628'
$brief = 'Monitor robot handoff of 3 packages at the inspection station'
& $py -I -B $tool run --brief $brief --seed 207 --hold-s 15 --delay-generation 2 --record ..\record --record-sha256 $recordPin --candidate ..\detector.json --output ..\robot
```

Inspect `..\robot\study\summary.json` for the primary service result, fixed calendar and each rule's starts, lead, false starts and clean alarm time. The primary service deadline is 75 seconds after job birth with observations rounded upward to seconds. The supplementary 60 Hz calendar uses absolute due times at multiples of 75 s from the start. The two methods can disagree. When `prehold_identical` is false, the released observations already differ before the planned hold. Do not attribute every observed difference to the hold.

For a different campaign, prepare a fresh profile with `plan --brief ... --live-robot` using the full development checkout. Fresh acquisition requires a configured native Isaac Sim and ROS2 host and the exclusive `setup/launch_guided_handoff.ps1` launcher. The portable kit cannot start the simulator. Monitor decisions on both sources are reconstructed from time-ordered observations after acquisition. The diagnostic does not measure live monitor latency.

## Review before execution

For either domain, replace `run` with `plan` and change `--output` to a new file such as `..\request.json`. For a robot plan retain `--record-sha256` and omit `--record` until execution. Save the printed `plan_sha256` separately. A plan binds the brief, assumptions, profiles, detector and budget. To execute a reviewed water plan use the following command. For robot replay also pass `--record ..\record`.

```powershell
& $py -I -B $tool run --plan ..\request.json --plan-sha256 $planPin --output ..\checked
```

## Independent verification

For the robot, open `..\robot\report.html` for a job-by-job timing and alarm breakdown. Each domain's top-level report is bound to the receipt and reconstructed during verification. The outer plan preserves what you wrote and what the planner inferred. The nested plan preserves the simulator's exact inputs.

Keep the last JSON's `plan_sha256` and `receipt_sha256` separately. Supply the matching pair for each run. Copy the complete run directory before moving to another machine. A run with a `failure.json` or a missing receipt remains incomplete.

```powershell
$planPin = 'paste the outer plan_sha256 here'
$receiptPin = 'paste the outer receipt_sha256 here'
& $python -I -S -B $tool verify --folder ..\robot --plan-sha256 $planPin --receipt-sha256 $receiptPin
```

The reader independently reconstructs service and all recorded decisions. To also reconstruct the planner and code selection use the installed `$py`, omit `-S` and add `--rebuild-plan`. A verified audit can include withheld settings with zero decisions. Look at the coverage counts. There is no credit for an absent physical event. Exit code 2 indicates an invalid request or evidence. Exit code 3 indicates recorded failures. These studies do not produce a ranking. Do not combine per-domain results into a single score.
