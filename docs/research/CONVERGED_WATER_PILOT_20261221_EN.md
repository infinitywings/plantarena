# A reviewed water study with the local EPANET 2.3 diagnostic

21 December 2026 · Windows x64 development checkout · [Frozen contract](../evidence/plantarena-controller-20261221/converged/trial03/freeze.json) · [Acquisition results](../evidence/plantarena-controller-20261221/converged/trial03/result.json) · [Independent readback](../evidence/plantarena-controller-20261221/converged_check01/check02.json)

**The guest's own detector ran against nine fresh hydraulic arms.** All three scheduled standby cases triggered their first alarm at second 366. Alarm coverage of the affected intervals ranged from 29.6% to 44.5%. The three matched normal controls had no incremental shortage. The independent reader reproduced all 32,400 recorded scores. These are development results for a locally modified solver on one machine. They establish neither field validity nor a formal ranking.

## What the pilot connects

The [adapter](../../sim/profile_demo/converged_water.py) accepts one frozen [guest plan](../evidence/plantarena-controller-20261221/guest_dev5/review.json) and [guest detector](../evidence/plantarena-controller-20261221/guest_dev4/draw.py). The original request specified one pump, one storage tank and customer demand of 14.292 m³/h, equivalent to 3.97 L/s. The tank size was unknown. The selected level-guard profile supplied the 12 m³ default and the 8 and 16 m³ sensitivity cases. Original wording, exact demand, initial fraction, pressure law, graph, detector threshold and case schedule remain fixed.

1. **Bind the study.** The reader resolves the original dev5 plan and checks both guest receipts, the detector, source inventory and the [numerical review](PDA_NUMERICAL_VALIDATION_20261221_EN.md). The [prior reviewed diagnostic](../evidence/plantarena-controller-20261221/limit_review01/review01.json) supplies the exact input, native binary and direct CSV hashes for each configuration.
2. **Version the realization.** The new backend is water.epanet23_local_limit@0.6.0. Its resource is water.local_23_demand_1e_5_cfs@0.6.0. Distinct testbed, scenario, threat, protocol and manifest references prevent accidental reuse of earlier physical, cohort or pair identities. The original structural family, detector identity and passive observation semantics are preserved.
3. **Run hydraulics.** WNTR 1.3.2 writes a new INP from the reviewed profile. Its bytes must match the original input. The adapter loads only the reviewed Windows DLL by absolute path and verifies the loaded module path. Direct project-handle calls read 3,601 one-second endpoints in double precision. The unmodified native files and direct observations must match the pinned diagnostic. The adapter checks storage, service boundary, controls and numerical residuals before starting a detector.
4. **Attach the user detector.** The existing passive gateway starts a fresh Python process per physical arm and invokes the original draw.py. The only time-varying observation is tank inventory at 1 Hz. The header supplies inventory units and scale. The host accepts one score per release with the existing two-second watchdog. Solver outputs, future data and labels are outside the ABI. The detector remains trusted local code with user-level OS permissions.
5. **Judge both comparisons.** The original Node judge uses the same captured reference against the standby and normal arms. The additional normal arm is a separate hydraulic run and detector process. Its measurements and scores match the uninterrupted reference. Clean event onset, recovery, coverage and eligible rank remain undefined when there is no incremental event.

## Numerical scope

The reviewed upstream version is EPANET 2.3 at commit 8a15ba7c7eb216aaa33dcf19b6276149bbc196eb. The local copy changes only the demand convergence comparison in src/hydsolver.c from 0.0001 to 0.00001 ft³/s. The separate deficit reporting limit stays unchanged. The file named original_23.dll is the historical API selector in the isolated limit01 directory. Its content is the local diagnostic. Both source trees contain 144 files. The adapter verifies their complete hashes, the sole change, the original build record, the independent review and the compiled library hash. It installs no binary and changes no WNTR or release files.

The pilot requires direct pressure-law departures no greater than 0.00028317 L/s and reported departures no greater than 0.001 L/s. All nine native inputs, nine hydraulic binaries and nine double-precision CSV files matched their reviewed counterparts exactly. The largest direct departure was 0.000278821 L/s. The largest binary-derived departure was 0.000279306 L/s. The largest absolute integrated volume residual across the independent checks was approximately 0.00001042 m³. The original [2.2 guest discrepancies](DEMAND_LAW_GUARD_20261221_EN.md) remain on record. These checks are numerical evidence for this configuration. They cannot establish an operational treatment claim or substitute for external calibration.

## Results from the independent reader

The scheduled case disables the pump from 360 s inclusive to 1800 s exclusive. Scoring begins at 60 s. The judge first integrates requested and delivered volume in ten-second blocks. A block is affected when its additional shortage reaches 0.1 L. Coverage measures the fraction of affected seconds with the alarm active. A silent block contains no active alarm second.

