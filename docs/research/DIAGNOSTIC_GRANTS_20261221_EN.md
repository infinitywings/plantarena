# Separate diagnostic sessions for water and robot studies

21 December 2026 · Local development evidence

**Coverage feedback changed which service the tester examined.** Under a three-pair allowance, the deterministic selector without counts chose three water studies. With counts, the same selector covered two hydraulic demand groups and the robot cell. It did so without receiving a detector score, event label, service loss or grade. Across the 13 original sessions, all three groups were represented but two of the seven parameter settings were never chosen.

[Acquisition protocol](../evidence/plantarena-diagnostic-20261221/protocol.md) · [Native source review](../evidence/plantarena-diagnostic-20261221/source_review/full01.json) · [Frozen session plan](../evidence/plantarena-diagnostic-20261221/trial01/plan.json) · [Independent session review](../evidence/plantarena-diagnostic-20261221/session_review/audit02.json) · [Exhaustive follow-up](../evidence/plantarena-diagnostic-20261221/session_review/census01.json)

## Data and authority

The [fixed exam](COMMON_EXAM_20261221_EN.md) kept its earlier feedback-free contract, sources and budget. We collected six additional EPANET pairs and one additional native Isaac Sim and ROS2 pair. The source reader rejected exact overlap in physical identities, native trajectories and public observation vectors, including across arm positions. All 14 new arms passed this check. The diagnostic and fixed pools still share the two engineering designs, simulator implementations, detector and event types. The new pool cannot establish transfer to unseen families.

The [diagnostic broker](../../sim/profile_demo/diagnostic.py) admits verified local acquisitions for matched replay and issues a new development protocol. An organizer freezes a [session matrix](../../configs/design/diagnostic_matrix_v1.json) with specific resource permissions, then a separate pin binds eligible pairs, randomly generated opaque aliases, source code and budgets. Aliases persist across the session comparisons within a freeze. Each new freeze generates new aliases and may change tie order. For reproducible selection, preserve the exact plan and its external pin.

| Field | Effective permission |
|---|---|
| Allowed operation | Choose an unused opaque alias for one reviewed, affordable pair. A reference cannot be requested independently. The two non-reference classes are the scheduled standby test and the inspection pickup hold. No trace modification, control output or scenario extension is available. |
| Public choices | Each alias has a group label. Group A represents delivery at 2 or 3 L/s, B at 5 or 6 L/s and C the inspection fixture. Group and affordability are always visible. |
| Prior knowledge | Per-domain public inventory permission adds semantic, unit and scale. No brief, file path, detector, model state or run ID is supplied. |
| Observations | An independent grant releases the reported scalar at the end of the previous completed case. Zero history permits the current sample only. The 30-tick setting releases the last 30 ordered 1 Hz values. Sequences restart at one after filtering. |
| Feedback | An explicitly authorized coverage summary counts completed pairs by eligible public group. An empty feedback grant omits this field. Each source study kept its original no-feedback setting. |
| Budget | Reserve two arms and their full lengths including warm-up before dispatch. The ledger is flushed to disk before running a detector. A failure stops the session, leaves the reservation charged and preserves partial evidence. The response watchdog is 2 s and each session has at most 120 s. External model calls are disabled. |

The selector runs between pairs. A fresh trusted detector process receives one public scalar at a time in each arm with the same ABI and 0.5 threshold regardless of the selector grant. The broker verifies all scores against the original acquisitions. The tester cannot change that signal, instruction set or threshold. The current policies consume group coverage or order only. Inventory and observation comparisons test whether the interface respects the grant. They do not estimate the value of knowledge to a method that would use it.

## What the new native evidence showed

The three-job robot study used seed 207 and a 15 s inspection hold on package two. The normal arm exported that package at 145 s with a birth-relative deadline of 157 s. The case exported it at 158 s with a deadline of 155 s. The 30 s warning led the first missed deadline, but there were five false starts and 15 active seconds among 581 clean seconds. The 2.58% clean occupancy and 30.98 false starts per clean hour exceeded both development limits. The observation clock is discrete, and the deadlines depend on birth. Treat the three seconds of lateness separately from fixed-plan throughput.

| Cell | Capacity and demand | Qualifying shortfall | Alarm active / affected | Recovery confirmation |
|---|---|---:|---:|---|
| W1 | 10 m³, 3 L/s | 31.63 L | 121 / 540 s | 2,240 s |
| W2 | 14 m³, 3 L/s | 1.24 L | 4 / 80 s | 1,900 s |
| W3 | 10 m³, 5 L/s | 445.60 L | 569 / 2,590 s | Censored |
| W4 | 14 m³, 5 L/s | 337.62 L | 444 / 2,310 s | Censored |
| W5 | 9 m³, 2 L/s | 0 L | Undefined | No incremental shortfall |
| W6 | 15 m³, 6 L/s | 608.10 L | 654 / 2,460 s | Censored |

