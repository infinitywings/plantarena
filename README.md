<p align="center">
  <img src="docs/figures/banner.svg" alt="PlantArena: a physically closed factory testbed for evaluating anomaly detectors and attackers on industrial control" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/status-research%20preview-orange" alt="Status: research preview">
  <img src="https://img.shields.io/badge/OpenModelica-1.27.1-1f6feb" alt="OpenModelica 1.27.1">
  <img src="https://img.shields.io/badge/Isaac%20Sim-6.2-76B900" alt="Isaac Sim 6.2">
  <img src="https://img.shields.io/badge/ROS%202-Jazzy-22314E" alt="ROS 2 Jazzy">
  <img src="https://img.shields.io/badge/OpenPLC-IEC%2061131--3-a35f0f" alt="OpenPLC, IEC 61131-3">
  <img src="https://img.shields.io/badge/python-%E2%89%A53.11-3776AB" alt="Python 3.11 or newer">
  <img src="https://img.shields.io/badge/platform-Windows%20(WSL2)%20%7C%20Linux-lightgrey" alt="Platform: Windows with WSL2, or Linux">
</p>

<p align="center">
  <a href="#why-plantarena">Why</a> ·
  <a href="#how-plantarena-differs-from-c-town">vs. C-Town</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#project-status">Status</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#documentation">Docs</a> ·
  <a href="#citation">Citation</a>
</p>

**PlantArena** is a research framework for evaluating anomaly detectors on simulated
physical systems. Start with a short brief, review the generated assumptions and
alternatives, attach a passive detector and check the resulting measurements.
The current development kits cover water delivery and recorded robot handoffs.
The factory is a separate high-complexity reference. Its two wet lines share
utilities and feed a packaging, inspection and robotic handling cell.

> [!NOTE]
> **Research preview.** The [acceptance matrix](docs/research/PLANTARENA_V1_ACCEPTANCE_EN.md)
> separates development evidence from release criteria. The [water pressure check](docs/research/DEMAND_LAW_GUARD_20261221_EN.md)
> can withhold a physical comparison even when the detector trace verifies. The
> [factory rehearsal](docs/scenarios/S1_V3_CLOSED_TRIAL_20261222_EN.md) completed
> two mechanical orders and failed a motion check. Whole-plant ranking remains closed.

<p align="center">
  <img src="docs/figures/simulation.gif" alt="Animated Isaac Sim footage of one production cycle: product from the OpenModelica wet plant is dosed into containers, which are capped and weighed; the UR10 places a container on the Q502 fixture, the lid is pulled for a retention check, and the container is lowered onto the GOOD conveyor; a second container follows" width="100%">
  <br>
  <sub>One production cycle, step by step. Actual footage of a qualified run (<a href="docs/scenarios/NATIVE_CYCLE_F2_20261103_EN.md">F2</a>): the dry chain in Isaac Sim, fed by the OpenModelica wet plant, sped up 12.5x. No attack applied.</sub>
</p>

## Why PlantArena

Most ICS security testbeds either run real controllers against a thin, scripted
plant, or simulate the plant in detail but skip the controllers and the shared
clock. Detection and attack results on such benches can rest on effects the plant
could never produce. PlantArena closes that gap:

- **Causally closed physics.** Material and energy move only through modeled
  transfers: finite supplies, metered pipes and pumps, shared hot and cold
  utilities, CIP, gravity dosing, and rigid-body containers and lids with contact.
- **Real control stack.** Recipe, CIP, filling and the dry-cell supervisor run as
  IEC 61131-3 programs on the official OpenPLC runtime; the UR10 runs through ROS 2
  Jazzy and ros2_control; independent level and thermal trips protect the plant.
- **One causal clock.** Every participant steps in lockstep through declared
  bridges, with restart and epoch handling, so a command and its physical
  response can be traced end to end.
- **Pluggable experiment layer.** Detectors (GDN, MinMax), testers (Random, GA, an
  LLM), faults and oracles plug in from outside the testbed boundary.
