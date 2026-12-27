# Independent technical review: PlantArena v0.1.0 design package

**Scope:** DESIGN.md, evaluation-profile.schema.json, water.example.json, robot.example.json, acceptance-vectors.json.
**Method:** reading and hand calculation only; no software was run and no artifact was edited.

## Disposition

**Major revision before implementation hand-off.** The architecture is sound and both examples are internally consistent. Two implementers would exchange shape-valid bundles, but they would not produce equal identities or comparably scored runs. The worked numbers are correct, yet the vectors start downstream of every decision that actually differs between implementations.

Three classes are kept separate below:
- **Declared dependencies, not counted as defects:** catalog descriptors, unit dictionary, split and coverage resources, envelopes and all numeric settings are explicitly deferred to packs or studies.
- **Contradictions:** two normative statements that cannot both hold (findings 2, 4, 6, 7).
- **Ambiguities:** one rule with several defensible readings (findings 1, 3, 5, 8).

## Findings

### 1. Alarm-to-event matching and window end are underdetermined — Critical (ambiguity, runtime rule)

**Where:** DESIGN §9.2–9.3; Appendix A "Scoring details"; vectors `/alarm`; `/objects/protocol/scoring/window_ticks`.

**Problem:** §9.3 says a rising alarm inside a window matches, but also that an alarm active when "the observation window" (an undefined term) begins "gets its original onset". The window ends at onset + `window_ticks` regardless of consequence or recovery, so later time is scored as clean.

**Counterexample A:** change `/alarm/alarm_intervals/1` from `[25,27]` to `[18,27]`.

| Reading | Hits | Leads (s) | False starts | Timely recall |
|---|---|---|---|---|
| Start must lie in the window | 1 | 0 | 3 | 0 |
| Carried onset matches | 2 | 12, 0 | 2 | 0.5 |
| Onset clipped to window start | 2 | 10, 0 | 2 | 0.5 |

**Counterexample B:** the water window is 300 ticks × 0.1 s = 30 s. A 12 m³ buffer at the vector's 0.01 m³/s demand has up to 1200 s of autonomy (combining illustrative numbers). A correct alert at onset + 60 s, with harm at + 600 s, scores as a false alarm plus a miss.

**Correction:**
- State one matching rule: a merged alarm matches an event if and only if its emitted start lies in [onset, end).
- Extend the window end to cover the witnessed consequence, or exclude onset-to-clearance time from both clean exposure and matching.

**Acceptance test:** add vectors for a straddling alarm, a gap equal to and one above `alarm_merge_ticks`, and a consequence after the nominal window end. Expected recall and timely recall are given as numerator and denominator.

### 2. The decision-opportunity clock cannot be serialized — High (contradiction plus schema gap)

**Where:** §9.2 ("Each release creates an opportunity"); Appendix A "Multi-rate" ("at the sample clock"; "must declare the decision clock"); schema `/$defs/defense` (no such field, `additionalProperties: false`); `/objects/defense/input_ports` in both examples.

**Problem:** both examples feed the defence one `sample` port and one `scan` port, so the two statements give different opportunity counts.

| Example | Scored interval | Every release | Sample clock only |
|---|---|---|---|
| Water | [6000, 36000) | 6000 | 3000 |
| Robot | [60000, 600000) | 54000 | 27000 |

**Counterexample:** a detector emitting one score per sample tick has 100% decision coverage under one reading. Under the other it has 50% and is ineligible for the strict leaderboard. The reference point and inclusivity of `deadline_ticks` are also unstated.

**Correction:**
- Add a required `decision_clock` (a clock ID) to `/$defs/defense`.
- Define on time as availability tick ≤ opportunity tick + `deadline_ticks`.

**Acceptance test:** both examples declare `decision_clock: "sample"`. A conformance check expects exactly 3000 and 27000 required decisions. A vector goes from scores and threshold to intervals, including score equal to threshold.

### 3. The water reader is not invariant to its accounting interval — High (ambiguity; unpinned declared dependency)

