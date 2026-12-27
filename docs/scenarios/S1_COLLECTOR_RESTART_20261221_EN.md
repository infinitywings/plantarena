# S1 collector restart and receipt attribution

## What was verified

A cold OpenPLC v4 process reproduced the recorded V2 wet controller state immediately before the full receiver exchange. A second check recovered a response across a broken connection. A separate readback assigned residual flow to its observed recipient. All three checks use previously captured inputs. They add **zero** new physical pairs.

| Check | Observed result | Boundary |
| --- | --- | --- |
| Matched and recovery inputs | 29,737 wet scans per arm, 21 split points per arm | Offline reconstruction. The older order reader omits collector observations on all 420 coupled scans per arm. |
| Cold start of the recovery controller | 29,612 scans reproduced 4,234,516 output values exactly | Two distinct runtime processes, identical build and recorded inputs. The dry channel stayed idle. |
| Response lost after acknowledgement | Scan 29,613 recovered once, 125 logical scans in the suffix including this one | The transport was closed after acknowledgement and before the full response was read. |
| Historical package run | 6,792 synchronized intervals, 13,584 lane packets, 14 package grants | Earlier S1 QA run, separate from the collector trials. |
| Collector runs | 150 collection intervals per arm, 255.742 g received per arm, no package grants | Each capture had its own input stream and meter. |

## What the restart proves

[Input review](../evidence/plantarena-controller-20261221/restart/offline01.json) binds each stream to its arm, raw input hashes, absolute ticks, observations and request sequence. The sequence wraps from 65,535 to 1 in a synthetic example only. A sequence value by itself is ambiguous. The earlier dry timing check covered 33,430 dry and 36,003 wet scans through frame 80,232 on a different archive.

[Contract](../evidence/plantarena-controller-20261221/restart01/contract.json) and [execution record](../evidence/plantarena-controller-20261221/restart01/result.json) describe the controller-only run. The first process ended with phase 7, no pump request and no clearance. The new process began with both acknowledgement registers clear. It received the exact original prefix without driving the wet plant, moving a body or repeating a receiver exchange. Both processes exited with code zero. Logs retained missing log-socket messages and two unresolved Python hook symbols per process.

The [independent check](../evidence/plantarena-controller-20261221/restart_audit01.json) compares all 122 narrow and 21 wide outputs per scan. The prefix and its replay have the same SHA-256 digest over canonical tick, sequence and output records. The exchange resumed in phase 5 using the acknowledged response. Clearance returned at coupled scan 388 and persisted through scan 29,737. The 59,349 application writes include the cold replay of the prefix. The experiment does not cover loss before acknowledgement, checkpointing a running physical model, hot retention or recovery of a moving load.

## Who owns the last drops

[ReceiptRouter](../../sim/materialflow/collector_custody.py) uses the preceding dry station image, the wet grant, batch identity and independently observed receiving geometry. A waiting request receives no material. A collector draw cannot consume the first package's QA slot. A package retains custody through its outlet tail. The observer latches a fault on missing support, duplicate grants, a shifted clock or conflicting identities. It has no control authority.

[Separate readbacks](../evidence/plantarena-controller-20261221/routes02.json) recovered A000 and B000 as first packages. B000 received 1,005.680 g including 6.154353 g after the close command. A small model residual of 6.103 × 10⁻⁸ kg continued after the wet head returned to idle. Ending accounting on a command edge would misassign mass. In both V2 collector records the two package batch counters stayed at zero. These checks do not establish a continuous transition from priming to package filling. The original quality rejection remains in force.

## Recheck on the acquisition host

Use the checkout with the original LF source bytes, V2 build, raw archives under `outputs/plantarena_plc_20261221` and the separate `outputs/s1_release_20261221/trial01/short` evidence. The compact Git receipts do not include those inputs. The following checks do not launch the PLC. Choose unused filenames for every rerun.

```powershell
$base = 'outputs/plantarena_plc_20261221'
python -B -m pytest -q -p no:cacheprovider tests/test_collector_restart_review.py tests/test_collector_restart_runtime.py tests/test_collector_routes.py
python -B setup/audit_collector_restart.py "$base/restart01" --output "$base/restart_recheck02.json"
python -B setup/review_collector_routes.py --output "$base/routes_recheck03.json"
```

The 99 tests and eight subtests passed locally. [Runtime launcher](../../setup/launch_collector_restart.ps1) is reserved for an isolated controller rerun with a fresh output directory and the local runtime lock. Full dry and wet integration, stop continuity, physical restart and production qualification remain open.
