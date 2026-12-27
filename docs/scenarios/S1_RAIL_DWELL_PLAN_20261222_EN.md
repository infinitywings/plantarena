# S1 rail dwell study

22 December 2026 · Prospective isolated PhysX diagnostic · No production substitution

## Why test a stationary rail

During the matched production prefix, the point-force carriage reached the home region with a 20 g liquid heel and received clearance at physics step 3,552. Its Y coordinate remained unchanged through step 13,872. Over these 86 seconds, the reported velocity integrated to −11.217 mm. The deviation first exceeded 2 mm at frame 5,393. The earlier loaded travel result and the parked failure remain separate observations.

At clearance the difference from the binary32 anchor was approximately 3.70 µm. The reported speed was −130.4 µm/s and the reconstructed force request was nearly zero. The finite position error and the damping term can cancel while the velocity is still nonzero. A test of the final settling behavior is needed. This observation does not identify the internal PhysX cause.

## Matched inputs and single change

The [driver](../../setup/run_rail_dwell.py) binds the original plant02 manifest and 1,156-interval paired comparison. From that same run it uses a fixed 310-interval prefix for the actuator command and material history. It verifies hashes for all selected rows from physics, force, routing, waste and wet transactions. It copies the measured 120 Hz commands through frame 3,720, then holds zero displacement through frame 17,952. The 14,400 steps after clearance span exactly 120 simulated seconds. The driver reuses the original hollow vessel with its 270 mm rail, physical travel limits, raised nozzle, open jaws, mount and original colliders. The comparator has one registered CPU TGS scene at 120 Hz. The joint drive gains are zero in both arms.

The production configuration explicitly assigns 32 position and 8 velocity iterations to robot and gripper bodies. The original carriage did not log an explicit per-body value. This isolated study assigns 32 and 8 to the carriage in both arms to test the hypothesis at the same iteration budget. The study measures differences from the integrated trace separately. It cannot establish equality of every island setting.

| Arm | Condition | Actuation |
|---|---|---|
| Point | All steps | The original sampled spring at the measured center of mass with K = 5,000 N/m and D = 100 N s/m |
| Band | The previous and current displacement targets are identical and equal to 0 or 270 mm, and the absolute measured endpoint error is at most 10 µm | Set effective K to zero for this step. Retain D = 100 N s/m. All other steps use the same calculation as Point. |

The actuator uses a backward Euler force request. At a held endpoint within the band it reduces to F = −Dv / (1 + hD/m) for measured speed v, mass m and h = 1/120 s. Outside this condition it uses the original sampled drive unchanged. Both arms apply one binary32 Y force limited to ±15 N at the observed world center of mass. Changes to poses, velocities, gravity, mass to induce settling, counters or solver clocks are forbidden. A 10 µm band is 0.5% of the existing 2 mm seat tolerance. It includes the observed residual offset and remains fixed across both stops. During the final approach the target may already be within the band. Two successive identical endpoint commands are required to avoid premature suppression.

The only mass-property updates use the measured hydraulic history. The driver applies 150 original receipt increments on frames 252 through 2,040 and 95 extraction increments on frames 2,412 through 3,540. The final extraction removes approximately 0.742 g. The original wet density at each receipt is used for the mass properties. Extraction retains the last fill density, matching plant02. Frames record the mass before and after each update. Fluid amount, marker and enthalpy stay bound to the same dispatch ticks. The wet model, waste system, controller, conveyor and robot are absent from this isolated execution. Advancement requires actual physical seating at the relevant rod endpoint.

## Frozen criteria

| Window | Frames, inclusive endpoints | Purpose |
|---|---|---|
| Empty move | 12–252 | Measured indexing command through the 240-step window |
| Fill hold | 252–2,052 | Stationary, including all incoming transfers |
| Loaded move | 2,052–2,412 | 360 steps referenced to actual retraction dispatch |
| Pump-down | 2,412–3,552 | Stationary extraction and 20 g heel |
| Cleared hold | 3,552–17,952 | Independent 120 s settling test |

