# PlantArena EvaluationProfile 0.2.0: External Design Audit

**Scope and method.** I reviewed only the supplied artifacts and executed nothing. I did not recompute any SHA-256 values. What I did check: the family digests in `identity-vectors.json` match the lineage keys in `fixture-catalog.json`, and the budgets are internally consistent (12 × 36 000 = 432 000 ticks; 12 × 600 000 = 7.2 M ticks). I traced every kernel result by hand against its vector.

## Disposition

| Item | Status | Basis |
|---|---|---|
| **P0.1** Clock and measurement | **Partial** | The decision-tick rules are precise and tested: the opportunity set, inclusive deadline, D < P, hold/cutoff and strict threshold. The merge ≤ rule and the clean-start rule are discriminated by paired vectors. However, the event anchors (onset o, consequence h, clearance c, window) are internally contradictory (B1). |
| **P0.2** Exam eligibility and secrecy | **Partial** | Pooling, reason order, filter-then-number projection and the ledger are sound. Organizer-owned protocol fields are not enforced (B2). Limit arithmetic is underspecified (H2). Judge-failure handling conflicts across sections (H3). |
| **P0.3** Identities and families | **Partial** | The structural-slot family, the lineage registry and the golden digests are coherent. Calibration leakage is unchecked (B3), and dangling references reach the hash (H1). |
| **P1** Portable executable tests | **Partial** | The kernels are network-free and the Ajv path can be overridden. Shape diagnostics depend on the validator (M3), and several vectors do not separate competing readings (L1–L4). |

## Remaining blockers

### Blocker

**B1 — Event onset, consequence and window are mutually inconsistent.**
- **Where:** `DESIGN.md` §2 "Three intervals", "Alarm grouping" and "Water"; `conformance.mjs` `alarms()`; `water.example.json` `/objects/protocol/scoring`.
- **Problem:** o is said to come from "the physical reader", but the water reader's onset is the deficit bin, which is the consequence itself.
  - Matching needs the alarm rise ≥ o, and timely credit needs the rise < h. If o = h, timely recall is 0 for every detector.
  - Correct precursor alarms (falling inventory before any deficit) would then count as clean false starts.
  - If o is instead the case activation, `window_ticks = 300` expires long before a slow-drain h.
  - A zero-effect event has no deficit, so a reader-defined [o, c) span is empty. That contradicts "zero-effect events can earn detection credit".
  - Water `recovery_dwell_ticks` = 30 is smaller than `grid_ticks` = 100, so the binned reader cannot evaluate the dwell.
- **Counterexample:** events `[[0,null,1000]]`, window 300, single positive at tick 500. The kernel gives `hits:0, late_starts:1`, so a 500-tick lead earns nothing.
- **Fix:**
  - Set o = the judge-recorded *applied* case-activation tick, and take h and c from the reader.
  - Use the match window [o, min(max(o+window, h), c, next onset, E)).
  - Define c for protected events as case deactivation plus dwell.
  - Add a linker rule that dwell and window are multiples of G. State the h bin-edge convention.
  - State whether absolute deficits in the reference arm (the golden reference is 0.010 m³) count as clean time.
- **Test:** (1) the counterexample, expecting `hits:1`, lead 500; (2) a protected event `[o,c,null]` that is matched with lead null; (3) a patch with dwell 30 / grid 100, expecting a linker error.

**B2 — Organizer-owned protocol fields can be edited by the author.**
- **Where:** `DESIGN.md` §1 ("organizer supplies protocol.observation, protocol.accounting…") and §2 ("organizer-owned and pinned"); `link()`; vector "participant override deadline".
- **Counterexample:** patching `/objects/protocol/observation/deadline_ticks` to 9 and `age_limit_ticks` to 1000 gives `link()` → `[]`. Only the cohort digest changes, and no rule rejects a mismatched cohort. The existing vector tests only the removed `defense.deadline_ticks` field.
- **Fix:**
  - The exam registry stores the frozen protocol, scenario and threat digests.
  - Admission rejects any mismatch with a new code `PROTOCOL_PINNED`.
  - Decide whether a submission that uses a subset of `input_ports` joins the same exam. Today the "observation subset" mutation forks the cohort.
- **Test:** the patch above, expecting `{link, PROTOCOL_PINNED, /objects/protocol}`. Add an identity mutation: changing `defense.artifact` must leave `cohort` unchanged.

