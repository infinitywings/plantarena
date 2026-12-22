# Reproduce first-package results from the S1 V3 startup

**The two first fills meet the provisional mass and composition bands. The collector fails its independent velocity check.** Both findings come from the same recorded run. The unresolved motion discrepancy prevents physical qualification.

## Run offline

Extract the archive, open a terminal at its root and run these commands with Python 3.10 or later. The two commands use only the standard library. No network connection, GPU, PLC or simulator is required.

```sh
python -I -S -B setup/verify_plant_startup.py
python -I -S -B tests/test_plant_startup.py
```

The [reader](../../setup/verify_plant_startup.py) prints a new JSON result. Add `--output my-result.json` to write a new file. Compare it to the [archived readback](../evidence/plantarena-controller-20261221/first_packages/readback.json). A zero exit and `verified=true` indicate successful evidence checks. Evaluate `velocity_consistent` separately. Its expected value is **false**. The [tests](../../tests/test_plant_startup.py) exercise the recorded failures and mutate the input digest, timing, prior commands, switch values, nozzle geometry, body mass, waste and QA identities in memory.

## What the evidence covers

This extract fixes the first 1,156 consecutive 100 ms intervals after wet tick 29,318. The native solver had reached 2,931.8 s at the common start. The extract ends 115.6 s later. Each wet decision uses the preceding dry station command. Its measured outlet increment is the difference between adjacent cumulative CSV endpoints. The next dry station image arrives after that decision. The evidence includes 13,873 carriage states at 120 Hz including frame zero and all 69,360 package observations at 10 Hz. The first B package leaves the filling station on frame 13,860. A001 is still being filled at the cut.

| Event | Frame | Time since join |
| --- | ---: | ---: |
| Carriage dispatched | 12 | 0.1 s |
| Prime begins under the indexed B head | 252 | 2.1 s |
| Retraction begins | 2,052 | 17.1 s |
| First pump request | 2,412 | 20.1 s |
| B clearance and first external belt command | 3,552 | 29.6 s |
| First observed B000 displacement above 0.1 mm | 3,564 | 29.7 s |
| A000 grant | 4,428 | 36.9 s |
| B000 grant | 7,968 | 66.4 s |
| A000 exits the filling station | 10,224 | 85.2 s |
| B000 exits the filling station | 13,860 | 115.5 s |

The supported B000 position stayed constant at the recorded 10 Hz endpoints through dispatch. The lowest measured vertical support on EXT_B was 1.0993 N and the maximum sampled speed was 0.00000411 m/s. At every interval, the verifier projects each nozzle tip into the local coordinate frame of all 60 bodies and checks the cup independently. It assigns liquid only with a matching receiving aperture and a valid grant history. This keeps the first cup draw separate from the first package.

The cup collected 255.742135 g. The recorded 95 strokes left 20 g in the cup, 10 g in the suction line and 225.742135 g in the receiving vessel. The reader checks liquid mass, tracer and enthalpy in those locations and the packages. The largest error between package rigid mass and tare plus reconstructed contents was 8.89 × 10⁻⁸ kg or less. A full utility or energy balance lies outside this extract.

| First fill | Mass | Stock share | Provisional share band | Received after feed ended |
| --- | ---: | ---: | ---: | ---: |
| A000 | 1.006522 kg | 28.393651% | 27–33% | 6.278383 g |
| B000 | 1.005635 kg | 58.930351% | 57–63% | 6.138026 g |

The common mass range is 0.98–1.02 kg. Stock share equals cumulative marker mass divided by liquid mass times the reciprocal marker concentration of 2 × 10⁻⁶ kg per kg of stock. Each outlet continues delivering after its command closes, including about 6.09 × 10⁻⁸ kg for B000 after the head returns to idle. This is a model-based candidate grade. It supplies no independent laboratory assay, shipment approval, detector ranking or whole-plant qualification.

## Why the motion result remains negative

For each leg the verifier compares displacement along the rail with the integral of reported velocity, using both right endpoints and trapezoids at 120 Hz. It also compares each position difference divided by 1/120 s with the right-endpoint velocity. The limits are 2 mm per integral and 0.005 m/s per speed difference.

| Leg | Actual displacement | Right-endpoint integral | Trapezoid integral | Peak speed gap |
| --- | ---: | ---: | ---: | ---: |
| Outbound | 269.998 mm | 231.841 mm | 231.841 mm | 0.039733 m/s |
| Return | −269.996 mm | −251.221 mm | −251.220 mm | 0.013588 m/s |

Both travel legs fail. The two dwell periods meet those checks. The sign change on return must not cancel the outbound discrepancy. The evidence alone does not identify a cause.

## Source and data layout

The [index](../evidence/plantarena-controller-20261221/first_packages/index.json) binds the program, limits, source manifest, exact prefix lengths, hashes of the original decompressed bytes and compressed extract hashes. Two independent extractions on the acquisition host produced identical bytes. Every evidence file is below 1 MB. The reader pins the SHA-256 digest of the index and ignores the archived readback when recomputing results. These hashes detect changes relative to the supplied reader. They do not authenticate the acquisition host.

- `native.jsonl.gz` stores the native time, line 1 head A and line 2 head B totalizers in mass, tracer and enthalpy order, B's mass flow and valve position, and the two applied inlet commands from CSV columns applied[25] and applied[28].
- `dry.jsonl.gz` stores one S observation per interval. Fields are frame, dry tick, sequence, IW510–513, QW0–3, QW169–176, clock echo and external B command scaled by 2⁴⁰. `wet.jsonl.gz` stores wet tick, sequence, all written registers, QW and QL.
- Each `poses-*.bin.gz` stores 289 intervals in the exact body order in the index. Each body uses 11 little-endian binary64 values, consisting of world position in metres, quaternion in wxyz order, rigid mass in kg, and contents in kg, kg of marker and J. `stations.jsonl.gz` adds nozzle poses, external B movement, station status, and the measured supports and velocities for A000 and B000.
- The collector carriage, route, drain and first three QA grant streams retain their original lines. CSV and raw traces are projected by the [extractor](../../setup/extract_plant_startup.py) from the acquisition host's fixed source prefixes. Re-extraction requires those original files. The portable reader requires only the included projections.

The prefix provides no evidence of later stop, restart, support through export or sustained operation. It counts as zero new physical pairs.
