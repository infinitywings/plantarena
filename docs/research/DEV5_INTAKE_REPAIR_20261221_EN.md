# PlantArena Local dev5 intake and installation repair

21 December 2026 · Windows x64 · [Acceptance record](../evidence/plantarena-controller-20261221/dev5/acceptance.json) · [Install and run](../../distribution/plantarena-local/dev5/README.md)

The installed dev5 kit ran the original new-user request without rewording. The missing size generated 8, 12 and 16 m³ tank candidates. The input customer demand remained exactly 14.292 m³/h, equivalent to 3.97 L/s, in every candidate. This is a developer regression on one host. A new independent user trial is a separate check.

> I want to test an anomaly detector for water delivery. There is a pump and one storage tank, and customer demand is 14.292 m³/h. I have no tank size yet.

## Two reported issues and a third installation issue

1. The [previous release](DEV4_DECIMAL_20261221_EN.md) matched “no tank” inside the final sentence and classified the equipment as absent. With the exact brief it exited 4. Replacing only the final sentence with “Tank capacity is unspecified.” yielded three candidates. Both outcomes were reproduced and saved. The [new reader](../../sim/profile_demo/intake_dev5.py) first recognizes entire missing-measurement clauses. It records the field, original clause and half-open character offsets, then checks the remaining text against the existing equipment and exact-unit rules.
2. On this machine uv failed to inspect a stale python3.12.exe command in the user's local bin directory. The [installer](../../distribution/plantarena-local/dev5/install.py) takes the working CPython executable that started it and supplies its full path to uv. It checks the base interpreter and its 64-bit environment before installing. It leaves PATH, existing virtual environments and the old launcher unchanged.
3. During validation, uv 0.11.15 split an absolute wheel filename at a space in the extraction path. The initial failed package and error log are retained. The corrected installer verifies the release members first, then supplies wheel and constraints filenames relative to the release folder. The fresh installation succeeded in a directory containing a space. A repeat targeting the existing environment was refused.

## Reproduce the study

Unpack the [dev5 ZIP on the acquisition host](../../outputs/plantarena_dev5_20261221/build02/PlantArena-Local-dev5.zip) into a fresh directory. Use the installation instructions with an actual Windows x64 base CPython 3.12 path. The validated path on this machine was C:\isaac\python312\python.exe. The offline installer also expects uv and its populated cache of the 24 locked dependencies. Doctor and evaluation require Node 22 or newer. Select a working node.exe using PLANTARENA_NODE when required.

~~~powershell
$python = 'C:\isaac\python312\python.exe'
& $python -I -B .\install.py --venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -I -m plantarena_local doctor
& $py -I -m plantarena_local example --rolling monitor.py
$brief = 'I want to test an anomaly detector for water delivery. There is a pump and one storage tank, and customer demand is 14.292 m³/h. I have no tank size yet.'
$review = & $py -I -m plantarena_local decimal plan --brief $brief --layout level-guard --alternatives --output plan.json | ConvertFrom-Json
$review.explicit_unknowns
$review.candidates
~~~

Inspect plan.json, confirm the assumptions and preserve the displayed plan hash. The user supplied no tank dimension. Twelve cubic metres is the template default and the other two values are sensitivity bounds. This comparison depends on the choice of the guarded one-pump layout. Only run trusted Python code.

~~~powershell
$run = & $py -I -m plantarena_local decimal evaluate --plan plan.json --plan-sha256 $review.file_sha256 --detector monitor.py --output study | ConvertFrom-Json
$run.receipt_sha256
& $py -I -m plantarena_local decimal verify study --receipt-sha256 $run.receipt_sha256
~~~

Keep the trusted digest separately. The study receipt binds intake.json, which retains the exact Unicode request and its original character positions. The complete request is also present in the planned, approved and detector-bound profiles of every candidate. The readback verified all nine profile copies. The result independently carries the UTF-8 brief SHA-256 and the explicit unknowns. On the original brief, positions 129 through 151 inclusive identify the missing tank size, excluding punctuation.