For every window report the right-end and trapezoidal velocity integrals, the net displacement and worst framewise gap between reported velocity and change in measured Y per second. Limit the absolute errors of both integrals to 2 mm per window. The largest speed gap anywhere in the experiment must be at most 0.005 m/s. Track the two signed integrals from frame 3,552 at each subsequent step, recording the first exceedance and maximum absolute error across **all** post-clearance prefixes. An exceedance cannot be cancelled by a later movement. Also report absolute integrated speed, final displacement and the count of nonzero velocity samples.

Use the original 0.35 m/s speed limit on both reported and position-derived speed, 2 mm seat and travel tolerances, and 0.005 m/s seated limit. Preserve the prismatic axis, aperture, filtered plate, swept geometry, 350 g capacity and positive quasi-static freeboard checks. Mass must agree to 2 mg and a mirror must shift the body by at most 1 µm. Require the manager and registered scene to agree on 120 Hz. Every physics step needs matching pre/post callbacks, one increment in the physical count and elapsed time within 1 µs of the expected endpoint. No applied force or inferred inertial demand may exceed 15 N. Recompute the force using an independent end-velocity solve, validate the measured application point, and retain the 0.001 N residual limit for both legs whenever both endpoints are more than 2 mm from the mechanical limits. Hard-stop exclusion applies only to the impulse test.

The [reader and producer](../../setup/run_rail_dwell.py) retain both independent records. To support the change, the matched Point control must pass the previous travel and force checks and reproduce a parked discrepancy. Band must satisfy every requirement, including the maximum parked prefix criterion. Otherwise retain the result as negative or inconclusive. This decision does not authorize a component substitution in the full testbed. An integrated rerun with the original stop, recovery and quality checks remains necessary.

## Execution

Use the acquisition checkout in PowerShell. The offline registration and check run in an isolated standard Python environment. Acquisition requires the existing Isaac Sim environment and an exclusive runtime lock. The two native arms run in separate processes under one lock. Each writes a new directory. Keep partial records if either process fails.

```powershell
$ErrorActionPreference = 'Stop'
$root = (Get-Location).Path
$runtime = 'C:/cps-envs/robot-platform'
$py = "$runtime/.pixi/envs/default/python.exe"
$out = "$root/outputs/plantarena_plc_20261221/dwell01"
$driver = "$root/setup/run_rail_dwell.py"
& $py -I -S -B tests/test_rail_dwell.py
if ($LASTEXITCODE -ne 0) { throw 'Offline checks failed' }
if (-not (Test-Path -LiteralPath $out)) {
    & $py -I -S -B $driver register $out
    if ($LASTEXITCODE -ne 0) { throw 'Registration failed' }
}
& $py -I -S -B $driver check $out
if ($LASTEXITCODE -ne 0) { throw 'Registration changed' }
. ./setup/runtime_lock.ps1
$lock = Enter-RuntimeLock 'S1-TGS-dwell'
$previous = $env:S1_DWELL_LOCK_HELD
try {
    $env:S1_DWELL_LOCK_HELD = '1'
    foreach ($arm in 'point','band') {
        if (Test-Path -LiteralPath "$out/$arm.log") { throw 'Preserve original trial' }
        & "$runtime/tools/pixi.exe" run --manifest-path "$runtime/pixi.toml" python -B $driver acquire $out $arm *> "$out/$arm.log"
        if ($LASTEXITCODE -ne 0) { throw "Keep failed acquisition $arm" }
    }
} finally {
    $env:S1_DWELL_LOCK_HELD = $previous
    Exit-RuntimeLock $lock
}
& $py -I -S -B $driver review $out
if ($LASTEXITCODE -ne 0) { throw 'Incomplete dwell readback' }
Get-Content -Raw -LiteralPath "$out/review.json"
```

The environment variable guards against accidental direct acquisition. The shared lock supplies mutual exclusion. A successful readback means the evidence could be compared. Consult `baseline_dwell_failure_reproduced` and `component_candidate` for the physical decision. The original [rail study](S1_RAIL_FORCE_DESIGN_20261221_EN.md) and [production trial](S1_INTEGRATED_FORCE_PLAN_20261222_EN.md) retain their separate claims.
