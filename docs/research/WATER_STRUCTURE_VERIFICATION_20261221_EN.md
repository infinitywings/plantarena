# Independent readback of the reserve connection pilot

21 December 2026 · PlantArena local hydraulic development study

**All six structural comparisons can be reconstructed from their native files. Physical service validity remains open.** At two of the three demand settings, moving the checked reserve upstream of the filter changed reserve flow, service loss and alarm coverage. Six individual runs also departed from the stated pressure-dependent demand relationship. Use the quantities below to describe solver outputs within this pilot.

## Controlled change

Both designs use a source, pump, filter, checked reserve, distribution manifold, customer and a 10 m³ buffer with separately checked inlet and return. The initial storage is 7.5 m³. Only the reserve connection changes. In the downstream variant it enters the manifold after the filter. In the upstream variant it joins at the pump discharge, so both sources traverse the filter. Each reference runs with the pump enabled. Its paired case has a scheduled pump standby from 360 s inclusive to 1,800 s exclusive. All runs cover one hour.

The [standalone reader](../../setup/audit_water_structure.py) uses Python's standard library. It reads the saved INP files, EPANET report text, native little-endian binary control and result records, CSV boundaries, observation streams, decision streams and adjudication artifacts. It imports neither the producer nor the detector. The study contains one lineage with two structural variants and three decimal demand settings. These six pairs do not establish performance across six independently held-out families.

The audit checks the frozen inventory of 153 files and acquisition source pins. It verifies the profile edges, graph quantities, single-feed manifold, merge interface, tank dimensions, check valves, pump curve and operating schedule. Every effective INP token must agree with its prior matched input except the permitted endpoint. The binary reader separately verifies graph incidence, labels and link types, pressure and flow units, sample count, warning flags and terminal record. Across all downstream arms the 30 designated INP, binary, boundary, observation and score files exactly match the earlier decimal study.

## Native service and warning persistence

The service calculation covers 354 ten-second blocks after a 60 s warm-up. For each arm, subtract delivered volume from demand in each complete block before applying the zero floor. Then subtract reference loss from case loss. The excess column sums all blocks. A block qualifies as affected at 0.1 L of extra loss. Coverage counts positive one-second decisions inside qualifying blocks. Alarm lead refers to the first qualifying block. Recovery needs two consecutive below-threshold blocks beginning no earlier than pump reactivation.

| Demand, L/s | Reserve join | Reserve supplied in case, L | Excess, L | Lead, s | Coverage while affected | Recovery start, s |
|---|---|---:|---:|---:|---:|---:|
| 2.0000000001 | Downstream | 0 | 0 | Undefined | No affected time | No shortage |
| 2.0000000001 | Upstream | 0 | 0 | Undefined | No affected time | No shortage |
| 3.97 | Downstream | 1,394.81 | 165.08 | 895 | 340 / 1,410 (24.11%) | 2,680 |
| 3.97 | Upstream | 1,229.75 | 178.09 | 895 | 353 / 1,500 (23.53%) | 2,770 |
| 5.9999999999 | Downstream | 5,109.34 | 822.17 | 488 | 789 / 2,750 (28.69%) | Unobserved |
| 5.9999999999 | Upstream | 4,749.52 | 886.96 | 488 | 818 / 2,750 (29.75%) | Unobserved |

All three references and the lowest-demand case had no reserve exposure. Between variants their reported deliveries and alarms agreed exactly. The largest storage difference in those controls was 2.981 × 10⁻⁶ m³. In the exposed cases upstream connection increased reported excess by 13.01 and 64.79 L respectively. The filter dissipated 8.30 versus 9.51 kJ at 3.97 L/s and 10.40 versus 19.07 kJ at the highest demand. These changes are consistent with the altered flow path.

The reader reconstructs the public passive detector using the 30 s drop in tank volume and its strict 0.05 m³ threshold. It checks 43,200 raw outputs including warm-up and 42,480 scored opportunities, exact release times, one-second merge gaps, alarm grouping, clean periods and eligibility. Both low-demand alarms began at 388 s despite no incremental shortage. Both cells remain ineligible for a consequential-event score. The two exposed demand levels retained their first warning times across variants. The number of changed positive decisions was 13 at 3.97 L/s and 29 at the highest demand. Early warning alone does not measure sustained coverage. The study assigns no formal rank.

## Hydraulic checks and limits

The reader inspected 43,212 native endpoints and integrated 43,200 intervals. It reconstructs junction continuity directly from the incidence matrix. With upstream supply the filter accepts pump flow plus reserve flow. With downstream supply the reserve joins the filter discharge. It also checks both tank connections, status signals, disabled flow, one-way flow, tank limits and the pressure drop along passive flow. Storage ranged from 1.48495 to 9.49910 m³ over the twelve runs. No reverse pump flow was reported.

