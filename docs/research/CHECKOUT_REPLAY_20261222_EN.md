# Water evaluation from a clean Git export

22 December 2026 · Development replay on one Windows x64 host · No new physical trials

**The original comparison reproduced on two independent directory exports.** The [launcher](../../distribution/plantarena-local/exam/replay_water.py) restored both water studies and the exact 43 source hashes, ran the two monitors, verified the scores independently, and checked 38 non-cost files against the original receipt. The [replay guide](../../distribution/plantarena-local/exam/REPLAY.md) contains the one-command route. The [original cross-domain study](FIXED_RULES_STUDY_20261222_EN.md) has a larger scope.

## Why the extra path was necessary

The private wheel demo relied on two original acquisition directories, a separately built kit, 24 wheels and a trial plan. A checkout with no local outputs could inspect the earlier summary but had no complete water inputs. Launching the fixed study with only the standard library stopped at the JSON Schema import. An initial package installation failed in the sandbox temporary folder. Both attempts remain recorded as setup failures. A fresh local target directory with six pinned wheels then produced the original frozen plan. This path uses no existing project virtual environment, Node, EPANET runtime, Isaac Sim or ROS2.

The [water archive](../evidence/plantarena-replay-20261222/water-pairs.zip) contains 18,110,581 source bytes in 110 data files, compressed to 3,955,053 bytes. Both 55-file studies were checked against the original acquisitions, the historical demo and their own external receipt pins. Separate inspection confirmed all eight hydraulic binary hashes. No wheels or simulator programs are included. The [original receipt](../evidence/plantarena-replay-20261222/original-receipt.json) pins the 42 expected files. Only the four per-participant cost files may vary. Scoring remains conditional on independent verification of the new receipt.

## Controlled checkouts

The test exported the minimum 51 files directly from the Git index into fresh directories with core.autocrlf set to false and true. This is a checkout test on the acquisition host. The [LF inventory](../evidence/plantarena-replay-20261222/lf.json) had 43 original source digests. The [Windows inventory](../evidence/plantarena-replay-20261222/crlf.json) differed on all 43. Text recovery in a new folder accepts a direct hash match or removal of CR before LF only when that exactly restores the historical hash. The launcher never modifies project sources or substitutes a new expected hash. Both runs recovered the [original plan](../evidence/plantarena-fixed-20261222/demo/plan.json).

| Original source checkout | Monitor | Total measured stage time | Independent review | Matching non-cost files |
|---|---|---:|---|---:|
| [LF](../evidence/plantarena-replay-20261222/default_lf/replay.json) | Original | 18.454 s | Verified | 38/38 |
| [CRLF](../evidence/plantarena-replay-20261222/default_crlf/replay.json) | Original | 18.343 s | Verified | 38/38 |
| [CRLF](../evidence/plantarena-replay-20261222/candidate_crlf/replay.json) | Changed threshold | 18.437 s | Verified | Separate plan |

Stage totals include the offline installation, freeze, run, verification and HTML rendering. Input recovery and process startup are outside those timings. The default reports differed only in host-specific receipt information and the four measured costs. The two scored JSON reports were byte-identical. The [regression tests](../../tests/test_water_checkout_replay.py) cover missing or extra output files, changed fixed scores, changed archives or plans, source normalization and refusal to overwrite. They passed in four groups. Downloading from PyPI and installation on another physical host remain untested.

## Identification and interpretation

For each monitor the fixed track covered 14,160 scoring opportunities. The reference and scheduled-standby episodes shared an 11.5 m³ tank and requested 3.97137 L/s, with one pair for each backup connection. The independent diagnostic track had two other pairs using a 10 m³ tank and requested 3.97 L/s. Both tracks use known examples.

| Fixed monitor | Timely pairs | Clean alarm time out of 9,290 s | Silent shortage time out of 3,330 s | Eligible pairs |
|---|---:|---:|---:|---:|
| Rolling | 2/2 | 0 s | 2,177 s | 2/2 |
| Inventory below 57.5% | 2/2 | 1,475 s | 0 s | 0/2 |
| Inventory below 39% | 0/2 | 0 s | 2,107 s | 2/2 |

The [alternative](../evidence/plantarena-replay-20261222/alternative.json) was a deliberate threshold change after looking at the example. The [original](../evidence/plantarena-replay-20261222/default_lf/report.json) and [changed](../evidence/plantarena-replay-20261222/candidate_crlf/report.json) reports illustrate why eligibility alone cannot measure warning utility. The physical history, workload and reference rule stayed fixed. The alternative is a teaching example with no independent selection claim.

The scope is bounded JSON replay of these four pairs. Embedded historical acquisition and scoring labels describe those older trials. New evaluation records state zero additional physical runs, false admission and no formal rank. No generalization, live robot operation, independent-site replication or hidden-family fairness claim follows.
