# Cross-process handoff study

The study tracks product identities through the existing CIPPlant and Isaac Sim / ROS2 handoff. It reuses `plantarena.passive.v1` and the earlier dwell monitor. The physical reader runs separately from the detector. The FIFO contains single items. The robot claims two items per carrier.

## Read the archived evidence

On this workstation, start in the repository root. The archive contains the frozen protocol, the exact detector, campaign configurations, raw evidence and derived tables. Use a new output path for each scoring attempt.

```powershell
$py = 'D:/CPS/outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$env:PLANTARENA_NODE = (Get-Command node.exe -ErrorAction Stop).Source  # Select Node 22+ on PATH
$study = 'outputs/profile_demo/handoff_lineage_20261212'
& $py -B -m sim.profile_demo.lineage_check "$study/s201_n8" --output "$study/s201_n8/recheck"
```

The verification command reads the existing launches. It does not start another simulator. It writes the independent readback, eight deliberate corruption checks and four recovery controls. It also copies the case and reference evidence into a fresh pilot scoring dossier, replays the original detector and runs the usual verifier. The pilot's time allowance starts at each job's birth. The lineage study's fixed calendar starts at simulation zero. Never merge their denominators.

## Run a new replication

Use the existing Windows deployment with Isaac Sim, ROS2, Pixi, Node and the pilot dependencies. Keep the source configuration fixed during a campaign. The study is intentionally narrow. It assumes the original warmed 12-item FIFO, two items per job, a pickup hold of 13 s on job one, the 75 s first deadline and 72.45 s cadence. Use a separate version of the protocol and reader for a different design. A profile alone does not qualify the workstation or certify a new queue topology.

```powershell
$dest = 'outputs/profile_demo/my_lineage_replication'
New-Item -ItemType Directory -Path $dest -ErrorAction Stop
Copy-Item "$study/protocol.json","$study/inspection_dwell.py" -Destination $dest
& $py -B -m sim.profile_demo.lineage_run $dest
foreach ($tag in 's201_n8','s202_n8','s203_n8','s201_n12') {
  & $py -B -m sim.profile_demo.lineage_check "$dest/$tag" --output "$dest/$tag/analysis"
  if ($LASTEXITCODE) { throw "Verification did not pass for $tag" }
}
& $py -B -m sim.profile_demo.report_lineage $dest --output "$dest/release"
& $py -B -m sim.profile_demo.handoff_timing_review $dest --output "$dest/release/timing_sensitivity.csv"
```

The command runs eleven serial acquisitions. Budget several hours and several GB. The native launcher takes the project runtime lock. Each attempt writes a start receipt, a separate native folder and a completion or failure record. Check all eleven outcomes. A process exit alone does not certify them. A failed or censored arm is inconclusive and retains its evidence. Never replace an unfavorable scored result. Repeating the successful command skips completed arms with matching protocol and profile hashes. The optional `--select` accepts exact labels such as `s201_n8_case`. An infrastructure retry must be diagnosed and explicitly selected. The scoring wrapper refuses to silently substitute a retry.

## Audit boundaries

- The warm-up includes historical event-service jobs. The live robot window starts when the plant issues the first actual robot job. Only jobs whose backend is `isaac-ros2` count.
- The 60 Hz simulation clock includes saved poses three or four steps apart. The output time is the earliest recorded confirmation of a supported, stationary, released package held for at least 0.5 s. Controller acknowledgement comes later.
- Raw event files use plant time. Each ledger includes the clock offset. The robot view uses simulated seconds since the robot clock's zero. CSV columns ending in `_s` are seconds. The JSON arm and contrast ledgers use native ticks for time fields.
- The detector gets only fixture occupancy at integer seconds. Independent verification recomputes pose samples, the 25th occupied observation, alarm merging, clean exposure, custody, balance and the integral of the paired positive output gap.
- The timing review is a separate post hoc diagnostic. It aligns on completion of the first inspection before pickup. It never replaces the frozen wall-independent simulation calendar. Its mixed-arm slack compares the normal claim time to the delayed run's item availability. It cannot estimate a causal mediation effect.
- The plotting utility additionally uses Matplotlib. The approved protocol and original detector are copied with this study's release package.
