# Replaying the known handoff timing recordings

Use Python 3.12 or later from the checkout root. These are the commands used for the first two plans. For a repeat, choose fresh output basenames in every step. Switch the input names to the files just written and pass the new receipt from each run. Measured host durations can change the receipt. All basenames resolve under `outputs/plantarena_epoch_20261222/secondary`. The candidate argument is a path to a JSON file.

## Original demo monitors

~~~powershell
python -I -S -B setup/diagnose_recorded_handoffs.py freeze --output default-plan.json
python -I -S -B setup/diagnose_recorded_handoffs.py run --plan default-plan.json --plan-sha256 25a2585d8b6d0c6ab4e6652ea7e4b20b03c3fccea2771bb9ea58f11ae9f5c020 --output default-run
python -I -S -B setup/diagnose_recorded_handoffs.py verify --plan default-plan.json --plan-sha256 25a2585d8b6d0c6ab4e6652ea7e4b20b03c3fccea2771bb9ea58f11ae9f5c020 --run default-run --receipt-sha256 19f0f171362b9f8ca63cfb58dade6a68bc14b6486f61975d968329d1040c37b9 --output default-review.json
~~~

## Separate guest example

~~~powershell
python -I -S -B setup/diagnose_recorded_handoffs.py freeze --candidate docs/evidence/plantarena-fixed-20261222/guest/sustained.json --output guest-plan.json
python -I -S -B setup/diagnose_recorded_handoffs.py run --plan guest-plan.json --plan-sha256 9a318044f3a3ae5c07cf61f21bd3a46d7cd005e97ee57056758bdeaba106fba4 --output guest-run
python -I -S -B setup/diagnose_recorded_handoffs.py verify --plan guest-plan.json --plan-sha256 9a318044f3a3ae5c07cf61f21bd3a46d7cd005e97ee57056758bdeaba106fba4 --run guest-run --receipt-sha256 3662b381dda3ec7b3b5f6794468fe4ed38b96948e78ea173c1952a3358751ef3 --output guest-review.json
python -I -S -B tests/test_recorded_handoff_diagnostic.py -v
~~~

## Attempt record

The Windows sandbox denied creation of the secondary directory during the first default freeze. No plan or score was written. Permission for this directory allowed the same freeze to finish. Both registered runs and both independent verifications succeeded on their first attempts. All nine tests passed. The clean-checkout test copied only the diagnostic, four pinned reader modules, the demo plan, the robot ZIP and its original receipt. It reproduced the same plan and verified a separate execution.

These are retrospective diagnostics on known recordings. The original timing acquisition invoked zero detectors. Both plans reuse the same eight native arms, six distinct releases and three distinct ordered pairs. Each monitor saw all 2,408 samples and had 2,400 scored opportunities. An alarm that began during a hold does not establish a timely warning of a missed delivery. No job missed the primary 75-second allowance measured from birth. The two fixed calendars remain supplemental. No live performance, ranking or production credit follows.
