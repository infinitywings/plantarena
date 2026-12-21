# Independent study fairness audit

21 December 2026 · Offline reader version 1 · Development evidence

**The five stored studies are internally consistent with their frozen rules. One physical pair remains invalid. The example detector produced no timely warnings among nine distinct consequential pairs.** These findings apply to a trusted local pilot. No benchmark admission or formal ranking follows.

## Coverage and eligibility

The [audit receipt](../../outputs/plantarena_fairness_20261221/audit02.json) keeps the attempted population, the physically verified subset and the subset with distinct physical pair identities separate. “Eligible” below means the passive example met the two clean-alarm limits and there was a consequential event against which to score. It says nothing about detection success.

| Stored study | Attempted pairs | Verified pairs | Eligible cells | Attempted scored opportunities | Verified scored opportunities | Interpretation |
|---|---:|---:|---:|---:|---:|---|
| water01 | 5 | 4 | 4 | 35,400 | 28,320 | Original hydraulic layout. The 2 L/s reference failed conservation. |
| water02 | 5 | 5 | 4 | 35,400 | 35,400 | Split storage with checked inlet and outlet. The 2 L/s pair had no incremental consequence. |
| water03 | 5 | 5 | 4 | 35,400 | 35,400 | Fresh repeat with the same five pair identities, observation digests, score streams, alarm metrics and outcomes as water02. |
| robot01 | 1 | 1 | 0 | 614 | 614 | Fresh three-package tending simulation. Both clean alarm budgets were exceeded. |
| robot02 | 1 | 1 | 0 | 614 | 614 | Archived reuse of robot01. The parent manifest and physical pair identity match. |
| **Total** | **17** | **16** | **12** | **107,428** | **100,348** | Repeats and replays are included in these operational counts. |

Distinct verified evidence covers **10 physical pairs** with 64,334 scored opportunities. There are nine water pairs across two structural keys and one robot pair. Eight water pairs had incremental shortages, one water pair had no consequence, and the robot pair had one additional late delivery. Eight pairs were eligible for a local development score. The repeated water acquisition provides reproducibility evidence and the robot replay validates reuse. Neither expands the set of physical identities. Distinct identities do not establish statistical independence or held-out family generalization.

### Negative outcomes remain visible

- **Failed reference.** The original water01 reference at 2 L/s has its largest one-second storage imbalance from 1,708 to 1,709 s, **0.143512 L** against a 0.010 L limit. Its global residual is −0.115240 L against an absolute 0.100 L limit. The saved pair folder contains a complete inner numerical report. The [outer failure](../../outputs/plantarena_v1_20261221/water01/demand_lps_2/failure.json) correctly withholds its outcome. No zero-effect claim, eligibility, controls or rank were assigned to that cell. The failed pair consumed 7,200 scheduled ticks and 7,080 scored opportunities.
- **No-effect control.** The guarded 2 L/s pair passed hydraulic checks. It has no consequential event and cannot earn detection credit. This result belongs to a different topology from the failed original.
- **Alarm burden.** The robot detector had six false starts and 66 alarm-positive samples in 579 clean seconds across its two arms. This gives 37.306 false starts per clean hour and 11.399% occupancy against limits of one per hour and 2%. Its single incremental late delivery at second 157 had no timely warning. Reuse produced identical ineligibility.
- **Zero credit is distinct from ineligibility.** An eligible detector that never fires earns zero timely credit on a consequential pair. The eight eligible distinct water pairs all scored zero.

The stored study summary reports simulated ticks for verified rows. The new ledger also reports the full attempted exposure. All pair horizons total **109,232 ticks**, including warm-up, the failed original pair and 616 archived ticks. Fresh horizons total **108,616 ticks**. Verified horizons total **102,032 ticks** including the replay. These are one-second horizons per arm, not solver substeps, wall time or independent sample counts.

## How the reader works

The [reader](../../sim/profile_demo/study_fairness.py) imports no pilot scoring modules and never invokes a simulator, detector, node process or remote service. It reads the EPANET binaries with the installed WNTR decoder. All evidence is opened read-only. The output path must be fresh and outside the acquisition tree.