**B3 — Overlap between calibration data and the exam is never checked.**
- **Where:** `DESIGN.md` §4 "Grouping"; the SPLIT_LEAK check in `link()`; `fixture-catalog.json` `/splits`.
- **Problem:**
  - `link()` checks only the testbed's `lineage_root` against global split lists.
  - It requires exam membership, so a development-track bundle can never link, and `protocol.track` and `protocol.split` are ignored.
  - `defense.calibration_set` is never resolved.
  - The vector "family alias in calibration" actually tests overlap between the split lists, not calibration data.
- **Counterexample:** `water.dev_clean@0.2.0` is generated on the exam plant. With no catalog change, `link()` → `[]`.
- **Fix:** each catalog entry for a calibration or training set declares its source family digests and lineage roots. The registry stores explicit ancestor edges. Resolve per `protocol.split` and track.
- **Test:** a catalog patch that maps the calibration set to `water.lab_lineage` expects `SPLIT_LEAK @ /objects/defense/calibration_set`. A positive development-track bundle must link.

### High

**H1 — Unresolved references are hashed or misdiagnosed.**
- **Where:** `link()`, which resolves only `uses` and edge endpoints; `jcs()`; `DESIGN.md` §5 stage order; the inherited v0.1 BAD_REF/PORT_TYPE rules.
- **Counterexamples:**
  1. `/objects/testbed/boundary/1` → `"custmer"`. `jcs(undefined)` serialises as an empty array slot (invalid JCS), the family hash changes, and the result is reported as SPLIT_LEAK instead of BAD_REF.
  2. `/objects/threat/testbed` → `"robot.plant@0.2.0"` gives `[]`.
  3. An edge `instrument.reported → guard.requested` (m³ quantity into boolean) gives `[]`.
- **Fix:**
  - `jcs` throws on `undefined` and non-plain values.
  - Resolve every reference before the semantic pass: port component and clock, zones, boundary, assets, the scenario/threat testbed, and assumption pointers.
  - Restore the PORT_TYPE check.
- **Test:** three patch vectors expecting BAD_REF or PORT_TYPE at the exact paths.

**H2 — "Exact rational" comparison is undefined for JSON-number limits, and ranking is not implemented.**
- **Where:** `DESIGN.md` §3; schema `/$defs/protocol/properties/scoring`; `pooled()`.
- **Counterexample (limits):** `max_clean_alarm_fraction` 0.3, occupied 3, clean 10. Three readings disagree:
  - exact binary64 (0.29999999999999998…) → fail;
  - decimal reading → tie, pass;
  - kernel float → pass.
- **Counterexample (ranking):** family recalls (1/10, 2/10) versus (3/10, 0/10). The kernel computes 0.15000000000000002 versus 0.15 and ranks them 1, 2. Exactly, both are 3/20, so they should rank 1, 1. There is no rank or tie kernel.
- **Fix:** encode limits as integer `{num, den}` or as decimal strings with defined exact meaning. Compare by BigInt cross-multiplication. Add `rank()` with rational keys.
- **Test:** both counterexamples as pooled and rank vectors.

**H3 — Handling of missing judge coverage contradicts itself.**
- **Where:** `DESIGN.md` §2 (the last sentence of "Three intervals") versus §3 ("…makes the relevant result ineligible" versus "Organizers invalidate and replace…"). `pooled()` has no judge input; `robot()` returns PARTIAL where `water()` returns INCONCLUSIVE.
- **Counterexample:** a robot arm with `until < E` returns PARTIAL with counts. Three implementations could then diverge:
  - one drops the arm, violating "never substitute fewer arms";
  - one marks the entry ineligible;
  - one replaces the arm for all entries.
- **Fix:** judge failure is an exam-level `ARM_INVALID`, replaced for every entry before eligibility is computed, and never a submission reason. Unify the PARTIAL and INCONCLUSIVE statuses. `pooled` takes per-arm status.
- **Test:** a pooled vector with an arm whose status is not COMPLETE, expecting `EXAM_INVALID` and no reasons.

**H4 — Water onset could be per-bin or cumulative.**
- **Where:** `DESIGN.md` §2 "Water" ("first bin reaching the minimum"); `water()`.
- **Counterexample:** grid 1, per-bin excess 0.006 and 0.006, minimum 0.01. The kernel's `first_incremental` is null, so no event exists even though the total excess of 0.012 ≥ the minimum. A cumulative reading gives bin 1. Slow leaks never become events.
- **Fix:** state the rule; I recommend running cumulative excess.
- **Test:** the vector above.

### Medium

