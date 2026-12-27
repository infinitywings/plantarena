# PlantArena Local 0.1.0.dev3

Turn a short water-delivery or robot-handoff brief into a reviewable plan. Attach your trusted Python detector, then verify the resulting evidence from the original records. This private development kit includes **fresh EPANET water simulations** and **offline scoring of compatible recorded robot pairs**. It never launches Isaac Sim, ROS2 or a PLC. No complete factory qualification, official ranking or untrusted submission isolation is provided.

## Install

Use an empty directory on Windows x64 with CPython 3.12 and Node.js 22+. Unpack the ZIP and compare the wheel hash against a trusted release receipt. SHA256SUMS provides local integrity checks only. The wheel contains the application and its resources. CPython, Node and dependency packages are external. The included lock file pins the 24 tested dependencies. With a populated local uv cache, run the following from the extracted directory.

~~~powershell
uv venv --offline --no-project --python 3.12 .venv
$py = '.\.venv\Scripts\python.exe'
uv pip install --offline --python $py --link-mode copy --only-binary :all: -c requirements-win-py312.lock .\plantarena_local-0.1.0.dev3-py3-none-any.whl
uv pip check --offline --python $py
& $py -I -m plantarena_local doctor
~~~

Set PLANTARENA_NODE to the full executable path if the correct Node version is outside PATH. The installed alias is plantarena-local. Doctor and evaluation require Node. Offline verify and coverage do not. The WNTR 1.3.2 dependency may log a pkg_resources deprecation warning on stderr. Keep the pinned setuptools release. Save application JSON from stdout separately.

## Run a reviewed plan

Review the generated assumptions, provenance, workload, released signal and time budget before execution. A single numeric CLI value such as 12 or 12.0 is normalized to the same representation. Keep input units unambiguous. The grammar is deliberately limited and can require clarification. State a fixed service when “anomaly detection” alone is ambiguous. Quality or chemical treatment requests are unsupported.

~~~powershell
& $py -I -m plantarena_local example --rolling .\monitor.py
$brief = 'Monitor water delivery from one pump, a filter and a clean water tank'
& $py -I -m plantarena_local plan --brief $brief --capacity-m3 12 --layout level-guard --alternatives --output .\review.json
~~~

Read review.json and retain its printed file_sha256 independently. Use the hash from the trusted planning output for $reviewPin below. The pin is optional. A reviewed plan cannot be combined with profile-setting overrides.

~~~powershell
& $py -I -m plantarena_local evaluate --plan .\review.json --plan-sha256 $reviewPin --detector .\monitor.py --output .\run
& $py -I -m plantarena_local verify .\run --receipt-sha256 $runPin
& $py -I -m plantarena_local coverage .\run --receipt-sha256 $runPin --output .\service.json
~~~

Use the receipt_sha256 printed by a successful evaluation for $runPin. A receipt supplied independently can detect a replaced study. A hash taken only from the same untrusted files cannot authenticate their origin. No participant module is executed during verification or coverage. Keep every study directory intact. Each new output path must be unused. Place the coverage report outside the source study.

## Direct execution

Pass the brief and settings to evaluate when a separate plan file is not needed. This uses the same canonical intake resolver. Use --brief-file for a UTF-8 file, including an optional BOM. Use --normal-control for two clean arms. The following command produces one pair.

~~~powershell
& $py -I -m plantarena_local evaluate --brief 'Evaluate water delivery from a 12 m3 tank at 4 L/s' --layout level-guard --detector .\monitor.py --output .\quick
& $py -I -m plantarena_local verify .\quick
~~~

Supported hydraulic claims are delivered volume at one pressure-dependent customer with a pump, equivalent filter resistance, reserve and tank. Storage range is 8–16 m³ and demand range is 2–6 L/s. The assumed defaults are 12 m³ and 4 L/s. The alternatives flag varies missing values one at a time at the published bounds. The original shared-branch model can fail conservation when full. The level-guard topology uses separate checked inlet and outlet paths with a 3.8 m high and 3.5 m low threshold. This model change is an engineering assumption. The outage is from simulated second 360 until 1,800 on the case arm. Warm-up is 60 seconds out of 3,600. Failure, absence of shortage and unsuccessful detection are separate outcomes.

The trusted detector ABI uses initialize(header) and score(frame, state). Storage or station occupancy is passed once per second. Only finite scores are accepted. A score must strictly exceed the threshold, normally 0.5. Never run code from an untrusted party under your account.

## Recorded robot handoff

The plan describes the original Isaac/ROS2 backend. The installed execution mode is recorded_pair_only. Obtain an original fresh native pair folder from a trusted operator, including its complete manifest, both native arms, software snapshots, actor identities, motion traces and runtime inventories. Obtain the SHA-256 of the pair's manifest.json separately. Do not point --recorded-pair at an intake report or a replay of a replay. The workload, seed, hold and generation must match the recording. One package contains two upstream items. Example for the independently checked 3-package pair:

~~~powershell
& $py -I -m plantarena_local plan --brief 'Monitor robot handoff of 3 packages at the inspection station' --delay-generation 2 --hold-s 15 --seed 207 --output .\robot-plan.json
& $py -I -m plantarena_local evaluate --plan .\robot-plan.json --recorded-pair $pair --pair-sha256 $pairPin --detector .\monitor.py --output .\robot
& $py -I -m plantarena_local verify .\robot --receipt-sha256 $robotPin
~~~

An unpinned pair, mismatched campaign, incomplete custody evidence or altered recording is refused. The archive itself is not in the wheel. One campaign configuration and the original PowerShell launcher source are included solely for matching historical settings and source hashes. The native runner, physical assets and ROS runtime are absent. This path replays previously acquired evidence and never increases independent physical sample size.

## Evidence and compatibility

The distribution binds plantarena.intake.v1, plantarena.study.dev3 and plantarena.offline_fairness.v1 from source commit 5dca76457ec558b742d0e0c9e84d426a558424cd. Each successful intake directory contains intake.json, execution.json, an unchanged study/ subtree, independent.json and receipt.json. Verification requires both the original backend reader and the separate fairness reader. A verified study can still have an ineligible detector.

Coverage reads the guarded water model water.epanet_level_guard@0.3.0 with profile schema 0.2.1. It retains the plantarena.service_coverage.v1 metrics and frozen scoring kernel. It accepts a completed intake directory or the prior standalone study.dev3 water directory. Use the receipt hash of the exact folder supplied. Original standalone studies use the original verification path and report dual_review=false. Coverage never changes scores. Silent litres count only whole 10-second affected blocks with no detected second. The 20-second recovery dwell and right-censoring limits apply. Post-recovery burden is undefined if there is no shortage or recovery cannot be confirmed. Do not infer per-second volumes from partial blocks.

Exit 0 means the requested operation succeeded, 2 indicates an invalid request or evidence error, 3 requests clarification, 4 means unsupported and 5 retains incomplete attempts. Ranking is always disabled. Trusted input and local execution are required. This is a private development build.

## Rebuild

From a checkout matching the pinned files, use Python 3.12 with setuptools 80.10.2, wheel 0.48.0 and packaging 26.4. Run python distribution/plantarena-local/intake/build_intake.py outputs/my_new_build. The builder checks inputs.json, reproduces the previous wheel in an isolated staging directory, then adds the reviewed intake and independent reader. The dev2 service adapter's distribution-version constant is updated only in the new staging area. The original dev1 and dev2 files and the scoring modules remain untouched.
