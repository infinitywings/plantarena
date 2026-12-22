# PlantArena v1 delivery and acceptance

21 December 2026 · Active programme · Local research release

A new researcher can describe a CPS incompletely, inspect a justified completion, run an appropriate simulator with a detector they own and independently reproduce the evaluation. The report tells them whether the conclusion changes across plausible completions, which assumptions matter, how much evidence is missing and what the result cost.

The unit of completion is the delivered evaluation framework with a qualified industrial reference. A single experiment, a repaired reader, a successful replay or a new report is evidence toward this goal. None closes it.

## Two workstreams

**Framework.** Reuse the [pilot](../../sim/profile_demo/USER_GUIDE.md) and [profile contracts](evaluation-profile-v0.2/DESIGN.md). Aim for one local entry point with plan, execute and verify modes. A user can inspect alternatives before execution. Resolve declared domains, keep explicit constraints and show provenance for every consequential default. A missing objective, incompatible equipment or unsupported quality claim must not silently turn into another evaluation. Provide the same detector and independent review contract in each domain.

**Plant.** The [whole-testbed gates](../GOAL_TESTBED_CLOSED_LOOP_V1_EN.md) remain binding. The [December diagnostics](../scenarios/S1_DIAGNOSTICS_V2_20261220_EN.md) preserve the negative 56-order verdict. Fresh formal whole-plant evaluation depends on the full G0–G7 evidence. Independent water, robot, generation and scoring development can proceed concurrently. Computationally expensive native acquisitions share the existing exclusive runtime lock. Run inexpensive falsification checks and reuse existing trajectories before each new campaign.

## Acceptance matrix

Status is conservative. Partial evidence is never a pass. Every row needs an owner-readable versioned receipt, raw evidence, a reproducible command and a reviewer check. Where an external reference or blind participant is missing, retain the gap.

| ID | Required release evidence | Current basis and remaining gap |
|---|---|---|
| F1 Intake and completion | Ambiguous briefs, incompatible constraints, explicit units and alternatives survive round-trip. Show the cost of clarification and every assumption that changes an outcome. | Reviewed intake supports two services, explicit quantities, refusal and dual readback. Need independent briefs, clarification effort, broader equipment coverage and an exact decimal flow representation. |
| F2 Executable generation | Generate real networks and cells from typed structure, check units, material reachability, schedules, clocks and instrumentation. Unsupported configurations get explicit reasons. | EPANET and Isaac/ROS2 adapters exist. Fixed templates do not demonstrate structural diversity. |
| F3 Replaceability | Versioned interfaces cover plant, controller, detector, knowledge, threat scope, objective and judge. Test replacements through the same admission process. | Passive detector ABI exists. Existing profile and runner paths still need integration. |
| F4 Defensive evaluation | A matched fixed exam and separately budgeted interactive diagnostics over reviewed simulation scenarios. Enforce observation, allowed operations and knowledge independently. | Six fixed pairs and a distinct seven-pair diagnostic pool. Grant and exposure checks passed for trusted local selectors. Still need isolation, fresh confirmation, hidden assignments, clean calibration splits and side-channel tests. |
| F5 Independent evidence | Rebuild metric and eligibility results from native records. Detect mutated signals, identities, duplicated receipts, late results, missing steps, stale clocks and omitted failures. | Several independent readers exist. Connect their scope to one auditable report. |
| G0–G2 Physics and custody | Full material-chain review, finite ingress, utilities, concentration and condensation, CIP, mass, species, energy and continuous body/lid custody through supported export. | S1 has verified ledger and shipment evidence. Repeated phase operation, full physical references and startup quality remain open. |
| G3 Control and timing | Same causal clock, fresh controller updates, applied targets, bounded interlocks and restart. Include stationary, moving and loaded cases with matched budgets. | Stale ROS2 timing reproduced locally. Keep original deviations. Production hold and downstream quiet need separate evidence. |
| G4–G5 Sustained operation and recovery | Meet all original sustained production, changeover, capacity, blockage, protection, paired fault and recovery gates. Freeze new claims before collecting data. | Native acquisition reached 56 deliveries with 54 conforming. Full independent verdict remains negative. |
| G6–G7 Interfaces and reproducibility | Complete original gates, pinned dependencies, tested replacements, native normal and abnormal recordings, English walkthrough and report, RKA provenance and hash readback. | Existing recordings and checks are scoped to their original experiments. Assemble the release from eligible evidence only. |
| V6 Research and usability | Clean environment installation, blind users, unseen briefs, independently annotated held-out families, uncertainty estimates and independent reproduction. | Previous usability trials are development evidence. Need a prospective evaluation and a redistributable package. |

## Study design and reporting

The [stage review](EVALUATION_FRAMEWORK_STAGE_REVIEW_20261210_EN.md) and [validation ladder](evaluation-profile-v0.2/VALIDATION_AND_PROTOTYPE.md) govern the study. Freeze family splits, brief inclusion, candidate completions, calibration, metrology, budgets, expected coverage and sample size before comparing methods. Use a development run to estimate resources, then choose holdout size against a stated precision target. Do not tune on hidden data.

