# Guest trial | Elevated water delivery to two taps

The shared main produced **165.19 L more extra shortage** than direct service in the simulation. Its shortage began 230 s sooner and had no confirmed recovery by 3,600 s. The shared main adds pipe resistance. These results apply to the two particular geometries below. Capacity and the installed piping remain unknown.

## Request and review

> 监测高位水箱供水，有两个用水点，总需求每分钟240升。容量和供水管线怎么接的还不知道。

I followed START_HERE.md and used GUIDE.md for the rule grammar. I used the supplied extracted kit, environment and local diagnostic engine. I checked the engine SHA-256. I did not install dependencies or verify a source archive in this trial.

* The first CLI plan accepted the full text unchanged with `--alternatives`. The parser found 两 and 每分钟240升 and recorded 4/1 L/s **total**. No clarification was requested. A later plan-only check without that flag selected direct service alone. See `first.json` and `no-flag.json`.
* I accepted the default 12 m³ cylindrical tank for illustration. It starts at 9 m³, with 3 m of water above a base 6 m above both outlets. The service model requests 2 L/s per tap. Actual delivery depends on pressure. The choice of capacity, even split, geometry and standby schedule would need confirmation for a real installation.
* I reviewed the request, parsed spans, assumptions, graphs, profiles and parameter choices in `plan.json`. A pump and a resistance feed the tank. Direct service uses two separate 12 m × 120 mm outlet pipes. The other layout adds a 45 m × 90 mm common main before those pipes. Both networks use an 8 m required pressure head. All supply passes through the tank. There is no reserve path or level controller.
* Each layout has a one-hour reference and a one-hour case with the pump off from 360 s up to 1,800 s. The first 60 s of each arm are warm-up. A 10 s bin qualifies when combined additional loss reaches 0.1 L. Positive shortfall is evaluated per tap. Recovery starts at the first of two consecutive clear bins after restart.

## Rule and measured outcomes

I kept both sensor keys from `template.json`, changing only the active water expression in `rule.json`. I chose a three-node OR rule before simulation. A 20 s drop threshold of 0.004 of capacity corresponds to 48 L, compared with 80 L of nominal demand in that interval. The second condition keeps an alarm on below 58% full (6.96 m³), when static head is below 8.32 m before pipe losses. It uses the one-second volume signal and public capacity. The rule has no actuators.

| Service | Extra loss, L | Onset, s | Recovery, s | Alarm start, s | Lead, s | Clean alarm, s | Eligible |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Direct | 216.5480 | 1,170 | 3,160 | 373 | 797 | 440 / 4,280 | No |
| Shared main | 381.7346 | 940 | Unconfirmed | 373 | 567 | 0 / 3,840 | Yes |

Both references had zero shortfall. Times are seconds from the start of each simulated arm. The candidate warned 13 s after pump shutdown in each case. There were no false starts and no silent seconds during 4,650 qualifying seconds. The alarm stayed active for all 440 s after confirmed direct recovery, so that pair failed the occupancy limit. The shared-main case had no observed post-recovery interval to test that behavior. By comparison the rolling control passed both eligibility checks but missed 3,142 qualifying seconds. No ranking or field validation follows from these two pairs.

## Audit and first attempts

Both pairs verified. There were zero failed or withheld pairs and 70,800 scored decisions across the five rules. The stock Python 3.12.13 verifier passed in isolation, then the supplied environment also regenerated the plan. Both checks returned exit 0. Read [the report](guest.html) and [the numeric summary](guest-summary.json) alongside the [archived verification logs](guest01.zip).

* A host permission issue preceded the first CLI attempt. PowerShell returned `Access to the path '<kit>\guest01' is denied.` Creating the requested directory with approved access resolved it. The initial plan, candidate plan, run and both verification commands each succeeded on their first invocation. Their stdout and stderr are retained. WNTR emitted a deprecation warning in `run.stderr`.
* My first independent CSV calculation assumed that `ideal_lps` was the fixed requested rate. This assertion failed. The original `check_csv.py` and `check.stderr` preserve that mistake. The column describes pressure-dependent ideal flow, which falls below 2 L/s at low pressure.
* The corrected standard-library `crosscheck.py` checks that pressure relationship and uses the planned 2 L/s per tap for shortfalls. It integrates recorded CSV intervals from tick 60 through 3,599. It checks event bins, alarm starts and coverage against saved scores. Its totals of 216.54828 L and 381.73501 L agree with the retained summary within 0.001 L each. Event times match exactly. This additional check is narrower than the kit's complete verifier.
* A useful documentation improvement would be to label `ideal_lps` and distinguish it from requested flow in the new-user guide. The example command also says to edit each instrument, while this elevated study needs only its water rule changed.

## SHA-256 pins

| Item | SHA-256 |
| --- | --- |
| Diagnostic EPANET 2.3 DLL | `2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343` |
| First plan without candidate | `2d9130cc83438495fc14fa7144323c0f33921ef8bbeb5eaf63799e241f041570` |
| Plan without alternatives or candidate | `afccfae72877864962364e467ac0390ba6e62b715df504b00f2ad2a1b6805fdf` |
| Rule file | `446ce3a405939f2869ce074821e9c7bcf24df164ecf00170ddacbfbad80e3343` |
| Candidate ID printed by planner | `42e1ffc308f2186d0889d2dadf2ea78d610d9528f93467f3b5648c5e546d0265` |
| Reviewed plan | `37ceb5141bf5c68f27515ba4271eed8be37ba801aef16e48741133b325c720d7` |
| Receipt | `0cf72c3dc6fbfb13513b082b47ae278ebbc38f7b19f72a6188a81f098deb0c13` |

## Recheck locally

Open PowerShell in the extracted kit beside this `guest01` folder. Set `$python` to stock CPython 3.12. The first two checks need only that interpreter. The last check also needs the supplied environment.

```powershell
$tool = 'setup/service_study.py'
$plan = '37ceb5141bf5c68f27515ba4271eed8be37ba801aef16e48741133b325c720d7'
$receipt = '0cf72c3dc6fbfb13513b082b47ae278ebbc38f7b19f72a6188a81f098deb0c13'
& $python -I -S -B $tool verify --folder ../guest01/mine --plan-sha256 $plan --receipt-sha256 $receipt
& $python -I -S -B ../guest01/crosscheck.py
& ../env/Scripts/python.exe -I -B $tool verify --folder ../guest01/mine --plan-sha256 $plan --receipt-sha256 $receipt --rebuild-plan
```

To repeat acquisition with an installed environment and the matching diagnostic engine, choose a fresh destination. Keep the review pins above with the original evidence. Save each new run's own pins separately.

```powershell
$env:PLANTARENA_EPANET23_DLL = (Resolve-Path ../engine/epanet23-local-demand.dll).Path
& ../env/Scripts/python.exe -I -B $tool run --plan ../guest01/plan.json --plan-sha256 $plan --output ../guest01/repeat
```
