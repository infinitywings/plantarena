# Standby equilibrium on the two reserve layouts

**The largest water delivery discrepancy begins while the reserve is still closed.** Solving the pipe and pressure equations from tank level alone recovers every standby second previously flagged by the customer pressure-law check. The six original structure cases show the same pattern as their EPANET 2.2 comparison runs. Preserving mass at each junction did not guarantee a physically consistent customer demand.

This is an offline diagnostic of the [guarded structure study](WATER_STRUCTURE_20261221_EN.md). The [reader](../../setup/reference_water_equilibrium.py) inspects the saved inputs, release sources and recorded states. It never invokes a hydraulic engine or substitutes computed values into the benchmark. The [receipt](../evidence/plantarena-controller-20261221/equilibrium01/standby01.json) records the numerical comparison, its scope and input hashes.

## Evidence and scope

The pump is scheduled off for 1,440 one-second intervals from second 360 inclusive to 1800 exclusive. The native traces cover three requests (2.0000000001, 3.97 and 5.9999999999 L/s), two reserve join points, two accuracy settings (10⁻⁴ and 10⁻⁵), and three builds. Each build contributes 17,280 standby samples. These are repeated deterministic conditions. They provide no independent population confidence interval.

The reader checks the original structure receipt, the separate version report, their referenced source and build pins, and the state CSVs and binary hashes for all 72 arms. For the equations it uses only the 36 standby case windows. Pressure-dependent delivery when the main pump is running requires a different network reduction. No pump-on interval is inferred from this result.

Every standby sample had zero tank inlet flow, positive tank discharge and a level strictly inside the permitted 0–4 m range. The reference additionally checks that its predicted flow stays in this discharging regime. This excludes the parallel fill path in both layouts. The closed main pump isolates the primary source. The reserve connects directly to the manifold downstream, or through the filter upstream. Customer elevation is zero. The reserve head is 7.6 m and the tank floor is at 6 m.

## Independent equations

The [acquisition code](../../setup/pda_version_trial.py) records the buffer pressure head multiplied by 2.5 in the field named `volume_m3`. Recover the observed free-surface head as 6 plus that field divided by 2.5. The conditional solution uses no observed customer pressure, demand flow, outlet flow or reserve flow as an input. Those observations are comparison targets only.

For nonnegative flow *q* in L/s, a pipe consumes *a q*¹·⁸⁵² + *b q*² metres of head. With length *L* in metres, roughness *C*, loss coefficient *K* and diameter *d* in feet, the coefficients are

```
a = 4.727 L / (C^1.852 d^4.871 28.317^1.852)
b = 0.3048 × 0.02517 K / (d^4 28.317²)
```