- **Scalability.** Count independent topology families separately from scenarios and seeds. Include at least two non-isomorphic families per supported domain and a held-out family. Show counts attempted, rejected, generated, admitted, simulated, independently witnessed and eligible, with wall time, simulation time and human interventions. Include the tails and failed attempts.
- **Reliability.** Preserve user constraints, justify parameters and initial stocks, compare to independent evidence, check convergence and causal control. Count only physically witnessed effects. Show uncertainty and null, protected, censored, unresolved and invalid outcomes separately. Test whether a conclusion survives plausible profile completions.
- **Fairness.** Same released prefixes, workloads, deadlines, initialization, budgets and judge for comparable submissions. Deny access to private labels, future values, hidden configuration and evaluator state. Test constant, late, missing, duplicate, high-frequency and invalid responses. Separate false-alarm burden, effect size, response timing and coverage. Keep trusted local development separate from isolated external submissions and rankings.
- **Usability.** Run the same documented entry point in a clean installation with new users and no private coaching. Compare direct generation, a questionnaire and constrained completion at equal budgets. Include ambiguous and unsupported briefs. Report disagreements with independent review, abstentions and user effort.

## Continuity rule

At each milestone record the supporting evidence and remaining gaps here or in the linked evidence index. Move to the next unresolved dependency under the same goal. Failure of one simulator does not stop work on independent contracts, tests and offline validation. Never promote a result by changing its original threshold or relabelling captured data as fresh. A genuine authorization or missing external reference should be isolated to the dependent work.

## Evidence index

- [User-facing pilot](../../sim/profile_demo/USER_GUIDE.md) and [design validation](evaluation-profile-v0.2/VALIDATION_AND_PROTOTYPE.md).
- [Preserved S1 campaign verdict and diagnostic results](../scenarios/S1_DIAGNOSTICS_V2_20261220_EN.md).
- [21 December study evidence](PLANTARENA_V1_STUDY_20261221_EN.md) covers F1, F2, F5 and V6 in part. The study includes two alternative water layouts, a fresh native robot pair and an independently rechecked recording. No release gate closes on this pilot alone.
- [Controller clock and loaded pickup](../scenarios/S1_CONTROLLER_CLOCK_GUARD_20261221_EN.md) covers a local part of G2–G3. Seven guarded acquisitions include loaded, no-close and refused-clock conditions. PLC integration, downstream proof, sustained operation and recovery remain open.
- [Independent fairness review](STUDY_FAIRNESS_20261221_EN.md) covers parts of F4–F5. Ten distinct verified physical pairs remain after deduplication. The retrospective evidence cannot establish a hidden exam or participant isolation.
- [Water package validation](../../distribution/plantarena-local/VALIDATION.md) covers the local install part of V6. Two clean environments on one Windows host succeeded. The separate robot runtime, independent users and other hosts remain outside this result.
- [Two-order coupled timing result](../scenarios/S1_GUARDED_COUPLED_20261221_EN.md) covers short G2–G3 integration with PLC, recorder, restart, closure proof and supported export. The guarded 56-order case, B000 release quality and the wider qualification matrix remain open.
- [First-unit segregation](../scenarios/S1_FIRST_UNIT_SEGREGATION_20261221_EN.md) adds a physical dwell and external QA receipt. It establishes no assay, customer release or sustained replacement capacity.
- [Two isolated AI proxy sessions](BLIND_WATER_20261221_EN.md) and [independent persistence analysis](SERVICE_COVERAGE_20261221_EN.md) check F5 and V6 in part. One common consequential pair supports a direct comparison. Users, hosts, blinded families and prospective outcome definitions remain to be validated.
- [Service coverage in the second local kit](../../distribution/plantarena-local/metrics/VALIDATION.md) reproduced 15 blind cells and five earlier kit cells across two installations on a single host. This covers a guarded EPANET subset of V6.
- [Fixed common exam and repeat](COMMON_EXAM_20261221_EN.md) extend F3–F5. Independent readers recovered 108,042 scored decisions per execution. The same six physical pairs underlie both runs. Early warnings, clean alarm burden and sustained service coverage gave different answers.
- [Interactive diagnostic grants](DIAGNOSTIC_GRANTS_20261221_EN.md) extend F3–F5. The first 13 sessions visited five of seven fresh study pairs. The follow-up exhausted all seven with exactly 43,820 ticks. The selector learned only the permitted public history, inventory, choices and group counts. No replay counted as fresh confirmation.
- [Reviewed intake](INTAKE_V1_20261221_EN.md) extends F1 and F5. The new checkout entry point can execute a reviewed plan with an attached detector, retain its provenance and check the inner study with two readers. Its validation used fresh EPANET and archived native robot inputs.
- [Installed intake and independent readback](../../distribution/plantarena-local/intake/VALIDATION.md) extend V6. Two clean installations each exercised 48 calls on one Windows host. Both support new hydraulic runs and separately supplied robot evidence. [Build and acceptance](../evidence/plantarena-controller-20261221/install/acceptance.json) and [relocation](../evidence/plantarena-controller-20261221/install/relocation.json) are archived. Fresh packaged robot acquisition and independent hosts are open.
- [Startup collector commissioning](../scenarios/S1_PRIME_COMMISSIONING_20261221_EN.md) adds G1–G3 and G5 evidence from separate trials. Matched wet runs corrected B000 in a synthetic recipient. The isolated live wet/PhysX repeat verified metered collection, movement and clocks. The integrated package path, PLC, full collector destination, assay, changeover and sustained capacity remain open. The original QA and 56-order verdicts stand.
