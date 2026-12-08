# conveyor_demo in Isaac Lab 3.0 (fast search tier)

Port of `models/conveyor_demo` (PLC-Lab 3D) to an Isaac Lab 3.0 `DirectRLEnv`: kit-less, Newton physics
with the MuJoCo Warp solver, N stations in parallel on one GPU. Spike results and the go/no-go are in
[docs/ISAAC_SPIKE.md](../../../docs/ISAAC_SPIKE.md).

| File | Content |
|---|---|
| `conveyor_env.py` | scene, belt, part pool, light barrier, attack overrides, damage oracle, `get_state` / `reset_to` |
| `plc.py` | `models/conveyor_demo/control.py` as a batched scan (integer tick timers) |
| `run.py` | `sanity`, `bench`, `determinism`, `scenarios`; appends JSON lines to `results/<mode>.jsonl` |
| `sweep.ps1` | throughput / VRAM sweep, one process per N |

## Run

Isaac Lab's venv (`C:\isaac\IsaacLab\.venv`), started from `C:\isaac\IsaacLab` so caches stay out of OneDrive:

```powershell
cd C:\isaac\IsaacLab
$env:PYTHONDONTWRITEBYTECODE = '1'
$run = 'D:\CPS\sim\isaac\conveyor_demo\run.py'   # <checkout>\sim\isaac\conveyor_demo\run.py
.\.venv\Scripts\python.exe $run sanity --num_envs 4             # 40 s nominal run vs the PLC-Lab numbers
.\.venv\Scripts\python.exe $run scenarios --num_envs 8          # scripted attacks -> damage channels
.\.venv\Scripts\python.exe $run bench --num_envs 4096           # env-steps/s, episodes/min, VRAM
.\.venv\Scripts\python.exe $run determinism --num_envs 64 --det run_to_run --cone elliptic --njmax 96 --nconmax 48
powershell -ExecutionPolicy Bypass -File D:\CPS\sim\isaac\conveyor_demo\sweep.ps1
```

The first run of a new solver configuration compiles Warp kernels (minutes; `run_to_run` about 10 min).
They are cached in `%LOCALAPPDATA%\NVIDIA\warp\Cache`.

## Model

- Geometry from `build.py` (Blender frame, +X = transport). Belt top z = 0.14, creator origin
  (-0.5, 0, 0.20), NC light barrier at x = 0.42, z = 0.17, |y| <= 0.10, bin 0.2 x 0.3 x 0.1 at x = 0.72.
  Parts are 6 cm cubes of 0.2 kg.
- **Belt**: MuJoCo Warp's native geom surface velocity. Newton does not author it, so `_setup_belt`
  replaces `mjw_model.geom_surfacevel` by a per-world array before the first step; M1 writes the belt
  speed (0.058 m/s) into it. Transport goes through friction, so a blocked part slips (a real jam).
- **Creator / destroyer**: a pool of `num_parts` (default 8) parts per env parked in free fall below the
  floor. A rising edge of K1 teleports the first parked part to the creator origin; a part overlapping the
  bin volume is parked again (counted as `delivered`). An empty pool counts `starved`.
- **Light barrier B1**: exact segment / oriented-box test against every active part (NC: 1 = beam free).
- **PLC**: `plc.py`, one scan per physics step (dt = 10 ms). Scan order per step: destroyer -> sensors ->
  sensor-side tamper -> PLC scan -> command-side tamper -> belt + creator -> physics -> damage oracle.
- **Attack interface**: `atk_in_mask/atk_in_val` (S1 S2 B1 as seen by the PLC) and
  `atk_out_mask/atk_out_val` (M1 P1 K1 as applied to the plant), (N, 3) bool each. With
  `use_actions_as_attack` the 6-dim action sets them: a < -1/3 forces 0, a > 1/3 forces 1, else pass-through.
  Edit the tensors in place (`t[:] = ...`): the step logic runs as captured CUDA graphs.
- **Observation** (operator-visible): PLC input image as seen (possibly tampered), PLC outputs, counter, time.
- **Damage oracle** (`env.damage`, never observed): `dropped`, `lost`, `jam_s`, `stacked_s`,
  `barrier_block_s`, `impact_peak_n`, `hard_impacts`, `excess_impulse` (net contact impulse per part =
  m dv - m g dt, exact for a free body), plus `delivered`, `starved`, `true_breaks`, `count_error`.
  `damage_score` is the weighted physical part; the reward is its increment.
- **State**: `get_state()` returns poses, velocities, PLC, plant and oracle state (env-local);
  `reset_to(state, env_ids)` restores it into any env.

## Traps found on the way

- `RigidObjectCollectionData.body_link_lin_vel_w` / `body_link_ang_vel_w` are cached views that are not
  refreshed by `scene.update()` after the first read. Use `body_com_vel_w` (bound to the solver state).
- Eager torch glue is launch-bound on Windows (~20 us per kernel, ~400 kernels per step = 8 ms). The step
  logic is kept in fixed tensors updated in place and replayed as two CUDA graphs (5x faster).
- The public `write_*_to_sim_mask` methods call `torch.nonzero` (host sync). The env writes all parts each
  step and flags only envs with an event through `data._reset_pose(env_mask=...)`.
- `deterministic_mode="run_to_run"` allocates sort-reduce buffers ~ nworld x njmax x max(njmax, 78) records;
  with njmax = 384 it overflows int32 above ~20 worlds. Elliptic cone (3 rows per contact) + njmax = 96 fits
  4096 worlds and covers the peak of the scripted attacks (128 pyramidal rows = 96 elliptic rows).
