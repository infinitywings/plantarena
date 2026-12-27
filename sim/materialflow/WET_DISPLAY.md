# Wet-line rendering in Isaac Sim

The two backends have different upstream models. The active model owns all transfers. Display objects have no rigid-body or collision APIs and do not issue commands.

## S1 dual production and filling

The native cycle attaches the cutaway under `/World/WetLine` during requested viewport recordings and in the final scene export. Use the usual commissioning launcher with a positive `--record-period-s` to capture frames. At zero the skid is built after the run for the final scene only. The native recorder checks that a capture does not advance the physics clock. It includes the wet timestamp in the frame context. This path is limited to the supported HFix build or its declared qualified parent, line 1 head A and line 2 head B. A stop between wet scans must not display a stale wet state.

The right-hand tanks supply water and concentrate to the two mixer pairs. Teal identifies line A and amber identifies line B. Product moves down through jacketed reactors, buffers and receiving tanks to separate heads above the existing packaging lanes. Red and blue branches represent shared thermal circuits. The purple vessels are drains. A green collar indicates nonzero flow above the display threshold. The nozzles follow the measured axes. A visible liquid column requires positive recorded outlet flow above 0.0000001 kg/s. The cutaway uses actual package mass and outlet density.

Vessel heights, cross sections and cascade elevation changes use `models/wetplant/geometry_hfix_dual.json`. Horizontal runs, supporting frames, hose widths and color coding are schematic. The level of each of the twelve process vessels comes directly from its native channel. Raw tanks use mass divided by 997 kg/m³ and the vessel cross section. Hot and cold water use the initial reservoir charge as a fixed level reference and the actual temperature for color. Loop mass includes pipework. The display does not solve sloshing, free jets or optical properties.

### Reproduce the English demonstration

From the repository root on the configured workstation, choose a new destination.

```powershell
.\setup\render_s1_wet.ps1 -Run .\outputs\s1_m1ea_20261204\short_v1\attempt_1 -OutputDir .\outputs\my_wet_replay
```

The launcher reserves the local simulation runtime and uses the existing Isaac Sim, Pixi and FFmpeg installations. Add `-StillsOnly` for six uncaptioned test views without the movie or its audit. Original assets, including the referenced UR10, must be available. Full reproduction requires the original binary traces and the compiled XML in the project output directory.

The replay reads the world layer without its ROS graph and leaves the timeline stopped. It hides downstream equipment during batch preparation. Once the clocks join, it restores body poses, gripper, mechanisms, lids, contents and arm kinematics from the same run. The flange position is checked to 1 mm. The movie ends before the first robot pickup. It is an accelerated replay of the opening batch and first fill. The displayed clock is the native process clock. The saved USD is a single visual snapshot with a referenced robot, not a restart checkpoint. Keep the attempt directory intact. A failed Isaac launch can return exit code zero, so the wrapper also requires a completed replay manifest.

### Robot handoff profile

The standard low-order `plantwide` robot profile updates 18 inventory gauges from CIPPlant once per simulated second and at shutdown. The gauges show normalized mass fractions, with two mixer compartments per line. Thermal color follows reactor and utility temperatures. The purple tank represents CIP waste. Its beacon lights during an active cleaning cycle. The small teal lamps on the packing interface count queued items. The existing robot job protocol is the only owner of the actual packaged workpiece. In this profile, item grouping and placement on the infeed are a logical handoff. Only S1 displays open-container filling.

Keep `show_wet_line` enabled for presentation or set it to false in a standalone plant configuration to use the original robot camera. Do not change a frozen benchmark profile between the arms of a comparison. The server saves `cell.usda`, `cell_final.usda`, `cell.png` and `wet_display.json` for the enabled profile. The alternative process-network backend and single-cell tasks are unchanged.

The two-job reference check uses the original seed 201 campaign, including its normal-arm horizon. Supply the matching delayed-arm duration to recover that horizon.

```powershell
$prior = 'outputs/profile_demo/handoff_one_factor_20261211/s201_n2_g2_h13/pair/reference'
$out = 'outputs/my_wet_handoff'
$py = 'D:/CPS/outputs/profile_demo/user_pilot_env/Scripts/python.exe'
.\sim\profile_demo\native_handoff_run.ps1 -OutputDir $out -Config "$prior/campaign.json" -PythonExe $py
& $py -B setup/audit_handoff_wet.py $out --previous $prior --planned-hold-s 13
```

The audit uses the original profile reader for physical delivery and checks final mass and reactor energy against the independent physical-state export. A passing sample cannot establish timing equivalence across runs.
