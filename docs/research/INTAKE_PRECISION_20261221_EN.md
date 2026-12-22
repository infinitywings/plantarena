# Reviewed decimal demand for water delivery

21 December 2026 · Checkout only · [Acceptance evidence](../evidence/plantarena-controller-20261221/decimal/acceptance.json)

A user can now specify a constant customer demand of **3.97 L/s**, **0.00397 m³/s** or **14.292 m³/h** and obtain the same hydraulic configuration. All three descriptions and a fourth run with the command-line option produced identical EPANET inputs, hydraulic binaries, observation streams, physical outcomes and alarm counts. Their reviewed plans retain the original wording or option.

## Run a study

Use the Python 3.12 pilot environment with WNTR 1.3.2 and a Node 22+ executable. The commands assume the repository root, a fresh output directory and Node 22+ first on the search path. Set `PLANTARENA_NODE` explicitly if the default executable is older. Use a trusted local Python detector that implements the [passive detector interface](../../sim/profile_demo/USER_GUIDE.md).

```powershell
$py = 'outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$env:PLANTARENA_NODE = (Get-Command node.exe -ErrorAction Stop).Source
& $env:PLANTARENA_NODE --version
$dir = 'outputs/reviewed_decimal_example'
$brief = 'Monitor water delivery from a 10,000 L tank with demand 14.292 m3/h'

& $py -B -m sim.profile_demo.intake_precision plan --brief $brief --layout level-guard --output "$dir/plan.json"
& $py -B -m sim.profile_demo.intake_precision evaluate --plan "$dir/plan.json" --detector sim/profile_demo/rolling_monitor.py --output "$dir/run"
$receipt = (Get-FileHash -Algorithm SHA256 "$dir/run/receipt.json").Hash
& $py -B -m sim.profile_demo.intake_precision verify "$dir/run" --receipt-sha256 $receipt
```

For direct execution, replace `--plan "$dir/plan.json"` with `--brief $brief --layout level-guard`. The full intake is retained under `run/intake.json`. Without an explicit service boundary, a brief such as “Check anomaly detection for a water pump with 3.97 L/s customer demand” prompts for clarification. Add `--service delivery` to confirm evaluation of supply shortfall. Select `--alternatives` to vary unspecified settings one at a time. The known demand remains fixed when testing other tank sizes. Keep the receipt digest separately for later verification.

This is an opt-in source entry point. The original [dev3 intake](INTAKE_V1_20261221_EN.md), robot path and installed packages retain their earlier contracts. The v2 plan is specific to the new command. Its candidates are stored in the top-level `candidates` array. Only the water delivery service has this decimal implementation.

## Why the conversion matters

The earlier validator divided a binary floating-point litre value by 1,000 and multiplied back to rebuild the profile. For 3.97 L/s this yields 0.0039700000000000004 m³/s and then 3.9700000000000006 L/s. The old intake declined the measurement to prevent conflicting identities. Among 4,001 rates from 2 to 6 L/s in 0.001 L/s steps, 45 failed that equality. Starting from a binary SI number and testing the inverse equality would fail on 92 rates. This grid is an arithmetic test.

The [new planner](../../sim/profile_demo/intake_precision.py) reads complete flow tokens using exact rational arithmetic. It handles L and m³ per second, minute or hour and selected Chinese unit spellings. A capacity in litres remains a separate storage quantity. Within the 2–6 L/s envelope, WNTR writes 11 significant digits for junction demand. The planner requires an exact multiple of 0.0000000001 L/s and retains canonical ASCII strings for both units. It converts the SI string once for the numerical profile. The hydraulic solver and instruments still use their own numerical precision.

The [quantity reader](../../sim/profile_demo/intake_precision_review.py) checks the declared tokens through a separate conversion to litres per hour. It reads decimal literals from the plan and executed profiles, the two INP files, 7,200 one-second boundary rows and 3,600 judge intervals for each pair. It rejects an altered demand even when the changed JSON token would parse to the same binary float. It also checks the LPS unit, unique customer, demand multiplier and absence of overrides. Existing physical readers and the independent fairness reader recompute conservation, service shortfall, alarm timing, exposure and eligibility. No detector runs during verification.

