# Active pump and one-hour water reference

**The high-demand reference arm itself loses service.** Starting from the specified 3 m tank level, independent hydraulic equations predict 78.199 L of unmet demand in one hour even when the pump stays enabled. The frozen original downstream reference recorded 0.000199 L. Subtracting that reference materially changes the reported consequence.

This [offline reader](../../setup/reference_water_active.py) extends the [standby equations](RESERVE_EQUILIBRIUM_20261221_EN.md) to the active pump. Its [readback](../evidence/plantarena-controller-20261221/active01/active01.json) preserves both the original measurements and the independent arithmetic. No solver, detector, field device or new physical acquisition was used.

## What was compared

The original typed graphs connect the check-valved reserve either directly to the manifold or upstream of the filter. Each has one customer and a 10 m³ tank with independent inlet and return check valves. For each graph, the reference pump stays on. The test pump turns off over [360, 1800) seconds and restarts at 1800. Demand is 2.0000000001, 3.97 or 5.9999999999 L/s.

The release comparison covers 96 one-hour arms, comprising six graph and demand combinations, two accuracy settings, two roles and four builds. The 276,480 pump-on seconds include startup and post-standby recovery. The original 12 structure arms are cross-checked separately. Evaluating the same inputs across builds does not create independent replications.

The conditional check reads the recorded tank level and valve positions, then predicts pressure, delivery, pump, filter, storage and reserve flows. It uses no observed flow to select the hydraulic root. A second check propagates one hour from the original input state without feeding later levels, flows or valve positions back into the reference.

## Customer flow during pump operation

Each row covers 34,560 active seconds. A flagged second exceeds the existing 0.001 L/s exploratory screen. The local test evaluates the pressure law at measured pressure. The network test derives pressure from the observed tank head, link states and pipe equations.

| Build | Accuracy | Network flags | Local pressure-law flags | Peak network flow error | Peak pressure error |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original 2.2 | 10⁻⁴ | 2,722 | 2,724 | 0.112747 L/s | 1.47797 mm |
| Original 2.2 | 10⁻⁵ | 0 | 0 | 0.00000255 L/s | 0.00364 mm |
| 2.2, minimum two iterations | 10⁻⁴ | 0 | 0 | 0.00000255 L/s | 0.00364 mm |
| 2.2, minimum two iterations | 10⁻⁵ | 0 | 0 | 0.00000255 L/s | 0.00364 mm |
| Original 2.3 | 10⁻⁴ | 61 | 63 | 0.002759 L/s | 0.03639 mm |
| Original 2.3 | 10⁻⁵ | 61 | 63 | 0.002759 L/s | 0.03631 mm |
| Local 2.3 convergence limit | 10⁻⁴ | 0 | 0 | 0.0002812 L/s | 0.00374 mm |
| Local 2.3 convergence limit | 10⁻⁵ | 0 | 0 | 0.0002812 L/s | 0.00374 mm |

The original 2.2 result at 10⁻⁴ differs on both high-demand reference arms from second 2239 through 3599. All 2,722 flags followed one iteration. Changing the global accuracy removed these active flags, but [standby discrepancies persisted](RESERVE_EQUILIBRIUM_20261221_EN.md). In original 2.3, 59 of 61 active flags followed one iteration at 10⁻⁴. At 10⁻⁵ none did. Iteration count alone is insufficient to qualify a solver.

The two extra local-law flags occur at second 2238, one per high-demand reference layout. In the downstream 2.2 record at 10⁻⁴, the measured pressure differs from network equilibrium by about −0.0133 mm. The customer-flow residual is 0.00100409 L/s at the measured pressure and 0.00099910 L/s at the independently computed pressure. Both diagnostics are retained. Their counts are not merged.

## One-hour propagation and incremental loss

The calculation uses the original 60 s warmup and ten-second accounting blocks. It subtracts reference unmet volume after applying the positive part separately in each arm. Onset requires at least 0.1 L of incremental loss in a block. Recovery begins with the first pair of consecutive subthreshold blocks after the intervention. An absent shortage has no defined recovery. The high-demand runs remain unrecovered at the horizon.

