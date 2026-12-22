# PlantArena | Water service and alarm recovery

Use this local development kit to ask whether a detector gives early warning and clears after supply actually recovers. The recovery command is for elevated water delivery. The same entry point also accepts the earlier water and recorded robot workflows described in GRAVITY.md and GUIDE.md. Only water quantity is modeled in the extended study.

## Read an existing experiment

Run PowerShell in the extracted source directory. CPython 3.12 and its standard library suffice for an offline review. Unpack the separate experiment in a sibling directory. Put your externally saved receipt and folder in the first two variables.

```powershell
$receipt = 'paste the 64-character receipt_sha256 printed when the study finished'
$folder = '../result'
python -I -S -B setup/evaluate_service.py recovery --verify $folder --receipt-sha256 $receipt
```

The check authenticates the folder against your supplied digest, reads the EPANET binary and direct outlet observations, reconstructs delivery and pressure checks, solves an independent continuous model and recomputes every alarm. It launches neither the original simulator nor a submitted program. The original language and schema check requires the optional installed environment. Use that interpreter with `-I -B` and add `--rebuild-plan`.

The one-hour study under `primary/` has its own receipt. Use the **outer** receipt for recovery. A receipt supplied by an untrusted party without a separate reference cannot establish provenance.

## Generate a study

New acquisition requires Windows x64, a CPython 3.12 x64 environment with the pinned dependencies and the separate reviewed EPANET 2.3 diagnostic library. Follow the installation instructions in GRAVITY.md. Set the interpreter and library below to local absolute paths. The source kit excludes the DLL and wheels. Use new output folders for each run.

```powershell
$py = '../env/Scripts/python.exe'
$env:PLANTARENA_EPANET23_DLL = (Resolve-Path '../engine/epanet23-local-demand.dll').Path
$tool = 'setup/evaluate_service.py'
$brief = 'Monitor water delivery from an elevated tank to two taps. Total demand is 258 L/min.'
Copy-Item -LiteralPath example.json -Destination ../my-rule.json
& $py -I -B $tool recovery --brief $brief --alternatives --candidate ../my-rule.json --output ../result
```

You can edit `../my-rule.json` before running. Keep both rule keys, including the inactive robot expression. The only water reading is stored volume sampled once per second. `drop_fraction` tests whether the decrease since `lag` seconds ago is greater than the specified fraction of tank capacity. `below_fraction` tests the current volume against a fraction of capacity. Combine expressions with `any` or `all`. See GUIDE.md for the grammar. Exact copies of built-in controls are refused. Detector code, hidden states and actuator access are outside this interface.

If you prefer to review before execution, prepare the same plan with the following commands. Save the printed plan hash separately. Inspect `primary.panels[0]` for assumptions, topology, quantities and profiles. Inspect `extension.intake.original` for your exact request and `extension.intake.effective` for what reached the equipment parser. The approved plan fixes both the initial hour and the four-hour extension before any solver call.

```powershell
& $py -I -B $tool plan --brief $brief --alternatives --candidate ../my-rule.json --output ../plan.json
$approved = 'paste plan_sha256'
& $py -I -B $tool recovery --plan ../plan.json --plan-sha256 $approved --output ../reviewed
```

Total demand must be between 3.75 and 5 L/s, exactly representable with at most six decimal places in L/s. A total for two outlets is split equally. Use a 10–16 m³ tank. The defaults are 4 L/s and 12 m³. With two outlets and unspecified routing, use `--alternatives` to generate separate branches and a shared main. If the brief explicitly ends with a recognized uncertainty such as “Pipe routing is unknown” or “我不确定两个用水点之间的管路怎么接。” the command compares both layouts automatically. Otherwise the default is separate branches. Describe an elevated tank and delivery explicitly. Requests about water quality, additional feed sources and asymmetric loads are unsupported.

Use `recovery` for the whole workflow, including verification. The earlier one-hour commands remain available from `setup/service_study.py`. A submitted JSON rule never receives the scenario label or customer delivery readings.

## Interpret the result

1. Read `report.html`. Check assumptions and the number of verified pairs. Expand a case to inspect its physical effect and alarm history. The pump runs continuously in the reference. The comparison places it on standby from 360 to 1,800 s. Each verified layout uses four fresh native arms totaling ten simulated hours. The first hour of each extended arm must reproduce its original counterpart exactly.
2. The one-, two- and four-hour observations overlap. Additional shortage compares both arms. Absolute clearance concerns the standby arm itself. The earliest reported clearance requires 20 s of evidence before it can be confirmed. If the reference also falls short, the difference can vanish while delivery stays inadequate.
3. A matched follow-up counts alarm seconds during 300 consecutive seconds of adequate delivery in both arms, beginning at incremental clearance. A missing or impaired window has no score. More than six active seconds is a descriptive 2% screen. The original eligibility calculation pools all clean time and remains visible alongside it. Review timely warnings, silent shortage time and post-recovery alarms together.
4. Save `receipt_sha256` from the final JSON line separately and repeat the offline review. Exit code 0 means all requested pairs were reconstructed or acquired, 2 signals an error and 3 means incomplete coverage. Retain partial folders and repeat into a fresh one. Disagreement with the independent projection appears separately in the case details.

The example uses a bounded hydraulic catalogue. It carries no claim about water quality, field accuracy, independent held-out performance or production ranking.
