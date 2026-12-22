# S1 two-order closure with the physical collector

22 December 2026 · plant01 · Single native development run

**The two-order cycle closed, with a failed carriage velocity check.** The [combined readback](../evidence/plantarena-controller-20261221/plant01/closed01/report.json) verifies the recorded outcomes and explicitly withholds physical qualification. One commissioned package entered rejection, the other entered a QA hold. Neither was released to a customer. The original [56-order result](../evidence/plantarena-v1-20261221/campaign_verdict.json) remains negative.

![A000 in transit to Q502 at 190.1 s after wet join](../evidence/plantarena-controller-20261221/plant01/000095.png)

## Two paths through a common production cell

| Milestone, seconds after join | A000 | B000 |
| --- | ---: | ---: |
| First liquid | 36.900 | 66.400 |
| Exit from filling station | 85.200 | 115.500 |
| Physical lift from pick deck | 178.633 | 337.842 |
| Supported receipt by Q502 | 201.850 | 361.050 |
| Inspection decision | Reject at 230.550 | Pass at 392.300 |
| Supported crossing of receiving plane | 360.533 | 508.592 |
| End zone rest begins | 426.900 | 574.950 |
| First request for external collection | 486.900 | 634.950 |
| Mechanical removal | 486.900 | 644.950 |
| Absence confirmed and recorded | 486.950 | 645.000 |
| Destination | Reject | QA slot 1 |

The [first fill review](S1_COLLECTOR_PLANT_20261221_EN.md) measured 1.00652 kg at 28.394% stock fraction in A000 and 1.00564 kg at 58.930% in B000. Both reached the candidate liquid ranges. The intentionally weak A000 lid [separated](S1_FIRST_PICK_PROOF_20261221_EN.md) by 0.634 mm against a 0.5 mm limit. The [B000 proof](../evidence/plantarena-controller-20261221/plant01/proofB01.json) held for one second across 21 observations with 1.854–2.007 N hook pull. Its largest relative displacement was 0.041 mm. Closing an inspection does not establish a chemical assay. The [QA readback](../evidence/plantarena-controller-20261221/plant01/closed01/qa.json) recovered positive support at all 1,201 hold endpoints and the separate absence acknowledgement.

The [B handoff](../evidence/plantarena-controller-20261221/plant01/handB01.json) accounted for 2,390 steps of positive vertical contact from both jaws and 396 steps of table support before custody changed. The body retained its identity between the gripper and the fixture. A position-only transfer could not satisfy these checks.

## Why delivery time alone misses a cost

The prior two-order QA rehearsal started B000 at 36.9 s and confirmed receipt at 644.95 s. With physical priming, B000 started 29.5 s later yet receipt shifted only 0.05 s. A000 occupied the shared inspection and unloading path ahead of B000. Early B arrival did not imply immediate access to the robot. This is a possible explanation for the small change in receipt time, without a separate resource-isolation trial.

The [fixed cutoff comparison](../evidence/plantarena-controller-20261221/plant01/admission01.json) reveals an additional effect. B grant delays grew from 29.5 s for B000 to 30.0 s for B005. At the 400 s stop request, B006 was already inside the original line. In plant01 the same item remained supported at EXT_B, with no external B belt command from issue through 500 s. A006 and B005 were already in their respective inbound zones, allowing them to reach the fillers during stopping. At 500 s the original history had 14 starts and plant01 had 13. The [ordered dry replay](../evidence/plantarena-controller-20261221/plant01/dry5000.json) and [physical prefix](../evidence/plantarena-controller-20261221/plant01/review5000.json) use the same cutoff.

At closure there were 13 completed fills, 2 terminal receipts and 11 units in process carrying 11.052 kg. The [product ledger](../evidence/plantarena-controller-20261221/plant01/closed01/product.json) uses GOOD as the mechanical route for B000. Only the separate QA record resolves its actual destination. The comparison changes the physical startup operation and the timing of admissions. A single episode cannot estimate sustained capacity.

## Stop and restart

The PLC requested a stop at 400 s. The dry path completed prior work and the two wet lines acknowledged their protected states. The [held interval](../evidence/plantarena-controller-20261221/plant01/closed01/hold.json) began at 668.05 s. All 200 dry control samples and 100 wet samples across the ten-second hold were quiet, with no boundary movements or shipments. The cold controller restart at 668.6 s replayed 33,430 dry and 36,003 wet images including 6,686 collector observations. There were zero mismatches and no physical events were issued during replay. The wet native solver and physical world stayed open. Rebuilding the PLC took 721.29 s of wall time.

The resume request came at 678.05 s. Both wet lines logged a new charge plan at 678.10 s during resumption. RUN was observed at 678.15 s and the simulation ended at 679.20 s. The first attempt exited normally after about 128 minutes of wall time. Diagnostic logging errors remain archived. The two controller processes exited with code zero.

## Independent checks

- The [clock reader](../evidence/plantarena-controller-20261221/plant01/closed01/clock.json) recovered 81,504 robot updates and 340 original captures. It recognized 3,250 additional clock-only publications on those captured steps. Maximum joint target discrepancy was 1.19 × 10⁻⁷ rad, with a peak observer wait of 14.64 ms.
- The [physical reader](../evidence/plantarena-controller-20261221/plant01/closed01/physical.json) checked 36,111 solver endpoints, 1,011,052 applied command values and 407,520 body observations. Maximum absolute residuals were 2.76 × 10⁻⁸ kg of material, 1.09 × 10⁻¹³ kg of marker, 0.464 J of energy and zero utility water drift. The original global limits were 10⁻⁶ kg, 10⁻¹¹ kg, 2 J and 10⁻⁵ kg.
- The [dry twin](../evidence/plantarena-controller-20261221/plant01/closed01/twin.json) rechecked 33,960 ordered transactions. The observer, controller and mechanical reports do not substitute for the independently failed motion measurement.

The original rail's integration errors exceeded 2 mm on both legs. The [isolated control experiment](S1_INTEGRATED_FORCE_PLAN_20261222_EN.md) supports a separate matched trial of a sampled force. Only its full coupled outcome can justify replacing the existing actuator.

## Local reproduction

The first command needs the intact local plant01 acquisition and prior control archives. The second recomputes the short first-article evidence from the checkout alone. Use fresh paths.

```powershell
$py = 'C:/cps-envs/robot-platform/.pixi/envs/default/python.exe'
$d = 'outputs/plantarena_plc_20261221/plant01'
& $py -I -B setup/review_collector_campaign.py --output "$d/closed_repeat"
& $py -I -S -B setup/verify_plant_startup.py
```

Keep the isolated QA evidence, the acquisition with the velocity failure and later trials separate. The whole-plant gates and customer release remain open.