| Demand | Reserve connection | Ideal reference | Ideal case | Ideal incremental | Frozen original incremental | Ideal onset / recovery |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 2.0000000001 L/s | Both | 0 L | 0 L | 0 L | 0 L | No effect |
| 3.97 L/s | Downstream | 0 L | 178.252 L | 178.252 L | 165.076 L | 1040 / 2680 s |
| 3.97 L/s | Upstream | 0 L | 191.223 L | 191.223 L | 178.091 L | 1040 / 2770 s |
| 5.9999999999 L/s | Downstream | 78.199 L | 836.086 L | 757.886 L | 822.168 L | 680 s / censored |
| 5.9999999999 L/s | Upstream | 78.199 L | 900.828 L | 822.628 L | 886.958 L | 680 s / censored |

The frozen studies put the 3.97 L/s onset at 1270 s and the largest-demand onset at 850 s. Differences in the reference and case can have opposite effects on the net estimate. At high demand on the downstream layout, the original reference misses about 78.2 L of deficit, while the case misses about 13.9 L. Their subtraction inflates the incremental estimate by roughly 64.3 L. At 3.97 L/s the reference is healthy, so the original incremental estimate is lower than the independent estimate.

The largest disagreement in direct-state incremental litres across both accuracy settings and all cells is 64.3304 L for original 2.2, 0.002051 L for minimum-two 2.2, 0.03822 L for original 2.3 and 0.003252 L for local-limit 2.3. The recorded pressure-based tank trend also agrees more closely in the latter two diagnostic builds, with peak level differences below 0.015 mm and 0.132 mm respectively. These comparisons preserve all historical outcomes. They establish numerical agreement for this panel only.

## Equations and numerical checks

The three frozen pump points are (0, 11.3), (4, 9.4), (9, 3) in L/s and metres. The source reservoir elevation is zero and enabled speed is one. Both releases use the three-point power function. Its coefficients follow algebraically from the supplied points, without fitting to a trajectory.

```
c = log((11.3 − 3.0) / (11.3 − 9.4)) / log(9 / 4) = 1.8181609208120033
k = (11.3 − 9.4) / 4^c = 0.15279588305686292
Y(x) = 11.3 − k x^c
```