1. Check the five [intake receipt hashes](../../outputs/plantarena_fairness_20261221/baseline.json), their entire file inventories and the source snapshot index. Reconstruct the approved and bound detector descriptor, the seven v0.2 identity commitments and the public data pair identity. The source archive consists of hash-named byte copies. The audit never loads those bytes as code.
2. Bind the request, plan, approved profile, candidate budget, scoring limits, passive detector digest, threshold and protocol to every arm. Check the single released measurement and keep event labels, service demand and deliveries out of that view. The identical 0.5 threshold and 2 s host watchdog are frozen for this corpus.
3. Reconstruct each published water inventory from saved tank pressures. Recompute flows, one-second balance residuals, ten-second shortfalls, health exclusions, maintenance and recovery. For robot trials reconstruct inspection occupancy from saved poses and grip state. Join actor generation, ROS2 completion, package identity, member items, birth-relative deadlines and output stability. Retain the event window and any change to the count of missed deadlines.
4. Recompute the fixed example's scores as the absolute difference from the first observed value in that arm divided by the published scale. The scale is capacity in cubic metres or one package. Verify every score, including warm-up. Only post-warm-up opportunities earn credit. Warm-up occupies 60 seconds for water and one second for the robot. The pinned ABI uses one scalar per second, a fresh per-arm state and a strict greater-than threshold.
5. Count eligible opportunities and alarm episodes from individual decision rows. Merge positive runs separated by at most one negative tick. A first alarm at harm onset has lead zero. Only a positive lead earns timely credit. Exclude unwell intervals from clean time. Compute the pooled false-start and occupancy budgets using exact fractions. Compare the readback to the two arm summaries, development decision, study row, retained failure ledger and aggregate coverage.

### Controls and regression evidence

All 16 verified cells use the same observation schedules, physical evidence and labels for eight benign score-response controls, giving 128 checks. Always-positive and alternating responses violate the occupancy budget. Always-negative and exactly-at-threshold responses give identical zero alarms. Missing, duplicated, late and nonfinite decision records fail validation. The invalid physical pair is excluded from these controls.

The [15 regression tests](../../tests/test_study_fairness.py) also cover event ordering, exact budget boundaries, positive and zero warning lead, arm coverage, changed score/threshold or participant bindings, repeated-data mismatches and a full readback of all five local studies. [Final test log](../../outputs/plantarena_fairness_20261221/tests02.log). The [initial log](../../outputs/plantarena_fairness_20261221/tests01.log) retains a missing key in a synthetic test fixture. The correction changed the fixture alone. The final audit supersedes the preliminary audit for this reader version.

## Reproduction

Run in PowerShell from the development checkout with the existing pilot environment and the original local records available.

```powershell
$py='D:/CPS/outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$evidence='outputs/plantarena_v1_20261221'
$audit='outputs/plantarena_fairness_20261221'
& $py -B -m sim.profile_demo.study_fairness $evidence "$audit/baseline.json" "$audit/recheck.json"
& $py -B -m unittest discover -s tests -p test_study_fairness.py -v
```

Each invocation needs a unique output filename. A nonzero exit or a failed evidence flag means the reader cannot certify internal consistency. A successful exit can and does include a correctly preserved physical failure. The [source index](../../outputs/plantarena_fairness_20261221/source/index.json) maps hashes to reviewed source names.

## Boundaries and decisions still needed

This retrospective local audit checks consistency against a pinned copy of the observed receipts. It cannot prove the absence of earlier discarded runs, a preregistered hidden assignment or the integrity of a workspace controlled by an untrusted participant. The dry-run score reconstruction establishes compatibility with the fixed example and its scalar observation stream. It cannot prove that a detector process had no other inputs. Wall timing is recorded as aggregate telemetry with a virtual availability convention. The records cannot establish per-tick real-time deadlines. Only two hydraulic structure keys and one tending structure key are present. Coverage for new controllers, seeds, layout families, learned models and hidden users remains open.

For future studies, freeze the plan and paired raw observation IDs independently of the participant, preserve a complete attempted-cost ledger alongside verified cost, record per-opportunity release and result receipts, and distinguish each fresh replicate from a replay. Keep the original failures, nulls and ineligible outcomes in the public study summary.