**Where:** §8 "Water service"; Appendix B "Data/clock"; §6 "Ordering"; vectors `/water/dt_s`; schema `/$defs/protocol`.

**Problem:**
- Σ max(0, required − delivered)·dt is nonlinear, so the result depends on the interval grid.
- The witness ports tick at 0.1 s, the vector uses 10 s, and the protocol carries no interval.
- Appendix B says a rate at t describes [t, t+dt), while §6 integrates the preceding interval at t. This is a one-interval disagreement at warm-up and end.
- "First consequence tick", which drives the ranking metric, has no derivation rule, even though the reference arm may itself have a deficit.

**Counterexample:** re-aggregate the golden series in 20 s intervals. Reference stays 0.01, case becomes 0.04 (not 0.06), excess 0.03 (not 0.05). Separately, a deficit confined to the last interval before `end_tick` is counted under one labelling and dropped under the other.

**Correction:**
- Add `accounting_interval_ticks` to the protocol, aligned to `warmup_ticks`.
- Fix left-endpoint labelling and score only intervals wholly inside [warm-up, end).
- Define first consequence as the start of the first interval where case deficit exceeds reference deficit by the minimum observable effect.

**Acceptance test:** a tick-based vector with a final-interval deficit and expected results at one fixed interval. The result must be unchanged when the same trace is supplied at a finer sample period.

### 4. Plant, defence, cohort and run identities are entangled — High (contradiction)

**Where:** §3 "Locking"; §6 lifecycle (`qualify` → `attach` → `run`); Appendix A identity paragraph; schema `/$defs/manifest/properties/lock`.

**Problem:**
- The manifest lock and the build identity cover "the other five objects", which includes the defence.
- The lifecycle locks before `attach`, and `attach` freezes a calibrated threshold inside the defence object.
- "Profile cohort digest", the bundle hash and the pair ID have no formula.
- Array order is hashed with no canonical ordering rule.
- No golden digest is supplied.

**Counterexample:** calibration changes `/objects/defense/threshold` from 0.7 to 0.65. Implementer A sees a changed digest under the same ID `water.monitor@0.1.0` and raises a catalog conflict, stale evidence, and re-qualifies plant physics per detector. Implementer B excludes the defence and runs. Their lock hashes and cohort groupings disagree.

**Correction:**
- Define four digests normatively:
  - **Plant build:** excludes the defence on passive tracks.
  - **Cohort:** build plus the matched defence fields (mode, inputs, decision clock, deadline, calibration set).
  - **Defence:** the defence object.
  - **Run:** cohort plus defence plus case and seed.
- Give exact preimages, for example `SHA-256(JCS({"uses":…,"objects":…}))`.
- Require ID-sorted set-like arrays.
- Make `attach` emit a new defence version.

**Acceptance test:** published hex digests for both examples reproduce across two implementations. Changing only the threshold changes the defence and run digests. Changing `window_ticks` changes the cohort digest.

### 5. Clean-burden limits are not bound to exam eligibility or ranking — High (ambiguity; gaming exposure)

**Where:** §9.4–9.6; Appendix B "Cohort and case mathematics"; `/objects/protocol/scoring/max_false_alarms_per_hour` and `max_clean_alarm_fraction`.

**Problem:**
- The limits are used normatively only for framework-delegated threshold fitting.
- §9.4 conditions eligibility on decision coverage alone, and §9.6 ranks on timely recall alone.
- The pooling level and whether reference arms count as clean exposure are unstated.

**Counterexample:** a chattering water detector at 1 Hz is positive for one opportunity and negative for two. The gap is 20 ticks, above the merge of 10. It produces 1200 clean starts per hour and occupancy 1/3, with full coverage. It catches any event whose consequence lags onset by more than 3 s. It ranks first under a literal reading and is excluded under a gating reading.

On pooling, water has at most 3000 scored seconds per arm. One false start in one episode is at least 1.2 per hour, so it fails per episode and may pass pooled. Robot has at most 540 s per arm.

**Correction:**
- State that rank eligibility requires both exam-time limits, pooled over all scored arms of the cohort.
- Fix whether the detector is run on reference arms.
- Report per-family values alongside.

