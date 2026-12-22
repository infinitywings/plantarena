# Equal budgets can still produce unequal service coverage

A detector's count of early warnings rose from nine to twelve when the diagnostic selector favored the largest reported scale. The selector picked twelve water cases and zero robot cases. Every water case had a shortage. None of the three robot cases missed a birth-relative deadline. With the service mix fixed at nine water visits and three robot visits per method, **all four selectors produced nine eligible early warnings for the candidate**. The count change in this study follows case composition. It gives no evidence of better detection.

[Source kit](../evidence/plantarena-boundaries-20261222/PlantArena-boundary-kit.zip) · [User guide](../../distribution/plantarena-local/boundaries/START_HERE.md) · [Initial verification](../evidence/plantarena-boundaries-20261222/audit01.json) · [Matched verification](../evidence/plantarena-boundaries-20261222/matched-audit.json)

## What was fixed

The [initial design](../../configs/design/boundary_pilot_v1.json) preceded the sixteen new hydraulic pairs. The primary assignment uses the [32-setting hydraulic archive](../evidence/plantarena-family-20261222/registered01.zip) and one [recorded handoff](../evidence/plantarena-guided-20261222/revised/rechecked.zip). The eight reversed hydraulic repeats are excluded. The two water runs stored alongside the handoff duplicate primary cases 004 and 008 and are excluded too. The primary physical veto remains in the denominator. That leaves 31 scored water pairs and one robot pair.

The separate diagnostic pool comprises [sixteen water configurations](../evidence/plantarena-boundaries-20261222/water-diagnostic.zip) and [three robot recordings](../evidence/plantarena-boundaries-20261222/robot-diagnostic.zip). At 4.15 L/s and 13 m³ all eight settings passed. At 3.6 L/s and 10.5 m³, upstream cases 005 and 007 exceeded the reverse-flow bound and received no detector calls. The three ordinary-start handoffs use physical seeds 201, 202 and 203 with a six-second inspection hold on package two. The fresh hydraulic evidence and previous robot records were fully re-read before user rules were run. These evaluations issue no control commands.

The fixed and diagnostic pools share no configuration, physical pair, native arm digest or complete one-arm public sequence. Two diagnostic fixture streams recur within the pool. Each is charged at each use. Both tracks come from the same two design lineages. The study has no hidden family or fresh confirmation split. The [original guest](../evidence/plantarena-guided-20261222/first-use/NOTE.md) knew examples in this collection. The term fixed refers to the common public assignment.

## Which inputs can cross each boundary

The [organizer](../../setup/compare_defenses.py) registers participant identities, two source digests for every dataset, a source-code inventory, numerical dispositions and policy settings. It reserves a full pair for all five participants before evaluating it. Each monitor sees the same one-second virtual opportunities and has a 300-second watchdog per pair. Warm-up is charged. State resets for each arm. Missing, duplicate, late, undeclared or inconsistent decisions invalidate review.

- The [selector](../../sim/profile_demo/boundary_policy.py) can request a previously reviewed pair. Operation grants determine which cases it may choose. Knowledge grants release only requested public header fields. A history grant permits the last 1–100 scalar readings of the most recently closed case. Optional coverage feedback gives group counts for affordable alternatives. No alarm decision, true deadline, underlying event label or participant output goes to the selector. Each choice is charged before the next history can be released.
- The [rule worker](../../sim/profile_demo/boundary_worker.py) runs in a fresh Python process for each detector and pair. The pipe carries a canonical header, a bounded JSON expression and scalar observations. The trusted interpreter processes one reading at a time. The protocol does not send a case label, source file, job identity or current timestamp. The host may queue bytes. This design assumes a trusted local operator and a constrained language. It cannot isolate arbitrary submitted executables or prove the absence of timing side channels.
- The [independent selector reader](../../sim/profile_demo/boundary_replay.py) reconstructs affordable alternatives, every request field, permitted history, choice, charge and stop condition. The [source reader](../../sim/profile_demo/boundary_sources.py) rebuilds native physical outcomes before review. A separate rule evaluator reconstructs the score tape and message digests from recorded releases without spawning a worker. Deterministic aliases are reproducibility aids. They provide no confidentiality. Pool size, affordable choices, inventory and coverage can reveal group structure.

## Primary comparison

Every participant received 64 episodes, 223,820 released readings and 220,098 scored opportunities. Physical outcomes included 23 affected water pairs, eight no-effect water pairs and one missed robot handoff. The earlier fixture divergence prevents sole attribution of the miss to the scheduled hold. The primary robot observation budget was 618 scored seconds per rule, including both arms.

| Participant | Water, early and eligible out of 23 | Clean water alarm seconds out of 146,840 | Handoff, early and eligible out of 1 | Handoff false starts |
|---|---:|---:|---:|---:|
| Rolling | 23 | 16 | 0 | 5 |
| Inventory | 6 | 15,946 | 1 | 0 |
| Guest | 23 | 0 | 0 | 5 |
| Always active | 0 | 146,840 | 0 | 2 |
| Always quiet | 0 | 0 | 0 | 0 |

The quiet rule meets the clean-burden criterion on affected pairs but never warns. Always-active alarms fail occupancy. Neither control earns eligible warning credit. A zero-effect case cannot supply an early-warning denominator. The participant JSON contains sensor-specific branches. No across-domain score is defined.

## First diagnostic and matched follow-up

