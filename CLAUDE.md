# CPS workspace

**Latest handover — 7 December 2026:** read `docs/CLAUDE_CODE_HANDOVER_20261207_EN.md`
first. The project now lives in `D:\CPS`. Its first action (a compatibility junction at
the old checkout path) is done and over: the junction was removed on 8 December and nothing
needs the old C: path (`docs/scenarios/CHECKOUT_RELOCATION_20261208_EN.md`; do not recreate
it). Its live state supersedes the notes below;
the 1 November note still holds the tool setup and security rules.

**Claude Code takeover — 1 November 2026:** read
`docs/CLAUDE_CODE_HANDOVER_20261101_EN.md` first. It contains the current research
and demo scopes, unfinished source changes, verified MCP/runtime paths, the RKA
project/mission IDs, and concrete next work. Tool setup is part of that note;
Codex-specific tools are not automatically available in Claude Code. A safe RKA
MCP merge example is `docs/claude-code.mcp.example.json`, and the starter prompt
is `docs/CLAUDE_CODE_START_PROMPT.txt`.

The handover supersedes historical priority, branch, live-job and mandatory-tool
claims below. The current root branch is `codex/native-factory-loop` at
`337264f`, with uncommitted numerical diagnostics; the Site is a separate nested
Git repository at `d83fc3f`. All whole-testbed gates remain incomplete. RKA's
mission is active; the Codex app Goal currently reads paused. The connected web
relay is publishing a terminal legacy demo episode, not running new-chain
physics. Recheck live state before starting or stopping anything.

**Current direction (27 October 2026):** read `README.md`,
`docs/GOAL_TESTBED_CLOSED_LOOP_V1_EN.md` and
`docs/scenarios/ORIGINAL_BODY_ROBOT_LOADING_EN.md` first. The current branch is
`codex/native-factory-loop`; the continuous material-flow backend is under
qualification and all whole-testbed gates remain incomplete. Historical worker
status, default architecture and priority statements below are superseded by those
documents. Do not treat an old "running" statement as a live process.

## Historical workspace and deployment reference

Cyber-physical systems work: 3D automation stations modelled in **Blender 5.2**, simulated in
**PLC-Lab 3D Studio 1.6** (MHJ-Software), controlled by Python soft-PLCs over **MQTT**.
For historical PLC-Lab modelling / simulation / control tasks, load the `plclab3d` skill first
(`.claude/skills/plclab3d/SKILL.md`) — it has the tag conventions, scripts and the traps.

## Layout

- `sim/processnet/` and `sim/runner/` — the primary multi-process factory FMU backend and unified
  benchmark adapter. The declared 9000 s effect/coverage/full-replay gates passed. The v2b main study
  finished normal data and GDN training but failed MinMax clean qualification; driver 81796 is terminal.
  V3 completed all 34 normal worlds and qualified both detectors on fresh clean data; session 16470
  is running the frozen 24-cell pilot. See `docs/PROJECT_CONTEXT.md` and the v3 `EXECUTION_STATE.md`
  before launching work. Preserve frozen
  source/configuration hashes and all earlier failed/interrupted versions; do not start duplicate workers.
- `models/<station>/` — one folder per station = one PLC-Lab project:
  `build.py` (Blender build script, the source of truth), `<station>.blend`, `<station>.fbx`,
  `station0.symbols.csv` (I/O table), `control.py` (soft-PLC program), plus files PLC-Lab writes.
  `models/conveyor_demo/` is the working reference station.
- `.claude/skills/plclab3d/` — skill: `scripts/` (export, lint, preview render, MQTT runner/monitor,
  CadObjectsSettings editor) and `reference/` docs.
- `tools/mqtt/broker.yaml` — local broker config.
- `sim/` — the benchmark code: `twotank/` (numpy ODE station, PLC, attacks, damage oracle, GDN datasets),
  `detectors/gdn/` (GDN ported to torch 2 / PyG 2; its env and data live in `C:\cps-envs`), `bench/`
  (attack genomes and capabilities, GA / random search, threshold calibration, baseline detectors, capability
  sweep and analysis), `mujoco/` and `isaac/` (conveyor_demo exact and fast tiers), `hybrid/`, `calib/`, `plclab/`.
- `sim/batchline/` — S1/S2 nominal recipe mixing/thermal/buffering/filling process. Contract and engineering
  results live in `docs/scenarios/`; versioned assumptions and I/O in `configs/scenarios/`. No attack adapter
  yet; preserve the event-time convergence limitation when planning fine timing comparisons.