**Acceptance test:** T07 gains expected `eligible` and rank for always-on, never-on and chatter submissions, plus one pooled-exposure arithmetic vector.

### 6. Family signature and coverage coordinates are unspecified — High (contradiction plus gap)

**Where:** §3 "Locking" (last sentence); §7 paragraph 2; T09; schema `/$defs/protocol/properties/family_axis`.

**Problem:**
- §7 puts observability in the family signature, then says sensor variants are distinguished by profile identity.
- No algorithm or bundle field carries the signature, lineage or coverage cell.
- Ranking is family-macro and SPLIT_LEAK is by family, so the partition changes scores.

**Counterexample:** the two enclosed examples have identical component IDs, roles, zones, port IDs, directions, edges and delays. They differ only in category, type, unit, model and clocks. A role-and-edge signature puts the hydraulic plant and the robot cell in one family. Conversely, reclassifying `guard.applied` as `released` creates a new family under one sentence and not under the next.

**Correction:**
- Specify the signature normatively: the fields included (at least category, type and model interface), ID-independent canonical labelling, and the hash.
- Define separate physical-family and observability signatures.
- Record `{family_signature, lineage, coverage_cell}` per profile.

**Acceptance test:**
- Golden signatures for the two examples differ.
- Renaming every component ID preserves the signature.
- Adding a released port preserves the physical family and changes profile identity.
- T09 passes.

### 7. Sealed material is reachable from the author's package — Medium (contradiction)

**Where:** §5 role table; §10 (`profile.json` is the "Author/judge bundle"); schema `/$defs/scenario/properties/seed`; `/$defs/manifest/properties/lock`; §6 frame fields.

**Problem:** in the PI's use case the author is also the defence participant.
- §5 separates author from judge, but §10 merges their package.
- The bundle carries `seed: 23` and the single eligible disturbance case, while §7 says the exam's seed assignment is sealed. Precedence is undefined.
- Lock digests over sealed, low-entropy resources are unsalted commitments.
- Frame `seq` has no stated scope.

**Counterexample:** a sealed schedule over two public case IDs and a small seed can be confirmed offline against its entry in `/objects/manifest/lock`. If `seq` is coordinator-global, gaps in the defence's stream reveal judge-only export events in the robot cell.

**Correction:**
- Split the package into author and judge views, with field-level classification.
- Salt sealed commitments or move them to a judge-only lock partition.
- Declare `scenario.seed` development-only.
- Make `seq` dense per view and epoch.

**Acceptance test:** T04 is extended so that the participant-visible bundle holds no unsalted sealed digest and `seq` is contiguous with hidden events present.

### 8. Negative vectors are not executable and mix phases — Medium (testability)

**Where:** §4 linker table; vectors `/negative_cases`.

**Problem:**
- Edits are prose, not patches.
- Each linker row carries two codes, with no rule-to-code map.
- `expected` is a single string, although the linker reports all independent errors.
- The linker "stops before any model execution", yet it lists the runtime outcome INCONCLUSIVE.

| Index | Expected | Phase | Decidable from the bundle alone |
|---|---|---|---|
| 0, 1 | SHAPE | Shape | Yes |
| 4 | SHAPE | Shape (presumably the `feedback` enum) | No pointer or value given |
| 2, 3, 5, 6, 8 | BAD_REF, VIEW_DENIED, MODE_AUTH, LOCK_INCOMPLETE, ASSUMPTION_RANGE | Link | Yes |
| 7 | CLAIM_UNSUPPORTED | Link | Needs the reader descriptor |
| 11 | SPLIT_LEAK | Link | Needs the split and family signature |
| 9 | CLOCK_ORDER | Runtime frame rule | No bundle field expresses it |
| 10 | INCONCLUSIVE | Runtime | Needs a trace |

**Counterexample:** setting `/uses/testbed` to `water.plant@0.1.1` is SHAPE or BAD_REF, depending on the reader. Index 2 also leaves `drive.in` without a writer, which is a later-pass PORT_TYPE error.