## Outcomes

Three fresh matched EPANET 2.2 simulations used the same example rolling monitor and the same scheduled standby test. Each pair yielded 7,080 scored opportunities after warmup. The 21,240 decisions, both one-second demand ledgers and the 3,600 judge intervals per pair passed independent checks. Each detector result was eligible with a timely warning. The older reformulated plan produced identical profile objects, including physical components, controls, demand and budget. The original text and plan identities remain distinct.

| Capacity | Extra unmet water | First incremental shortfall |
| --- | ---: | ---: |
| 8 m³ | 209.490181 L | 1,090 s |
| 12 m³ | 125.493190 L | 1,450 s |
| 16 m³ | 51.164532 L | 1,800 s |

The unknown capacity shifted the first consequential interval by 710 seconds and changed the extra shortage by 158.326 L. These values depend on the model's initial storage, pressure law and standby schedule. The observed spread illustrates why assumptions must remain visible. It does not establish performance on an actual plant.

## Regression boundary

Six [source tests](../../tests/test_intake_dev5.py) and four [installed groups](../../tests/test_installed_dev5.py) passed. The 20 installed CLI calls included 13 intentional refusals. Missing tanks, absent filters, a missing pump, zero or absent demand, conflicting known and unknown rates or capacities, and a nonrepresentable rate stopped before detector execution. The wrong external receipt hash also failed. The earlier decimal water study and the historical 618-decision robot recording passed offline verification with Node unavailable. The robot detector remained ineligible. No live robot ran.

The parser supports a bounded set of explicit English and Chinese phrases. Use separate sentences for missing values. Ambiguous clauses may require clarification. A user who now has the measurement must remove the contradictory unknown statement before supplying the value. The current decimal plans use plantarena.intake.water.v3. Existing decimal v2 evidence is verified by its original reader. Previously reviewed v2 plans have an additional conflict check before execution. The original historical CLI, pinned release ZIPs and earlier measurements remain unchanged.

## Evidence and release hashes

Two builds produced the same 146,819-byte ZIP. The installer validated Python 3.12.13, Node 24.22.3, WNTR 1.3.2 and the copied 24-dependency lock. The release has 37 source assets. Of 36 prior assets, 33 are byte-identical. The three staging edits cover version checks, asset count and the decimal route.

| Artifact | SHA-256 |
| --- | --- |
| Dev5 ZIP | 2be46f44bf3dddcb0087daf39f8bae7439cedb5accfe6c56193bc6db52bf6b80 |
| Dev5 wheel | 87804ca419a25cb779977f216d8c80285c0d249a82c408ece73b8915fdff0c24 |
| Original UTF-8 brief | 4663a24cbb81d5ed3f96a1d3c8049e3436147e303394486f382ff2a7a8dbf0b0 |
| Installed study receipt | 3f30c29614d507474c101ab156c182313423243f2502b02ceadc343e6961d207 |
| Acceptance record | b3316955ca5c78b71fa9979ffacadb4b2a12971286220fb9fbd19de41665b581 |

The [acceptance reader](../../distribution/plantarena-local/dev5/accept_dev5.py) uses saved evidence under outputs/plantarena_dev5_20261221. The repro directory contains the dev4 request pair and interpreter checks. The first uv failure remains under clean 01. The final installed evidence is under clean 02/trial01/researcher files/run. The source directory also retains the two final builds and aggregate test logs. Recheck on the acquisition host from the checkout with an unused output filename.

~~~powershell
& 'outputs/profile_demo/user_pilot_env/Scripts/python.exe' -B distribution/plantarena-local/dev5/accept_dev5.py --output outputs/dev5_rechecked.json
~~~

For a fresh package build use the [pinned build script](../../distribution/plantarena-local/dev5/build_dev5.py) with a new destination and the dev4 build environment. The compact evidence contains the relevant hashes. Reproduction of the original experiment requires the corresponding raw files. No formal rank, external human validation or new host coverage is inferred.