| Diagnostic | Largest observed magnitude | Limit |
|---|---:|---:|
| Tank one-step residual | 3.007 × 10⁻⁶ m³ | 10⁻⁵ m³ |
| Hourly net volume residual | 2.695 × 10⁻⁵ m³ | 10⁻⁴ m³ |
| Nodal continuity residual | 1.026 × 10⁻⁸ m³/s | 10⁻⁶ m³/s |
| Reverse flow through a check valve | 1.156 × 10⁻⁹ m³/s | 10⁻⁸ m³/s |
| Instantaneous hydraulic power residual | 0.001133 W | 0.05 W reader check |
| Active pump head versus three-point curve | 1.159 × 10⁻⁶ m | 2 × 10⁻⁵ m reader check |

The first four limits come from the freeze. The two extra numerical checks were introduced in this readback. Pump hydraulic power uses ρgQΔH with ρ = 1,000 kg/m³ and g = 9.81 m/s². The balance includes reserve head, customer and storage ports and passive dissipation. The reported electrical energy and calculated hydraulic energy are consistent with nominal 75% efficiency to within 0.002 absolute fraction. A separate Hazen–Williams and minor-loss approximation differed from endpoint head losses by at most 0.000305 m. This is a hydraulic energy check within a simulation. It cannot establish electrical calibration, contamination, water quality or field realism.

## Pressure-law discrepancy

The INP specifies PDA with minimum pressure 0 m, required pressure 8 m and exponent 0.5. The reports identify PDA and show no convergence warnings. The binary warning flags are zero. For each customer row the reader separately evaluates requested flow multiplied by the square root of the pressure fraction, clamped between zero and one.

At the frozen 0.001 L/s review threshold, 3,614 scored seconds depart from this ideal law. Each row below applies separately to **each** of the two topologies.

| Arm | Seconds above threshold per topology | Peak difference, L/s | Peak time, s |
|---|---:|---:|---:|
| 3.97 L/s case | 262 | 0.105419 | 1,275 |
| Highest demand reference | 1,362 | 0.113312 | 3,599 |
| Highest demand case | 183 | 0.167849 | 851 |

For example, the upstream high-demand case at second 851 reported 7.558663 m pressure and 5.9999995 L/s through both the customer and the outlet. The ideal relation yields 5.8321508 L/s. At second 852, 7.558811 m and 5.8322077 L/s agree with the formula within 0.000001 L/s. Pairing the same decisions with pressure one sample earlier or later still leaves 183 or 185 discrepancies in that arm. A one-second shift does not explain this pattern.

Mass and head continuity can hold for a flow that disagrees with its demand relationship. The original native deliveries, outcomes and eligibility remain unchanged. This audit identifies an inconsistency and does not establish its solver-level cause. Any convergence experiment requires a separate acquisition and claim.

## Reproduction

Use the original acquisition checkout. The [tests](../../tests/test_independent_water_structure.py) examine adverse graph, flow, timing, pressure, alarm, warm-up, coverage and warning cases. Eleven tests passed under isolated standard Python. Pytest also reported 26 passing subtests. The first audit attempt expected no space between the label and the sequence of dots on the PDA report line. It failed at that parser check. The second accepted the actual whitespace while retaining the same mandatory PDA label, binary checks, thresholds and native inputs. Keep both receipts.

```powershell
$py = 'outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$study = 'outputs/plantarena_structure_20261221/trial01'
$dest = 'outputs/plantarena_structure_review_20261221'
& $py -I -S -B tests/test_independent_water_structure.py
if ($LASTEXITCODE -ne 0) { throw 'Tests failed' }
& $py -I -S -B setup/audit_water_structure.py $study --output "$dest/recheck01.json"
if ($LASTEXITCODE -ne 0) { throw 'Review failed' }
Get-FileHash -LiteralPath "$dest/recheck01.json"
```

Choose a fresh filename on every rerun. The compact [first reader failure](../evidence/plantarena-controller-20261221/structure/review01.json) and [verified readback](../evidence/plantarena-controller-20261221/structure/review02.json) are archived. Their source inputs remain local. The successful receipt has SHA-256 `fc0f6d28f2deb440da18814fd5a27ad5ddc76b86bc714646bab27c598e1e520b`. The acquisition receipt is `1cd5ede1e286fb536a9ba4621f3c6b3a074a8d9f5273a89e7c6cc0778de2106e`. The pre-run freeze is `e56123ca6f61ef52053bfedb591812ff9b9f81ce6e5e238175616a00cc874578`.