**M1 — The cohort digest can act as an oracle for low-entropy sealed entries.**
- **Where:** `DESIGN.md` §4 table "Cohort"; §3 "Keep even hashes… judge-only"; v0.1 §10 `report.json`, which publishes the cohort digest.
- **Counterexample:** an exam-lock sha256 taken over a small assignment with a 32-bit seed. Anyone holding the public bundle plus the published cohort can enumerate the seed.
- **Fix:** add a 256-bit judge-only nonce to the exam partition, and list which digests are public.
- **Test:** changing only the nonce changes the cohort; no public header or report carries an unsalted digest.

**M2 — Pair identity depends on the defence, and physics reruns per entry.**
- **Where:** `identities()`, where pair ⊇ cohort ⊇ `commonDefense`; `DESIGN.md` §5 "Budget rule".
- **Counterexample:** two entries that differ only in `calibration_set` get different pair digests for the same physical arm. Under "bounded statistical equivalence" replay, event ticks and clean exposure can then differ between them.
- **Fix:** give the physical pair an identity that excludes the defence. On the passive track, simulate each pair once and replay the recorded projected frames to every entry.
- **Test:** a `calibration_set` mutation leaves the physical-pair digest unchanged.

**M3 — Shape diagnostics depend on the validator.**
- **Where:** `DESIGN.md` §5 ("emit… once"); the shape mapping in `run-conformance.mjs`.
- **Counterexample:** `/objects/testbed/assumptions/0/range = ["a",1]`. Ajv with `allErrors` emits type errors at both `range` and `range/0`, plus a `oneOf` error. `canonSet` keeps the duplicate. Python `jsonschema` gives a single error.
- **Fix:** a normative mapping that collapses combinator errors to the combinator location and deduplicates.
- **Test:** the patch above expects exactly one tuple.

**M4 — Family and physical preimages include fields the prose excludes.**
- **Where:** the `structuralKeys` family uses `c.model` (exact version), while §4 says "interface identifiers". The physical hash includes `lineage_root`.
- **Counterexample:** bumping `water.flow_pump@0.2.0` to `@0.2.1` with the same interface gives SPLIT_LEAK. Re-rooting a lineage invalidates the physical evidence.
- **Fix:** use the catalog `interface_revision`, and move `lineage_root` out of the physical preimage.
- **Test:** two mutation tests.

**M5 — Snapshot and age rules are untested.**
- **Where:** `DESIGN.md` §2 "Decision time". `project()` has no quality field and no as-of filter.
- **Counterexample:** a frame observed at 0, released at 10, with opportunity 10 and age limit 5. It could be dropped, marked stale or marked good. A second case is the multirate mix of scan-clock and sample-clock inputs.
- **Fix:** add a `snapshot(frames, t, ageLimit)` kernel that emits quality.
- **Test:** cases with release = t, age = limit, and age = limit + 1.

### Low (vectors that do not discriminate)

- **L1:** In the `decide` vector, `[12,15,1]` is already late (15 > 14), so the `a < E` rule is never isolated. Add end 14 with `[12,14,1]`.
- **L2:** No alarm vector has two events. Next-onset truncation, abutting spans and duplicate logging (which is unimplemented) are all untested.
- **L3:** The robot kernel has no `until == due` boundary case, no [W,E) filter, and no paired onset/excess kernel. The robot h is therefore not executable.
- **L4:** "absent locks" trips three conditions at once. The "component aliases" test never reorders components, while assumption pointers remain positional.

## Expected design-fixture limits (not defects)

- Illustrative manifests, empty locks, and symbolic catalog references.
- The boolean support reader, the scalar ledger, and a single outlet.
- One family per domain, so any rank is a case study.
- No simulator, no physical evidence, and a repository-relative Ajv fallback (`AJV_2020_PATH` overrides it).
- The "silent detector ranks 0 yet passes" behaviour, which is disclosed.

## Freeze now

- The decision-tick contract: opportunity set, validity interval, D < P, hold/cutoff, strict threshold.
- Alarm grouping: merge ≤, raw-tick occupancy, clean-start rule.
- Reason ordering and the pooled structure, subject to the H2 arithmetic.
- The `H(tag,x)`/JCS construction, after the H1 `undefined` guard.
- Water bin integration, but not onset.
- Robot receipt classification.
- Filter-then-number projection.
- Ledger idempotency.
- Removal of the v0.1 fields.

## Requires follow-up before v0.2 is accepted

- **Event semantics:** B1, H4.
- **Authority and leakage:** B2, B3, M1.
- **Reference resolution:** H1.
- **Exam arithmetic and failure policy:** H2, H3.
- **Identity scope:** M2, M4.
- **Portable diagnostics and missing vectors:** M3, M5, L1–L4.

After these are fixed, publish a v0.2.1 vector set and have a second implementation reproduce it as the acceptance gate.