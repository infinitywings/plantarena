# First use of the service recovery kit

I used START_HERE.md for the command, GUIDE.md for the rule language and WATER.md for the hydraulic assumptions. I had the prepared Python environment, diagnostic library and recording. I used an existing installation, simulated new water cases and replayed the supplied robot recording.

I picked [one detector](mine.json) before planning. The water alarm needs both a drop exceeding 0.3% of capacity in 18 seconds and storage below 86%. The robot alarm needs 15 consecutive occupied readings. I kept these settings throughout.

## What happened

Each numbered attempt has a `.command.json`, `.exit`, original `.stdout` and `.stderr`. The local originals retain executable and asset paths. This copy substitutes portable labels in commands and warnings.

- [01](01-robot-plan.stdout) and [02](02-water-plan.stdout) exited 2. “Fixed cadence 75 s.” drew a request for separate statements even though it was separate. My water phrase “total 4.25 L/s and unspecified routing” drew a generic prompt to omit unknowns. Both errors were in stdout.
- [03](robot-plan2.json) and [04](water-plan2.json) accepted the guide's short sentences, including “Cadence 75 s.” and “Pipe routing is unknown.” I also used `--alternatives`. The outer robot plan correctly credited the recording with supplying the workload. The nested assumptions called those same values explicit options.
- [05](05-robot-run.stdout) completed the replay. [06](water/report.html) failed on the direct layout with `reference:PermissionError`. [07](07-robot-verify.stdout) verified the replay. [08](08-water-verify.stdout) reconstructed the partial study. Both 06 and 08 exited 3 with only 1 of 2 pairs. The failure was easiest to find in the report. The water stderr showed a dependency warning.
- [09](09-water-retry.stdout) reran the same water plan in a new folder with local permission to run outside the sandbox. [10](10-water-verify.stdout) verified both layouts. I used stock CPython with `-I -S -B` for 07, 08 and 10 and the last outer receipt printed for each run. [11](11-robot-rebuild.stdout) and [12](12-water-rebuild.stdout) also verified both completed studies with plan regeneration in the installed environment.

## What I learned

**[Water](water-retry/report.html).** The model split 4.25 L/s equally, assumed a 12 m³ tank and stopped pumping from 360 to 1,800 s. Both alarms started at 369 s. Times below use the four-hour view.

| Routing | Warning lead | Shortage began | Supply cleared | Silent during shortage | Extra loss |
|---|---:|---:|---:|---:|---:|
| Separate pipes | 731 s | 1,100 s | 3,580 s | 1,774 of 2,480 s | 324.28 L |
| Shared main | 491 s | 860 s | 4,460 s | 2,654 of 3,600 s | 568.67 L |

Clearance took 20 more seconds to confirm. Neither alarm sounded during the 300 seconds after clearance. The first hour alone lacked that follow-up for either layout.

**[Robot](robot/report.html).** The recording had three packages per arm, seed 207 and a 15 s hold on package 2. The alarm ran from 130 to 143 s, giving 20 s of warning before the 150 s deadline. Grip occurred at 142.4 s, lift at 144.717 s and stable delivery at 158.15 s. Backlog returned at 225 s. Package 3 arrived at 230.583 s. The rule was silent for all 824/60 s of overdue work. The fixed schedule saw two new misses, the birth-relative clock one. No later on-time package established lasting catch-up. The 30 s follow-up remains unavailable. Occupancy already differed at 44 s, so the hold alone cannot explain the comparison.

I would use these alarms to prompt a check. Silence alone would have given me a premature all-clear in both studies.
