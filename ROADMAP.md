# PlantArena roadmap

The [v1 acceptance matrix](docs/research/PLANTARENA_V1_ACCEPTANCE_EN.md) governs the framework.
All eight [factory gates](docs/GOAL_TESTBED_CLOSED_LOOP_V1_EN.md) also remain binding.
The [original factory plan](docs/PLAN_NEXT_STEPS_20261109_EN.md) and
[progress log](docs/PROGRESS.md) preserve the earlier studies. Work items are tracked as
[GitHub milestones](https://github.com/infinitywings/plantarena/milestones) (one per gate)
and [issues](https://github.com/infinitywings/plantarena/issues); their estimated dates are on the
[timeline](https://github.com/users/infinitywings/projects/3). A short guide to the project is on the
[wiki](https://github.com/infinitywings/plantarena/wiki).

Legend: ✅ done · 🚧 in progress · ⬜ not started

## Current goal

Deliver a reproducible cross-domain evaluation from an incomplete user brief
through a reviewed profile, an executable testbed, an attached detector and an
independent measurement of service consequences. Continue both tracks.

- **Framework.** Preserve typed quantities, unknowns and explicit assumptions.
  Carry the [local numerical checks](docs/research/PDA_NUMERICAL_VALIDATION_20261221_EN.md)
  through installation and independent review. Extend validated structures,
  calibrate against independent evidence and test held-out families and users.
  Separate fixed evaluation and diagnostic budgets, and verify isolation before
  any external ranking.
- **Reference plant.** Verify the [matched force trial](docs/scenarios/S1_INTEGRATED_FORCE_PLAN_20261222_EN.md)
  against the [two-order run](docs/scenarios/S1_V3_CLOSED_TRIAL_20261222_EN.md).
  Keep unqualified motion, incomplete product release, changeovers, concentration,
  condensation, sustained operation and failure recovery visible as separate obligations.

## Historical milestone plan from 3 December

**Goal 2, set 3 December 2026** (PI: "设定一个长期一些的goal"). Starting from the frozen
design ([freeze record](docs/scenarios/G0_DESIGN_FREEZE_20261203_EN.md)), make the
physical testbed run as a plant: sustained production on both lines, every remaining
wet and discrete item, and faults with recovery. Interfaces and the release package
(G6, G7) are the goal after this one.

Done when G1, G2, G4 and G5 pass, each by its own preregistered gate. The milestones
run in this order; within a milestone, independent items run in parallel.

- [ ] **M1. S1 prerequisites (Tier B).** Each item is declared first, then exercised
      by the shortest run that shows it. Declared 3 December:
      [M1 declaration](docs/scenarios/S1_PREREQUISITES_DECLARATION_20261203_EN.md) (control path PLC + ROS 2;
      PLC parity; boundary supply actors; long episodes and the planned stop).
  - [x] **M1a. Filler slowdown (review R13).** Diagnosed 3 December
        ([note](docs/scenarios/S1_M1A_FILLER_SLOWDOWN_20261203_EN.md)): the engineering runs' finite,
        unreplenished 10 kg dosing buffer; S1 reports fill time against receiver mass. In S0-1N and S0-2N each fill took longer
        than the last (52 → 88 s). Find the cause from the stored runs, with no new
        physics, and decide whether it is a property of the held-input wet source or
        of the frozen plant.
  - [ ] **M1b. Coupled runner for the frozen design.** 4 December: the S1 plan, the
        declared campaign caps and the H-fix build v2 (horizon only) are merged
        ([W3a report](docs/scenarios/S1_W3A_RUNNER_CAMPAIGN_20261204_EN.md)). W3a found that
        a multi-batch programme would mix both batches in the receiver, so the driver refuses
        it until **W3b** (per-batch join, hold at release; Amendment 2) lands. W3b merged
        4 December ([W3b report](docs/scenarios/S1_W3B_PER_BATCH_JOIN_20261204_EN.md)): the
        `first_batch` join and the release hold, with 0 PLC/twin differences. The plant-level
        merge check passed (C2-P1 and C3-P1 chains unchanged). The planned stop (**W5**) merged
        4 December ([W5 report](docs/scenarios/S1_W5_PLANNED_STOP_20261204_EN.md)). Its PLC/twin
        parity covers stop → STOPPED → resume, with a restart at STOPPED, and shows 0
        differences. All identity chains are unchanged. The S1 v3 plan adds the stop at 5,400 s.
        Still open:
        - the plant-PLC regeneration for the S1 plan;
        - wiring the stop schedule into the native and robot-cycle drivers;
        - ~~the F1-RH run that admits release-hold plans~~: done 5 December. v1 failed on the 5 J
          replay energy limit; v2 passed under the PI-approved scale-aware limit
          ([F1-RH](docs/scenarios/S1_F1_RELEASE_HOLD_20261204_EN.md)).
        Original text: One episode on one clock with
        the H-fix wet plant (`SLT-HFIX`), the wet and dry PLCs, and the Isaac dry cell
        using the frozen dry profiles. Gate C ran on the pre-H-fix plant (review R17).
  - [x] **M1c. Control-path parity for nominal operation.** Done 4 December: `dock_full`,
        boundary collection (the PLC decides; removal stays the external customer's) and the
        Q502 v9 loose-lid domain are in the dry PLC, all opt-in. Six PLC/twin variants and every
        earlier identity (R4-P1, S0-6P, C2-P1, C3-P1) replay unchanged
        ([W1 report](docs/scenarios/S1_W1_PLC_PARITY_20261203_EN.md)). Original text: The dry PLC gets the
        `dock_full` refusal. Boundary collection is placed explicitly, either in the
        PLC or as the external customer outside the controller.
  - [ ] **M1d. Finite stocks for long campaigns.** Boundary supply actors (container
        ingress, lid refill) merged 3 December for the Python path
        ([W2 report](docs/scenarios/S1_W2_BOUNDARY_SUPPLY_20261203_EN.md)); not yet shown natively.
        Under the PLC, container ingress needs W4 first: the dry PLC holds 9 bodies per lane
        in fixed identity slots, and a supplied body would alias an existing one.
        **W4** replaces them with recycled slots that fault explicitly on an unknown code.
        W4 merged 4 December: 64 recycled slots, explicit identity faults, every earlier
        identity replays unchanged ([W4 report](docs/scenarios/S1_W4_PLC_IDENTITY_SLOTS_20261204_EN.md)).
        Container ingress is admitted under the dry PLC; not yet shown natively.
        Original text: Declared replenishment at the
        boundary for every stock a campaign exhausts: empty containers (the G2
        ingress item), lids, the scrap tray, raw water and stock, and waste.
  - [ ] **M1e. Coupled smoke and reader rehearsal.** A short coupled run of the frozen
        design, with every S1 reader run on it.
        In progress: M1e-a merged; smoke_v5 reached 475.6 s simulated (14 boundary entries,
        2 robot cycles, 1 shipment) before the collected body was refused in the outbound
        zone image (finding 9; revision 12 and smoke_v6 next). S1 v2 with the release hold
        still needs an F1 source admission
        ([M1e-a report](docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md)).
- [ ] **M2. S1 campaigns (G4, Tier A).** Preregistered: both lines through at least two
      production cycles each, with CIP, a recipe change, a planned stop and a restart,
      at 18.5 packages per hour, with no state reset and at least one weak-closure
      body per campaign. Report capacity, backlog and stock trajectories.
- [ ] **M3. G1 remainder.** STAG-OPEN
      ([#4](https://github.com/infinitywings/plantarena/issues/4)). Concentration and
      condensation integration, S0-5
      ([#5](https://github.com/infinitywings/plantarena/issues/5)), which starts once S1
      runs.
- [ ] **M4. S2 fault matrix (G5).** First the S2 preconditions from the review: a
      physical receiver for a diverted outbound delivery (R3), and requesters for
      robot-cell and zone-transfer holds (R6, R7). Then one preregistered case each,
      with matched references: receiver blockage, utility or CIP interruption, a fill
      with no container, a bad closure, a jam or drop, a false ready signal, a lost
      receipt, and full stocks.

## Goal 1 (done 3 December): design freeze (G0) with the wet-line fixes

**Goal 1, set 30 November 2026; done 3 December.** Close the open design issues S0 and the two wet-line
plant defects found in plan H, requalify the wet line on the revised plant, and freeze
the design so that sustained operation (S1) can start.

Done when all of these pass, each by its own preregistered reader. The two H-fixes passed their gates HF0–HF2 on
30 November ([report](docs/scenarios/WET_HFIX_DECLARATION_20261130_EN.md)), and all eight wet gates passed again on the revised plant
on 1 December ([report](docs/scenarios/WET_HFIX_REQUALIFY_20261130_EN.md)). S0-1 passed natively on 3 December
([report](docs/scenarios/S0_1_BOUNDARY_SINK_20261201_EN.md)). S0-2 (filled grip and drop recovery) and S0-6 (PLC
reconciliation wiring) passed on 3 December ([S0-2](docs/scenarios/S0_2_FILLED_GRIP_20261203_EN.md),
[S0-6P](docs/scenarios/S0_6_PLC_RECONCILIATION_20261203_EN.md)). The G0 review package was assembled and the
PI approved the [design freeze](docs/scenarios/G0_DESIGN_FREEZE_20261203_EN.md) as proposed on 3 December: **G0 is closed.**
- [x] **H-fix: mix-low switch** ([#1](https://github.com/infinitywings/plantarena/issues/1)) reads the combined mix inventory with hysteresis; a
      driven drain to the switch shows no chatter.
- [x] **H-fix: isolating recirculation valve** ([#2](https://github.com/infinitywings/plantarena/issues/2)); a stopped recirculation passes no flow
      above the isolating-closure limit used for the other cuts.
- [x] **Wet requalification** on the revised plant ([#3](https://github.com/infinitywings/plantarena/issues/3)): the RQ, DC1, TR and H readers pass
      unchanged or with declared revisions.
- [x] **S0-1 boundary sink, native** ([#6](https://github.com/infinitywings/plantarena/issues/6)): at least 6 bodies per route reach the sink,
      support contact on every zone transit, no removal before the last zone, and
      back-pressure with collection paused.
- [x] **S0-2 filled grip, native** ([#7](https://github.com/infinitywings/plantarena/issues/7)): filled 1.10 kg ledge-grip lifts and forced-release
      drop recovery.
- [x] **S0-6 PLC wiring** ([#8](https://github.com/infinitywings/plantarena/issues/8)): FAULT_HELD reconciliation in the dry-line PLC program.
- [x] **G0 review package** ([#9](https://github.com/infinitywings/plantarena/issues/9)): process graph, station purposes, support and clearance,
      gripper and load path, cycle chart, reservation and timeout semantics; then the
      design freeze is recorded. Approved by the PI, 3 December.

Concentration and condensation (S0-5) stay in G1 but start after S1, as declared on
24 November; so G1 closes after this goal, not with it.

## Gates

| Gate | Status | Milestone work |
|---|---|---|
| G0 Process rationale | ✅ | S0-1 ✅ (native, 3 December), S0-2 ✅ (native, 3 December), S0-3 ✅, S0-4 ✅, S0-5 (after S1) ⬜, S0-6 ✅ (PLC wiring, 3 December), review package and design freeze ✅ (PI approval, 3 December) |
| G1 Wet loop | 🚧 | Lines, CIP, filling and switches ✅; mix-low hysteresis ✅ (HF1); isolating recirculation valve and inlet-high hysteresis ✅ (HF2); requalification ✅ (RQ-HFIX, 8/8); STAG-OPEN ⬜; concentration and condensation ⬜ |
| G2 Discrete loop | 🚧 | Fill to GOOD/REJECT export ✅; external container ingress ⬜; supported dock and boundary sink (S0-1) ✅; filled grip and drop recovery (S0-2) ✅ |
| G3 Control and clock | ✅ | R1–R4, C1–C3, Gate C (19 November) |
| G4 Sustained operation | 🚧 | S1 campaigns at 18.5 packages per hour on both lines, with CIP, changeovers, planned stops and restarts. Preserve the rejected 56-order result. |
| G5 Coupling, faults, recovery | 🚧 | S2 matched references for receiver blockage, utility and CIP interruption, no-container fill, bad closure, jam and drop, false ready, lost receipt and full stocks |
| G6 Interfaces | 🚧 | Versioned contracts for testbed, controller, detector, evaluator, threat profile and knowledge, with separate privileges |
| G7 Reproducible evidence | 🚧 | Frozen identities, native recordings, walkthrough, raw-data audit, RKA hash readback and Linux replication L1–L4 |

## Timeline

Estimated dates, approved by the PI on 4 December 2026. They are planning estimates, not
commitments: a gate passes only by its preregistered criteria, whatever the date. The same dates
are on the GitHub milestones and the [timeline](https://github.com/users/infinitywings/projects/3).

| Item | Start | Target |
|---|---|---|
| G3 Control and clock | 10 Nov 2026 | ✅ 19 Nov 2026 |
| G0 Process rationale | 9 Nov 2026 | ✅ 3 Dec 2026 |
| M1 S1 prerequisites | 3 Dec 2026 | 11 Dec 2026 |
| M2 / G4 S1 campaigns (includes about a week of speed work) | 12 Dec 2026 | 31 Dec 2026 |
| G2 Discrete loop (closes with G4) | 25 Nov 2026 | 31 Dec 2026 |
| M3 / G1 remainder | 19 Oct 2026 | 15 Jan 2027 |
| M4 / G5 S2 faults and recovery | 4 Jan 2027 | 5 Feb 2027 |
| G6 Interfaces | 1 Feb 2027 | 26 Feb 2027 |
| G7 Reproducible evidence, with L1–L4 | 15 Feb 2027 | 26 Mar 2027 |
| Study 1 | 29 Mar 2027 | 30 Jun 2027 |

## Phases

- ✅ **R: dry chain under PLC and ROS 2.** R1 UR10 through ROS 2; R2 cell supervisor on
  the IEC PLC; R3 PLC to ROS 2 handoff; R4 every dry controller on the PLC.
- ✅ **C: wet and dry chains on one clock.** C1 one PLC and clock; C2 dosing requests and
  grants; C3 restarts and epochs; Gate C dual-line campaign with causal trace.
- ✅ **Q: exploratory stress tests** (not gate evidence). Q2 adversarial search, Q1 single
  bounded faults.
- ✅ **S0: design resolutions and plant fixes** (S0-5 continues in G1 after S1 starts).
- 🚧 **S1: sustained operation** (G4), Goal 2: prerequisites M1 under way.
- ⬜ **S2: faults and recovery** (G5).
- ⬜ **G: interfaces and release package** (G6, G7).
- ⬜ **L: Linux replication** (L1 install, L2 wet cross-machine, L3 native dry cycle,
  L4 remove Windows-only launch code).

## After the gates: the first study

Can tester agents find and substantiate blind spots of a frozen industrial defence,
judged by independent readers, on the whole plant; and what do process knowledge and
run-to-run feedback add over strong non-AI baselines at the same budget? Design and
requirements: [plan section 5b](docs/PLAN_NEXT_STEPS_20261109_EN.md#5b-after-g7-the-first-study-tester-agents-and-defence-blind-spots).
Related work: [literature survey](docs/LITERATURE.md).

## Working rules

Every gate is preregistered before it runs, run fresh, read by an independent reader,
and every failure is kept beside its declared revision; see
[CONTRIBUTING](CONTRIBUTING.md).

**Tiered acceptance (from 3 December 2026).** S0-1N took seven launches over three days.
Most of its failures were reader or tooling defects, and each one cost a full native rerun
of several hours. Rigor is therefore matched to what a result is used for. Every failure
is still kept and every revision is still declared before it is applied.

- **Tier A: gate evidence.** Applies when a gate (G0–G7) closes, for example the G0 design
  freeze or the G4 campaigns. Tier A runs are preregistered, long, native and fresh, and
  are read by independent readers. A gate's long run exercises all the sub-phase
  behaviours together, so it re-checks every Tier B result.
- **Tier B: sub-phase engineering.** Applies to items such as S0-x and individual S2
  cases. The work is declared first. The native run is the shortest one that exercises
  the behaviour, for example two or three orders rather than twelve shipped bodies.
  - **Reader-only faults.** If physics and control ran as declared and only a reader is
    wrong, the fix is a declared reader revision and a re-read of the stored run. The
    physics is not rerun.
  - **Thresholds.** Pass/fail criteria cover only what later gates and the study rely
    on. Finer quantities are reported, not judged.
- **Reader rehearsal.** Before any native run longer than 30 minutes, every reader is run
  on a short smoke run of the same configuration.
- **Parallel work.** Python, PLC and reader work proceed in a separate worktree while
  native runs are in progress.
