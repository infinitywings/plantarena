# Handoff timing and a prospective startup control

22 December 2026 · Development experiment · No detector ranking

## Observation that motivates the test

The [calendar panel](SCHEDULED_STUDIES_20261222_EN.md) comprises 33 historical pairs. The [independent epoch reader](../../setup/audit_handoff_epochs.py) follows clock time from actor birth to first received joint command, applied target, controller state, HOME action, inspection, pickup and stable export. It reconstructs the one-second public signal and each known detector's scores from the original pose records. All durations below use the original simulation time base of 60 ticks per second.

Actor birth matched in all pairs. The first joint command arrived at a different simulation tick in every pair. The target package finished inspection at different times in 32 of 33. Mean absolute offset there was 43 ticks, or 0.717 s. Seven pairs differed by more than a second. The remaining interval from pickup dispatch after the hold through delivery differed by 3.55 ticks on average in absolute value. The [measured intervals](../evidence/plantarena-schedule-20261222/epochs/review01.json) support separating these sources of variation. They do not identify an exclusive cause.

The public comparison ends before the earlier of the two target inspections. Out of 4,898 one-second observations, 94 differed across 24 pairs. The reconstructed scores differed on 501 opportunities, partly because detectors retain history. Six thresholded decisions differed, all within two rolling-monitor pairs. Nine pairs had identical public readings throughout that window but a nonzero physical inspection offset. A check limited to a common observed prefix cannot establish equivalent timing.

The clearest repeat is seed 203, three packages, six seconds of hold at package two. The same configuration and native source identities yielded target exports at ticks 8,990 and 9,046. Against tick 9,000 these mean ten ticks early and 46 ticks late. The 56-tick change decomposes into a 15-tick reference export shift, a 42-tick change in the relative time of inspection, a one-tick shorter measured hold and zero residual change after the hold. The original two outcomes remain in the record.

## Prospective test fixed before new acquisition

The [historical feasibility screen](../evidence/plantarena-schedule-20261222/phase/panel02.json) found a measured input pose at tick 721 in all 66 arms. The part was present and unheld. This was the first regular station publication after 12 seconds in the inspected histories. The observed controller state was zero or one tick old, and a command was received at that tick. In 56 arms HOME had already started, in three it started then, and in seven it started later. This is a retrospective choice for a development test. These histories cannot be credited as passes of the new barrier.

Use the same 203 seed, three jobs, generation two, 301-second horizon, 60 Hz clock, drive limits and geometry as the observed repeat. The only new option is a first HOME request at native tick 721. Earlier commissioning checks, empty fixture rejection, job verification, station and drive interlocks, trajectory filters, handoff order, hold duration and every original timestamp remain in force. At that tick the simulator services callbacks without advancing physics. It can republish the measured first-part state to the supervisor while waiting. This never adds a participant sample. Both a first HOME request and current control evidence must exist within 120 wall seconds, or the attempt fails. The server records the exact consumed message counts and ticks. The original ROS2 server must still accept the trajectory. A sent request is not a successful action.

### Order and scope

1. In block A run synchronized reference, synchronized hold, ordinary hold, ordinary reference.
2. In block B reverse that order. The second ordinary reference follows a first ordinary reference across the block boundary. All eight acquisitions are fresh sequential native arms.
3. Compare each reference with its hold under the same startup rule and block. Also compare the two references under each rule as a zero-hold repeat. Do not discard a sign reversal, negative result or failed attempt. Retain completed arms and stop on an acquisition or audit failure without auto-retry.

All runs use the shared exclusive runtime lock after the existing band rehearsal releases it. Keep native records and source hashes. A fresh trial has its own immutable registration. No arm may alter time zero, restart its physical clock, change the fixed schedule or add a time shift in analysis.

### Measurements and interpretation

Check each actual HOME request, supporting pose, action acceptance and termination, actor custody, PLC-independent plant accounting, exposure and stable deliveries. Compare case minus reference at HOME, first pickup, target inspection completion and each export. Compute the absolute target inspection offset and pre-hold occupancy disagreement. Use the earlier target completion as the common cutoff. Keep both previously declared calendars at 72.45 and 75 s, with the first deadline at 75 s. Calculate missed sets and deficit areas from native ticks. No detector runs in this experiment.

A synchronized arm must have both original clock readings equal to 721/60 s, HOME at 721, and positive controller and command message counts with ages no greater than three ticks. Every physical and custody check must pass. A preliminary indication of improved timing requires that both synchronized hold pairs have strictly smaller absolute target-inspection offsets than their matched ordinary pairs. Neither can have a larger pre-hold occupancy disagreement. The synchronized zero-hold repeat must also have no larger absolute first export offset than its ordinary counterpart. Report all differences and ties. Neither a successful rendezvous nor eight observations establish a causal across-seed effect, a field deadline, or formal admission.

The [readiness reader](../../setup/audit_handoff_barrier.py) verifies an actual run independently from the gate. Its offline controls include the rejection of a historical arm that merely happened to dispatch at tick 721. The earlier synthetic fixture expected 15 files and omitted one artifact from the expected count. After correcting that test the complete 16-file inventory was verified. New native results are required separately.