| Assumed tank | Extra shortage | First affected block | Alarm lead | Active / affected seconds | Coverage | Silent blocks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 m³ | 219.953 L | 910 s | 544 s | 735 / 1,650 | 44.5% | 91 |
| 12 m³ | 141.317 L | 1,170 s | 804 s | 635 / 1,600 | 39.7% | 96 |
| 16 m³ | 71.408 L | 1,420 s | 1,054 s | 385 / 1,300 | 29.6% | 91 |

The detector identifies sustained drawdown. It can clear once the rate of inventory loss slows, while pressure and delivery remain impaired. The 16 m³ case shows the largest lead and the lowest sustained coverage. All its decisions match the earlier stored detector scores. Its service onset moved from the previously reported 1,800 s to 1,420 s. For 8 m³ the detector remained active for three additional seconds, until 1,645 s. All three scheduled detector outputs met the original local eligibility criteria. The corresponding normal controls returned NO_EVENTS.

Nine fresh runs yielded six distinct binary hashes because each matched normal control reproduced its reference. The detector produced 32,400 raw scores and 31,860 scored opportunities after warmup. The six judgments cover 42,480 opportunities when the three shared references are counted in both comparisons. Shared observations add no independent sample. The sum of the three cell acquisition times was approximately 12.30 seconds, excluding preflight and independent review.

## Retained incidents

- [Trial 01](../evidence/plantarena-controller-20261221/converged/trial01/result.json) stopped before simulation because the input check lacked a Fraction import. Its three failed cells remain recorded.
- [Trial 02](../evidence/plantarena-controller-20261221/converged/trial02/result.json) reproduced each reference binary and CSV, then passed an integer capacity to a reader that distinguishes integer counts from continuous measurements. The resulting geometry comparison required exact equality. Trial 03 supplies the original reviewed floating-point capacity. Its reader and physical tolerances remain unchanged.
- [Independent check 01](../evidence/plantarena-controller-20261221/converged_check01/check01.json) assumed a single subsystem. The profile contains hydraulic and I/O subsystems. The corrected [check 02](../evidence/plantarena-controller-20261221/converged_check01/check02.json) selects the hydraulic component and independently reconstructs the native results and guest rule. The acquisition itself retained its pending-review flag. The later review is separate.

## Reproduction and limits

This is an opt-in checkout-only study. The code requires the existing local diagnostic DLL, both original source trees, the guest's frozen plan and records, the numerical review, CPython 3.12 x64, WNTR 1.3.2 and Node 22+. Set PLANTARENA_NODE to the appropriate executable if needed. The [tests](../../tests/test_converged_water.py) include the two retained failures, immutable inputs, source and library provenance, correct physical identity separation, new decisions and shared-reference accounting. All six tests passed on the acquisition host.

~~~powershell
$py = 'outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$root = 'outputs/plantarena_converged_20261221'
& $py -B -m unittest discover -s tests -p test_converged_water.py -v
& $py -I -S -B setup/audit_converged_water.py "$root/trial03" --receipt-sha256 29d192e83352b5bfa582d539543969b95a4e386172360e1ffddfb00f546588ed --output "$root/independent-repeat.json"
~~~

For a fresh acquisition, freeze a new directory and retain the printed SHA-256 separately. Inspect the plan and source pins before passing that digest as $pin. The adapter refuses to reuse a started trial. The independent reader consumes the raw acquisition directory and its external receipt hash.

~~~powershell
& $py -B -m sim.profile_demo.converged_water freeze "$root/repeat01"
& $py -B -m sim.profile_demo.converged_water run "$root/repeat01" --freeze-sha256 $pin
~~~

The [receipt](../evidence/plantarena-controller-20261221/converged/trial03/receipt.json) covers 127 files. The study retains three native arm directories under each cell's pair directory. The clean comparison uses copies of the reference and matched normal observations and scores. Native binaries, direct snapshots, solver reports, detector scores and timing remain on the host. Compact records cannot reproduce the guest study by themselves.

| Artifact | SHA-256 |
| --- | --- |
| Local diagnostic DLL | 2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343 |
| Original guest detector | 88e909872aca0b4f503a35c6e89f3e11de464d8c8ead8ef730387ef0f7c499dc |
| Original guest plan | 84f48c78ca7aabbf8d331fc1e7878b8ae3e05e43e813c215897f4b7ad4fba329 |
| Trial 03 freeze | 11c5da8802af61d1ce63f8cef06b55b4e786fb793dd0655d6bfc2cdf78203b69 |
| Trial 03 receipt | 29d192e83352b5bfa582d539543969b95a4e386172360e1ffddfb00f546588ed |
| Independent check 02 | 968b7cbbc50d53e854699f104d03e2a2d31b5957245cd84771e04da61da3a1a3 |
