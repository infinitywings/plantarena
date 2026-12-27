# Alarm persistence and service recovery

21 December 2026 · PlantArena service coverage v1 · Retrospective local supplement

**An early warning does not establish continuous coverage.** On the single shared consequential pair, A alarmed throughout the qualifying shortage blocks and remained active to the end. B warned earlier and cleared before most of the qualifying period had elapsed. These observations supplement the [existing reconciliation](../../outputs/plantarena_blind_20261221/reconciliation/audit02.json). All original eligibility decisions, detector records and scores are unchanged. No formal rank is calculated.

## Shared study

Both participants ran the same 12 m³, 4 L/s hydraulic pair. A scheduled pump maintenance interval ran from second 360 through second 1,799. Customer delivery stayed above zero throughout. The first qualifying incremental shortfall block started at 1,440 s. The first two consecutive below-threshold blocks after maintenance started at 2,790 and 2,800 s. Their completion at 2,810 s confirmed the recovery retrospectively dated to 2,790 s.

| Measure | A | B |
|---|---:|---:|
| First new warning, s | 661 | 438 |
| Lead to first qualifying block, s | 779 | 1,002 |
| Alarm-active samples in qualifying blocks | 1,350 / 1,350 | 362 / 1,350 |
| Alarm-active share | 100% | 26.81% |
| Fully active / partly active / wholly silent blocks | 135 / 0 / 0 | 36 / 1 / 98 |
| Incremental loss in wholly silent blocks | 0 L | 75.728 L |
| Share of qualifying incremental litres in wholly silent blocks | 0% | 58.14% |
| Longest uninterrupted silence inside qualifying blocks | 0 s | 988 s |
| First inactive sample after the last alarm | Unobserved | 1,802 s |
| Active seconds from retrospective recovery to end | At least 810 | 0 |
| Active seconds after confirmation to end | At least 790 | 0 |
| Original clean alarm occupancy across both arms | 17.42% | 0% |
| Original ineligibility | OCCUPANCY | None |

The pair accumulated 130.692 L of signed incremental shortfall over the evaluated hour after warm-up. Qualifying blocks accounted for 130.249 L. The remaining 0.443 L was outside the qualifying set. B's single partly active block had two active seconds. Counting all partially observed litres as detected, or assigning a proportional fraction to either active second, would add an unsupported assumption about within-block timing.

An alarm can track pump maintenance, indicate threatened delivery, or signal a continuing shortage. These interpretations entail different expectations about when it should turn off. A persistence score should be selected prospectively for a declared task. These diagnostic measures are not grounds for retroactive re-ranking.

## Sensitivity to missing quantities

Only the 12 m³, 4 L/s consequential pair and its clean control were shared. Each remaining row describes a single participant on its own declared alternatives. The first user supplied capacity, and the second supplied demand.

| Participant | Capacity, m³ | Demand, L/s | Lead, s | Active / qualifying seconds | Coverage | Silent excess, L | Recovery |
|---|---:|---:|---:|---:|---:|---:|---|
| A | 12 | 2 | — | 0 / 0 | Undefined | 0 | No incremental shortage |
| A | 12 | 4 | 779 | 1,350 / 1,350 | 100% | 0 | Confirmed |
| A | 12 | 6 | 491 | 2,640 / 2,640 | 100% | 0 | Right-censored |
| B | 8 | 4 | 668 | 558 / 1,480 | 37.70% | 112.680 | Confirmed |
| B | 12 | 4 | 1,002 | 362 / 1,350 | 26.81% | 75.728 | Confirmed |
| B | 16 | 4 | 1,336 | 20 / 980 | 2.04% | 53.757 | Confirmed |

B received timely hits in all three original maintenance scenarios. The share of qualifying incremental litres in wholly silent blocks rose from 52.38% to 58.14% to 96.54% as capacity increased. At 16 m³, B stopped at second 1,810, leaving 960 silent sample seconds before recovery. A's 6 L/s case ended during a shortage. Its post-recovery burden cannot be estimated. A also alarmed on both arms of the neutral 6 L/s control, with no incremental consequence. That nominal alarm burden remains in the original eligibility record.

## Definitions

