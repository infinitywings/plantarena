# HOME synchronization and sensitivity to the production calendar

22 December 2026 · Eight live Isaac Sim and ROS2 acquisitions · Development evidence for seed 203

**All five preregistered timing comparisons passed.** Across the two blocks, synchronizing the first HOME request reduced absolute inspection offsets from 60 to 12 ticks and from 11 to 4 ticks. Occupancy disagreement before the hold fell to zero. A synchronized production deadline still had a different outcome from an ordinary one in block B. This is evidence for a timing control in a specific simulation, with no population or detector ranking.

## What was measured

The [design](HANDOFF_EPOCH_CONTROL_20261222_EN.md) fixed three jobs, a six-second requested hold after inspection of the second job, and the original 301-second simulation budget. Four new paired comparisons and two reference repeats use the same eight arms. Each time base has 60 ticks per second. Block B ran in reverse order. The [final registration](../evidence/plantarena-epoch-20261222/controlled/protocol.json) and [results](../evidence/plantarena-epoch-20261222/controlled/results.json) retain both absolute calendars.

All eight arms completed on their first attempt. The native commissioning check observed a valid first part, no payload in the jaws, current controller state and command receipt at the gate. All four synchronized arms sent HOME at tick 721 and finished it at tick 1,041. The clock did not advance while waiting. The four ordinary starts were 781, 714, 661 and 658 ticks in acquisition order. No run was realigned. Total host acquisition plus per-arm readback was 3,407.344 seconds for 2,408 budgeted simulation seconds. Host workload changed during block B as independent CPU-only thermal experiments ran. The observed wall costs and timing variation cannot isolate a hardware or scheduler effect.

## Effect path

Every difference below is the held arm minus its corresponding reference. A negative inspection offset means the second job was ready earlier in the held run. Post-hold time is the remaining change in time from pickup dispatch to stable export. The three timing components add to the export shift exactly.

| Block and startup | HOME | Second inspection | Hold | Post-hold | Second export | Third export | Different public seconds before hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| A ordinary | +67 | +60 | 361 | −9 | +412 | +409 | 3 |
| A synchronized | 0 | −12 | 361 | 0 | +349 | +345 | 0 |
| B ordinary | −3 | −11 | 361 | −1 | +349 | +353 | 1 |
| B synchronized | 0 | −4 | 360 | −3 | +353 | +357 | 0 |

In block A the first differing synchronized motion duration was the placement into the machine, four ticks longer. In block B the first change was output placement, four ticks shorter. Before the intervention the first tiny command difference occurred at tick 1,042 in both synchronized pairs. These observations do not identify the exact cause of later motion variation. The two synchronized references differed by seven ticks on the first export, versus 60 ticks for ordinary references. Both synchronized references exported their second job at 8,686.

The third job in synchronized A was born 345 ticks later and spent precisely the same time in its own cycle. In synchronized B it was born 352 ticks later and took five additional ticks. The [duration reconstruction](../evidence/plantarena-epoch-20261222/controlled/full.json) separates arrival delay from processing time for all comparisons and follows each physical job, item identity and custody change.

## What a fixed plan changes

Both calendars require the first export by tick 4,500. The first adds 4,347 ticks per job (72.45 seconds), the second adds 4,500 (75 seconds). The area is accumulated positive backlog in package-ticks. All references had zero backlog. All scheduled jobs eventually reached stable output.

| Comparison | New late jobs at 72.45 s | Area | New late jobs at 75 s | Area |
|---|---|---:|---|---:|
| A ordinary | 2 and 3 | 510 | 2 | 106 |
| A synchronized | 2 and 3 | 364 | 2 | 35 |
| B ordinary | 2 and 3 | 256 | None | 0 |
| B synchronized | 2 and 3 | 376 | 2 | 39 |

In B, ordinary held export at 8,979 was 21 ticks ahead of the 9,000 deadline. Synchronized held export at 9,039 was 39 ticks late. This change of sign occurred with only four ticks of difference between the two measured delay effects, 349 and 353 ticks. Baseline deliveries were 8,630 and 8,686 ticks respectively. The absolute deadline exposes baseline variation that could disappear in a relative metric.

## Verify independently

The [full reader](../../setup/review_epoch_durations.py) authenticated the complete 1,003-file receipt, checked raw command and applied targets, and reconstructed 24 stable exports and all six contrasts. No detector was invoked. The [portable reader](../../setup/read_epoch_archive.py) recomputes custody, station sequence, deadlines and the public projections from 91 selected original files. It verifies only the saved barrier evidence for synchronization. Full command histories, process runtime and source trees remain with the original acquisition.

From a clean checkout use Python 3.12 or later. The command reads the original receipt without launching Isaac Sim.

~~~powershell
$receipt = 'f395ca384ff8575d77edc8d35fed99623863da316d3a00081450c5b4a9a8294d'
python -I -S -B setup/read_epoch_archive.py verify docs/evidence/plantarena-epoch-20261222/controlled/portable --receipt $receipt
~~~

On the research host, recompute the full study into a new file.

~~~powershell
python -I -S -B setup/review_epoch_durations.py verify outputs/plantarena_epoch_20261222/trial01 --receipt $receipt --output ..\independent-timing.json
~~~

The [archived review](../evidence/plantarena-epoch-20261222/controlled/portable/review.json) reports the subset explicitly. All 11 archive controls and 10 timing controls passed, including amended files, missing arms, mixed startup modes and clock gaps. The [original histories](HANDOFF_EPOCH_CONTROL_20261222_EN.md) retain their previous results. Require an independent multi-seed comparison before considering a default change. The barrier remains opt-in.
