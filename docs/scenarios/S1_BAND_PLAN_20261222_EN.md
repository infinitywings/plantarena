# Preregistered coupled endpoint damping trial

22 December 2026 · PlantArena V3 development run · No production release

## Question

Can the B carriage retain its recorded travel, custody and controller behavior while staying within the signed velocity integration bound after clearance? The original point force failed the parked test. Baseline plant02 has manifest `10823eb5f8a8bc2c5db2234abdd6440f642722cbf782a56d75b633edac1359ef`. The [quantization readback](S1_RAIL_QUANTIZATION_20261222_EN.md) supports a numerical explanation. In the [isolated control](../evidence/plantarena-bridge-20261222/dwell01/review.json), the point arm reproduced the plant's first 3,720 position and velocity samples. The band arm passed 120 seconds of dwell. This supports testing the full physical cell.

## Single intervention

Use the same V3 compiled PLC, pump and valve logic, timing and wet initialization as plant02. Retain two commissioned orders, the weak A closure, QA hold for B, planned stop at 400 seconds for 10 seconds, restart by replay, the existing endpoint, 900 second ceiling, original timeout and one acquisition attempt. Use the runtime lock. The comparison is point versus endpoint damping. The controller, trajectory generator, solver settings, 120 Hz clock, liquid transfers, contact measurements, sensor releases and QA policy remain unchanged. Preserve any failed or interrupted attempts in a new directory.

The commanded Y force uses the original implicit spring and damper except when the target is unchanged, exactly home or the 270 mm seated endpoint in binary32, and measured position differs by at most 10 µm. In that case apply only implicit damping with 100 N s/m. Retain the 15 N force limit. All requests act at the measured center of mass. Record each input and whether damping alone was selected. No position or velocity reset, smoothing, target editing or extra step is allowed.

## Admission to further testing

- Preserve the [original force criteria](S1_INTEGRATED_FORCE_PLAN_20261222_EN.md) and [stop protocol](S1_STOP_PREFIX_20261222_EN.md). Bind the input and source snapshots explicitly. Compare point and band command edges, duties, every physical delivery, dry and wet registers and the stop and recovery sequence. Retain different routes, grades or movement times as findings requiring explanation.
- Check every force request independently, including the activation predicate, clamp, physical input, loading, center of mass and free-motion impulse. The peak free-motion residual must be at most 0.001 N, with the original hard-stop exclusion only for impulse checks. Preserve the pose, support and no-spill controls. Report maximum speed discrepancy against 0.005 m/s.
- Keep both right-endpoint and trapezoid signed Y velocity integrals within 2 mm of reported position changes. Require the original 240 and 360 moving-step tests and check cumulative drift at every prefix after clearance through the final recorded step, with at least 14,400 stationary increments. Do not infer performance through 900 s from an earlier endpoint. Compare the observed onset, magnitude and direction of the original point failure directly.
- Require complete independent handoff, proof, material, energy, restart, QA, actor and clock checks. A passed actuator test alone supplies no whole-plant admission. Report the actual duration and censor incomplete windows. The next long production campaign remains subject to the original gates.
