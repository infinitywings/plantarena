# When should the startup timer begin?

21 December 2026 · Isolated generated controller methods

The startup collector uses 100 ms observation intervals, a 20-scan minimum delay and a 100-scan indexing deadline. The original V3 function counted scans while a planned hold still prevented dispatch. It could issue the first dose too soon after a short wait, or time out during a normal move after a long wait.

The [candidate generator and comparison](../../setup/check_collector_dispatch.py) preserve the current program and derive a single timer change. The new condition increments age only after the function leaves phase 0. A held, parked unit has no indexing time debt. A unit already in motion keeps its deadline even if another hold arrives. The existing safety checks continue evaluating while parked.

## What failed

The [first check](../evidence/plantarena-controller-20261221/dispatch01/failure.json) expected only the movement timeout. Its synthetic fixture asserts high level at scan 20. V3 started dispensing earlier than expected after just one held scan. When the high signal arrived it raised fault 7. This finding prompted a second check against the physical plant01 startup trace, where there was no artificial high signal. The first source, input and both outputs remain in the local dispatch01 folder.

Each counterfactual delay prepends parked, held observations to a fixed observation history. That establishes a property of a controller function under supplied measurements. No simulator responses were recomputed after a different command. In particular, the test does not estimate the physical effect of an earlier dose.

## Results

The [second comparison](../evidence/plantarena-controller-20261221/dispatch02/report.json) includes 104 cases and 89,410 input scans per implementation. Both programs were translated using the same pinned IEC compiler and their generated collector methods executed in an isolated C++ process. Each case starts a fresh instance. Indices below start at zero on the first unheld scan.

| Inputs | Original V3 | Candidate |
| --- | --- | --- |
| 310 measured plant01 scans | All ten observed outputs matched on every scan | Identical outputs |
| One held scan followed by the recorded startup | First dose at index 19 | First dose at index 20 |
| 81 held scans followed by the recorded startup | Timeout at index 19 | Exact nominal suffix |
| 100 or more held scans in the tested set | Timeout at index 0 | Exact nominal suffix |
| Missing index feedback after dispatch | Preserved in the historical comparison | Fault 5 at index 100 in all four control cases |
| Invalid input, missing home, occupied station or lowered nozzle during hold | Physical protections retained | Fault latched in all four cases |

The candidate restored the original delay-free sequence for both histories under each of 17 wait lengths, including 30,001 scans spanning counter saturation. The original 62 regression fixtures agreed on all 12,862 scans. The physical plant01 experiment continues to use V3. The candidate has no deployment or full-program runtime credit. The next version must bind this timer to the dry witness, verify release under the shared stop schedule and repeat the coupled regression.

## Reproduction

Run the following on the acquisition host with the pinned local STruC++ source, V3 artifacts, the original 31 s collector history and a fresh folder. Only the isolated offline controller methods run in Ubuntu 22.04. The native simulator environment is left untouched.

```powershell
python -B setup/check_collector_dispatch.py outputs/plantarena_plc_20261221/dispatch03 --node node
python -B tests/test_collector_dispatch.py
```
