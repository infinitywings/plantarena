# Restored service and alarm persistence in PlantArena

22 December 2026 · Native follow-up with an automated first-use trial · Development evidence

**A longer recording can make an unchanged detector look better.** In case 009, the guest alarm occupied the same 267 clear seconds after delivery returned at 3,030 s. With both arms pooled, the clear-time denominator grew from 4,410 to 26,010 s. Occupancy fell from 6.05% to 1.03% and crossed the original eligibility threshold. A fixed five-minute observation after recovery still shows 267 alarm seconds. Report both measurements.

[Explore all 24 pairs](../evidence/plantarena-duration-20261222/revised/study.html) · [Try the revised source kit](../evidence/plantarena-duration-20261222/revised/PlantArena-duration-source.zip) · [Read the user guide](../../distribution/plantarena-local/duration/START_HERE.md) · [Open the new user's report](../evidence/plantarena-duration-20261222/revised/report.html)

## What changed when the observation period grew

The [original comparison](ELEVATED_DELIVERY_20261222_EN.md) left 11 pairs unresolved at one hour. After inspecting those observations and the reduced model, we fixed a [native follow-up protocol](../../configs/design/elevated_native_duration_v1.json). All 24 primary layouts retained both arms. Only the solver duration changed. The original episodes, detector rules and one-hour eligibility remain intact. The three earlier reverse repeats are outside this denominator.

| Observed in the same 24 pairs | 1 hour | 2 hours | 4 hours |
|---|---:|---:|---:|
| Incremental shortage cleared | 13 | 23 | 24 |
| Absolute standby shortage cleared | 13 | 23 | 23 |
| Full 300 s of adequate service in both arms after incremental clearance | 9 | 23 | 23 |
| Original guest rule eligible and early | 11 | 7 | 8 |
| Inventory rule eligible and early | 9 | 6 | 6 |

The windows are nested. Counting them as independent replicates would overstate the evidence. Four one-hour recoveries lacked the additional 300 s. Their alarm burden remained unobserved. All 23 complete four-hour windows covered the same 6,900 seconds for every detector. The earlier guest occupied 5,665 of those seconds and exceeded six seconds in 22 windows. The inventory rule occupied 5,300 s and exceeded six seconds in 21. The rolling rule occupied none, yet stayed silent through 52,427 of 70,180 seconds of incremental shortage. No single count captures both effects.

Case 015 shows a different problem. The shared main supplies 5 L/s from a 10 m³ tank. The uninterrupted reference also fell short after 6,530 s. Differential clearance started at 10,670 s, but the standby arm never met absolute clearance. In the final ten seconds the two shortages were 0.19445 L and 0.21016 L respectively. Both exceed 0.1 L. The 300 s alarm observation is unavailable, and a value of zero would be misleading.

## Measurement and checks

The original control schedule places the pump on standby during [360, 1,800) s. Meter readings define one-second intervals. Integrate ten consecutive seconds per outlet and clip unmet demand separately before summing. Exclude the 60 s warm-up. Absolute and incremental clearance require two consecutive intervals below 0.1 L after restart. A reported clearance timestamp denotes the start of the dwell. Confirmation arrives 20 s later. The [judge](../../sim/profile_demo/service_recovery.py) retains relapses, impaired reference duration and the reason for every missing follow-up.

All 48 arms reproduced their original 3,601 binary periods and corresponding direct CSV observations byte for byte. The [physical reader](../../sim/profile_demo/gravity_duration_physics.py) checked hydraulic balance, energy, duty and head laws through 14,400 s. Peak absolute global volume residual was 2.473 × 10⁻⁵ m³ rounded up. The [second reader](../../sim/profile_demo/gravity_duration_witness.py) independently derived binary and direct shortfalls, with no threshold discrepancies over 34,416 compared intervals. Maximum disagreement between the two exports was below 0.000006 L per interval. Both exports originate in the same solver.

Against the separate continuous model, no onset, clearance, relapse, reference impairment or follow-up classification changed. Maximum difference in integrated additional shortage was 0.20516 L, under the declared 0.5 L screen. These are internal consistency checks on the specified hydraulics. No field observations were used.

Six rules received the same allowed one-second tank readings and a fresh state per arm. Each had 300 wall seconds per pair, no model calls and no feedback. The [stored decisions](../evidence/plantarena-duration-20261222/review01.zip) include 4,129,920 scored seconds and exclude overlap double counting. Summed acquisition timers were 18.10 s and summed rule-worker timers were 36.68 s on this host. These timers exclude planning, physical review, archival and secondary reconstruction. No official ranking was computed.

## What a new user encountered

A [first packaged run](../evidence/plantarena-duration-20261222/original/trial.html) used two taps at 258 L/min, a default 12 m³ tank and a supplied example rule. It matched checkout execution across 44 hydraulic and decision files. The separate [automated guest](../evidence/plantarena-duration-20261222/guest/guest.md) saw the guide, preinstalled runtime, local engine and a different incomplete brief. It wrote its [own rule](../evidence/plantarena-duration-20261222/guest/detector.json) before execution.

> 我只有一座14立方米的高位水箱，两个用水点，总需求每秒4.6升。如何监测供水异常？我不确定两个用水点之间的管路怎么接。

The [first](../evidence/plantarena-duration-20261222/guest/plan.out) and [second](../evidence/plantarena-duration-20261222/guest/plan2.out) calls rejected a second reference to the same two taps. The [third](../evidence/plantarena-duration-20261222/guest/plan3.out) rejected explicit routing uncertainty. The guest removed the last sentence and used the alternatives flag to obtain the [original result](../evidence/plantarena-duration-20261222/guest/result.zip). One absolute package path in the archived warning was redacted. Original logs remain local. The guest had preinstalled dependencies and ran on the same machine. This was an automated development exercise.

The [revised intake](../../sim/profile_demo/layout_request.py) preserves the entire request, the normalized routing clause, its offsets, and the effective parser input. For recognized final routing questions with two clearly stated outlets it compares both layouts automatically. Contradictory counts, explicit route conflicts and unsupported requirements remain subject to rejection. The [approved plan](../evidence/plantarena-duration-20261222/revised/approved.json) came from the original text with no manual edits or alternatives flag. The research team reran the same detector. Both offline review and optional plan regeneration passed. The [comparison](../evidence/plantarena-duration-20261222/revised/comparison.json) covers all 44 model input, binary, outlet and decision files plus both complete result rows.

| Same guest rule | Separate branches | Shared main |
|---|---:|---:|
| First alarm | 375 s | 375 s |
| Shortage onset | 1,130 s | 830 s |
| Additional loss over four hours | 388.82 L | 807.44 L |
| Start of absolute clearance | 4,280 s | 6,200 s |
| Alarm seconds in the 300 s follow-up | 300 | 0 |
| Shortage seconds without alarm | 0 | 1,535 |

Both layouts had an eligible early warning at one hour. Separate branches subsequently showed 732 s of alarm after clearance. On the shared main, the alarm cleared 1,535 s before supply returned. Unknown routing can alter the interpretation of the same rule even when the first alarm is identical.

## Reproduce the checks

For the new-user trial, extract the [revised kit](../evidence/plantarena-duration-20261222/revised/PlantArena-duration-source.zip) and [experiment](../evidence/plantarena-duration-20261222/revised/retry.zip) as sibling folders named `clean` and `study`. From `clean`, CPython 3.12 can verify the experiment without a solver installation. The source ZIP SHA-256 is `7db223beeff97c66be3d327f63775c08ca3ecd6c569f68d4365e847520a73cd4`.

```powershell
python -I -S -B setup/evaluate_service.py recovery --verify ../study --receipt-sha256 0d7e8e718a83514188ae9261d6cb866b29449cf534bb6061f5338f0dafcf2c6b
```

For the full fixed comparison, use the repository root and a fresh temporary directory. It uses the earlier primary archive and independent projections from the checkout.

```powershell
$p = 'docs/evidence/plantarena-duration-20261222'
$d = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
Expand-Archive -LiteralPath "$p/raw-part-1.zip" -DestinationPath "$d/raw"
Expand-Archive -LiteralPath "$p/raw-part-2.zip" -DestinationPath "$d/raw"
Expand-Archive -LiteralPath "$p/review01.zip" -DestinationPath "$d/review"
$native = 'e344e3bf48c0bfd5c18db6e1b386b4117225bd4f5289ea010df359187f8da31a'
$review = '2552d98809bcf7849f548065699f6c639fcc1b85d2eb2c3ac5bb23315ae0765d'
python -I -S -B setup/observe_duration.py verify "$d/raw" $native "$d/review" $review
```

The [summary](../evidence/plantarena-duration-20261222/summary.json) and [source digests](../evidence/plantarena-duration-20261222/protocol.json) provide the review trail. Keep one-hour outcomes and the matched follow-up separate in future work. Freeze the role of each measure before testing another family. Additional physical domains, independent installations, unseen briefs and held-out users remain open.
