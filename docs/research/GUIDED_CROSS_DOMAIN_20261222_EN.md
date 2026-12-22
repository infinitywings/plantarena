# One submission across water delivery and robot handoff

## What a first user could do

A fresh agent with a short, incomplete English request, a prepared environment and the English guide planned two water configurations and one robot setting. The agent wrote a [single bounded detector](../evidence/plantarena-guided-20261222/first-use/detector.json). All eight CLI invocations succeeded on the first attempt, including separate standard-library evidence checks and plan regeneration. Creating the initial empty folder required a sandbox permission retry. This is one local trial with an automated participant. It cannot estimate success for unseen human users or machines.

The [original note](../evidence/plantarena-guided-20261222/first-use/NOTE.md) and [first-use evidence](../evidence/plantarena-guided-20261222/first-use/guest01.zip) retain the plans, decisions and command outcomes. The [manifest](../evidence/plantarena-guided-20261222/first-use/evidence.json) records the digest of an omitted dependency warning containing the local installation path. The original stderr remains local. A separate environment was installed from the 24 locked dependencies by the operator before the blind trial.

| Verified result | Water, two fresh pairs | Robot, one recorded pair |
|---|---|---|
| Instrument at 1 Hz | Stored volume | Unheld inspection fixture occupancy |
| Candidate rule | Drop of more than 0.5% in 20 s or remaining stock below 45% | 12 consecutive occupied samples |
| Service outcome | 138.01 L and 141.24 L additional unmet demand | One primary miss, two on the fixed calendar |
| First warning | 794 s before both onsets | 29 s before the primary miss |
| Clean false starts | 0 | 5 |
| Candidate eligibility | Both pairs eligible | Ineligible |
| Decisions checked across all three rules | 42,480 | 1,854 |

One file carries two sensor-specific expressions. Each expression can read only its own instrument and permitted history. The two existing baselines and the user file have the same three identities in both plans. Physical outcomes, monitor budgets and denominators remain domain-specific. The two water cases identify 322 and 327 qualifying seconds respectively without an active guest alarm. An early warning does not establish continuous coverage.

## What the robot evidence supports

The [recording](../evidence/plantarena-guided-20261222/handoff-record.zip) preserves 28 entries from a three-package, seed-207 pair. Original per-arm sources match. Equipment configuration, pose, birth, custody, payload, exported item identities, issued ROS2 joint targets and their applied filtered values are reviewed. Each physics step uses the last applicable command from a preceding tick. The archive omits local paths and stores only the task, smoke flag, controller and fault selection from each native launch manifest. It includes neither earlier participant scores nor a new physical acquisition.

The robot case held pickup of package 2 for 15 seconds. That package reached supported output at tick 9,489. At 1 Hz, export was observed at 159 s against a birth-relative due time of 156 s. Package 3 was observed at 231 s against its own due time of 243 s. A fixed 75 s cadence instead yields due times of 150 and 225 s, so both packages miss. The case accumulated 824 package-ticks of schedule deficit, or 13.73 package-seconds at 60 Hz. The reference accumulated zero. Fixture occupancy first differed at 44 s while the hold started at tick 7,381, about 123.017 s. This ordinary-start recording cannot attribute the difference solely to pickup delay. A causal comparison still needs a controlled physical startup with matched pre-hold evidence.

## What changed after the trial

The earlier outer plan showed an inferred count as a fact from the translated brief and the water run printed two similarly named plan hashes. Version 1.1 records the original wording, marks the count and unknown reserve position as uncertain, nests the internal progress messages and identifies recorded robot evidence in the assumptions. Both top-level English reports are hash-bound and independently regenerated during review. The robot reader compares the first divergent sample with the unrounded native hold tick. New native acquisitions additionally bind the exclusive launcher, compare runtime inventories and check the Python environment locks. The current source ZIP excludes the full Isaac environment.

The [revised source](../evidence/plantarena-guided-20261222/revised/PlantArena-guided-source.zip) built twice with identical bytes. Re-running the exact guest request and detector produced all original service and decision fields unchanged. The [checksums](../evidence/plantarena-guided-20261222/revised/verification.json) and [rechecked records](../evidence/plantarena-guided-20261222/revised/rechecked.zip) are separate from the first attempt. This is a regression, with no additional blind participant.

[Open the water report](../evidence/plantarena-guided-20261222/revised/water.html) · [Open the robot report](../evidence/plantarena-guided-20261222/revised/robot.html) · [Read the guide](../../distribution/plantarena-local/guided/START_HERE.md)

## Reproduce from the archive

The [common entry](../../setup/plantarena.py) supports planning, direct execution, execution of a chosen plan and independent evidence checks. After verifying and extracting the revised ZIPs separately, supply the matching verification file. From the extracted source directory run the following, adjusting the two paths to the extracted results and retained verification file.

~~~powershell
$record = Get-Content -Raw ..\verification.json | ConvertFrom-Json
foreach ($name in 'water','robot') {
    $entry = $record.runs.$name
    python -I -S -B setup/plantarena.py verify --folder "../rechecked/$name" --plan-sha256 $entry.plan_sha256 --receipt-sha256 $entry.receipt_sha256
    if ($LASTEXITCODE) { throw "Independent verification failed for $name" }
}
~~~

The portable verifier neither executes a detector nor relies on the original working directory. The digests must be held independently. An operator with authority to rewrite both inputs and trust anchors is outside the demonstrated trust boundary. No secret split, adversarial isolation, customer shipment, measured online latency or industrial ranking follows from this trial.
