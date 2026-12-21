# Validation and prototyping plan · 11 December 2026

## Decision and scope

Start with a passive detector observing one water-delivery reference/case pair, then replay original-body export evidence to exercise the second domain. This vertical slice tests the path from a short user brief to a claim-specific report. The water pack uses an inventory-limited service model; tank volume and metered deliveries support a quantity claim. A water-quality request requires a constituent model and held-out measurements. The robot pack reads existing admitted-stage outputs rather than spending a second Isaac run to retest report plumbing. The first milestone is a development exercise with named assumptions. An external detector leaderboard is a later release.

## Reuse and cost

| Existing asset | Use now | Scope and subsequent validation |
|---|---|---|
| `sim.batchline.physics.Inventory`, `sim.batchline.spec.load_spec` | Run mass and enthalpy packet transfers using the project's fluid inventory and constants. Meter transfer out of the buffer and append its initial/final stocks. | Source/pump/filter rated throughput is an engineering assumption. Validate real pump, head and transient dynamics later against a component test or an independently parameterized WNTR/OpenModelica backend. |
| `sim.runner.adapters.detectors.MinMaxDetector` and `NullDetector` | Fit MinMax on a separate nominal development schedule. Feed one released row at a time; attach a null detector to the identical captured pair as a control. | Trusted local built-ins only. Before accepting third-party containers add causal-prefix tests, process/network isolation, quota and label-canary checks. |
| `short_v1` cycle and boundary readers | Cross-check which original bodies have a supported export, when it occurred, and whether the downstream boundary counted each once. | These are stored independent reader outputs. Due times and a counterfactual delay used in a scoring illustration are study fixtures. A native replay does not establish the fault's physical consequence. Before a fault-effect claim, run both physical arms on a frozen schedule. |
| v0.2 protocol, catalog and judge | Use frozen decision clock, accounting bin, validity status and scoring kernels across the profile examples, nominal calibration and both arms. Verify against an independently implemented raw-data reader. | Synthetic fixture pins exercise the data contract. A formal common exam requires sealed assignments, signed referents and complete scoped qualification. |
| G0/G3/Gate C evidence, M1e-a two-order short rehearsal, Q1/Q2 datasets | Later commissioning references, clock/custody oracle tests, offline cost estimates and historical score cross-checks. | Keep component and whole-system claims tagged by source build. Study 1 remains behind the whole-plant research gates. |

## Validation ladder

| Gate | Acceptance rule, control and failure outcome | Stage |
|---|---|---|
| V0 contracts | Both domain profiles validate; reviewed mutations produce exact phase/code/path sets; clocks and all specified golden digests reproduce. No result from a solver is required. | Design verification |
| V1 generator and admission | Template-only frontend retains input brief, records assumptions, accepts only supported claim variants, prompts on ambiguity and rejects quality requests without compatible physics. Manual edits and generated profiles take the same validation path. | First prototype |
| V2 metering and provenance | Same inputs and seed policy for reference and case except the declared maintenance interval. Independently recompute total unmet volume, per-bin onset and conservation from stored traces. Check healthy twin, delayed depletion, a protected/zero-effect variant, and a changed receiver capacity. Record every failure. | First prototype |
| V3 detector fairness | Replay exactly one captured pair to all passive detectors. Require complete opportunities, clean-exposure burden and oracle labels withheld from scoring inputs. Always/never/chatter and late inputs have golden expected outcomes. Exhaustion or judge missingness gets an explicit status. | Development fixtures then isolated submissions |
| V4 cross-domain | Compare independent boundary and cycle readbacks by body ID and duration. Exercise wrong/unsupported identity, duplicated receipt, missing witness and censored due tick. | Stored evidence plus synthetic reader controls |
| V5 transfer to native and validation | Freeze graph, assumptions and solver/reference builds; rerun one native matched short pair and step refinement, compare signed effects and event times. Declare allowable error from metrology; obtain an independent held-out empirical reference before asserting operational validity. | Future commissioned study |
| V6 scale and user evaluation | Split by family/template before sampling. Track eligible, build-admitted, simulated and independently witnessed cells. Test two non-isomorphic families per supported domain, use unseen authors/briefs and a held-out family with independent annotations. Compare direct generation vs questionnaire vs constrained completion under equal user/compute budgets. Report per-family denominators, censored profiles and sign/rank reversals. | Future study; increase family count to meet prespecified precision |

**For the initial fixture** require mass ledger closure below 1e-5 kg per arm, raw-reader vs kernel deficit agreement within 1e-8 m³, exact pair agreement on simulator ticks, and supported robot IDs/time agreement across the stored evidence. Water bin threshold is per bin; publish total loss even below threshold. Demonstrate repeatability using trace content hashes from a fresh output directory. The tolerances are numerical smoke criteria. Physical qualification requires acceptance values set using model uncertainty, supplier curves, calibration and metered data.

**Experimental reporting.** Define a shared physical pair ID independently of the submitted defence. Reserve two arms and shared calibration costs, meter actual host and simulated time and retain all attempted profiles in coverage. Distinguish development tuning, fixed-exam scoring and between-case diagnostics. Never claim generalization or a detector ranking on two examples. Keep late alarms in impaired time separately from false alarms in independently healthy time. Signed physical excess, detection timing, admission and ranking are separate outputs. Pin inputs before a formal run and publish the decisions and raw observer versions in RKA.

**Approval boundary for the design.** The local pack checker is a design-conformance and development entry point. It implements the review's reproducible counterexamples. Production work still includes signed multi-party registries, verification of raw dependency closure, an independent physical model, and isolated submissions. Normal, degraded and protected development fixtures do not confer whole-factory qualification.

**Prototype command** (Windows PowerShell in the repository root; use the installed scientific Python and a supported Node with Ajv 8):
```powershell
& C:/cps-envs/gdn/Scripts/python.exe -m sim.profile_demo --brief "Monitor clean-water delivery from a pump, filter and tank" --output outputs/profile_demo/my_first_run
& C:/cps-envs/gdn/Scripts/python.exe -m sim.profile_demo.audit outputs/profile_demo/my_first_run
```
Each output path must be new. Robot mode uses a brief such as `Check original robot part deliveries at a dock`. The prototype README describes the exact output types, reference model assumptions and fixture boundaries.
