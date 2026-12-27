# PlantArena | Service recovery

Use the same command and a single JSON detector to study elevated water supply or robot handoff. Read the report for each domain separately. The simulation clocks, delivery obligations and evidence for recovery differ.

## Review a saved result

Extract the source kit in a folder named `clean` and extract a separate result to a sibling directory named `saved`. Run PowerShell from `clean`. CPython 3.12 and its standard library can verify either study without an installed simulator. Save the receipt SHA-256 from the final line of the original execution separately.

```powershell
$tool = 'setup/recovery_study.py'
$receipt = 'paste the 64-character outer receipt_sha256'
python -I -S -B $tool verify --folder ../saved --receipt-sha256 $receipt
```

Check `verified_pairs` against the requested number of pairs. Open `../saved/report.html`. A successful readback means the evidence supports the displayed measurements. These are local development evaluations. The checks do not attest a host or establish a field ranking.

## Run your detector on a recorded robot pair

Planning and evaluation use the pinned Windows CPython 3.12 environment described in GRAVITY.md. No simulator is needed for replay. The recording is a separate `handoff-record.zip` containing Isaac Sim UR10 and ROS 2 measurements. Its SHA-256 is `a71dde75d1ad3f0dfec2e0aa7dcd1c4e371b25f8e94da44609bdf71f5b9a55e0`. Unpack the files into `../record` so that `../record/record.json` exists. Keep the receipt below separate from the files.

```powershell
$py = '../env/Scripts/python.exe'
$tool = 'setup/recovery_study.py'
$pin = '69c4ef72da3ce73323502ab778ac0d45f24295d948a95dff576545b355fb7628'
$brief = 'Monitor robot handoff at the inspection station. First due at 75 s. Cadence 72.45 s.'
Copy-Item -LiteralPath detector.json -Destination ../mine.json
& $py -I -B $tool run --brief $brief --candidate ../mine.json --record ../record --record-sha256 $pin --output ../robot
```

Edit `../mine.json` before running if you want a new rule. Keep both expressions. The robot uses only `inspection_fixture_occupancy`, which reports an unheld body at the inspection fixture once per second. `occupied_for` uses consecutive occupied samples, including the current reading. A fresh rule starts in every arm. The example uses 13 samples. The study already includes 10- and 20-sample rules and constant controls. Pick a distinct expression. See GUIDE.md for the closed expression language.

The supplied recording has three packages per arm, plant seed 207 and a 15 s pickup hold on the second package in the case. Omitted workload settings come from the recording. An incompatible requested count or hold is rejected. An example in Chinese is `监测机械臂上下料，3个包裹。首件交付期限为75秒，交付节拍为72.45秒。`. A package is one closed carrier with two input items. State counts as packages or jobs. Place clock requests in separate sentences. The first fixed deadline is 75 s and the supported cadences are 72.45 s and 75 s. The default selection is 72.45 s. The original service budget remains 75 s from the birth of each package.

To review a plan first, use `plan` with the same brief, candidate and record options and a fresh `--output ../robot-plan.json`. Check `mapping`, `origins`, `base.assumptions` and `base.plan.design.profiles.base`. Save the printed hash and then run the following command.

```powershell
$approved = 'paste plan_sha256'
& $py -I -B $tool run --plan ../robot-plan.json --plan-sha256 $approved --record ../record --output ../reviewed
```

Use the last receipt printed, for the directory containing `experiment` and `review`. Run `verify` as above. With the installed interpreter, use `-I -B` and add `--rebuild-plan` to regenerate the interpretation too.

## Run the water expression

The water branch uses `stored_volume` from the same file. It requires the local diagnostic library for fresh hydraulic acquisition. Install the pinned dependencies and provision the engine as described in GRAVITY.md. WATER.md explains the one-hour study, four-hour extension and physical limits. The entry point below handles both services.

```powershell
$env:PLANTARENA_EPANET23_DLL = (Resolve-Path ../engine/epanet23-local-demand.dll).Path
$water = 'Monitor water delivery from an elevated tank to two taps. Total demand is 258 L/min.'
& $py -I -B $tool run --brief $water --alternatives --candidate ../mine.json --output ../water
```

## Read recovery carefully

The robot report distinguishes hold release, physical pickup, lift, stable delivery, and clearance of work due. A later on-time job is necessary for evidence of sustained catch-up. An empty final queue without that opportunity is right-censored. The separate lag test compares paired exports, allowing one second of shift. It requires two successive jobs back in tolerance. A new deficit remains visible even after a first clearance. A 30 s robot alarm follow-up requires witnessed subsequent work and adequate service in both arms. The hydraulic follow-up uses a distinct five-minute period. Missing exposure is unavailable.

Robot evidence is read at 60 ticks/s with sparse pose observations. A one-second alarm applies until the next release. An early warning can cease before the equipment moves or the job reaches the output. Compare both the warning and the duration of missed service without an alarm. An ordinary-start pair can differ before the requested hold. Treat its differences descriptively.

## Native robot acquisition

A full Windows checkout with the configured Isaac Sim, ROS 2 and shared runtime lock is required for `--live-robot`. The portable kit covers replay and verification. In a full checkout, replace both recording options with `--live-robot` and choose `--jobs`, `--delay-generation`, `--hold-s` and `--seed`. Review the plan before a long acquisition. Omitting the count in a fresh request uses the existing six-job default. If acquisition fails, keep the result directory and failure record. Always choose a new destination. Fresh robot acquisition in this particular wrapper still requires end-to-end validation.