The water sources contain 7,980 qualifying seconds of partial shortage. The rolling monitor was active for 1,792 of those seconds (22.46%). Fully silent ten-second bins account for 984.982 L of 1,424.185 L. Flow never fell to zero. W5 still triggered 1,416 s of alarm activity during the case, even with zero additional shortage. Its original NO_EVENTS decision remains. W3, W4 and W6 had no confirmed recovery before the horizon. No permanent disruption is inferred. [Metric definitions](SERVICE_COVERAGE_20261221_EN.md)

Each acquisition includes one fresh native pair. The seven studies logged 43,820 released opportunities and 43,098 scored after warm-up. The native study timers summed to 10.344 s for water and 761.829 s for the robot on this host. Those timers include scoring. A replay adds no independent physical pair.

## Selection and budget checks

The original [13 sessions](../evidence/plantarena-diagnostic-20261221/trial01/summary.json) issued 34 paired selections and replayed 68 arms. The reader verified 205,320 detector inputs and decisions, 362 history samples, 18 coverage disclosures and 108 inventory disclosures. The sum of session clocks was 22.455 s. Counts and timings concern local development, with no comparison of simulator speed across domains.

| Session | Ordered selections | Charged ticks |
|---|---|---:|
| Opaque, knowledge, current, history, water only, first alias (six separate runs) | W1, W4, W6 | 21,600 each |
| Coverage and combined (two separate runs) | W1, W4, robot | 15,020 each |
| Uniform among least-covered groups, seed 2301 | W4, robot, W5 | 15,020 |
| Same, seed 2302 | W5, W6, robot | 15,020 |
| Same, seed 2303 | W1, robot, W6 | 15,020 |
| 7,199-tick cap | Robot only | 620 |
| No authorized cases | None | 0 |

The ordinary allowance is six episodes, 21,600 ticks. Only five distinct pairs were selected. After seeing this gap, we froze a separate [exhaustive control](../../configs/design/diagnostic_census_v1.json) with a new common alias set. A 14-arm budget with 43,820 ticks visited all seven settings. With the same aliases and 43,819 ticks the first six requests, released inputs and decisions matched. Exactly 7,199 ticks remained, so W6 was never dispatched. This follow-up adds 80,440 replayed ticks. It is a targeted budget test and carries no extra statistical weight.

The discovery count is zero. A confirmed finding would require a newly acquired confirmation pair. These replay overlays explicitly allocate zero confirmation pairs. Sharing one physical trace across many grants or seeds does not replicate a physical outcome. No trial here supports an external leaderboard.

## How to verify

Run on the evidence host from the checkout root. The local source studies and full ledgers live under outputs. The Git evidence folder contains compact receipts and plans only. Use fresh destination filenames.

```powershell
$py='outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$d='outputs/plantarena_diag_20261221'
& $py -I -B setup/audit_diagnostic_sources.py $d --output "$d/native-recheck.json"
& $py -I -B setup/audit_diagnostic_sessions.py "$d/trial01" --pin "$d/plan01.sha256" --review "$d/native-recheck.json" --output "$d/grant-recheck.json"
& $py -I -B setup/audit_diagnostic_census.py "$d/census01" --pin "$d/census01.sha256" --review "$d/native-recheck.json" --output "$d/census-recheck.json"
& $py -B -m unittest discover -s tests -p 'test_diagnostic*.py'
```

The source reader rebuilds hydraulic service and robot package outcomes using native evidence, including all unselected cells. The session reader reconstructs the public projections and decisions before joining organizer-only outcomes. Neither executes a detector. The 40 tests of the original broker and readers include modified public prefixes, private fields, hidden-label changes, budget drift, repeated choices, invalid histories, timeout, incomplete arms and failure retention. An unsupported grant fails before a case can be selected. Filtered choices are distinct from denied attempts.

To try a reviewed matrix on the same private pool, use a new path and preserve the external pin. A changed matrix requires a separately reviewed audit definition. The original offline reader checks its exact frozen matrix.

```powershell
foreach ($action in 'freeze','run') {
    & $py -B -m sim.profile_demo.diagnostic $action "$d/my-trial" --pin "$d/my-plan.sha256" --review "$d/native-recheck.json"
    if ($LASTEXITCODE) {throw 'Retain the attempt and inspect the error'}
}
```

The selector is a trusted built-in function. The passive detector process inherits the local user's OS privileges. The current records establish the contents of observed requests, reset behavior under tests and consistency of timing receipts. They cannot exclude other host access or independently authenticate elapsed time. Pool matching, public-group visibility, local trusted execution, preselected cases and the small number of structural families limit the conclusions.
