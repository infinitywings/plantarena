# S1 collector clearance during a planned stop

21 December 2026 · Offline controller regression · Archived B005 inputs

**The V3 controller preserved the original B005 fill during STOPPING.** At the
400.0 s stop, V2 removed the clamp, nozzle and feed requests and put the
head into tail state. V3 retained command word 23 and the open head. Both
programs inhibited new orders at the external admission points.

## What the comparison measures

The [driver](../../setup/check_collector_stop.py) compiled each complete,
unchanged STruC++ generated.cpp with the project headers and Ubuntu g++ 11.4.
The isolated executable called Program_PLANTCONTROL::run() through its
process-local input and output variables. This exercises the compiled
collector, filler, dose grant, admission gates, mask and stop transitions.
No PLC service, transport plugin, wet solver or robot ran.

Each version first reproduced all 29,737 wet output images of the V2
matched commissioning run, including the 420 collector scans. The two archives
had identical inputs and outputs through wet tick 29,317. For each comparison
the driver started a fresh program, replayed this common prefix, and copied
only the terminal parked collector function block into the program.
This is a synthetic initial condition. The old package run has its own head
totalizer and dose counters. The transferred state does not add a physical
prime to that run or establish a new liquid balance.

The driver replayed the [original two-order QA rehearsal](S1_FIRST_UNIT_SEGREGATION_20261221_EN.md).
It applied K and C twice, then wet and S once per 100 ms interval, in the
recorded order. The dry data include work in process beyond the two designated
deliveries. The prior S image supplied nozzle, station and quiet indications.
The collector input included the parked 20 g heel, 236 g suction reading and a
fresh echo. Other original wet inputs were unchanged in the 400 s comparison.
All actuator responses after an output disagreement remain conditional on
those recorded inputs. They cannot predict the next physical state.

## Recorded stop and phase probes

The main run covered 679.2 s. V3 reproduced all words and signed long values
of the 33,960 dry transactions and the 6,792 post-join wet transactions,
excluding the 11 new collector wet output words. The reader checked the
collector fields separately. B005 became DONE at 433.8 s and the filler
returned to IDLE at 443.5 s. The original stop reached STOPPED at 668.05 s.
At the 100 ms observation rate, V3 had 100 stopped samples from 668.1 through
678.0 s, with a zero in-flight mask. The first sampled RESUMING and RUN states
were at 678.1 and 678.2 s. The replay did not restart the PLC process.

V2 first differed at 400.0 s. Its B command became zero and the head changed
from 2 to 4. The B filler stayed in FILL until resume. On the archived inputs
it entered FAULT at the first sampled resume. This is a controller discrepancy
under fixed observations. The historical campaign itself used a different PLC.

Seven additional probes changed only the planned stop timing relative to the
same package observations and ended at 444.0 s. Counts below compare B filler
state, item, command and completion count with the archived values. Each row
uses the same 641 samples from 380.0 through 444.0 s inclusive. The dose head
and valve were checked separately. The V3 head and valve matched throughout
these intervals. Whole-program equality is required only at the original
stop time because the other schedules change the stop words themselves.

| State before S | Stop (s) | V2 differing scans | V3 differing scans | V2 mask bit 32 at 444 s |
|---|---:|---:|---:|---|
| Idle, B005 already in transit | 390.0 | 530 | 0 | Clear |
| Clamp | 391.4 | 527 | 0 | Set |
| Lower | 392.1 | 520 | 0 | Set |
| Fill, original stop | 400.0 | 441 | 0 | Clear |
| Tail | 431.0 | 131 | 0 | Set |
| Raise | 432.9 | 112 | 0 | Set |
| Unclamp | 433.5 | 103 | 0 | Set |
| Done | 434.0 | 101 | 0 | Clear |

The five set bits indicate a stalled filler through the observation window.
V3 cleared the filler bit in all eight probes. Other masks can still delay
STOPPED, as required by [W5](S1_W5_PLANNED_STOP_20261204_EN.md).

## Five separate controls

These short synthetic cases omit the planned stop. Losing home, changing the
echo or changing the residual cup weight to 45 g at 400 s caused faults 15, 2
and 21. Each revoked permission, filler commands and valve output. A synthetic
1 kg receiver starting at 392.5 s kept the head waiting with no open valve.
V2 assigned package route 2 while waiting. V3 assigned no recipient. Removing
the clamp indication at 392.4 s changed the station word from 23 to 7,
withholding the protected feed bit. The next wet scan did not open the head.
After the indication returned the head opened at 392.6 s.

V3 retained route 2 for the 23 head-tail scans from 430.1 through 432.3 s.
The original physical B005 ledger credited 5.824743 g after the request fell.
It still credited 0.000057566 g from 432.4 s onward, when the PLC route was
already zero. Preserve independent tip geometry, support and body identity
through residual flow. A route tag alone cannot settle physical custody.

## Evidence and reproduction

The local evidence directory is `outputs/plantarena_plc_20261221/stop_checks`.
The initial trial used the overwritten K/C input bank to derive head quiet.
Its [withdrawal](../../outputs/plantarena_plc_20261221/stop_checks/trial01/withdrawn.json)
remains with the first outputs. Trial02 reads the prior S record and checks
all three additional sensor fields. Both runs agree on every shared output
field across 57,882 macro observations per version. See the corrected
[report](../../outputs/plantarena_plc_20261221/stop_checks/trial02/report.json)
and [build and input pins](../../outputs/plantarena_plc_20261221/stop_checks/trial02/builds.json).
The 167 MB input bundle and compiled files remain local. The commands below
require the pinned QA and matched V2 archives, both generated builds, local
STruC++ headers and the dedicated WSL compiler. Use a new output folder.

```powershell
$out = 'outputs/plantarena_plc_20261221/stop_checks/new_trial'
python -I -S -B setup/check_collector_stop.py $out
python -I -S -B tests/test_collector_stop.py --evidence $out
```

The next physical check must combine the moving collector and the actual
dry lane, preserve the first B package identity and verify stop, restart
and resume with live observations. None of the current replay results
qualifies that handoff, the full factory or customer release.