These conversions follow the pinned OpenWaterAnalytics releases. The [2.2 resistance formula](https://github.com/OpenWaterAnalytics/EPANET/blob/4d8d82ddc260fce216af9321fc3d9a4646ac6827/src/hydcoeffs.c#L95) and [2.3 resistance formula](https://github.com/OpenWaterAnalytics/EPANET/blob/8a15ba7c7eb216aaa33dcf19b6276149bbc196eb/src/hydcoeffs.c#L132) agree. The [2.2 input conversion](https://github.com/OpenWaterAnalytics/EPANET/blob/4d8d82ddc260fce216af9321fc3d9a4646ac6827/src/input1.c#L610-L619) and [2.3 conversion](https://github.com/OpenWaterAnalytics/EPANET/blob/8a15ba7c7eb216aaa33dcf19b6276149bbc196eb/src/input1.c#L590-L600) include minor losses. The [unit constants](https://github.com/OpenWaterAnalytics/EPANET/blob/8a15ba7c7eb216aaa33dcf19b6276149bbc196eb/src/types.h#L75-L83) give 0.3048 m/ft and 28.317 L/s per ft³/s. No constant was estimated from the trajectories.

| Path | Length | Diameter | Roughness | Minor loss K |
| --- | ---: | ---: | ---: | ---: |
| Tank return check valve | 4 m | 150 mm | 120 | 0 |
| Customer outlet | 12 m | 120 mm | 120 | 0 |
| Reserve check valve | 80 m | 80 mm | 120 | 0 |
| Additional upstream filter | 15 m | 120 mm | 120 | 3 |

Let *D* be nominal demand and *p* customer pressure head in metres. Delivery is zero for nonpositive pressure, *D*√(*p*/8) for 0 < *p* < 8 and *D* above that range. The independent solution uses the ideal clipped law and monotone pipe losses. It does not numerically reproduce the solver's barrier functions, low-flow linearization or check-valve hysteresis.

1. With the reserve closed, test full demand against the combined tank-return and outlet losses. When pressure is inadequate, bisect the delivery *q* between zero and *D* until the computed pressure equals 8(*q*/*D*)². Increasing *q* increases required pressure and lowers available pressure, giving one solution.
2. If this solution's manifold head is below 7.6 m, let *s* denote reserve flow. Subtract the reserve path loss at *s* from 7.6 m to obtain manifold head *h*. Include both filter losses upstream. From tank head *H*, return flow is max(0, (*H*−*h*)/*a*ᵣ) raised to 1/1.852. Its sum with *s* gives *q*. Increasing *s* lowers *h*, increases *q* and increases required pressure. Bisect *s* between zero and *D*. Reject a solution if the tank is no longer discharging.
3. Compare equilibrium with recorded flow, pressure and the two supply branches. After 48 bisections the largest observed flow bracket was below 2.60 × 10⁻¹¹ L/s, with a pressure bracket below 3.23 × 10⁻¹³ m. These are floating-point bracket widths. They cannot bound model-form or instrument errors.

## Conditional comparison

The previous diagnostic used a 0.001 L/s customer-flow screen. Here it is also applied to the difference between recorded and equilibrium delivery. It remains exploratory. The interval list is identical at both accuracy settings and on both layouts.

| Build | Above screen / 17,280 | Peak delivery error | Peak pressure error | 3.97 L/s intervals | 5.9999999999 L/s intervals |
| --- | ---: | ---: | ---: | --- | --- |
| Original 2.2 | 1,780 | 0.166923 L/s | 2.399406 mm | [1014, 1276) | [669, 852) |
| 2.2 with a two-iteration minimum | 0 | 0.00000719 L/s or less | 0.028175 mm | None | None |
| Original 2.3 | 28 | 0.002751 L/s or less | 0.037664 mm | [1014, 1019) | [669, 671) |

The lowest demand had no flagged samples. Every flagged step terminated after one iteration and occurred before reserve admission. The largest tee mismatch was below 0.0000142 L/s. The largest discrepancy in one-second level change computed from the recorded tank discharge was below 3.16 × 10⁻¹³ m. These two small continuity residuals coexist with the customer-law deviations.

The [2.2 convergence check](https://github.com/OpenWaterAnalytics/EPANET/blob/4d8d82ddc260fce216af9321fc3d9a4646ac6827/src/hydsolver.c#L641-L686) tests the signs of demand and pressure. The [2.3 check](https://github.com/OpenWaterAnalytics/EPANET/blob/8a15ba7c7eb216aaa33dcf19b6276149bbc196eb/src/hydsolver.c#L705-L740) also compares solved demand to the pressure law with tolerance 0.0001 ft³/s, or 0.0028317 L/s. The latter permits differences larger than the study screen. The results are consistent with early termination near pressure deficiency. The separately named two-iteration build is a diagnostic intervention. This evidence does not establish a general correction for other networks.

## Reserve sensitivity and its bound

Eight one-second discrepancies in the presence of positive reserve flow occur at second 1279 for 3.97 L/s in the diagnostic 2.2 and original 2.3 runs. The ideal opening has already occurred, while recorded reserve flow remains zero until second 1280. In each case the closed-branch manifold head is within the [default head tolerance](https://github.com/OpenWaterAnalytics/EPANET/blob/8a15ba7c7eb216aaa33dcf19b6276149bbc196eb/src/input1.c#L27-L28) of 0.0005 ft, or 0.0001524 m. The [check-valve rule](https://github.com/OpenWaterAnalytics/EPANET/blob/8a15ba7c7eb216aaa33dcf19b6276149bbc196eb/src/hydstatus.c#L175-L200) can retain its previous status in that band. The archive exposes branch flow, so status is inferred. Both the ideal and held-closed customer predictions are recorded.

For a closed solution within that band, opening the reserve can raise manifold head by at most the band width *δ*. Outlet loss rises with delivery, so customer pressure also rises by at most *δ*. The local pressure-law derivative is bounded by *D*/(2√(8*p*ₘᵢₙ)), where *p*ₘᵢₙ is 7.6 − *δ* − outlet loss at *D*. This bounds the delivery difference below 0.000059 L/s across the three demands. Reserve flow itself is bounded by (*δ*/*a*ᵣₑₛ) raised to 1/1.852, at most 0.03552 L/s. This calculation applies only to the closed-versus-ideal choice inside the band.

At equal tank head, moving the reserve upstream reduces the ideal reserve contribution by up to 0.05950 L/s at 3.97 L/s and 0.09812 L/s at the largest demand. The simultaneous customer-flow reductions are at most 0.00000632 and 0.00002056 L/s. The tank supplies most of the difference. A comparison at equal time after depletion also reflects the preceding storage trajectory.

## Propagation from a single initial observation

For a separate check, initialize from the tank head at second 360 only. Solve equilibrium, then advance volume by tank discharge over one second. Recompute the next head using the cylindrical tank area from the input diameter and the original internal unit conversions. The coefficient is 0.3048³ divided by 28.317 times the reciprocal cross-sectional area, giving 0.00039999783297 m per one-second step at 1 L/s. This follows the [tank volume and head update](https://github.com/OpenWaterAnalytics/EPANET/blob/8a15ba7c7eb216aaa33dcf19b6276149bbc196eb/src/hydraul.c#L1054-L1089). No later observation updates this trajectory.

Volumes below sum the positive part of nominal demand minus delivered water after integrating each ten-second block over standby only. They exclude warmup, pump-on periods and recovery outside standby.

| Demand | Reserve | Original 2.2 recorded | From initial head | Difference |
| --- | --- | ---: | ---: | ---: |
| 3.97 L/s | Downstream | 87.713 L | 101.080 L | +13.367 L |
| 3.97 L/s | Upstream | 88.095 L | 101.456 L | +13.361 L |
| 5.9999999999 L/s | Downstream | 382.032 L | 396.224 L | +14.193 L |
| 5.9999999999 L/s | Upstream | 385.142 L | 399.316 L | +14.173 L |

The table uses the 10⁻⁴ setting and shows differences computed before rounding. Across all six cases and both settings the largest absolute disagreement was 0.001277 L for the two-iteration build and 0.009140 L for 2.3. The original 2.2 peak level disagreement exceeded 6 mm. Future comparisons should retain the independent pressure-law check alongside conservation and examine pump-on hydraulics separately. This result cannot validate a field installation or authorize formal scoring.

## Reproduce

Use Python 3.11 or later at the acquisition checkout root with the pinned release sources, original structure files and version comparison archives. Choose a fresh destination. The complete raw CSVs are required to regenerate the small receipt. The [tests](../../tests/test_water_equilibrium.py) include constructed solutions for both layouts, the closed-valve bound, unsupported states, altered input rejection, and the full recorded comparison when local evidence exists.

```powershell
python -I -S -B setup/reference_water_equilibrium.py --output outputs/standby-new.json
python -I -S -B tests/test_water_equilibrium.py
```

All ten tests passed on the acquisition host. The archived result is conditional on this graph, these heads and these three release builds. It introduces no new physical runs.
