# Where the wet energy error appears and how cleaning overlaps collection

**The wet process exceeds the registered 2 J limit before the first head opens.** Most of its signed residual is downstream of the reactors. Both lines subsequently finish the three-rinse control sequence, while solution from the previous charge continues through the collection heads. The prefix has no production qualification.

## Two errors of opposite sign

The [release audit](../../setup/review_wet_release.py) partitions the 46 wet stores into twelve disjoint control volumes. Each outgoing retained line is included up to its downstream meter. Internal crossings cancel once. The largest discrepancy between the sum of all zones and the independent wet ledger was 1.38 × 10⁻⁹ J and 9.77 × 10⁻¹⁵ kg. The analysis uses all 40,101 original grid rows through 4,010 s. See the [signed calculations](../evidence/plantarena-recovery-20261222/joint/live05/release4010.json).

| At 3,419.9 s | Signed residual in J |
|---|---:|
| A buffer and downstream hose | −0.655148 |
| A receiver and both head hoses | −0.756046 |
| B buffer and downstream hose | −0.463126 |
| B receiver and both head hoses | −0.079073 |
| Four downstream zones combined | −1.953393 |
| Entire wet process | −2.000964 |
| Recovery and phase equipment | +6.089607 |
| Utility and junction remainder | −0.000412 |
| Combined | +4.088231 |

The four downstream zones account for 97.62% of the wet residual magnitude at the crossing. Their contribution is −4.799401 J at 3,748.9 s when the wet magnitude peaks at 4.866006 J within the first 4,010 seconds. First head commands occur later at 3,902.8 s. In the early window before the A buffer's outgoing line first changes, the A buffer alone has an apparent −0.430347 J residual by 3,368.9 s. The equivalent B observation is −0.440135 J by 3,414.0 s. The stationary outlet test ends at the first detectable change, even if it is numerically tiny. The data do not establish unobserved valve-inlet fluxes or between-sample conditions.

The effective inventory implementation at the [wet vessel boundary](../../models/materialflow/CPSWetProduction.mo) allows mass and internal energy as alternate states. The [operating configuration](../../models/materialflow/CPSWetBuildings.mo) prefers level and temperature. The observed deviation is consistent with integration drift when converting nonlinear coordinates. This remains a hypothesis. The queued short experiment changes tolerance and drum scales. Since it ends before the first release, it cannot validate a downstream fix. A later matched release test must retain both outlet hoses, thermal work, crossings and the same independent gates. Check the numerical state choice in generated metadata and compare independently derived liquid properties before drawing a conclusion.

## Simultaneous cleaning and collection

The [controller witness](../evidence/plantarena-recovery-20261222/joint/live05/live05-prefix07.json) and [portable calculation](../evidence/plantarena-recovery-20261222/joint/live05/cip4570.json) reconstruct the first 45,701 wet observations. Rinse starts and ends use the controller measurement grid. Every rinse has positive water, reactor and waste receipts. The final endpoint closes the last interval. For the overlap metric, count a 100 ms interval only if both the drain and collection totalizers advance by more than 1 mg on the same lane.

| Quantity | Line A | Line B |
|---|---:|---:|
| Cleaning start, s | 3,699.8 | 3,709.7 |
| Three rinses completed, s | 4,555.1 | 4,568.6 |
| First rinse flow into reactor, s | 3,748.8 | 3,758.6 |
| Hot circulation above criterion, s | 60.0 | 60.0 |
| Total rinse water, kg | 12.1222 | 12.1860 |
| Waste crossing through declared end, kg | 12.5184 | 12.5815 |
| Further drain through 4,570 s, g | 7.62 | 7.59 |
| Reactor inventory at declared end, kg | 0.59173 | 0.59425 |
| Marker concentration relative to previous charge | 2.52% | 2.18% |
| Gross discharge during cleaning, kg | 10.0998 | 9.6963 |
| Simultaneous drain and discharge, s | 197.6 | 198.1 |
| Minimum receiver plus hose mass, kg | 9.7475 | 8.1792 |

The two receivers were already stocked and received 4.5646 and 4.0515 kg during cleaning. The largest absolute discrepancy of the receiver-plus-hoses mass ledger was below 4.3 × 10⁻¹⁰ kg. Buffer meter tails of 9.67 and 9.97 g after the transition to cleaning deserve explicit accounting. Only about 10.8 and 8.8 micrograms, respectively, crossed after first detected rinse flow into the reactors. These near-zero amounts cannot establish physical sanitation. The simulation represents bulk marker transport. The waste includes earlier residual inventory. Gross collection includes prime and tails, with no claim for finished units or dry custody.

Through 4,570 s, peak magnitudes were 7.409730 J for phase equipment, 5.883683 J for the wet process and 4.855948 J combined. The two earliest permitted new charges remain at 6,000 and 6,060 s. Recipe completion at this checkpoint refers to the cleaning operation only.

## Two return windows, two physical origins

The [return ledger](../evidence/plantarena-recovery-20261222/joint/live05/returns5160.json) reconstructs both S102 admission windows through 5,160 s from 51,601 rows. It separates the timestamp of an accepted flow from the liquid's origin. The [owner checkpoint](../evidence/plantarena-recovery-20261222/joint/live05/live05-prefix08.json) independently places the first above-threshold readings at 3,295.3 and 5,047.3 s. The interval starts are 100 ms earlier.

| Admission window in s | Total kg | Lot 1 kg | Lot 2 kg | Untagged kg | Mean marker ppm |
|---|---:|---:|---:|---:|---:|
| 3,295.2–3,341.8 | 0.559200 | 0.529631 | 0 | 0.029569 | 1.97692 |
| 5,047.2–5,159.4 | 1.343940 | 0.063054 | 1.277905 | 0.002981 | 2.01509 |

The second interval carried 63.05 g from the first extraction. Assigning all of its accepted volume to the second extraction would count carryover and untagged liquid as new material. The downstream threshold of 1 mg had not been crossed for either recovered origin at any stock feed or active head. The declared second charges start no earlier than 6,000 and 6,060 s. The total condensate meter read 3.26560 kg. It is a separate stream from the 1.90314 kg admitted to stock.

The three original energy failures were still present. The peak magnitudes through this checkpoint were 8.8980 J for phase equipment, 5.8837 J for the wet process and 6.3475 J combined. The recovery windows do not confer full cycle or production credit.

## Reproduce

Use CPython 3.12 with the standard library from the checkout. The first tool uses the two [prior archives](WET_ENERGY_SCREEN_20261222_EN.md). The second adds the [next 5,600 raw rows](../evidence/plantarena-recovery-20261222/joint/live05/rows40101-45700.zip). The three files reconstruct a 339,829,415-byte native stream with SHA-256 `27c2999fa00d3ec8a8c1f44b06b60436c64ea5c5d1daffa94d34296d099ec8df`. The portable checks can succeed only while retaining the energy failure.

~~~powershell
python -I -S -B setup/review_wet_release.py
python -I -S -B setup/review_cleaning_overlap.py
python -I -S -B setup/review_recovery_windows.py
~~~

The third tool also reads the [5,900-row continuation](../evidence/plantarena-recovery-20261222/joint/live05/rows45701-51600.zip). Its full combined native CSV SHA-256 is `e0031ec6c154687d7aaf913b1d9ca9dd804cadf74401cd47b00bf73fe33e26dd`.