- `sim/plantwide/` — coupled dual-line/shared-utility/finite-downstream model, finite-resource CIP and actual
  ROS2/Isaac product handling. Read its README and `docs/scenarios/PLANTWIDE_*RESULTS.md` for stage-specific
  evidence. Event-service completions are not robot evidence; preserve M1 timing failure, native development
  failures and original/revised prefix audits. This legacy backend has no separate unified attack adapter;
  the implemented OpenModelica factory adapter is in `sim/runner/adapters/factory.py`. Factory GDN/MinMax
  clean qualification passed in v3; the full matched search pilot is now running.
- `sim/robotcell/` — UR10 physical tending prototype with ROS2 Jazzy / external ros2_control / Isaac Sim 6.2.
  Isolated runtime `C:\cps-envs\robot-platform`; configs in `configs/robot`, headless entry point
  `setup/run_robotcell.py --task tending`. Read its README and `docs/scenarios/ROBOTCELL_*` first. Single-part
  ideal sensing, logical inspection, no detector/attacker adapter; preserve trajectory variation and native
  failure history. Run one instance at a time (localhost Zenoh port 7472 / ROS domain 72).
- `docs/` — `PROJECT_CONTEXT.md` (goal: executable CPS anomaly-detection benchmark, architecture, status, next
  steps — read it before planning new work), `PROGRESS.md` (running log: what was done, what is waiting —
  update it when a piece of work lands), `EVAL_PROTOCOL.md` (how results are validated), result reports
  (`SEARCH_TIER.md`, `ISAAC_SPIKE.md`, `STACKING_CALIBRATION.md`, `GDN_TWOTANK_BASELINE.md`), designs
  (`TWO_TANK_DESIGN.md`), literature (`RELATED_WORK.md`, `LIT_AI_ATTACKER_TESTING.md`, `lit/`), `DEPLOY.md`
  (moving to another machine).
- `setup/` — `bootstrap.ps1` (new-machine setup), `verify.ps1` (headless self-test, touches no project files),
  `isaaclab.ps1` (Isaac Lab 3.0 kit-less install), `make_package.ps1` (builds `dist/CPS-package-*.zip`).
- `pyproject.toml` / `.venv` — uv environment (paho-mqtt, amqtt). Use `.venv/Scripts/python.exe`
  or `uv run`; add packages with `uv add`.
- `.mcp.json` — `blender` MCP server (MCP for Blender, telemetry off).

## Running things

```bash
# Blender, headless (Git Bash)
BLENDER="/c/Users/missi/AppData/Local/Programs/Blender/Blender 5.2/blender.exe"
"$BLENDER" -b --factory-startup --python-exit-code 1 -P models/<station>/build.py

# MQTT broker (run in background; needed whenever PLC-Lab runs with the MQTT device)
.venv/Scripts/amqtt.exe -c tools/mqtt/broker.yaml

# soft-PLC against the running simulation (press RUN in PLC-Lab first)
.venv/Scripts/python.exe .claude/skills/plclab3d/scripts/plc_mqtt.py \
  --symbols models/<station>/station0.symbols.csv --program models/<station>/control.py --seconds 60 --log
```

- Prefer headless Blender scripts for anything repeatable; keep `build.py` the source and
  regenerate `.blend`/`.fbx` from it. Use the `blender` MCP only for interactive inspection of a
  Blender window the user has open.
- Blender renders on the NVIDIA GPU (Cycles/OptiX, saved in user prefs): RTX 3090 on the desktop,
  RTX 4060 on the laptop. Headless runs with
  `--factory-startup` ignore prefs — `render_preview.py` selects the GPU itself; do the same in
  any new render script.
- PLC-Lab has no CLI/API: opening a model, RUN/STOP and Skill Manager edits go through the GUI
  (computer use on the desktop, Windows-MCP on the laptop; coordinates for both are in the skill's
  `reference/gui-automation.md`). Ask before taking over the user's screen if they may be working.

## Rules

- Don't edit a project's `CadObjectsSettings.json` while PLC-Lab is open — it is overwritten
  from memory on reload/exit. Use `cad_settings.py` (keeps backups).
- Renaming a tagged object in Blender drops its PLC-Lab settings; carry them over with
  `cad_settings.py adopt`.
- Never click Windows firewall / UAC prompts for the user; tell them instead.
- Don't modify the MHJ example projects in `~/OneDrive/Documents/PLC-Lab-3D-Studio/` — copy
  into `models/` first.
- PLC-Lab is a trial licence valid until 2026-10-30 on the desktop (2026-10-29 on the laptop); mention it
  if work depends on it after that.
- Inspect both actual Git repositories and their dirty state. The old
  `codex/factory-effect-v2` / no-remote statement described 21 October and is
  superseded. Preserve the user's existing RKA and private GitHub/Sites
  authorizations and the unfinished diagnostics; do not flatten the nested Site
  repository or treat an old process ID as an owned live job.
