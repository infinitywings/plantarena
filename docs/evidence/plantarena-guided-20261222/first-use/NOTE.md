# First study from the English guide

I used only START_HERE.md, CLI help, supplied runtimes and my own outputs. I checked the supplied DLL digest and used the guide’s recording pin. No installation, live robot run or retuning. Both plans contain the same rules from detector.json. My water rule watches for a 0.005 drop fraction over 20 seconds or storage below 45% of capacity. My fixture rule requires 12 consecutive occupied samples at 1 Hz. These were exploratory choices.

## Assumptions and results

I requested both reserve joins. I treated “parallel filters” as two identical paths, as the translation suggests. The detail table labels the count as coming from the brief although the number was inferred. I accepted 12 m³ at 75% full, a guarded fill and 4 L/s total requested flow split equally. The pump stopped from 360 to 1,800 s in each case. Each comparison used a one-hour reference and excluded the first 60 s.

| Reserve | Extra shortfall | Each outlet | Onset | Recovery | Silent during shortage |
|---|---:|---:|---:|---:|---:|
| At manifold, downstream | 138.01 L | 69.007 L | 1,170 s | 2,730 s | 322 of 1,560 s |
| Before filters, upstream | 141.24 L | 70.620 L | 1,170 s | 2,760 s | 327 of 1,590 s |

Both references had zero shortage. My rule warned at 376 s, 794 s before each onset. It passed both checks with zero false starts and zero alarm seconds in 9,390 clean seconds. I checked outlet sums before rounding. These results leave the actual reserve connection unknown.

I replayed three jobs per arm, seed 207, with the 15 s hold on case job 2. The 75 s budget from birth gave one new miss, job 2 due at 156 s and delivered at 159 s. The fixed calendar gave two new misses, jobs 2 and 3. I checked both from the 60 Hz ticks. Signals differed at 44 s, before the hold at 123 s, so the hold alone cannot explain all differences. My alarm started at 127 s for job 2, a 29 s lead. It failed the false-start gate with three reference and two case false starts and 5 alarm seconds across 581 clean seconds.

## Commands and evidence

From the extracted kit directory I used the installed Python for steps 01–04 and 07–08, base CPython 3.12 for 05–06. Each numbered .args.json stores the exact arguments after the interpreter. Matching .out, .err and .exit files preserve first attempts. Set PLANTARENA_EPANET23_DLL to the supplied DLL. Use fresh destinations for any repeat.

- 01–02 ran plan with the two briefs and the same --candidate ../guest01/detector.json.
- 03–04 ran run --plan with each reviewed --plan-sha256 and the recording for replay.
- 05–06 ran -I -S -B setup/plantarena.py verify --folder with both outer pins.
- 07–08 repeated verification without -S and with --rebuild-plan.

The sandbox initially denied creating this empty folder. A scoped retry succeeded. All eight CLI commands exited 0 on the first attempt. Water emitted the documented dependency deprecation warning. The water run prints an inner plan hash first. Use the final pair below. Both verification methods passed with 2/2 water pairs (42,480 decisions) and 1/1 replay pair (1,854 decisions), including built-ins. No settings were withheld or failed. I also checked the outer file hashes directly.

~~~
detector file  6bef02ef785ce545c260b7f06e6a1cd2d69930c7b8ca80f9e9e5b1a2ac04afc4
candidate ID   5fdf0a1d544c966c7549e7f6b7ed834c625f154d2ebe2c62345bf113947ec480
water plan     e1b4524925657dadf91589d40fd7b90a2b1967c9e1d17a7d7dc5b9730b01f538
water receipt  ad3f99d07afd0c7eabafbc3f0f2b06144aab7bd289569abe4739ba6e0c0b9692
robot plan     33dcdc3a340f813f91072d090c9d8e3213933141760371aac239958353b0d0d7
robot receipt  d1eb50b1447ba7b05dbc52fe7cbd93e6782b2b54c82938c2d63f01f161df9b43
~~~