The official [2.2 parser](https://github.com/OpenWaterAnalytics/EPANET/blob/4d8d82ddc260fce216af9321fc3d9a4646ac6827/src/input2.c#L423-L455) and [coefficient calculation](https://github.com/OpenWaterAnalytics/EPANET/blob/4d8d82ddc260fce216af9321fc3d9a4646ac6827/src/input3.c#L2101-L2128) select this law. The [2.3 validation code](https://github.com/OpenWaterAnalytics/EPANET/blob/8a15ba7c7eb216aaa33dcf19b6276149bbc196eb/src/validate.c#L155-L182) implements the same expression. The [active pump routine](https://github.com/OpenWaterAnalytics/EPANET/blob/8a15ba7c7eb216aaa33dcf19b6276149bbc196eb/src/hydcoeffs.c#L848-L905) sets the speed and sign conventions.

Let *x* denote pump flow, *Y* its discharge head, *F* the filter head loss and *H* manifold head. The reserve contributes *s*. Its flow through an available forward valve is the positive head difference divided by its Hazen–Williams coefficient, raised to 1/1.852. All pipe coefficients and minor losses use the [standby unit conversion](RESERVE_EQUILIBRIUM_20261221_EN.md).

- Upstream, compute *s* from 7.6 − *Y* and then *H* = *Y* − *F*(*x* + *s*). The combined source flow crosses the filter.
- Downstream, compute *H* = *Y* − *F*(*x*) and then *s* from 7.6 − *H*. Only the pump flow crosses the filter.
- Net storage flow *w* is positive when the manifold drives the two inlet pipes through the open level gate, and negative when tank head drives the separate return. Each path has 4 m of 150 mm pipe, roughness 120. An unavailable branch contributes zero. Customer delivery is *q* = *x* + *s* − *w*.
- As *x* increases, *Y* and *H* decrease. Reserve inflow cannot decrease and net charging cannot increase. The customer flow therefore rises while available pressure falls. Bisect *x* over [0, 9] L/s against full-demand saturation or the partial-service equation *H* − outlet loss(*q*) = 8(*q*/*D*)².

The reference uses 55 bisections. Tiny head differences can make an inverse storage calculation ill-conditioned. After locating the root, the reader refines the smooth customer relation, obtains net storage by continuity on the active storage branch, and checks head losses and mass residuals again. The largest raw active delivery bracket was below 2.0 × 10⁻⁷ L/s. The reader refuses a screen comparison within that bracket. These floating-point checks do not bound modeling error.

### Actuator state and check valves

The [binary output writer](https://github.com/OpenWaterAnalytics/EPANET/blob/8a15ba7c7eb216aaa33dcf19b6276149bbc196eb/src/output.c#L397-L418) stores node and link arrays in order, including [link status](https://github.com/OpenWaterAnalytics/EPANET/blob/8a15ba7c7eb216aaa33dcf19b6276149bbc196eb/src/output.c#L545-L549). The reader verifies the little-endian 20012 header, node and link IDs, endpoints, type codes, report count and closing signature. It checks the binary pressure, delivery and branch flows against pinned CSV states. The WNTR scoring path rounds flow to binary32 during conversion into m³/s. Repeating that conversion with the standard library reproduced the published volumes and onset labels. The largest direct-versus-published incremental difference was below 0.000774 L.

For propagation, the initial free surface is at 9 m. The high-level relay closes at level 3.8 m and reopens below 3.5 m with the [one-step volume anticipation](https://github.com/OpenWaterAnalytics/EPANET/blob/8a15ba7c7eb216aaa33dcf19b6276149bbc196eb/src/hydraul.c#L594-L602) used by these releases. The independently propagated relay matches every recorded gate decision. Pump-off steps use the single-customer standby equations. Pump-on steps use ideal directional check valves without memory. At each second the calculated change in head is net flow times 0.3048³ divided by 28.317 and by the tank area. No observed level resets the propagation.

Check-valve states remain a separate uncertainty. Both 2.3 builds switched the inlet check valve 407 times on the high-demand downstream case during continuous pumping and once upstream at each accuracy setting. The first closed states with a positive inlet gradient occurred at seconds 3193 and 3419, respectively. The 385 positive-gradient closed samples stayed inside the solver's 0.1524 mm head band. Reopening ideal directional paths at the same head changed computed net tank flow by up to 0.00618 L/s and customer delivery by up to 0.00005821 L/s. Small negative branch readings reached approximately 0.00000116 L/s. They are retained in the reported residuals. No claim is made about physical valve wear, mechanical switching times or water hammer.

The maximum simultaneous change from moving the reserve connection at fixed head and ideal check-valve direction was 1.106 L/s in reserve supply but less than 0.000349 L/s in customer delivery. The much larger full-hour difference reflects storage history as well as instantaneous pressure.

## Reproduce

The [tests](../../tests/test_water_active.py) use independently constructed full-demand, partial-demand and reverse tank-flow examples, relay and check-valve controls, mutated curve and binary rejection, and the complete local panel. An initial test fixture specified 5.9 L/s of pump flow and implied downstream demand above the supported 6 L/s. The synthetic fixture was corrected to 5.8 L/s. No archived input, limit or result changed. All ten tests passed on rerun.

Run with Python 3.11 or later at the acquisition checkout. Required data include the original typed structure, the local 2.2 and 2.3 source trees, the version and limit archives, and their pinned reader sources. The compact receipt cannot reconstruct missing native records.

```powershell
python -I -S -B setup/reference_water_active.py --output outputs/active-water-new.json
python -I -S -B tests/test_water_active.py
```

The two diagnostic variants remain isolated research controls. The directory called `original_23` under `limit01` is a legacy driver alias for the locally modified build. The [local-limit protocol](../../setup/pda_local_limit.py) changes the customer-flow convergence test only. Neither experiment replaces the installed runtime or provides a formal score.
