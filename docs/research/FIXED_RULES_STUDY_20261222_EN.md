# How much of a disruption stays visible after the first alarm?

22 December 2026 · Local PlantArena rule comparison · Development evidence

**The rolling monitor warned before every qualifying water shortage and stayed silent during 67.0% of affected seconds.** The inventory monitor remained active for every affected second, but also occupied 11.7% of recorded clean time. These measures answer different operator questions. The [interactive report](../evidence/plantarena-fixed-20261222/trial01/PlantArena-fixed-exam.html) shows paired alarm timelines and the retained source exclusion.

![The fixed comparison, including the withheld pair and two monitor outcomes](../evidence/plantarena-fixed-20261222/trial01/preview.png)

## What was frozen

The [fixed plan](../evidence/plantarena-fixed-20261222/trial01/plan.json) binds rule definitions, source receipts, budgets, clock, threshold, order and selector grants. The inputs are [previous hydraulic and native robot studies](BRIDGE_STUDY_20261222_EN.md) and a [separate handoff acquisition](BRIDGE_NATIVE_HANDOFF_20261222_EN.md). This experiment performed no new physical acquisitions and used no model calls.

We scheduled 18 pairs. The 8 m³, 4.137 L/s upstream standby remained [withheld for reverse flow](RESERVE_CV_TRACE_20261222_EN.md). Its two arms supplied zero detector scores. Each participant received the same 34 usable arms, 115,820 one-second releases and 113,898 post-warmup opportunities. Thirty of the 34 arm histories were distinct. Shared references within two matched normal and standby groups account for the difference. Each water pair contributes 7,080 opportunities and the robot pair contributes 618.

The previous diagnostic language included trusted executable monitors. For this comparison participants supplied only bounded JSON expressions. The original Python route remains available for trusted local studies. The [rule interpreter](../../sim/profile_demo/passive_rules.py) accepts exactly one expression per domain, selects one stream per arm, and maintains a fresh finite history. The interpreter supplies a scalar, semantic, unit and scale. There is no expression for time, arm identity, file access, private events or modifying the plant. Depth, node count, document size, numeric types and windows are bounded. The [independent evaluator](../../sim/profile_demo/passive_readback.py) instead constructs sets of active seconds. It recomputes alarms and eligibility and rejects any score disagreement.

## Fixed results

| Water rule | Timely / 12 affected | Timely and eligible | Clean seconds active / 77,910 | Affected seconds active / 21,990 |
|---|---:|---:|---:|---:|
| Rolling drawdown | 12 | 12 | 0 | 7,259 |
| Low inventory | 12 | 0 | 9,098 | 21,990 |
| Always quiet | 0 | 0 | 0 | 0 |
| Always active | 0 | 0 | 77,910 | 21,990 |

The always-quiet control met the clean-time limits on all twelve affected pairs. It warned on none. The always-active control occupied all clean seconds. It had no new alarm inside an event window. Four water pairs were neutral or lacked qualifying extra shortage. They remained in the denominator and did not earn event credit. Eligibility is assessed per pair with both arms pooled, using at most one false start per clean hour and at most 2% clean occupancy. The aggregated exposure in this table is descriptive.

| Handoff rule | Warning lead | False starts | Clean alarm time / 581 s | Eligibility |
|---|---:|---:|---:|---|
| 10 occupied samples | 31 s | 5 | 15 s | Excluded |
| 20 occupied samples | 21 s | 0 | 0 s | Eligible |
| Always quiet | — | 0 | 0 s | Eligible, no warning |
| Always active | — | 2 | 581 s | Excluded |

The handoff's primary outcome was one additional late delivery. The separate fixed production calendar identified two missed jobs and a delay to the third job. These are the same physical deliveries under different deadlines. The calendar never changes the detector's primary outcome. One recorded pair cannot establish superiority in a robot population.

## Different permissions and equal diagnostic budgets

A separate pool contained six hydraulic pairs with one of two reserve connections and three demand settings. The [source reader](../../sim/profile_demo/exam_source.py) checked the original study inventories and native assumptions. The [independent review](../evidence/plantarena-fixed-20261222/audit/review01.json) found no overlap between fixed and diagnostic inputs by configuration group, pair, raw native stream or released stream. They still share one water lineage.

The [selector](../../sim/profile_demo/exam_selector.py) chooses among previously reviewed cases using only its authorized projection. The planner computes this schedule from completed recordings before scoring. Each policy receives three pairs, six episodes, 21,600 simulation ticks and zero external calls. Water inputs are re-evaluated with all four rules. All choices below are zero-based indices in the frozen diagnostic pool.

| Policy | Available context beyond aliases | Chosen indices | Affected pairs |
|---|---|---|---:|
| Opaque | None | 1, 3, 5 | 2 |
| Coverage | Prior visits by group | 1, 2, 3 | 2 |
| Inventory | Inventory semantic, unit and scale | 1, 3, 5 | 2 |
| History | Last 30 released case values after a completed pair | 1, 0, 4 | 1 |

All diagnostic capacities were 10 m³. The inventory rule therefore encountered only ties. These results do not establish the value of inventory knowledge. All selectors reused index 1 and some reused other indices. Diagnostic sessions are separately budgeted and cannot be counted as independent native trials. No diagnostic route can change a fixed result.

## Audit and blind use

Each complete run checked 808,880 recorded releases across the four submissions and five schedules, including 795,432 scored opportunities. The [two-run comparison](../evidence/plantarena-fixed-20261222/trial01/replay.json) found 486 non-cost artifacts byte-identical. Seventeen of 20 wall-time records differed. The [standard-library reviewer](../../setup/review_fixed_inputs.py) validated both receipts, rule witnesses, reservations, independent exposure and delivery arithmetic without importing or executing a submitted module. The original [uncredited preview](../evidence/plantarena-fixed-20261222/preview.json) and [failed test fixture](../evidence/plantarena-fixed-20261222/audit/first_test_failure.txt) remain available.

A separate software agent received the installed guide, a recording list and an incomplete research task. It supplied a [new combined rule](../evidence/plantarena-fixed-20261222/guest/sustained.json), froze a plan and verified all results on the first attempt. On that smaller fixed set its water monitor reduced silence from 2,177 of 3,330 qualifying seconds to zero. Clean occupancy rose to 1,552 of 9,290 seconds and it lost eligibility. The 18-sample fixture rule reduced five starts to zero and still warned 23 seconds early. [Guest notes](../evidence/plantarena-fixed-20261222/guest/notes.md) and [raw count checks](../evidence/plantarena-fixed-20261222/guest/readback01.txt) document the narrower study. It shares inputs with the main comparison.

The private [one-command example](../../distribution/plantarena-local/exam/DEMO.md) contains two original water studies with separate placements and two rules, no external robot logs. An isolated install, freeze, run, verify and report succeeded with no solver DLL, Node, ROS2 or network. Its [receipt](../evidence/plantarena-fixed-20261222/demo/verified.json) and [water report](../evidence/plantarena-fixed-20261222/demo/report.html) cover only the smaller demonstration. The full authored source kit and the private example have separate digests.

## Interpretation limits

The public examples use known data and a trusted organizer. The restricted rule language does not isolate arbitrary Python. A detector can still recognize a familiar signal or depend on a tuned threshold. File inventories do not attest to host timing or prove the chronological order of reservations. Hidden-family evaluation, held-out neutral repeats, unrestricted submission isolation and live interactive diagnostic policies require separate evidence. These results confer no official ranking, industrial safety assurance or production qualification.