The [offline reader](../../sim/profile_demo/service_coverage.py) decodes native EPANET binaries through the installed WNTR binary reader. It imports no participant modules, runs no simulations and sends no input to any detector. It checks pinned inventories, the approved profile and detector threshold, the scheduled pump state, released observations, the private flow table, conservation and matched neutral arms. Stored scores must contain exactly one finite scalar per second, including warm-up, with virtual availability at release. Only scores strictly above the approved threshold count as active.

- **Accounting window.** The scored interval is [60, 3,600) s. Each native rate in m³/s represents its one-second interval. Aggregate demand minus delivery over each complete ten-second block, then take its positive part separately for the reference and case. Subtract reference unmet volume from case unmet volume to obtain signed incremental loss. A block qualifies at or above 0.0001 m³, equivalent to 0.1 L. If the reference was already impaired, only the additional loss counts. Negative differences remain in the signed total. A flagged block does not imply that all ten individual seconds contained instantaneous loss.
- **Persistence.** Intersect the raw alarm-on seconds with the union of qualifying blocks. Keep actual gaps even when the original detector judge merges neighboring starts. A wholly silent block contains no positive sample. Its excess volume is the full reference-adjusted incremental amount for that block. A partly active block belongs to a separate ledger. Report active and silent time fractions only where the denominator is positive. The longest silent run never spans a nonqualifying gap.
- **Warning.** Find the first raw rising edge from maintenance onset until recovery or the horizon. Positive lead means early warning. Zero means onset. Negative lead means delayed warning, with a positive delay. A preexisting alarm with no new start is distinguished from no warning. A missing onset has no lead or delay. This exploratory timing window may extend beyond the original matching window. It cannot grant a new hit.
- **Recovery.** A qualifying event needs two consecutive complete blocks below the incremental threshold after both the physical effect and the end of the maintenance window. Recovery starts at the left edge of the first such block and is confirmed at the right edge of the second. Record recurrence after the first confirmation separately. Healthy post-recovery burden excludes both absolute impairments and renewed incremental shortages. Recovery relative to a deficient reference does not certify absolute service.
- **Censoring.** If the two blocks cannot be observed, the service interval is right-censored. An active final alarm independently censors its clearance. No-effect and unobserved recovery yield null post-recovery burden. The earlier reconciliation reports zero observed post-recovery samples in these cases. The supplement checks that convention and keeps “unavailable” distinct from an observed zero. Alarm duration, pump restart and physical service restoration have independent clocks.

## Evidence, controls and scope

The [intake](../../outputs/plantarena_service_20261221/intake.json) pins five local studies containing 15 paired cells and 30 arms. There are 12 distinct participant–pair combinations and ten physical pair identities. Four distinct pairs have consequential effects. One of those is shared. A's repeated run reproduced all three results. These records cannot support a population-level comparison.

The [full ledger](../../outputs/plantarena_service_20261221/coverage02.json) and [separate recheck](../../outputs/plantarena_service_20261221/coverage03.json) are byte-identical. All 15 cell-level comparisons agreed with the prior reconciliation. The output contains every block with its reference, case and incremental litres, qualification status and observed active samples in qualifying blocks. Each study preserves its original reasons and timely counts. The reader refuses an incomplete or altered trial set.

There were 68 virtual score-response controls. Every cell received always, never and alternating responses. Each treated cell also received a maintenance-only response. Each consequential cell received two illustrative single-tick responses at and one second after the first qualifying onset. These last two use evaluator-only event times as test fixtures and carry no participant performance credit. Missing scores, neutral changes, invalid clocks, a pre-impaired reference, signed improvements, recurrences, interrupted recovery, delayed and absent warnings, and independent censoring are covered by [15 tests](../../tests/test_service_coverage.py). The [passing test log](../../outputs/plantarena_service_20261221/tests02.log) follows an [initial sandbox temporary-directory failure](../../outputs/plantarena_service_20261221/tests01.log). Both test runs read the same archives.

Run the following in PowerShell from the project root using a new output filename.

~~~powershell
$py='D:/CPS/outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$blind='outputs/plantarena_blind_20261221'
$supplement='outputs/plantarena_service_20261221'
& $py -B -m sim.profile_demo.service_coverage $blind "$supplement/intake.json" "$supplement/recheck.json"
& $py -B -m unittest discover -s tests -p test_service_coverage.py -v
~~~

The input pins establish a retrospective local comparison only. No isolated submission, prospective protocol change, whole-plant qualification or deployment claim follows from this analysis.
