# Damping in the complete startup scene

22 December 2026 · Plant03 · Partial acquisition

The [preregistered endpoint band](S1_BAND_PLAN_20261222_EN.md) cleared the previously failing parked interval. This evidence covers the first 150 seconds of production and the two individual inspection decisions. It cannot authorize a replacement, assign a customer delivery or establish sustained performance.

## Mechanical and process checks

| Measurement | Point control | Damping band |
|---|---:|---:|
| Clearance and first B belt command | 29.6 s | 29.6 s |
| First observed package motion on B | 29.7 s | 29.7 s |
| Final displacement over 120.4 s at rest | 0 mm | 0 mm |
| Signed velocity integral over this rest | −15.704 mm | 1.85 × 10⁻¹⁹ mm |
| First prefix above the 2 mm bound | Frame 5,393 | None in the window |
| Confirmed controller commands | 18,000 | 18,000 |

The band retained all measured velocities. The two force requests first differed at frame 232 and the Y coordinates at frame 233. The peak position difference was 7.63 µm. The [force reviewer](../evidence/plantarena-schedule-20261222/band_pair/prefix_150s.json) verified 245 liquid updates, 14,448 post-clearance increments and both travel legs. The result explicitly keeps the overall verdict open. The [matched stream comparison](../evidence/plantarena-schedule-20261222/band_pair/cut_1500_a.json) found no different or missing entries in 14 signals or record types. The [command readback](../evidence/plantarena-schedule-20261222/band_pair/dispatch_1500_a.json) checked the full compressed stream. Camera repeats and peak wall waits differed, with no extra credited physical steps.

At 115.6 s the B000 package already had physical support on the capper but the controller still named the filling station. The [sensor and reservation check](../evidence/plantarena-schedule-20261222/band_pair/handoff_a.json) shows that access remained reserved for three 100 ms observations while the package reached the fully-inside sensor. Ownership changed at 115.8 s with feed disabled. The two package masses at the filling exits were 1.006522 kg and 1.005635 kg. Both closures had 36 consecutive compression observations. Their physical retention joints formed at 108.933 and 139.233 s. The reported closure claims followed at 112.65 and 142.95 s.

## Individual inspection decisions

The [first lid](../evidence/plantarena-schedule-20261222/band_pair/proofA01.json) exceeded its 0.5 mm limit at 230.55 s. The 0.634 mm relative separation led to rejection. The [second lid](../evidence/plantarena-schedule-20261222/band_pair/proofB01.json) passed at 392.3 s with maximum relative displacement 0.041 mm. Both raw Q502 prefix hashes and all eight and 58 decision observations matched the point case. Proof readers do not establish final custody.

The 400 s stop command was also observed. Full stop, restart, the two terminal destinations, subsequent contact history and the final parked interval require the closed acquisition and independent review. The [bounded reader commands](../evidence/plantarena-schedule-20261222/band_pair/README.md) retain the initially buffered command check and the first failed import. The [closure reader](../../setup/review_band_campaign.py) checks the full series separately, using the registered point control.

## Extension to the stop command

The [400 s comparison](../evidence/plantarena-epoch-20261222/band400/report.json) confirmed all 48,000 applied robot commands, 20,000 dry transactions per compared dry stream and 4,000 wet and package intervals per corresponding stream. No compared entry differed or was absent. The two runs had the same robot targets and identical maximum global mass, marker and energy residuals of 2.76 × 10⁻⁸ kg, 1.09 × 10⁻¹³ kg and 0.464 J. Peak controller wall wait changed from 12.655 to 82.137 ms while the worst target error stayed at 1.194 × 10⁻⁷ rad.

The [independent actuator review](../evidence/plantarena-epoch-20261222/band400/force.json) covers 44,448 parked increments through the stop command, or 370.4 s after clearance. Signed Y integrals were −48.311 mm with point control and less than 10⁻²¹ m in magnitude with the endpoint band. Both final displacements were zero. The prefix checks passed. The complete candidate flag remains false until the launch, recovery, inspection and terminal custody checks close.
