# S1 rail velocity and force trial

21 December 2026 · Prospective protocol for an isolated Isaac Sim component

## Question and scope

Can the existing 270 mm slide meet the velocity and delivery checks on the production TGS solver if the same spring and damper act through a sampled point force? The collector, travel limits, contact shapes, stroke command, mass loading history and time step stay fixed.

The [earlier crossover](S1_PRIME_COMMISSIONING_20261221_EN.md) establishes the scope of the problem. In its fresh 120 Hz TGS position run, frame 106 moved at a displacement rate of 0.280037 m/s. PhysX reported an endpoint velocity of 0.242431 m/s. The PGS values were 0.279737 and 0.279736 m/s. TGS missed 36.308 mm of travel by trapezoidal integration in the empty leg. Position and velocity targets together had a similar error. Those earlier observations motivated this test. They do not count as a fresh paired result.

One hypothesis is that the built-in drive distributes corrections within the TGS step differently from the velocity reported at its end. Alternative causes include the constrained body, the tensor state view, limit impulses or timing. This pair changes both where the force enters the solver and how the spring is discretized. It cannot establish a unique internal PhysX mechanism. The evidence applies only to the isolated B slide.

## Fixed acquisition

Run two separate Isaac processes in the order below. Make a new registration before either acquisition. Keep failed attempts and partial records. Do not adjust coefficients or choose a different step after seeing a result.

1. **Joint.** Execute the exact `fresh_TGS_position` branch of [the frozen driver](../../setup/run_s1_carriage_clock.py). Its dynamic prismatic drive uses 5,000 N/m stiffness, 100 N s/m damping, a 15 N force limit and a zero velocity target. Reproduction requires all recorded physics rows to equal the frozen reference.
2. **Point.** Set only the built-in linear drive stiffness and damping to zero before starting physics. Keep its position target for readback, the same axis and limits, the same scene and the same nominal force limit. At every physics step supply one capped global Y force at the measured world center of mass. The force controller uses the same gains as the joint. No force is applied to the reference arm.

Both arms copy the commissioned World subtree into a fresh stage. Each uses one registered CPU PhysX TGS scene, one manual step and one pre/post callback pair per interval. The isolated fixture includes a fixed raised outlet and open rollers. No position, orientation, velocity or joint state is assigned after startup. The 120 g cavity receives the same 150 archived B outlet transfers and corresponding densities at frames 612 through 2400, on the right edge of each twelve-step block. Only mass, center of mass and inertia are updated at those boundaries. The simulated vessel returns carrying about 255.742 g. There is no drainage, live hydraulic producer, ROS2 arm, external PLC or production qualification in this protocol.

The test uses the archived station source snapshot attached to the geometry and verifies it against the original manifest. The integrated production driver has since evolved. The script pins the reference scene, raw commissioning records, input ledger, historical TGS records, audit programs, local rigid-body API, study code and this note.

## Point-force calculation

The actuator measures translation along global Y from the authored float32 rail anchor. Let x and v be the previous measured displacement and velocity, m the measured mass after any load update, h = 1/120 s and r the current commanded endpoint displacement. The desired drive velocity is zero. Use a backward Euler prediction of the spring-damper response over one unconstrained step.

```text
K = 5000 N/m
D = 100 N s/m
v_next = v + h F / m
x_next = x + h v_next
F = K (r - x_next) - D v_next
F_free = [K (r - x) - (D + h K) v] / [1 + h (D + h K) / m]
F_request = float32(clip(F_free, -15 N, +15 N))
```

At the empty mass, hD/m is about 6.94. An explicit damping update would multiply velocity by approximately −5.94 even without the spring. The implicit predictor avoids that open-loop numerical instability. It computes a force request only. PhysX advances the actual constrained body. No computed future state is written to the solver. Any clipping is recorded.

In installed Isaac Sim 6.2.0.0 the experimental RigidPrim method `apply_forces` describes application at the link transforms. This trial uses `apply_forces_and_torques_at_pos` with explicit global positions, `local_frame=False`, index 0 and a single 1 × 3 force. It reads the local center via `get_coms`, rotates it by the measured wxyz quaternion and adds the measured world translation. The log records the measured inputs, application point, free force and submitted value. The API is a tensor operation. A request alone is insufficient to establish the resulting acceleration.

