# PlantArena EvaluationProfile v0.2.1: external design disposition

**Scope.** I reviewed only the supplied artifacts and did not execute anything. Every claim about behaviour comes from reading the code.

## P0 disposition

| P0 | Status | Basis |
|---|---|---|
| P0.1 Clock and measurement | **Partial** (close) | `decide`, opportunity counts, merge/occupancy, water binning and the robot single-arm reader are consistent with §2. Still open: the rule ordering consequence onset h against applied onset o and recovery c, the snapshot selection rule, and the reference-arm health input. |
| P0.2 Exam eligibility and secrecy | **Partial** | Exact rational burden, pooled exposure, ties and reason order are resolved and discriminated by the 0.1+0.2 vectors. Still open: the pin and suite admission boundary and its blinding, plus exam-wide invalidation. |
| P0.3 Identities and family grouping | **Resolved for fixture scope; lineage partial** | Seven digests are reproduced by an independent second implementation. Alias, reorder and patch-version tests discriminate. Still open: unregistered calibration roots, training lineage, and an unspecified catalog format. |
| P1 Portable tests | **Partial** | See B6. |

## Remaining blockers

**B1 (High): Admission conflates the submission with the sealed suite.**
- *Where:* `conformance.mjs` `admitExam`/`examMaterial`; `fixture-catalog.json` `/suites/*/pins`; DESIGN §3 "Sealed projection", §6.
- *Problem:* Admission requires the participant bundle to contain the organizer's exact testbed, scenario, threat and protocol. The pins are unkeyed `H('pin:'+k, …)` values over low-entropy material, and they sit in a "distributable" catalog. That catalog also holds exam `lineages` and `signatures`, which the participant-side `link()` needs.
- *Counterexample:* A participant enumerates the small case catalog, hashes each candidate `scenario`, and matches `pins.scenario`. That recovers the sealed case list. The alternative is that the organizer composes the bundle, in which case the pin check compares the organizer against itself.
- *Fix:* Define a submission envelope `{defense, submission locks, opaque suite token}`. Have the judge compose it with a sealed suite. Use HMAC with a judge-private nonce, or keep the pins judge-only. Split the catalog into a public part (packs, development splits, datasets) and a judge part (suites, exam lineages, parents).
- *Test:* A vector showing that a public-catalog `link()` succeeds without `suites`, and that admission of a defense-only envelope succeeds.

**B2 (High): The pin preimage is not canonical and not documented.**
- *Where:* `examMaterial`; DESIGN §3 ("compare all organizer-controlled fields").
- *Problem:* `examMaterial` hashes raw arrays without the set-sorting that `identities` applies.
- *Counterexample:* `testbed.edges.reverse()` leaves `identities` unchanged (the existing "set order invariance" test confirms this). But `admitExam` then returns `EXAM_PIN /objects/testbed`. Reversing `scenario.cases` behaves the same way.
- *Fix:* Normalize through the same set rules and specify the projection field by field in the design.
- *Test:* Add pin golden values to `identity-vectors.json` and a pin case to the reorder vector. Recompute them in the readback.

**B3 (High): Consequence/health timeline consistency is undefined.**
- *Where:* DESIGN §2 "Three intervals"; `alarms`.
- *Problem:* Health (c) and consequence (h) come from independent records, and nothing constrains how they relate.
- *Counterexample 1 (delayed depletion):* `events [[10,20,25]]`, window 5, alarm at 24. The match window is [10,20), so the alarm at 24 lands on "clean" time. It counts as a false start, and the event becomes a consequential miss. VALIDATION V2 explicitly plans this case.
- *Counterexample 2 (bin before onset):* o=6050 with G=100 gives h=6000 < o. Implementations that clamp h and those that do not will report different leads.
- *Fix:* Add a judge validity predicate. Use h_eff = max(h, o). If h ≥ c, either extend the abnormal span to the consequence or mark the event `AMBIGUOUS`, making the arm non-COMPLETE.
- *Test:* Vectors for both counterexamples with expected status and leads.

