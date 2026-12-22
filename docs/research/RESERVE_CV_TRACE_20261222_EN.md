# Why the upstream reserve stayed open for one reversed sample

22 December 2026 · Local numerical diagnostic · [Iteration readback](../evidence/plantarena-bridge-20261222/cvtrace/review.json)

**At 2,106 s the check valve retained its open state inside both EPANET status tolerances. At 2,107 s the second iteration closed it on reverse flow while the head difference was still inside the tolerance band.** The original upstream case remains withheld for BACKFLOW. All three instrumented hydraulic binaries matched the corresponding full original files byte for byte, including all 3,601 endpoints.

## The recording and the two rules

The 8 m³ tank case requests 4.137 L/s from the checked split-storage network. RESERVE_PIPE points from RESERVE to PUMP_OUT, upstream of FILTER. The main pump returned at 1,800 s. As tank inventory recovered, reserve flow approached zero. At 2,106 s, the native binary recorded −0.000106831845 L/s through the open valve. Integrated as a single left-endpoint second, this corresponds to 0.106832 mL in the reverse direction. This value is a numerical observation and cannot establish actual leakage or bound the counterfactual customer shortage.

The independent project guard withholds an arm if reverse flow exceeds 0.00001 L/s, or 10⁻⁸ m³/s. The observed magnitude was 10.68 times the project limit. The producer's basic mass balance passed because a negative branch can still conserve flow. The independent direction check supplied the missing constraint.

The local diagnostic starts from the [previously reviewed EPANET 2.3 variant](PDA_NUMERICAL_VALIDATION_20261221_EN.md). Its customer demand convergence change is separate from the check-valve decision. In the pinned source, src/input1.c lines 27–28 and 112–113 initialize the default head and flow tolerances to 0.0005 ft and 0.0001 ft³/s. The sampled values at every recorded valve call matched these settings, equivalent to 0.0001524 m and 0.0028317 L/s. Within the head band, src/hydstatus.c lines 175–200 retain the preceding status unless reverse flow exceeds the valve's flow tolerance. Neither the project limit nor the solver settings changed.

## What happened within the solve

Values below are double-precision internal observations. The flow sign is positive from the reserve toward pump discharge. Head difference is reserve head minus pump discharge head. Only the accepted endpoints contribute to the stored hydraulic series. Intermediate solver iterations do not constitute additional seconds of material transfer.

| Time s | Iteration | Flow L/s | Head difference m | Valve action |
| ---: | ---: | ---: | ---: | --- |
| 2105 | 4 | +0.026587000 | +0.000089128 | Open retained |
| 2106 | 2 | +0.000193194 | −0.000002044 | Open retained |
| 2106 | 3 | −0.000105733 | −0.000000018 | Flow update only |
| 2106 | 4 | −0.000106832 | −0.0000000033 | Open retained and accepted |
| 2107 | 1 | −0.027094052 | −0.000001527 | Flow update only |
| 2107 | 2 | −0.026299669 | −0.000087290 | Open to closed |
| 2107 | 4 | Approximately zero | −0.000864643 | Closed retained and accepted |

At 2,106 s the two node heads coincided at output precision. The direct trace resolves their small negative difference. At the next accepted endpoint the pressure difference was already outside the head band. Only the iteration trace shows that this larger difference arose **after** the flow-triggered closure. The previous [equilibrium check](RESERVE_EQUILIBRIUM_20261221_EN.md) found an analogous retained-closed state at opening in a different demand case. Its bound for an ideal opening does not apply to the current closure.

## Controls and verification

The [trace driver](../../setup/trace_reserve_status.py) pinned the original receipt and hydraulic files for each case, the 144-file source inventory, the expected instrumented files and the observation window. In a separate diagnostic tree, it inserted observations after each flow update, immediately before and after the reserve valve predicate, and at final acceptance. Only src/hydsolver.c and src/hydstatus.c acquired extra lines. No existing source line was removed or replaced. The observational DLL was built locally with Visual Studio 2022 x64 Release. It was never installed.

| Upstream arm | Reserve state at 2,106 s | Reported flow L/s | Complete native binary |
| --- | --- | ---: | --- |
| 8 m³, 4.137 L/s, scheduled standby | Open | −0.000106832 | Identical |
| 10 m³, 5.9999999999 L/s, scheduled standby | Open | +2.396861792 | Identical |
| 8 m³, 4.137 L/s, normal control | Closed | 0 | Identical |

The positive control stayed open for the entire three-second window. The neutral control stayed closed and emitted zero flow. For each solve the reader checked every iteration against the prior direct iteration count, the valve predicate against its observed thresholds, the before and after flow and heads, and the final output against the pinned binary. All three files were 1,211,520 bytes. Instrumentation reproduced this data on one host. It does not validate field hydraulics or make a solver-wide stability claim.

The first attempt used an incomplete native function invocation and produced no complete binary. It is retained under trial01. Trial02 supplied the project handle and explicit C signatures and stepped the original one-second clock. Only trial02 passed the comparison. No diagnostic outcome was substituted into the original study.

## Recheck and next test

On the acquisition host the trace tree is outputs/plantarena_bridge_20261222/cvtrace. The read-only standard-library command below checks an existing receipt. The second command is an optional fresh build and replay in an unused directory. Its inputs require the prior local solver and original archived studies.

~~~powershell
$base = 'outputs/plantarena_bridge_20261222/cvtrace'
$py = 'outputs/profile_demo/user_pilot_env/Scripts/python.exe'
& $py -I -S -B "$base/read_trace.py" --check
& $py -I -S -B setup/trace_reserve_status.py "$base/repeat01"
~~~

The diagnostic review SHA-256 is 8bab7229a46468b6c1ff41b1f7fb5ce14cb6d56d104eaae003135699208aff13. The original affected native binary SHA-256 is 3f795308e3b0b0d738eba8779ad674ca6d3939c2ba8c0dc5e09bdb6ff4b8d55b.

For subsequent work, enforce the same directional limit in the producer and independent reader. Keep raw traces and refusals. Before testing any new check-valve realization, freeze a separate comparison with positive, neutral, near-opening and near-closing cases. Require unchanged limits, conserved material, explicit switch timing and an independent bound on service sensitivity. Do not clip negative observations or relax the historical threshold.
