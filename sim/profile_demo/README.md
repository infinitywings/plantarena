# Running the first profile prototype

For the user-facing EPANET workflow, bring-your-own detector contract and cross-domain robot check, start with the [new user guide](USER_GUIDE.md). The packet-inventory development prototype and its verification remain documented below.

This local CLI starts with a brief and writes a development dossier. It uses the v0.2.1 profile contract to select a template, disclose assumptions, validate the resolved graph and construct an executable evaluation. The two domains deliberately exercise different sources of evidence. Water is a newly computed stock/transfer simulation. Robot results cross-check two readers of a past native run and then apply a labelled artificial due-time test.

## Run

Use Python with NumPy and the project checkout. Node.js 22+ and Ajv v8 are used by the conformance/evaluation module. On this machine run from the repository root:

```powershell
$env:PLANTARENA_NODE = (Get-Command node.exe -ErrorAction Stop).Source  # Select Node 22+ on PATH
& C:/cps-envs/gdn/Scripts/python.exe -m sim.profile_demo --brief 'Monitor clean-water delivery from a pump, filter and tank' --output outputs/profile_demo/my_water
& C:/cps-envs/gdn/Scripts/python.exe -m sim.profile_demo.audit outputs/profile_demo/my_water
& C:/cps-envs/gdn/Scripts/python.exe -m sim.profile_demo --brief 'Check original robot part deliveries at a dock' --output outputs/profile_demo/my_robot
& C:/cps-envs/gdn/Scripts/python.exe -m sim.profile_demo.audit outputs/profile_demo/my_robot
```

Always choose a new output path. The first operation resolves the brief. An ambiguous service or conflicting capacities returns a clarification in `resolution.json`. A quality request or unsupported multi-pump layout returns a scoped refusal. A ready water profile accepts an explicit capacity in the brief or via `--capacity-m3` (8–16). Choose `--detector minmax`, `silent` or `both`; both default submissions use the same recorded pair. `--no-maintenance` is the zero-effect control. The template frontend recognizes these use cases; arbitrary natural-language synthesis and loading external code are future interfaces.

## What is computed

The hydraulic boundary model moves finite water packets from existing PlantArena Inventory stocks, with a level controller, capacity guard, a rated inlet and independently metered service sink. A declared maintenance window suspends replenishment on the case arm. Feature release is 1 Hz and plant advance is 0.1 s. The filter/pump stage is represented by a lumped throughput assumption. Use the 12 m³ and 16 m³ cases to check sensitivity before interpreting the loss. The development MinMax fits a separately generated nominal schedule from the same family. Its input is the current buffer volume and requested enable. Each call receives one observation. The silent control reuses PlantArena's NullDetector. The inventory is shared by each physical pair, and separate submission descriptors identify which detector received it. The passive pair is recorded once before scoring. All rankings here are development-only; a real sequestered dataset and qualified plant are required for a comparative publication.

Robot mode verifies the supported IDs and physical supported export times in the stored `short_v1` boundary and cycle readbacks, with timestamps rounded to the example's 1 ms clock. An illustrative deadline 1 s later and a synthetic extra 2 s delay on the first item exercise the missed-at-due reader. The synthetic effect does not imply any recorded order was late. There is no reconstructed arm trajectory, new ROS2/Isaac run or claim of robot detector effectiveness.

## Independent readback

To reproduce all nine routes from one command, run `python -m sim.profile_demo.suite --output outputs/profile_demo/my_fresh_suite`. This runs six full development cases plus the unsupported and clarification paths, compares deterministic replays, then saves `readback.json`. Use a new directory on every invocation.

`audit.py` opens the produced artifacts, checks source and output identities, reconstructs water transfers/deficits and the MinMax/silent scores without importing the coordinator or JS judge, and cross-checks robot evidence directly. Run `python -m sim.profile_demo.verify_suite outputs/profile_demo` to verify the named stage2 runs. Output manifests record source SHA-256, file digests, execution mode and elapsed time. The shape/link check covers the supported fixtures. All model assets and profile identities in this prototype are marked illustrative. Failure after initialization writes `partial.json`; attempts use fresh directories. A clarification/unsupported result stops before physics.

| Verified case | Observed result |
|---|---|
| 12 m³ capacity, scheduled interruption | +1.000400 m³ paired unmet volume; first incremental bin at tick 24900 (2490 s). Independent maximum buffer closure error 3.01e-15 m³ or less. |
| 16 m³ capacity, same interruption | No measurable excess at 1e-8 m³ tolerance; no consequential bin. |
| 12 m³ capacity, no interruption | Identical physical arms; zero excess. |
| Same brief repeated | Byte-identical profile, per-arm physical traces, decisions and report. |
| Detector sanity | For 12 m³, MinMax issued a timely alert and exceeded the clean alarm-occupancy cap. Silent produced no timely hits. Neither demonstrates a deployable detector ranking. |
| Stored native robot evidence | A000/B000 supported exports at 349267/498175 ms. Synthetic delay produces one additional miss. |
| Quantity ambiguity / unsupported quality / contradictory capacities | Two clarification outputs and one unsupported output; no assessment report issued. |

The plan for native transfer, external referents, participation and family holdout is [in the design package](../../docs/research/evaluation-profile-v0.2/VALIDATION_AND_PROTOTYPE.md).
