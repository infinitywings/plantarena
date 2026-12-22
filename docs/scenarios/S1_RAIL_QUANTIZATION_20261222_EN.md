# Stationary rail discrepancy in S1

22 December 2026 · Retrospective readback through 580 simulated seconds

**The parked carriage showed zero displacement while its reported velocity integrated to −71.788 mm.** The 2 mm limit was first exceeded at frame 5,393. This result remains a failed motion check. The [independent reader](../../setup/review_rail_quantization.py) preserves the recorded velocity and recomputes both signed integrals at every prefix. The [readback receipt](../evidence/plantarena-bridge-20261222/forecast/recheck01.json) includes the successful numerical controls and the failed physical criterion separately.

## Evidence and arithmetic

In plant02 the point actuator returned home with a 20 g liquid heel at frame 3,552. Across 66,049 endpoints through frame 69,600, the recorded position, velocity, angular rate, mass and target stayed constant. The Y offset from the binary32 anchor was 3.69549 µm, equivalent to 31 units of the last place. The stationary force request was approximately 5.14 × 10⁻¹¹ N. The reported Y velocity was −130.429 µm/s, consistent with cancellation of the sampled spring and damping terms at that residual offset.

Start each calculation at the previous measured Y. Add the reported end velocity divided by (120 × N), rounding to binary32 after each of N additions. Here N is a candidate number of equal increments per physics step. A single step is 1/120 second in every case. The counts below describe exact equality of the predicted and observed right endpoints over 600 movement intervals.

| Native record | N = 1 | N = 16 | N = 31 | N = 32 | N = 33 | N = 64 |
|---|---:|---:|---:|---:|---:|---:|
| plant02, point force | 18 | 292 | 85 | 600 | 84 | 326 |
| plant01, joint drive | 2 | 54 | 72 | 78 | 71 | 72 |
| rail01, isolated point force | 45 | 600 | 81 | 325 | 75 | 194 |

For plant02, 32 additions also reproduce all 3,720 position endpoints over the first 31 s. At the home coordinate the binary32 spacing is 0.11921 µm. Under the 32-addition model, velocities below 228.882 µm/s can produce increments too small to move the stored position. The production joint arm and the isolated force arm serve as controls. Their behavior differs, so these calculations cannot identify a universal correction or an internal PhysX iteration count.

A second reconstruction uses only frame zero, each original target and the measured mass sequence. It computes the original capped backward Euler force, integrates velocity with explicit binary32 rounding and applies the same 32 rounded position updates. All plant02 positions match through frame 3,720. Peak velocity error was 7.28 × 10⁻¹² m/s. This is a fit to an observed trajectory. No state is written to a solver.

## Conditional prediction and test

The [registered dwell variant](S1_RAIL_DWELL_PLAN_20261222_EN.md) suppresses the spring only at repeated endpoint targets within ±10 µm and retains damping. The numerical reconstruction first diverges from the control at frame 232. It predicts a 7.510 µm offset and zero reported velocity by frame 3,552. This prediction excludes unmeasured disturbances, new contacts and heel changes.

For a fixed quantized position inside the band, fixed mass m and no external impulse, velocity contracts by a = m/(m + 100/120) ≈ 0.14384 per step. Starting with the observed point residual, the infinite discrete trapezoidal bound is 0.7261 µm. A sustained bias changes this conclusion. The following are conditional limits for constant position.

| Horizon | Time at home | Largest constant mean velocity compatible with 2 mm |
|---|---:|---:|
| Registered isolated dwell | 120 s | 16.667 µm/s |
| Archived joint run length | 649.6 s | 3.079 µm/s |
| 900 s rehearsal cap | 870.4 s | 2.298 µm/s |
| 10,800 s campaign cap | 10,770.4 s | 0.186 µm/s |

A hypothetical 40 µN bias applied after each sampled request would yield an asymptotic 0.334 mm discrepancy over 120 s and 2.421 mm over 870.4 s under this model. The fixture's actual bias is unknown. The follow-up test for a 900 s claim must cover all 104,448 post-clearance steps under the same command, load and physical feedback. Preserve the largest right-end or trapezoidal error at every prefix and reject any crossing of 2 mm. Report any contact, load or command change. An endpoint displacement diagnostic may supplement the recorded velocity but cannot supply missing intrastep motion.

## Reproduction

Use the acquisition host with both original production records, the isolated point trajectory, the previous fixed 580 s readback and dwell registration. The [tests](../../tests/test_rail_quantization.py) and reader need only standard Python. Use an unused filename for each execution.

```powershell
$py = 'outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$out = 'outputs/plantarena_bridge_20261222/forecast/recheck02.json'
& $py -I -S -B tests/test_rail_quantization.py
if ($LASTEXITCODE -ne 0) { throw 'Diagnostic controls failed' }
& $py -I -S -B setup/review_rail_quantization.py --output $out
if ($LASTEXITCODE -ne 0) { throw 'Readback failed' }
Get-FileHash -LiteralPath $out
```

Nine tests and nine subtests passed. The readback SHA-256 is `61be2048fb537931d59528a4a9a43d1498c622c3ed184877eba469f1f0562a73`. The original diagnostic `held_pose_bounds.json` remains unchanged, with digest `886643f44091b48c90b4e2949803a66ae9490e45f1407bbcdb78b66fdef66634`.