**B4 (Medium): Exam-wide invalidation is not executable.**
- *Where:* `pooled`; DESIGN §3.
- *Problem:* Invalidation is evaluated per submission. Arm status vocabularies diverge: `robot` uses PARTIAL, `robotPair` and `water` use INCONCLUSIVE, and `alarms` has no judge-coverage input at all.
- *Counterexample:* Submission Y's arm list includes one PARTIAL confirmation arm and X's list does not. X gets ranked while Y is `EXAM_INVALID`. §3 says the whole exam should be invalid.
- *Fix:* Add `exam(submissions, judgeArms)`, define a closed arm-status enum, and specify the reader-to-arm status mapping.
- *Test:* A two-submission vector expecting all entries to be `EXAM_INVALID` with null ranks.

**B5 (Medium): The snapshot rule contradicts itself.**
- *Where:* §2 says "most recent allowed release". §6 and `snapshot` use "freshest observed".
- *Counterexample:* Frame A (observed 9, released 10) and frame B (observed 5, released 11), evaluated at t=11. §2 selects B; the code selects A. The tie-break also uses internal `seq`, which §3 says to strip.
- *Fix:* Choose freshest observed, then break ties by (release, source id, source sequence).
- *Test:* A data vector for exactly this case.

**B6 (Medium, P1): The tests are not portable.**
- *Where:* `independent_readback.py` (hardcoded `D:/CPS/.../evaluation-profile-v0.2`); `run-conformance.mjs`.
- *Problem:* About 20 normative checks exist only as inline JS. These include pins, the header, `robotPair`, `snapshot`, the alias test and lineage-alias. The readback covers only identities and water totals. The catalog has no schema.
- *Fix:* Move these checks into `acceptance-vectors.json`, publish a catalog schema, and make the readback take its path as an argument.
- *Test:* The readback reproduces every vector kind.

**B7 (Medium): Calibration lineage accepts unknown roots.**
- *Where:* `link` SPLIT_LEAK; schema `defense`.
- *Counterexample:* `/datasets/water.dev_clean@0.2.1/roots/0 = "water.unregistered@0.2.1"` makes `link` return `[]`. §3 says unverifiable ancestry must be rejected. Training sources also have no schema field at all.
- *Fix:* Add an `UNVERIFIED_LINEAGE` code. Bind a training-lineage manifest under the submission lock.
- *Test:* A patch vector for the unregistered root.

**B8 (Medium): The reference-arm health input is missing.**
- *Where:* §2 ("deficit in the reference arm requires explicit treatment"); `alarms` input.
- *Counterexample:* A reference arm has an organic deficit over [100,200). A correct alarm there counts as a false start.
- *Fix:* Add per-arm health spans that are independent of the case events.
- *Test:* A reference-deficit vector.

**Low**
- `publicExam` never reads the scenario or locks. Likewise, `project` filters before numbering, so a projection compared against its own filtered input is trivially equal. Both secrecy tests therefore pass vacuously. Mutate the inputs that are actually read, such as `end_tick`, and test cadence.
- `alarms` assumes events are sorted and non-overlapping. `robot` takes the first receipt in input order. Neither validates ordering.
- `schema_version` is not in any preimage, and the tag stayed `plantarena/0.2` across a semantic change. The DESIGN title still reads 0.2.0.

## Expected fixture limits (not defects)

These are acceptable limits of the design fixtures:
- empty or illustrative locks
- a boolean support proof
- a scalar ledger
- self-generated pins
- an ASCII-only readback
- a single outlet
- no physical evidence

## Freeze now

- The schema shape and the patch vectors.
- `decide` and the opportunity rule.
- Merge, occupancy and late-start handling.
- Water binning and onset.
- The robot single-arm reader.
- Exact rational eligibility and competition ranking.
- The family, observation, physical, defense, pair and run formulas, restricted to the ASCII/I-JSON domain.
- The ledger semantics.

## Requires follow-up before any sealed exam or second-implementation claim

B1–B8.

## Local prototyping

**Prototyping can proceed safely** as a development exercise under these conditions:
- trusted built-in detectors only
- synthetic or development families only
- no sealed suite
- `admitExam` not treated as authorization

Decide the B3 rule before scoring V2's delayed-depletion fixture, because that fixture exercises exactly the undefined case.