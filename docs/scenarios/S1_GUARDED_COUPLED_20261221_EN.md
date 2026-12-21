# Guarded two-order plant rehearsal

21 December 2026 · S1 development evidence · Whole-plant qualification remains open

The first guarded two-order commissioning run reached the physical endpoint at 679.2 simulated seconds. The [timing and equivalence receipt](../evidence/plantarena-v1-20261221/coupled_clock.json), [development verdict](../evidence/plantarena-v1-20261221/coupled_verdict.json) and [v2 physical readback](../evidence/plantarena-v1-20261221/coupled_v2.json) all support this scope. The existing exception for an unadmitted development run remains visible. The older [56-order verdict](../evidence/plantarena-v1-20261221/campaign_verdict.json) remains negative.

## What ran

The [protocol](../evidence/plantarena-v1-20261221/COUPLED_PROTOCOL.md) preserved the mixed two-order workload, 120 Hz physics, 10 Hz wet line, original control program, 30-frame action lead, 2 s recording and 400 s stop request. All 95 common physical and control source pins matched the prior short rehearsal. The new driver and six timing and launcher source bindings were recorded separately. The guard is opt-in and scoped to the short mixed development profile.

- Acquisition elapsed 7,379.58 wall seconds. The controller guard checked 81,504 steps and 37 acknowledged ROS2 actions. Maximum target deviation was 1.1921 × 10⁻⁷ rad under the original 10⁻⁶ rad limit.
- The independent observer recorded a median wait of 0.078 ms and a maximum of 179.305 ms. The two-second guard deadline was not exceeded. These values are observer waiting times, separate from the total simulation cost.
- The independent reader found one JTC update per physical step. There were 3,226 additional clock publications at 340 captured frames, all at the immediately preceding frozen physics time. Every frame checksum and physical clock offset was checked. Camera-only publications could not satisfy a missing JTC update.
- The stop lasted 10 simulated seconds. The journal restart replayed 33,430 dry and 36,003 wet transactions. No mismatch occurred. All 100 stopped wet samples were held and there was no downstream movement in this short run.
- The prior seven decompressed physical and ROS2 streams and wet CSV matched, as did both dry PLC records and the wet PLC trace after removing exchange_ms. Twenty-nine events and ledgers, the two passive policy digests, and shipment identities and times also matched. The original local readings of 5,274 and 1,131 flagged lane samples are diagnostic controls.
- A000 was rejected at 487.05 s. B000 shipped via GOOD at 634.95 s despite a stock fraction below 57%. The v2 reader checked 407,520 body observations and 13,584 liquid packet records. Neither shipment qualified as a conforming GOOD product. This is still a required quality intervention.

## Reproduction and limitations

Use [the guarded launcher](../../setup/launch_s1_coupled.ps1) on the configured host, select `-Profile short -Mixed -SpeedMode optimized -ClockGuard`, and run the `prepare`, `run` and `audit` steps in sequence in a new output directory. Invoke [the independent timing reader](../../setup/audit_s1_clock_coupled.py) with the short directory and a fresh JSON path, and [v2](../../setup/s1_readback_v2.py) on the run with the original reader directory. The full archived baseline and locally built simulators are needed to reproduce the comparison. The source index records the acquisition's exact file bytes. The small Git receipts omit host paths.

This trial checks integration with the PLC job bridge, camera, physics, proof inspection, stop and supported export. It does not cover the previous late-campaign stale updates, the full production and recovery envelope, empirical calibration, or steady-state delivery claims. No long-run, admission or ranking decision follows from this result alone.