Conflicting rates, ranges, ambiguous equipment ratings and unsupported precision trigger clarification or refusal. For example, 14.293 m³/h produces a repeating decimal in L/s. The intake preserves the question and leaves the rate unresolved. A user may provide a measured value with supported precision. Approximate language, pump ratings and chemical-quality claims remain outside this bounded grammar.

## Measured results

The [frozen cases](../evidence/plantarena-controller-20261221/decimal/acceptance.json) cover 10 reviewed plans on one Windows host, 12 freshly acquired matched pairs, 84,960 scored decisions and **nine distinct native pairs**. The four equivalent runs contribute one distinct pair. A normal control and a near-lower-bound case had no incremental shortfall. Neither earned detection credit. All seven distinct consequential pairs were eligible and had a timely alarm from the same unmodified rolling monitor.

| Layout and case | Tank m³ | Demand L/s | Extra unmet L | First excess s |
| --- | ---: | ---: | ---: | ---: |
| Guarded, four equivalent inputs | 10 | 3.97 | 165.076 | 1,270 |
| Guarded, smaller capacity | 8 | 3.99 | 213.424 | 1,090 |
| Guarded, default capacity | 12 | 3.99 | 128.978 | 1,440 |
| Guarded, larger capacity | 16 | 3.99 | 54.516 | 1,790 |
| Original shared storage pipe | 10 | 3.911 | 154.359 | 1,290 |
| Guarded, near lower bound | 10 | 2.0000000001 | 0 | None |
| Guarded, near upper bound | 10 | 5.9999999999 | 822.168 | 850 |
| Guarded, compatibility check | 10 | 4 | 170.642 | 1,260 |
| Guarded, normal control | 10 | 3.97 | 0 | None |

The one-hour simulations use a 60 s warmup. The scheduled standby test spans seconds 360–1,800. The judge aggregates demand and delivered flow in ten-second blocks before taking the positive shortfall. First excess is the first block whose additional shortfall reaches 0.1 L. At 3.99 L/s, changing only the assumed tank size shifted the first consequential block by 700 s. Unspecified storage can change the estimated consequence even when the alarm is timely in every case.

The additional dev3 run at 4 L/s matched the v2 native pair, physical results, decisions and eligibility. Its receipt is separate from the 12 v2 acquisitions. The nine-plan exploratory run and the earlier single probe are also excluded from coverage. The measured v2 suite took approximately 55 seconds across the 10 invocations including planning and local readback. This host-specific time includes concurrent test activity.

## Validation and retained failures

Both suites passed 11 tests with fresh EPANET execution enabled. [New tests](../../tests/test_intake_precision.py) cover precise numeric endpoints, SI and litre conversions, conflicting or unrepresentable declarations, retained failures and modified native records. [Historical tests](../../tests/test_study_intake.py) still expect the older intake to reject its known non-round-tripping values. The final evidence used Python 3.12.13, Node 24.22.3, WNTR 1.3.2 and EPANET 2.2. The initial exploratory suite used Node 20.2.0. Repeated cases agreed on native pair identifiers, design identities, outcomes, alarm counts and eligibility.

Two original test failures remain in `outputs/plantarena_decimal_20261221/suite01/source/initial-failures.log`. One prompt explicitly labelled the customer demand after “pump with” and was rejected as an equipment rating. The parser now distinguishes that form. The first adversarial JSON test used a decimal change large enough to produce a different float. The corrected test uses a smaller change that preserves the float and still fails the exact audit. Initial sources are retained alongside the log.

```powershell
$env:PLANTARENA_PRECISION_NATIVE = '1'
& $py -B -m unittest discover -s tests -p test_intake_precision.py -v
& $py -B -m unittest discover -s tests -p test_study_intake.py -v
& $py -B tests/test_intake_precision_evidence.py --output "$dir/acceptance-recheck.json"
```

The [last command](../../tests/test_intake_precision_evidence.py) requires the acquisition host's raw `suite01` and `suite02` directories under `outputs/plantarena_decimal_20261221`. It recomputes the compact evidence from the saved records and checks the old 4 L/s control. The compact receipt SHA-256 is `4407a18379f24bfbb8fbdf653df561e63c3ca23ddcbb6bcd71e70f13b18fe00c`. Source and test hashes are recorded there. No comparison supports general language understanding, calibration to an actual plant, isolated submissions or a formal ranking.