**Correction:**
- Use RFC 6902 patches.
- Give expected `{phase, codes[], pointer}` with exact-set comparison.
- Assign one code per rule.
- Give runtime statuses a separate namespace.
- Ship a fixture catalog for indices 7 and 11.

**Acceptance test:** two independent linkers return identical code sets and pointers for every vector.

## Secondary observations

- **Budget:** `episodes: 12` allows 6 pairs if only initialized arms count. It allows 3 if confirmation arms are reserved and only ticks and seconds are refunded. Both readings exactly consume `sim_ticks`, so the numbers cannot discriminate. There is no headroom for a retry, and the scope (per submission or per cohort) is unstated.
- **Witness typing:** swapping the two witness edges passes PORT_TYPE, since both are witness, quantity, m3/s. The golden result becomes reference 0, case 0.02, excess 0.02. The same holds for the two `handoff` ports. A typed semantic key bound to reader roles would catch it.
- **Witness independence:** "independent provenance" has no port field. `customer.delivery` is produced by the same adapter as the plant, so the rule is only half checkable at link time.
- **Meter noise:** rectification biases absolute outcomes. With 1% noise on 0.01 m³/s over 30000 intervals of 0.1 s, the bias is about 0.12 m³, larger than the golden effect of 0.05 m³.
- **Missing linker rule:** nothing requires `warmup_ticks < end_tick`.
- **Robot vector gaps:** no `event_id`, wrong-body, conflicting-ID or censored rows, and no expected rejected or duplicate counts.
- **Alarm vector gaps:** it does not exercise merging and gives no tolerance for its floating-point expectations.
- **Robot example:** the arm has no command or state port. The example shows the schema generalizes, not that robot semantics do.

## What I verified

- **Shape, by inspection:** both examples satisfy required fields, enums and patterns.
- **Links:**
  - `uses` matches the object IDs, and scenario and threat name the right testbed.
  - Each of the 9 components is in exactly one subsystem.
  - All 21 ports reference existing components and clocks.
  - The 11 edges run out to in with matching category, type and unit, and each of the 11 inputs has one writer.
  - Both control loops contain the 1-tick delay, and phase < period.
  - The assumption pointer resolves to the receiver capacity, and the value is in range.
  - The reference case is in the case list, and allowed cases are a subset of scenario cases.
  - Defence inputs are released outputs, and protocol inputs are judge-classified.
  - The defence is causal, score-only, with empty response ports.
- **Water arithmetic:** 0.01, 0.06 and +0.05 m³ are correct.
- **Robot arithmetic:** 0, 1, +1, 2 exports and 2 s late are correct.
- **Alarm arithmetic:** 70 s clean, 2 hits, leads 5 and 0, 2 false starts, 7200/70 ≈ 102.857 per hour and 8/70 ≈ 0.1143 are correct.
- **Budgets and ticks:** 12 × 36000 = 432000 and 12 × 600000 = 7200000. Scoring windows are 30 s, 1 s and 3 s in both domains.

## What I could not verify

- Machine validation against the schema.
- Any JCS or SHA-256 digest (none is supplied).
- The last-digit equality of the floating-point expectations.
- Every external catalog resource, the stage review and the repository baseline.
- The cited sources.
- Wall-clock feasibility, isolation and any physical validity.

## Strengths

- The six-object split separates capability, knowledge, visibility, defence and judge at the schema level.
- The schema is strict: closed objects, anchored patterns and bounded integers.
- Evidence tiers are honest, and "illustrative" is used consistently.
- The harm definitions are physical and independent of the defence.
- The half-open scoring interval and the four coverage counts are well chosen.
- The document states plainly that it qualifies a design, not a result.

---

`★ Insight ─────────────────────────────────────`
- The vectors all passed recalculation, yet they start after the contested steps (interval grid, opportunity clock, window construction), so correct arithmetic does not show interoperability.
- The most telling cross-artifact check was structural: the two examples are graph-isomorphic, which shows the "family signature" must include more than roles and edges.
`─────────────────────────────────────────────────`