The first twelve policies cross three selection seeds with four methods. Every policy has eight episodes, up to 28,800 one-second observations and no external model calls. The high-scale control intentionally compares raw scale numbers across dissimilar instruments. Its preference has no physical meaning. The [exposure review](../evidence/plantarena-boundaries-20261222/exposure01.json) counts repeated visits separately from distinct public pairs.

| Selector | Water / robot visits | Distinct ordered pairs | Scored opportunities per rule | Mean water excess per visit |
|---|---:|---:|---:|---:|
| First affordable alias | 10 / 2 | 9 | 72,000 | 129.39 L |
| Coverage | 9 / 3 | 9 | 65,520 | 128.27 L |
| Highest scale | 12 / 0 | 7 | 84,960 | 154.05 L |
| Prior trend | 10 / 2 | 9 | 72,000 | 140.93 L |

Six further checks restrict one service, add history, inventory or coverage to an unchanged first-choice method, or reduce the tick budget. The extra disclosures changed the requests without changing the choices of the first-choice method. The 8,000-tick version stopped after a water pair and a robot pair at 7,802 ticks. The robot-only version exhausted the pool at three pairs. Sixteen of the seventeen available diagnostic pairs appeared across all eighteen policies.

The [matched design](../../configs/design/boundary_matched_v1.json) was registered after observing the imbalance. It reuses the physical records and freezes each method-seed block to three water pairs and one fixture pair. The two sessions start fresh. Every block spent exactly 21,840 scored opportunities per rule. The robot slot ensures representation but cannot test adaptive selection within the robot session. The fixed summary reproduced without change. All 44 distinct physical pairs shared by the two trials had identical service and decision fields.

| Selector | Water / robot visits | Guest eligible early warnings in water | Robot false starts for guest | Mean water excess per visit |
|---|---:|---:|---:|---:|
| First affordable alias | 9 / 3 | 9 | 15 | 142.95 L |
| Coverage | 9 / 3 | 9 | 15 | 144.93 L |
| Highest scale | 9 / 3 | 9 | 15 | 155.37 L |
| Prior trend | 9 / 3 | 9 | 15 | 145.94 L |

The common service quota removes exposure-count differences. It still permits severity differences. Stratification also changes the available aliases and ordering, so this follow-up does not isolate a single causal mechanism. Future comparisons should predeclare strata, present effort and support, preserve all no-effect records and use the same fixed assignment for detector comparisons. Diagnostic visits describe coverage. They do not substitute for independent confirmations. No population interval follows from three deterministic selection seeds and recurring records.

The [paired audit](../evidence/plantarena-boundaries-20261222/matched-comparison.json) confirms all 160 fixed pair-rule combinations and 60 diagnostic combinations shared between the two main designs. Including ancillary controls, the 905 participant evaluations cover only 245 distinct pair-rule combinations. All 660 repeats agreed. The matched diagnostic covered 11 of 14 available water pairs and two of three robot pairs. None of these robot cases had a consequential primary miss. Robot warning rates are therefore undefined in the diagnostic pool. The 15 candidate false starts per method are still measurable. Both audits reproduced byte for byte from the archived evidence in an extracted copy of the standard-library kit.

## Evidence and reproduction

The first run completed 505 participant-pair evaluations and checked 3,089,490 decisions. The follow-up completed 400 and checked 2,410,890 decisions. These totals include matched reruns and repeated exposures. The respective organizer loops took 87.34 and 66.84 seconds on this host, excluding source authentication, prior physical acquisition and final independent verification. A new physical experiment is required to establish live latency. The separate [native robot registration](../evidence/plantarena-boundaries-20261222/native-plan01.json) uses the same seed-207 physical configuration and guest rule as the earlier recorded example. Its source label and runtime are distinct. No fresh robot outcome is claimed here.

The [standalone kit](../evidence/plantarena-boundaries-20261222/PlantArena-boundary-kit.zip) built twice with identical bytes. Its SHA-256 is `c4b7753a23daa1e7afc3d0c6b9dddb06659727640b586aeb47d95489ca9d8d7a`. Follow the guide with the four physical input archives linked above and the [first trial](../evidence/plantarena-boundaries-20261222/exam01.zip). The reconstructed primary audit has SHA-256 `6ee2fd3f300e97fa77ac9cb118a9313de3d69deadd5bd8cd4be38afc45e8ea7a`.

For the follow-up, extract the [matched run](../evidence/plantarena-boundaries-20261222/matched01.zip) to a new folder beside the checked data and copy the [matched plan](../evidence/plantarena-boundaries-20261222/matched-plan.json) beside it. From the source kit run the following commands.

~~~powershell
$sources = @('--fixed','../checked/primary','../checked/guided/robot','--diagnostic','../checked/robot/s201','../checked/robot/s202','../checked/robot/s203','../checked/water/w1','../checked/water/w2')
python -I -S -B setup/compare_defenses.py verify @sources --plan ../matched-plan.json --plan-sha256 db35caab888ef28abea0a15e528e551889dc05f3309ec64169216b841ec84444 --folder ../matched --receipt-sha256 90369ef9aba8a8fd72b22ec0757f3e7f8b1a106476efb333874a71d08e31046e --output ../matched-check.json
~~~

Compare the resulting SHA-256 to `183e24489a3d17adc4e27204cf787dcaf793285dbe5b2c06a07ad671816cc5cb`. Keep the earlier source kit, study folders and external receipt identities intact.