## Decision rules

The [offline reader](../../setup/run_s1_rail_force.py) checks all 2,881 endpoints per arm. It uses the previous clock, geometry, mass, aperture, capacity, transfer, swept-clearance and freeboard checks. It verifies the exported baseline and permits only the two zeroed drive gains on the new rail. The reader compares both arms to the original command and load history.

| Check | Prespecified requirement |
|---|---|
| Registration and callbacks | One registered 120 Hz scene, 2,880 measured steps, correct pre/post pairs, total duration within 2 μs of 24 s |
| Motion and seating | Both pose-derived and reported speed at most 0.35 m/s. At rest stay within 2 mm and 0.005 m/s. Keep orientation, stroke and swept-clearance bounds. |
| Velocity | Right-end and trapezoidal integrals within 2 mm of displacement on each leg, frames 0–240 and 2400–2760. Worst framewise gap at most 0.005 m/s over the full record. |
| Mass and support | Per-step measured mass within 2 mg. Mirror displacement at most 1 μm. Preserve all transfers, support and positive quasi-static freeboard. |
| Force | All 2,880 point requests agree with an independent end-velocity solve and stay within ±15 N. Inferred inertial demand on either arm stays within 15 N. |
| Impulse | With both endpoints more than 2 mm from each hard stop, require an observation on each leg and a maximum absolute difference between m Δv / h and submitted force of 0.001 N. |

The 2 mm impulse exclusion follows the existing seat tolerance and applies only to the unconstrained force identity. Full-trace velocity and physical limits still apply at the endpoints. The 0.001 N residual is a prospective numerical tolerance on the frictionless rail. It exceeds the float32 velocity quantization contribution at 0.35 m/s and 0.47 kg by over two orders of magnitude. It is not a calibrated load-cell accuracy.

Advance the point arm for separate integration only if the baseline exactly reproduces the historical discrepancy and all point-arm gates pass. A matched force impulse with failed kinematics leaves the velocity or integration question open. An impulse discrepancy requires examining the force path and reaction forces first. A changed baseline or incomplete trace leaves the comparison inconclusive. No result changes the whole-plant qualification, earlier failures or score.

## Reproduction

From the acquisition checkout in PowerShell, pick a fresh child of `outputs`. The registration, test and review steps require only standard Python and the original local archives. Acquisition uses the installed Isaac environment. Wait for the shared runtime lock. Hold it across both native processes. Never run in parallel with the production testbed.

```powershell
$ErrorActionPreference = 'Stop'
$runtime = 'C:/cps-envs/robot-platform'
$py = "$runtime/.pixi/envs/default/python.exe"
$driver = "$PWD/setup/run_s1_rail_force.py"
$out = "$PWD/outputs/s1_rail_force_20261221_trial01"
& $py -I -S -B tests/test_s1_rail_force.py
if ($LASTEXITCODE -ne 0) { throw 'Offline tests failed' }
& $py -I -S -B $driver register $out
if ($LASTEXITCODE -ne 0) { throw 'Registration failed' }
. ./setup/runtime_lock.ps1
$lock = Enter-RuntimeLock 'S1-TGS-rail-pair'
$prior = $env:S1_RAIL_LOCK_HELD
try {
    $env:S1_RAIL_LOCK_HELD = '1'
    foreach ($arm in 'joint','point') {
        & "$runtime/tools/pixi.exe" run --manifest-path "$runtime/pixi.toml" python -B $driver acquire $out $arm *> "$out/$arm.log"
        if ($LASTEXITCODE -ne 0) { throw "Preserve failed arm $arm" }
    }
} finally {
    $env:S1_RAIL_LOCK_HELD = $prior
    Exit-RuntimeLock $lock
}
& $py -I -S -B $driver review $out
if ($LASTEXITCODE -ne 0) { throw 'Review incomplete' }
Get-Content -Raw -LiteralPath "$out/review.json"
```

The launcher flag guards against an accidental direct invocation. The PowerShell file handle supplies mutual exclusion. A successful reader exit indicates an intact comparison. Use the separate `baseline_reproduced` and `component_candidate` fields to judge the result.
