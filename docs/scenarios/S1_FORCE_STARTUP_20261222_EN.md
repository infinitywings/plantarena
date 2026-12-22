# The new rail in the production cell

22 December 2026 · plant01 and plant02 · Common 115.6 s diagnostic interval

**The sampled actuator corrected the travel discrepancy while leaving a separate stationary velocity error unresolved.** The controller streams and first packages agreed on this interval. A complete episode and a credible long-duration hold are still needed. Neither result confers plant qualification or supports replacing the original actuator.

## Paired evidence

The [protocol](S1_INTEGRATED_FORCE_PLAN_20261222_EN.md) changed how the cross-slide force is applied. Both runs used the same V3 PLC and two-order workload. The [31 s comparison](../evidence/plantarena-controller-20261221/plant02/paired01.json) captured startup and extraction. The [115.6 s comparison](../evidence/plantarena-controller-20261221/plant02/paired02.json) added both first packages through station exit. No temporal alignment was applied.

| Measurement | Joint drive | Force at measured center of mass |
| --- | ---: | ---: |
| Outbound velocity integral error, trapezoidal | 38.157 mm | 0.00724 mm |
| Return velocity integral error, trapezoidal | 18.775 mm | 0.05992 mm |
| Peak absolute speed discrepancy during entry | 0.039733 m/s | 0.000224 m/s |
| Clearance and first B belt command | 29.6 s | 29.6 s |
| First B000 movement | 29.7 s | 29.7 s |
| B000 grant and station exit | 66.4 s and 115.5 s | 66.4 s and 115.5 s |
| B000 liquid and stock fraction | 1.005635 kg and 58.93035% | 1.005635 kg and 58.93035% |

All 5,780 dry and 1,156 wet input, output and command records matched. Product endpoints, package station records and 13,872 rail targets matched too. Both ROS2 command traces were complete to this cutoff and had identical target digests. Each B000 protected feed interval had supporting contact with the package and opposite jaws. The point actuator never clipped, with peak force 0.0890 N and a worst free-travel residual of 3.32 × 10⁻⁷ N. Each run retained 20 g in the cup, 10 g in the line and 225.742 g in the isolated waste receiver.

## A failure outside the original motion windows

After observing a persistent velocity reading at home, we added a **retrospective** check. It integrates signed Y speed after clearance until the last available step and compares with the measured displacement. It preserves the original travel result. It also records the earliest threshold crossing even if later errors cancel. The two 2 mm criteria share a number but have different time windows.

At frames 3,552 through 13,872, both poses stayed fixed over 10,320 intervals. The joint velocity integrated to −7.286 mm. The force variant integrated to −11.217 mm. The first cumulative mismatch above 2 mm occurred at frames 6,385 and 5,393 respectively. Every sampled velocity on both arms was nonzero during this period. The position and velocity observations cannot both describe that motion over 86 seconds. This discrepancy does not show that the package or cup actually moved.

The point-force rail remained approximately 3.7 micrometres from its target. Its last observed spring and damping terms nearly cancelled while velocity stayed at approximately −0.13043 mm/s. Quantization during solver substeps is one possible explanation. A measured near-zero net force and a stable pose alone cannot resolve it. Do not zero the recorded velocity, smooth away the error or restart the integral at each command. Test a bounded settling policy on a separate physical acquisition with a long docked interval.

## Recheck

The first comparison was generated before the new dwell diagnostic. The extended comparison uses [the updated paired reader](../../setup/compare_coupled_rail.py). Recompute it on the acquisition host with an unused output filename.

```powershell
$py = 'C:/cps-envs/robot-platform/.pixi/envs/default/python.exe'
$d = 'outputs/plantarena_plc_20261221/plant02'
& $py -I -S -B setup/compare_coupled_rail.py --intervals 1156 --output "$d/recheck1156.json"
```

The final campaign reader requires a closed simulator process, endpoint evidence, full controller histories, supported handoffs, the restart and the sealed QA records. A prefix is never a substitute for the remaining records. The paired reader also withholds replacement on a failed dwell diagnostic or a changed outcome.
