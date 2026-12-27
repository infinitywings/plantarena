# Reproduce the two-domain detector study

This kit uses only Python 3.12 and its standard library. All processing is local. No simulator installation, model credentials, GPU or network connection is required to review the recorded evidence. The original simulations are separate from this offline evaluation.

## Check the frozen run

Verify the kit SHA-256 against the release record. Unzip the source kit and put these five **unopened** archives together in a separate directory. Keep around 1 GB free for extraction. Run from the source kit directory in PowerShell using the base interpreter.

| File | Contents |
|---|---|
| `registered01.zip` | Fixed hydraulic study. The eight repeated controls stay separate. |
| `rechecked.zip` | The fixed UR10 pair. Its water examples overlap the first archive and are excluded. |
| `water-diagnostic.zip` | Sixteen other hydraulic comparisons |
| `robot-diagnostic.zip` | Three previously recorded UR10 pairs under a shorter pickup hold |
| `exam01.zip` | Participant outputs, exposure reservations and selector transcripts |

```powershell
python -I -S -B setup/reproduce_boundary_exam.py --archives ../archives --output ../checked
```

The command checks all five archives and reconstructs service labels, detector decisions, selector messages and accounting from the inputs. It starts no participant process. A successful readback prints 3,089,490 decisions over 505 detector-pair evaluations. See `../checked/review.json`. These are repeated, matched comparisons from two known lineages. The fixed track has 32 scored pairs and one withheld pair. The diagnostic pool has 17 selectable pairs and two withheld pairs. The 18 policies sample that pool with overlap. Rows are not independent observations.

## Bring a rule and choose diagnostic access

Start with `participant.json`. Submit only a bounded JSON rule. It supplies one expression for stored water volume and one for inspection fixture occupancy. For example, change a water drop threshold or a fixture occupancy duration. In `policies.json`, choose one or more policies. Use fresh output directories for each run. Retain all failures. Use the matching final hashes from each command.

```powershell
$sources = @('--fixed','../checked/primary','../checked/guided/robot','--diagnostic','../checked/robot/s201','../checked/robot/s202','../checked/robot/s203','../checked/water/w1','../checked/water/w2')
$tool = 'setup/compare_defenses.py'
$plan = python -I -S -B $tool freeze @sources --sources source-pins.json --policies policies.json --candidate participant.json --output ../new-plan.json | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Registration rejected' }
$run = python -I -S -B $tool run @sources --plan ../new-plan.json --plan-sha256 $plan.plan_sha256 --output ../new-run | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Preserve the failed attempt' }
python -I -S -B $tool verify @sources --plan ../new-plan.json --plan-sha256 $plan.plan_sha256 --folder ../new-run --receipt-sha256 $run.receipt_sha256 --output ../new-review.json
```

The same public instrument is released for all monitors with a fresh instance per arm. Each detector and pair runs in a new Python child using an explicit protocol. Only the measurement header, submitted rule and scalar readings enter the pipe. The trusted interpreter is isolated from the organizer process. All rules are declarative. Arbitrary executable submissions and OS-level protection against a hostile operator are outside scope.

The organizer reserves the pair before exposure. Five monitors, including always-active and quiet controls, receive identical observations and a 300-second wall limit per pair. Warm-up consumes exposure. Clean false starts, occupied clean seconds and early warnings remain separate. A warning earns timing credit only when an affected pair passes the burden gates. An uneventful pair cannot earn timing credit. Eligibility alone says nothing about warning performance.

## Configure the tester

Each policy applies only to the separate diagnostic pool. The only operation is choosing a previously reviewed, complete simulation pair. Actuation, participant scores, truth, future observations and model calls are unavailable.

| Policy field | Allowed values or meaning |
|---|---|
| `allowed_cases` | One or both of `water.scheduled_standby_test@0.2.1` and `robot.inspection_pickup_hold@0.2.1` |
| `knowledge` | Any subset of `semantic`, `unit`, `scale` from the public header |
| `observation_ports` and `history_ticks` | Empty and 0, or `["instrument.reported"]` with 1–100 samples from the last completed case |
| `feedback` | `none` or `coverage` counts per available option's group |
| `method` | `first`, `coverage`, `high_scale` or `trend` |
| `seed` | Integer from 0 through 2,147,483,647 for deterministic aliases |
| `budget` | Even `episodes` from 2 through 128, `sim_ticks` from 2 through 1,000,000, `model_calls` fixed at 0 |

A method cannot use missing grants. `coverage` needs coverage feedback. `high_scale` needs scale. `trend` needs at least two history samples. It switches to the last alias after a non-decreasing suffix. The high-scale control compares numbers with unlike units. It deliberately tests selection bias and has no physical interpretation. The selector can observe the number of affordable options and can infer durations and group relationships. Aliases confer no secrecy.

Monitor budgets are equal within each track. The number of available observations can differ between diagnostic policies because the pair lengths differ. Read each track's realized exposure and domain mix before comparing results. The public fixed benchmark ignores diagnostic choices. No official ranking or causal attribution follows from this development study.
