# Numerical admission for saved guarded water studies

21 December 2026 · Local read-only dev5 check · [Scheduled study](../evidence/plantarena-controller-20261221/guard01/scheduled01.json) · [Clean control](../evidence/plantarena-controller-20261221/guard01/clean01.json) · [Rejected receipt](../evidence/plantarena-controller-20261221/guard01/wrong_receipt01.json)

**All three scheduled guest pairs are withheld from physical comparison.** The original detector and judge results reproduced. The saved customer flow disagreed with the configured pressure-dependent demand law at 937 of 21,240 scored seconds across both arms of the three pairs. All three reference arms were within tolerance. The [returning guest's](DEV5_RETURNING_GUEST_20261221_EN.md) clean control also passed the numerical check, with zero violations in 21,240 scored seconds and no incremental service events. Event recall remains undefined.

## What changed

The [admission reader](../../setup/check_guarded_demand.py) is an opt-in checkout tool for saved evidence. It does not modify the installed wheel, the guest's studies, the simulator, the original score or any measured flow. A verified detector report and a numerical-law verdict answer different questions.

- **Verified original** means the trusted input pin matched, the saved plan reproduced and the original backend and fairness checks independently reproduced the report. The output embeds that report unchanged as original_detector_report and records the SHA-256 of its original file.
- **Withheld** means at least one scored sample in either hydraulic arm exceeded the configured absolute residual limit. The unaltered detector report can remain useful for reproducing software behavior. Its historical eligibility flag cannot override this decision.
- **Within tolerance** means both arms passed this one diagnostic. Other physical checks and external validation are still required. No physical comparison or rank is generated here. When no incremental event exists, event recall remains null and the original NO_EVENTS reason is retained.
- **Invalid evidence** means a pin, scope, measurement, profile, dependency or readback check failed. This result cannot count as a clean run.

## Scope and measurement

The reader is restricted to plantarena.intake.water.v3, the pinned dev5 sources, schema 0.2.1, the checked single-tank water.epanet_level_guard@0.3.0 adapter, the original Windows EPANET 2.2 engine digest and WNTR 1.3.2. It requires an independently supplied outer receipt hash, validates the actual file inventory and pair manifests, reproduces each approved profile and checks the detector binding. The independent decimal reader checks the exact user quantity in the profile, each native input, both CSV ledgers and every required judge interval.

The numerical check runs before historical physical and alarm readback. It reads each original hydraulic.bin as a little-endian EPANET time series. The checks include node and link identities, directed incidence, tank capacity, unit flags, warning status, pump schedule, customer head and measured supply through the outlet. Reports cover all 3,601 endpoints. The 60-second warmup and the final right endpoint are excluded from the numerical decision. The scored interval is [60, 3600) at one second per sample.

The original input specifies pressure-dependent demand with minimum pressure 0 m, required pressure 8 m and exponent 0.5. For each scored tick the reader calculates

```text
expected_m3_s = request_m3_s * sqrt(clamp(customer_pressure_m / 8, 0, 1))
residual_m3_s = abs(customer_delivery_L_s / 1000 - expected_m3_s)
```

A residual **strictly greater than 0.000001 m³/s** (0.001 L/s) withholds the pair. Equality passes. This threshold follows the [previous diagnostic](../evidence/plantarena-controller-20261221/structure/freeze.json). It is a local numerical screen. It has no claim to represent an empirical flowmeter uncertainty or an industrial safety limit. The pressure-law calculation never substitutes for the recorded delivery in scoring.

## Recorded failures

All violating intervals below are half-open. The three guarded completions used a fixed demand of 3.97 L/s. The original reports recorded one timely alarm in each scheduled case. Neither alarm timing nor conservation alone resolves the pressure-law disagreement.

| Capacity | Scored case interval outside tolerance | Seconds | Peak time | Peak absolute difference |
| --- | --- | ---: | ---: | ---: |
| 8 m³ | [890, 1099) | 209 | 1098 s | 0.105228 L/s |
| 12 m³ | [1138, 1452) | 314 | 1451 s | 0.105278 L/s |
| 16 m³ | [1386, 1800) | 414 | 1799 s | 0.104171 L/s |

At second 1451 in the 12 m³ case the binary reports 7.581328 m of pressure and 3.970000 L/s of delivery. The configured law implies 3.864721 L/s. Each output includes the largest discrepancy with its native timestamp, pressure, measured rate, formula prediction and run of affected seconds. These findings alone do not diagnose solver behavior or establish a corrected shortage.

## Recheck

The [guest inventory](../evidence/plantarena-controller-20261221/guest_dev5/GUEST-SHA256SUMS) supplies both external study pins. Use the original local archives and the Python pilot environment. Save new output files outside the evidence directories.

```powershell
$py = 'outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$guest = 'outputs/plantarena_dev5_guest_20261221'
$check = 'setup/check_guarded_demand.py'
& $py -I -B $check "$guest/study2" --receipt-sha256 998d82748bd5fcbe310c598bab9f3c967a109b5bb06229f9e8ba48b81b97ba29 --output outputs/scheduled_recheck.json
& $py -I -B $check "$guest/clean" --receipt-sha256 b686b5ab920a7181c2a45fff5f90c2229144078bb3285d9f528dcff421ef4642 --output outputs/clean_recheck.json
& $py -I -B tests/test_guarded_demand.py
```

The expected command exit codes are 5 for the scheduled study and 0 for the clean control. An invalid pin exits 2. The [12 tests](../../tests/test_guarded_demand.py) passed with the original guest evidence. They include exact-threshold equality, a single representable increment above the threshold, missing and reordered ticks, sign errors, wrong native arm or version, modified pressure settings, native warnings, invalid receipts, read-only behavior and comparison of regenerated reports with the archived outputs. No detector, Node process or simulator was launched.

| Output | SHA-256 |
| --- | --- |
| Scheduled | 089785b61cccd91f25faa50975543d7f15c4764ae36add8417ce632fab32c022 |
| Clean | 590374ae0b45d83f758012bd33dcf62dae69c5bf98aa295eef6654c86ae549ec |
| Rejected mismatched external receipt | ab008e62b8714aea68dec099699b471714ca564fe0dfe4d0cf61983e8b7f573f |
