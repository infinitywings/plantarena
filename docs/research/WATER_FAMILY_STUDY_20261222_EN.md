# Water delivery under scheduled pump standby

## What the study shows

An early warning and a sustained alarm answer different questions. The rolling rule warned early in every verified setting with qualifying shortage. Across 45,880 seconds in qualifying intervals its alarm was off for 31,491 seconds (68.6%). The inventory and guest rules stayed on throughout those intervals, but both exceeded the allowed clean alarm occupancy in 17 of the 23 affected settings. No rule is awarded a rank.

[Inspect the 32 primary settings](../evidence/plantarena-family-20261222/report.html) · [Review the eight reverse controls](../evidence/plantarena-family-20261222/repeat.html) · [Read the setup guide](../../distribution/plantarena-local/family/START_HERE.md)

## Design and denominators

The [registered design](../../configs/design/water_family_study_v1.json) fixes a one-hour horizon, warm-up, bounds, service calculation and monitor allocation. Two development pairs were excluded before fresh acquisition. The saved plan pinned 52 source files, the four panels, all 40 ordered pairs and all three bounded JSON rules before the first primary solve. The guest rule was supplied in an earlier trial. This is transparent development on one deterministic, uncalibrated model family.

The generator compiled a pump, protected tank, reserve supply, one or two parallel filter resistances and one or two equal demand outlets. The reserve joins upstream or downstream of the filter bank. The added links retain their physical dimensions, changing available conductance. Each configuration gets its own normal reference and a matched standby intervention over [360, 1800) s. Each arm contains 3,601 solver endpoints and 3,600 one-second intervals. Each monitor sees only stored volume at 1 Hz and its scale. A pair supplies 7,200 opportunities, of which 7,080 are scored, with a 300 s per-monitor wall allowance.

| Total L/s | Tank m³ | Planned | Passed physics | Qualifying shortage | Confirmed recovery | Still unresolved at one hour |
|---:|---:|---:|---:|---:|---:|---:|
| 4 | 12 | 8 | 8 | 8 | 8 | 0 |
| 3.97137 | 11.5 | 8 | 8 | 8 | 8 | 0 |
| 5 | 8 | 8 | 7 | 7 | 2 | 5 |
| 3 | 16 | 8 | 8 | 0 | 0 | 0 |
| **Total** | | **32** | **31** | **23** | **18** | **5** |

All 31 accepted pairs had distinct released inputs. All normal arms in this set had zero measured shortage. The 3 L/s panel had no qualifying incremental shortage. Recovery and early-warning rates are undefined there. The five unresolved cases were 017, 018, 019, 021 and 022. No end time was imputed.

## Physical evidence

For each 10-second interval after warm-up, subtract integrated delivery at each outlet from that outlet's requested volume, clip the result at zero and sum across outlets. Subtract the matched reference shortage. At least 0.1 L additional unmet demand qualifies an interval. Recovery marks the first clear interval in a confirmed 20-second dwell after restart. The reader separately reconstructs equipment, control transitions, head and pressure, pump power, junction and tank balances, individual direct demand residuals and the customer service boundary. It requires identical pre-standby hydraulic histories.

Case 023 used 5 L/s, 8 m³, two filters, one outlet and an upstream reserve. At 2,318 s, the open RESERVE_PIPE reported −0.0016391454 L/s. Its head difference was about −0.000000954 m. At 2,319 s the link was closed and flow was zero. This single reported reversal exceeded the predeclared 0.00001 L/s bound. It coincided with the head crossing. The data do not establish a physical field reversal or its numerical cause. Both native arms remain in the archive, with no detector files and no score. The bound was retained.

[Matched contrasts](../evidence/plantarena-family-20261222/contrasts.json) vary one design choice per edge within each demand and tank panel. Each factor has 15 usable edges of 16. Upstream reserve placement increased extra shortage on 11 and left four unchanged. Adding a parallel filter reduced shortage on 11 and left four unchanged. Splitting total demand across two identical outlets also reduced shortage on 11 and left four unchanged. Endpoints recur across contrasts. These are descriptive counts with no independence or population inference. Changing both total demand and capacity between panels prevents separate attribution to either quantity.

## Alarm interpretation

| Rule | Early among affected | Early and eligible | Clean alarm seconds out of 146,840 | Silent seconds out of 45,880 qualifying |
|---|---:|---:|---:|---:|
| Rolling drop | 23/23 | 23/23 | 16 | 31,491 |
| Inventory threshold | 23/23 | 6/23 | 15,946 | 0 |
| Guest rule | 23/23 | 6/23 | 16,863 | 0 |

All three rules had zero clean false starts. A continuing alarm can extend into a clean period. A clean occupancy limit therefore matters independently of the count of starts. The rolling rule reacts to rapid depletion. It may fall silent when inventory remains low but changes slowly. The next evaluation should preregister separate onset, persistence, clearance and burden measures before comparing new rules. No metric was altered after observing these results.

## Reproduction and cost

The primary arms used 108,438,342 bytes of native files. Measured acquisition time summed to 10.215 s and local review with scoring to 15.098 s. These sums exclude planning, final independent reread, installation and packaging. The longest recorded primary monitor pair took 0.073 s rounded up. Timings are local observations and depend on the host.

The eight primary configurations at 4 L/s and 12 m³ were acquired again in reverse order. All 16 native inputs, binary time series and direct CSV records matched byte for byte. Native report differences disappeared after removing date stamps. All eight pairs reproduced the service series, public inputs, alarm digests and eligibility. Repeats confer no additional sample size.

The [source kit](../evidence/plantarena-family-20261222/PlantArena-family-source.zip) built twice with identical bytes. The separate [evidence archive](../evidence/plantarena-family-20261222/registered01.zip) restored all 562 files exactly. A standard-library-only [independent verifier](../../setup/review_water_family.py) checked 658,440 primary and 169,920 repeat decisions without executing a detector or solver. Its [record](../evidence/plantarena-family-20261222/portable.json) matched the readback from a separate installation. [Measurements](../evidence/plantarena-family-20261222/measurements.json) preserve file comparisons, costs and the five-second window around the excluded observation.

| Artifact | SHA-256 |
|---|---|
| Source ZIP | `ed341597acf94503c7a4c1099c43bbe0adca9b9315c10f5f7d66fa718df6e735` |
| Evidence ZIP | `c595ee2e3ec34a5cb480ec2d633c55b41f9dcb36780913c5a6be9e63393e8594` |
| Original receipt | `2c71fa4e666ab19ed648a33e2e19dc6e0ad33b01fc0f7a51c5416c6a0e67db81` |
| Enrolled plan | `63399698e2d6ae053e87a6b54c40019725a5391f758f3f9c9e57b892f52eb893` |

A fresh Windows CPython 3.12 installation using the 24 local wheels and the separate, modified EPANET 2.3 diagnostic reproduced both raw arms for the guide's first example apart from native report timestamps. Both built-in alarm records matched case 001. The embedded schema's split and confirmation fields do not prove secrecy or independent confirmation. The kit includes no DLL, dependency wheels or field calibration. No water quality, adversarial robustness or whole-plant score is supported.
