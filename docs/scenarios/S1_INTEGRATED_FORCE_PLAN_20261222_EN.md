# Coupled force rail trial

22 December 2026 · Prospective commissioning protocol · S1 two orders

## Hypothesis

A bounded sampled spring force applied at the measured center of mass will reduce the discrepancy between carriage displacement and integrated velocity in the full TGS production scene. Keep the mechanical rail and its travel stops. Disable only the original joint drive's spring and damper. Use the measured pose, velocity, rigid mass and local center of mass immediately before each physics step. The held 10 Hz position command generates the same smooth 120 Hz trajectory as before. Apply one global Y force using a backward Euler update with 5,000 N/m, 100 N s/m, a 15 N limit and zero target speed. No position or velocity correction is permitted.

## Prior evidence and design

The archived control is plant01, manifest SHA-256 `76fea51b6e27a55b4ef2fa03499a9f8bf33c5498b98fee135747e0a52f2087b6`. The [separate TGS experiment](S1_RAIL_FORCE_DESIGN_20261221_EN.md) used previously recorded wet loads and a static raised outlet. Its [first reader](../evidence/plantarena-controller-20261221/rail01/review.json) received an extra density field. A [corrected reader](../../setup/review_rail_force.py) checked equality of the two shared fields and used density only where required. The original records and decision criteria stayed fixed. The [corrected result](../evidence/plantarena-controller-20261221/rail01/review02.json) reproduced the historical joint case exactly. Its maximum trapezoidal error was 36.308 mm. The sampled force gave 0.0194 mm, with a maximum pointwise velocity difference of 0.000114 m/s and a maximum free-travel force residual below 0.000001 N. This warrants a coupled acquisition. It does not establish the internal cause of the solver discrepancy.

## Acquisition and decision

Run one fresh attempt under a shared runtime lock using the same V3 control binary and original station logic. Record every failed or interrupted attempt. Use both physical wet lines, ROS2 and the real Isaac development stage with its moving nozzles. The QA policy, development-only weak closure on A000, controller time base, 400 s planned stop, 10 s hold, cold PLC re-drive, 900 s horizon, wall cap and two-order plan remain unchanged. Do not introduce the separate timer change in this comparison.

- Measure the outbound 240 steps and loaded return 360 steps from the actual dispatch edges. Keep the intervening and post-return rests separate. Limit both right and trapezoidal velocity integration errors to 0.002 m and every observed speed gap to 0.005 m/s. Use the same pose limits, receiving checks and 120 Hz pre/post clock checks as plant01.
- Reconstruct all force requests from measured signals. Require valid center-of-mass positions, no second drive, a maximum of 15 N and an interior force residual limit of 0.001 N evaluated at the actual 1/120 s step. Exclude the original 2 mm hard-stop bands for this impulse check only.
- Keep all wet, dry, grade, support, custody, closure, dwell, restart and clock checks. Compare first commands, package transfer times, mixture and mass, terminal assignments, grant counts, stock remaining and physical completion separately. Report differences even where each individual test passes. No rebaselining or post hoc time alignment.
- A candidate meets this component test only if its full acquisition and independent readback are complete, the old motion discrepancy is reproduced in the archived control, and all new motion and force limits pass. A difference in process outcome requires separate explanation before substituting the actuator. A clock, control, conservation or custody failure precludes use of this acquisition as a replacement.

A two-order comparison cannot establish capacity, broad reliability, an external release or an official ranking. Neither first package is available for customer release.
