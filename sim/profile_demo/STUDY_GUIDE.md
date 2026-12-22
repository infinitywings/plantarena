# PlantArena study entry point

For a first evaluation, start with the [intake guide](../../docs/research/INTAKE_V1_20261221_EN.md). The intake command keeps the original brief and parameter provenance, can run a reviewed plan verbatim and invokes a second evidence reader. The lower-level study commands below regenerate the plan.

Use this local development workflow to check how missing assumptions affect an evaluation. Run it with your own trusted Python detector. There is no external submission sandbox or formal leaderboard.

## First run

Use the [pilot environment and detector contract](USER_GUIDE.md). From the checkout on the development workstation, set these PowerShell variables.

```powershell
$py='D:/CPS/outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$env:PLANTARENA_NODE = (Get-Command node.exe -ErrorAction Stop).Source  # Select Node 22+ on PATH
$model='sim/profile_demo/example_user_detector.py'
$root='outputs/my_first_study'
```

For a different host, use Python 3.12 with the pinned [pilot dependencies](requirements-pilot.txt) and Node 22 or later on PATH. The Windows native robot adapter needs the separately configured Isaac Sim and ROS2 runtime. Use a fresh path for every run. Replace the example module with your own before interpreting detector performance.

### Review the assumptions

```powershell
$brief='Monitor water delivery from a pump, filter and clean water tank'
& $py -m sim.profile_demo.study plan --brief $brief --layout level-guard --alternatives --output "$root/plan.json"
```

A successful plan includes each profile, budget and assumption. An incomplete request such as “a treatment plant for anomaly detection” needs a service boundary. Use the same brief and add `--service delivery` for a quantity study. A quality request is unsupported. The available hydraulic models do not simulate treatment chemistry. Use `--brief-file` for a UTF-8 description. Intake is rule based and bounded. Review the generated graph before relying on it.

### Evaluate and verify

```powershell
& $py -m sim.profile_demo.study evaluate --brief $brief --layout level-guard --alternatives --detector $model --output "$root/water"
& $py -m sim.profile_demo.study verify "$root/water"
```

Evaluation regenerates the plan from the exact request and runs an independent reader automatically. The separate verify command repeats the check from the local evidence. The plan-only file is for inspection and is not executed. In an evaluate directory, inspect `plan.json`, `protocol.json`, `study.json` and each candidate's `readback.json`. The raw arm directories are under `<candidate>/pair`. A failed candidate has `failure.json` and stays in the denominator. Verification is designed for complete studies. Rejected intake writes only the plan.

The optional level-guard layout has a dedicated checked inlet and outlet. The inlet closes near 3.8 m and reopens below 3.5 m in a 4 m tank. The two thresholds are engineering assumptions. The original single-pipe layout is still available with `--layout original`. Never pool the two layouts as equivalent trials.

`--alternatives` changes one unknown at a time. The base uses 12 m³ capacity and 4 L/s demand. Unspecified capacity is tested at 8 and 16 m³, and unspecified demand at 2 and 6 L/s. Explicit values stay fixed. These are sensitivity bounds, not a probability distribution. A false `effect_stable` means some tested interpretations have a qualifying consequence and others do not. A null value means there is too little verified coverage. Inspect the physical outcome, clean alarm fraction, eligible cells and timely hits separately. A zero-effect arm earns no detection credit. Verified evidence can describe an ineligible detector.

### Robot handoff

```powershell
$brief='Check robot handoff of 3 packages at the inspection station'
& $py -m sim.profile_demo.study evaluate --brief $brief --delay-generation 2 --hold-s 13 --seed 201 --detector $model --output "$root/robot"
& $py -m sim.profile_demo.study verify "$root/robot"
```

This selects the live tending cell by default. Each handling job groups two input items. Specify a workload with `--jobs` or in packages in the brief. A new pair requires two native launches. For a cheaper detector check, add `--recorded-pair "$root/robot/base/pair"` to the same request and use a fresh output directory. Only a matching acquisition with intact raw files can be reused. Reuse is flagged as archived and cannot increase independent physical sample size. The tending cell is separate from the coupled S1 factory.

### Interpreting errors

| Exit | Meaning |
|---|---|
| 0 | Plan is ready or the specified evidence verified. Read detector eligibility separately. |
| 2 | Invalid invocation, failed verification or incompatible evidence. |
| 3 | Clarification required. |
| 4 | Unsupported request. |
| 5 | At least one attempted candidate failed. Preserve the directory. |

The same detector module, threshold, per-call timeout and scoped observation contract apply to all completions within a study. The underlying virtual deadline and wall time are distinct. Receipts detect local inconsistency. Their integrity assumes a trusted operator. A submitted Python module executes under your account and should be treated like any local program.