- **Evidence first.** Every gate is preregistered, run fresh, read by an
  independent reader that recomputes it from raw traces, and every failure is kept
  beside its declared revision.

## How PlantArena differs from C-Town

The closest widely used simulation benchmark is **C-Town**, the water distribution
network behind the BATADAL detection competition
([Taormina et al., 2018](https://doi.org/10.1061/(ASCE)WR.1943-5452.0000969)),
the epanetCPA toolbox and the DHALSIM co-simulator
([Murillo et al., 2023](https://github.com/Critical-Infrastructure-Systems-Lab/DHALSIM)).
It is a sound benchmark for its question, *can a detector find manipulation of a
city water network from SCADA data?*, and PlantArena does not replace it.
PlantArena asks a different question: *what does an attack or fault physically do to
a production process, and does a detector notice before the harm is done?* That
question needs a different plant.

| | C-Town (BATADAL, epanetCPA, DHALSIM) | PlantArena |
|---|---|---|
| Process | Municipal water distribution: 388 junctions, 429 pipes, 7 tanks, 11 pumps, 4 valves, 1 reservoir ([`CTOWN.INP`](https://www.batadal.net/data.html)) | A small factory: dual mix/reactor lines on shared hot and cold utilities, CIP, gravity filling, capping, checkweighing, robot handling, lid inspection, GOOD/REJECT export |
| Physics | EPANET hydraulics: a sequence of steady-state network solutions, 15-minute hydraulic step in the shipped model; water quantity only | Continuous-time Modelica models of mass, energy and composition with thermal dynamics, coupled to rigid-body contact physics in Isaac Sim |
| Products and parts | None; the product is delivered water | Every container and lid has an identity from filling to export; failures have physical destinations (reject lane, scrap, held stock) |
| Control | 20 level-based pump and valve controls in the model file; PLC logic emulated in MATLAB (epanetCPA) or MiniCPS (DHALSIM) | IEC 61131-3 programs on the official OpenPLC runtime, a UR10 under ROS 2 and ros2_control, and independent level and thermal trips |
| Time base | Hourly SCADA records in the BATADAL datasets (43 signals) | Plant, PLC and robot in lockstep on one causal clock (dry cell at 600 ticks per second), with restart and epoch handling |
| What counts as harm | Labelled attack periods; BATADAL scores time to detection and classification accuracy | Physical oracles judged by independent readers: off-spec product, production shortfall, unprotected limits, silent stalls |
| Attacker in the loop | A fixed attack set (BATADAL), or attacks scripted in the experiment configuration (DHALSIM) | Adaptive search (Random, GA, an LLM) runs against the live plant, so each attack is re-simulated with its physical consequences |
| Where C-Town is ahead | City-scale network, published datasets since 2017, many published detector baselines, runs on a laptop; DHALSIM also emulates the industrial network and records packet captures | PlantArena is a research preview: it needs an NVIDIA GPU, has no public dataset or detector leaderboard yet, and does not yet emulate network attacks or publish packet captures |

In short, a detector that does well on C-Town has learned the signature of
manipulated tank levels and pump schedules in a quasi-steady water network.
PlantArena tests whether it also catches attacks whose harm only appears through
batch chemistry, heat, timing, finite stock and discrete handling, such as the
off-spec batches that passed a GDN detector in [Q2](docs/scenarios/PLANT_Q2_ADVERSARIAL_V2_20261119_EN.md).

## Architecture

<p align="center">
  <img src="docs/figures/overview.svg" alt="PlantArena boundary and components: an outside experiment layer plugs into the testbed; inside the dashed boundary are the PLC and ROS 2 control layer, one causal clock with its bridges, the wet process in OpenModelica and the dry chain in Isaac Sim; empty containers enter and finished packages leave at the boundary" width="100%">
</p>

The dashed line is the testbed boundary. Inside it are the plant, its control and
its clock. Outside it are the experiment runner, the detectors and testers under
evaluation, fault profiles with their oracles, and the readers that judge each run.
Material crosses the boundary in two places only: empty containers enter at the
filler, and a finished package leaves after resting 60 s on the last outbound dock
zone, as a customer collection. A full dock blocks the line upstream rather than
discarding anything.

| Component | Role | Built on | Code |
|---|---|---|---|
| Wet plant | Supplies, dual mix/reactor lines, utilities, CIP, buffer, dosing | OpenModelica 1.27.1, MSL, Buildings 14 | [`models/materialflow`](models/materialflow), [`sim/processnet`](sim/processnet) |
| Dry chain | Containers and lids from filling to export and the dock | Isaac Sim 6.2, PhysX | [`sim/materialflow`](sim/materialflow) |
| PLC programs | Wet recipe/CIP/filling; dry-cell supervisor and controllers | OpenPLC runtime, STruC++ | [`plc`](plc) |
| Robot control | UR10 trajectories and grip | ROS 2 Jazzy, ros2_control | [`sim/robotcell`](sim/robotcell), [`configs/robot`](configs/robot) |
| Clock and bridges | Lockstep stepping, typed I/O, restarts | OPC UA, Modbus/TCP, Zenoh | [`sim/processnet`](sim/processnet), [`sim/materialflow`](sim/materialflow) |
| Experiment layer | Campaigns, detectors, testers, faults, oracles | Python, PyTorch | [`sim/runner`](sim/runner), [`sim/detectors`](sim/detectors) |
| Readers | Independent recomputation of balances, protections, custody | Python | [`setup`](setup) (`audit_*.py`, `check_*.py`) |

The [material chain](docs/figures/material_chain.svg) and the
[experiment workflow](docs/figures/workflow.svg) have their own figures.

## Project status

The [factory gates](docs/GOAL_TESTBED_CLOSED_LOOP_V1_EN.md) apply alongside the
[framework requirements](docs/research/PLANTARENA_V1_ACCEPTANCE_EN.md).
The following table summarizes the factory evidence through 22 December 2026.

| Gate | Status | Key evidence |
|---|---|---|
| G0 Process rationale | 🟢 Passed (3 December) | [S0 design resolutions](docs/PLAN_NEXT_STEPS_20261109_EN.md#4-phase-s--sustained-operation-faults-and-recovery-g4-g5): S0-1–S0-4 and S0-6 closed ([S0-1](docs/scenarios/S0_1_BOUNDARY_SINK_20261201_EN.md), [S0-2](docs/scenarios/S0_2_FILLED_GRIP_20261203_EN.md), [S0-6](docs/scenarios/S0_6_PLC_RECONCILIATION_20261203_EN.md)); [design freeze](docs/scenarios/G0_DESIGN_FREEZE_20261203_EN.md) approved by the PI; concentration (S0-5) continues in G1 after S1 |
| G1 Wet loop | 🟡 Partly qualified | [RQ](docs/scenarios/WET_NATIVE_REQUALIFY_SLM2B_20261104_EN.md), [DC1](docs/scenarios/WET_NATIVE_DUALCIP_SLM2B_20261105_EN.md), [TR](docs/scenarios/WET_NATIVE_TRIP_SLM2B_20261105_EN.md), [H](docs/scenarios/WET_NATIVE_HIGH_TRIP_SLM2B_20261106_EN.md); two plant fixes and requalification passed ([HF](docs/scenarios/WET_HFIX_REQUALIFY_20261130_EN.md)); STAG-OPEN, concentration and condensation open |
| G2 Discrete loop | 🟡 Partly qualified | [F2](docs/scenarios/NATIVE_CYCLE_F2_20261103_EN.md), [F2-R](docs/scenarios/NATIVE_REJECT_PATH_F2R_20261104_EN.md); boundary sink ([S0-1](docs/scenarios/S0_1_BOUNDARY_SINK_20261201_EN.md)) and filled grip with drop recovery ([S0-2](docs/scenarios/S0_2_FILLED_GRIP_20261203_EN.md)) passed; container ingress open |
| G3 Control and clock | 🟢 Passed | [R1](docs/scenarios/ROS2_ROBOT_GATE_R1_20261109_EN.md)–[R4](docs/scenarios/DRY_LINE_PLC_GATE_R4_20261116_EN.md), [C1](docs/scenarios/PLANT_PLC_GATE_C1_20261117_EN.md)–[C3](docs/scenarios/PLANT_RESTART_GATE_C3_20261117_EN.md), [Gate C](docs/scenarios/PLANT_DUAL_LINE_GATE_C_20261119_EN.md) (19 November) |
| G4 Sustained operation | Open | [The prior 56-order verdict](docs/evidence/plantarena-v1-20261221/campaign_verdict.json) remains negative. The short rehearsal cannot establish sustained capacity. |
| G5 Faults and recovery | Open | [Startup, weak closure, QA and PLC recovery](docs/scenarios/S1_V3_CLOSED_TRIAL_20261222_EN.md) cover a subset of the S2 matrix. |
| G6 Interfaces | Open | [Profile and detector contracts](docs/research/INTAKE_V1_20261221_EN.md) have local pilots. General replacement and isolation remain open. |
| G7 Reproducible evidence | Open | [Portable first-article readback](docs/scenarios/S1_FIRST_PACKAGES_REPRODUCE_EN.md) and [Windows kit](docs/research/LOCAL_DELIVERY_20261222_EN.md). Independent hosts and Linux replication remain open. |

**Early stress tests** on the qualified slice (exploratory, not gate evidence): an
LLM-guided attack drove off-spec batches past a GDN detector with no alarm while
MinMax alarmed ([Q2](docs/scenarios/PLANT_Q2_ADVERSARIAL_V2_20261119_EN.md)), and
two single actuator faults caused silent harm on line 2 while the PLC reported
normal completion ([Q1](docs/scenarios/PLANT_Q1_FAULTS_V3_20261121_EN.md)).

The [roadmap](ROADMAP.md) tracks both the framework and plant work. The
[progress log](docs/PROGRESS.md) links to historical evidence.

## Quick start

**Compare two detectors from a clean checkout.** On Windows x64 with CPython 3.12
and pip, run the following from the repository root. This downloads six pinned
dependencies from PyPI, replays four water-supply pairs and independently checks the
scores. Open the printed HTML report. The [replay guide](distribution/plantarena-local/exam/REPLAY.md)
also covers offline use and your own bounded JSON detector.

```powershell
py -3.12 -I -B distribution/plantarena-local/exam/replay_water.py --download
```

The default comparison requires 38 recorded result files to match exactly.
The input archive contains existing simulations. The example has no formal ranking.

**Check a real archived run without installing a simulator.** From this checkout,
use Python 3.11 or newer. The reader recomputes package contents and the failed
rail velocity test. A successful exit means the observations reproduced.

```bash
python -I -S -B setup/verify_plant_startup.py
python -I -S -B tests/test_plant_startup.py
```

**Run your own detector.** See the [local Windows guide](docs/research/LOCAL_DELIVERY_20261222_EN.md)
and [evaluation commands](distribution/plantarena-local/dev6/README.md).
Use trusted code only. Local kits and the acquisition host's raw archives live
outside Git. The [checkout pilot](sim/profile_demo/USER_GUIDE.md) also documents
the separate live robot backend. Read the [solver study](docs/research/PDA_NUMERICAL_VALIDATION_20261221_EN.md)
before interpreting any water shortage as a physical effect.

### Full factory development environment

**Requirements.** Windows 11 with WSL2, or Ubuntu 22.04; an NVIDIA RTX GPU for
Isaac Sim; [uv](https://docs.astral.sh/uv/) and Git. All results so far ran on
Windows 11 + WSL2 (RTX 3090 and RTX 4060).

Clone the repository and run the unit tests, which need no simulator:

```bash
git clone https://github.com/infinitywings/plantarena.git
cd plantarena
uv sync
uv run python -m unittest discover -s tests -p "test_materialflow_*.py"
```

The full plant needs four isolated runtimes: an OpenModelica distro, Isaac Sim with
ROS 2 Jazzy (Pixi), the OpenPLC toolchain, and an analysis Python. None of them
changes a system-wide install. Follow the [installation guide](docs/INSTALL.md)
for Windows/WSL2 or the one-script Linux path, then
[run an experiment](docs/RUNNING.md): a plant build, a closed-loop run, a replay
reference and an independent reader.

## Repository layout

```text
models/materialflow/   Modelica sources of the wet plant
sim/materialflow/      dry chain, wet-line controllers, outbound receiving, dry-PLC twin
sim/processnet/        native OpenModelica owner, clock and typed input bridge
sim/runner/            experiment engine, adapters, testers, LLM search
sim/detectors/         GDN and baselines
sim/robotcell/         ROS 2 / ros2_control robot cell
plc/                   IEC 61131-3 programs and OpenPLC adapters
setup/                 builders, runners, readers, installers, figure scripts
configs/               frozen plans, design parameters, runtime pins
docs/                  goal, plan, progress log, reports (scenarios/), evidence/
tests/                 unit and contract tests
```

Run outputs, raw traces and pinned upstream checkouts (`outputs/`, `external/`) are
not in Git. Older backends (`sim/twotank`, `sim/plantwide`, `sim/batchline`,
`sim/mujoco`, `sim/isaac`, PLC-Lab/Blender models) keep their own narrower evidence
and are not interchangeable with the current chain.

## Documentation

| | |
|---|---|
| [Installation](docs/INSTALL.md) | Windows/WSL2 runtimes, Linux host script, local configuration |
| [Running experiments](docs/RUNNING.md) | Plant builds, closed-loop runs, references and readers |
| [Goal and gates](docs/GOAL_TESTBED_CLOSED_LOOP_V1_EN.md) | What "complete" means: G0–G7 |
| [Roadmap](ROADMAP.md) | Current goal, gate status and phases at a glance |
| [Timeline](https://github.com/users/infinitywings/projects/3) | Estimated dates per gate (GitHub Projects) |
| [Wiki](https://github.com/infinitywings/plantarena/wiki) | Short guide: architecture, running, gates, evidence, glossary |
| [Plan](docs/PLAN_NEXT_STEPS_20261109_EN.md) | Ordered steps, criteria and results |
| [Literature survey](docs/LITERATURE.md) | Closest testbeds, attacks on detectors, AI agents for PLC and CPS testing, and what they mean for our claims |
| [Progress log](docs/PROGRESS.md) | Dated results, newest first |
| [Documentation index](docs/README.md) | Every report by gate, and what is historical |
| [Contributing](CONTRIBUTING.md) | Research rules and how to report problems |

## Citation

If you use PlantArena in your research, please cite it as below (GitHub's
"Cite this repository" button reads the same entry from
[`CITATION.cff`](CITATION.cff)):

```bibtex
@misc{plantarena2026,
  title        = {PlantArena: A Physically Closed Factory Testbed for Evaluating
                  Anomaly Detectors and Attackers on Industrial Control},
  author       = {{PlantArena contributors}},
  year         = {2026},
  howpublished = {\url{https://github.com/infinitywings/plantarena}},
  note         = {Research preview}
}
```

## License

No project-wide license has been chosen yet, so all rights are reserved for now.
Third-party components keep their own terms, including GDN, OpenPLC (MIT) and
STruC++ (GPL-3.0 with the runtime-library exception); see [`third_party`](third_party).

## Acknowledgements

PlantArena builds on [OpenModelica](https://openmodelica.org/), the Modelica
Standard Library, the LBNL [Buildings](https://simulationresearch.lbl.gov/modelica/)
library, [NVIDIA Isaac Sim](https://developer.nvidia.com/isaac/sim),
[ROS 2](https://docs.ros.org/en/jazzy/) and ros2_control,
[OpenPLC](https://autonomylogic.com/) and STruC++,
[GDN](https://github.com/d-ailin/GDN), and the [Qwen](https://github.com/QwenLM)
models used as an LLM tester.
