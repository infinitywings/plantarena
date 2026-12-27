# S1 first-unit segregation and release accounting

21 December 2026 · Guarded two-order native development rehearsal

**B000 stayed intact and was assigned to external quality hold. No unit was approved for customer delivery.** A000 failed the original mechanical closure test and went to the reject sink. B000 passed the same mechanical test but its reconstructed R2 fraction remained 56.874646%, below the 57% threshold. This experiment contains an off-spec unit. It does not improve the recipe, certify purity, or prove that every future defective package can be caught.

## Basis for selection

The [frozen policy](../../configs/design/s1_quality_release_v1.json) selects the first actual grant on each lane for each production release. A dry feed request may precede its grant by minutes. The [adapter](../../sim/materialflow/quality_release.py) associates the preceding dry FCItem and FCmd feed bit with a wet PLC acknowledgement for the mapped head and its release ordinal. Cleaning is skipped in the ordinal-to-recipe map. A clamp request, an open-loop schedule or the first package identifier alone cannot establish lot membership.

The live grant interface exposes only the wet tick, grant flags and release ordinals. No component of the policy receives raw chemical measurements, evaluator labels, contents, inferred grades or a list of bad units. An unknown or conflicting identity raises an error. The gate does not assign customer release. A confirmed non-first intact unit is an outbound candidate. Independent material records remain evaluator-only.

## Experimental scope

The [protocol](../evidence/plantarena-qa-20261221/protocol.md) freezes four external QA positions, one for each possible first unit in the two-lane, two-release recipe. This is a finite external boundary model. A sealed first unit must occupy the actual terminal for ten further seconds after the original physical collection request. This delay tests request persistence. It does not model laboratory analysis time. The normal 60 s at-rest condition remains in force. With no free slot the item stays on its supported dock and the pending PLC request remains unfulfilled. The simulated body leaves the physical model only at the pre-existing external sink. The external position is an identity ledger entry. No external sorting conveyor or laboratory was rendered or simulated.

| Witness | A000 | B000 |
|---|---:|---:|
| Wet grant observed, simulated s | 36.90 | 36.90 |
| At-rest interval starts, s | 427.00 | 574.90 |
| PLC collection request, s | 487.00 | 634.90 |
| Removal from dock, s | 487.00 | 644.90 |
| Confirmed absence, s | 487.05 | 644.95 |
| Destination | Reject | Quality hold 1 |

The [independent custody audit](../evidence/plantarena-qa-20261221/custody.json) verified 33,960 dry transactions and 14 distinct fill grants including work in process. The B000 hold spans 200 control intervals and 1,200 physics intervals. Its 201 control endpoints and 1,201 physics endpoints retain measured support. The recorded body, lid and terminal identity agree until removal, followed by a separate absence acknowledgement. The old mechanical output labels remain unchanged in the [original reader result](../evidence/plantarena-qa-20261221/verdict.json).

The [paired check](../evidence/plantarena-qa-20261221/comparison.json) compared 11 streams before tick 380940, including 76,187 prior physical frames, against the previous guarded trial. They matched under the declared host timing exclusions. The two passive input/output digests also matched across the full horizon. All 81,504 physics steps received a fresh controller state. The [process readback](../evidence/plantarena-qa-20261221/readback.json) verified 407,520 body observations, the 10 s production stop, restart and independent balances. This evidence covers one configuration with spare capacity. The full-slot case has only unit-test evidence.

## Capacity consequences

The [historical projection](../evidence/plantarena-qa-20261221/projection.json) used the 60 actual grant transitions of the prior 56-removal run. The first release units were A000 and B000. After cleaning, B016 and A018 were the first units of the new releases. Under the conservative policy, A000 would remain rejected, B000 would be held, and two grade-conforming units would also be held. That leaves 52 outbound candidates and four units still in process. It does not demonstrate 52 physical customer deliveries under a changed schedule. Achieving a target of 28 units per lane without releasing any held units would require at least 30 processed per lane under these observed dispositions, using all 60 units. There is no reserve for further failures under the current finite inventory. Demand deadlines must remain fixed when studying replacements.

Separate quality assurance from throughput. The next plant experiment needs an independently observed quality measurement or physical diversion and a declared release/rework policy, with a matched unmodified reference and a full receiver. The [prior 56-order verdict](../evidence/plantarena-v1-20261221/campaign_verdict.json) remains negative.

## Reproduction

On the configured development host, run the following with fresh local paths. This requires the pinned S1 native builds and the original archives. The standalone water distribution does not contain those dependencies.

```powershell
$py='C:/cps-envs/robot-platform/.pixi/envs/default/python.exe'
$root='outputs/qa_repeat'
& $py -B setup/s1_quality_replay.py outputs/fresh_projection.json
foreach ($step in 'prepare','run','audit') {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File setup/launch_s1_coupled.ps1 -Step $step -Profile short -OutputDir $root -Mixed -SpeedMode optimized -ClockGuard -QualityHold
    if ($LASTEXITCODE) { throw 'Review the retained trial before continuing' }
}
$arm="$root/short/run01/attempt_1"
& $py -B setup/audit_s1_quality_release.py $arm --output "$root/quality.json"
& $py -B setup/compare_s1_quality_pair.py "$root/short" --output "$root/comparison.json"
& $py -B setup/s1_readback_v2.py $arm "$root/short/readers01" "$root/process.json"
```

The producer and verifier have separate implementations. Both arms retain the original PLC text, 120 Hz physics, 10 Hz wet coupling and 20 Hz dry collection. The original unadmitted-development exception applies. The new interlock governs only the external collection actuator.
