# First robot handoff and closure inspection

21 December 2026 · plant01 · Fixed diagnostic windows

**The A000 package passed its candidate fill checks and failed the closure inspection.** This was the declared weak closure. Liquid composition, closure retention and disposition are independent outcomes. The [first package record](S1_COLLECTOR_PLANT_20261221_EN.md) preserves the separate negative velocity result for the startup carriage.

![Recorded Isaac stage with the robot carrying the first package, the conveyor lanes and the two wet lines](../evidence/plantarena-controller-20261221/plant01/000095.png)

Isaac capture 000095, nominally 190.1 s after join. The physical evidence for the transfer is the force, pose and clock history. The camera is a visual reference. The screenshot SHA-256 is `e6bc804b485c62874a2994952edb42ae1d2a5d2dfcf64b61d4be4cb7f20556bf`.

## Identity through the pick

The [handoff reader](../../setup/review_plant_handoff.py) checked 24,360 consecutive 120 Hz steps against the external ROS2 observer, the joint trajectory controller output, before and after targets, Isaac joint positions, the dry controller state and the physics witness. The peak joint target discrepancy was 1.19 × 10⁻⁷ rad against 10⁻⁶ rad. It saw 995 extra clock-only publications at 102 expected camera steps. Each corresponded to an existing frame file. No duplicate physical step or controller update was credited. A closed recording manifest remains necessary for final image verification.

The measured shell and liquid together weighed 1.118583 kg, with a peak mass error of 2.31 × 10⁻⁸ kg. The lid is a separate body. The largest step in the package trajectory during the transfer was 1.566 mm. Its measured Y position changed from −349.67 mm to +250.33 mm. Its center rose from 840.00 mm to 985.02 mm. Support changed before the controller reassigned custody.

| First or last observation | Frame | Time after join |
| --- | ---: | ---: |
| Last qualifying conveyor support | 21,435 | 178.625 s |
| Both jaws support the lifted package | 21,436 | 178.633 s |
| Physical observer labels the transfer in transit | 21,553 | 179.608 s |
| Physical observer assigns robot custody | 22,205 | 185.042 s |
| Q502 first supports the package | 23,827 | 198.558 s |
| Neither jaw contacts the package | 24,070 | 200.583 s |
| Q502 receives custody | 24,222 | 201.850 s |

The two jaws each supplied positive vertical contact force throughout 2,391 consecutive steps with no deck support. The smallest contribution from one jaw was 4.845 N. The Q502 table supported the next 396 steps through receipt, at a minimum of 10.284 N. The [second handoff readback](../evidence/plantarena-controller-20261221/plant01/hand02.json) includes the initial lift before the observer's transit label. The local first readback started counting at the transit label and omitted those 117 steps.

## Independent closure result

[Geometry and force review](../evidence/plantarena-controller-20261221/plant01/proof01.json) uses the clamped body pose and lid pose at frame 25,806 as baseline. At each subsequent proof scan the reader transformed the lid center to body coordinates and the four rim corners into lid coordinates. It checked table support, both hook force arrays and the observed lid identity LA000. At frame 27,660 the center had shifted 0.1455 mm. One 50 ms scan later the shift reached 0.6343 mm and the largest gap reached 0.6344 mm. Each exceeded the frozen 0.5 mm limit. The body shifted 0.000133 mm and was still supported by 10.832 N. The measured hook force was 0.138 N at rejection. This is early separation, without a successful 2 N proof hold.

The [pre-stop QA cross-check](../evidence/plantarena-controller-20261221/plant01/qa2100.json) verifies only the first 2,100 wet intervals. It leaves completion false. Neither a lid separation nor a simulated destination transfer is a customer shipment. The development policy still routes A000 to rejection and B000 to QA hold. The final dock, stop, restart and full-record reviews are separate.

## Rerun on the host

The acquisition directory remains immutable. Choose fresh output names outside it.

```powershell
$py = 'C:/cps-envs/robot-platform/.pixi/envs/default/python.exe'
$r = 'outputs/plantarena_plc_20261221/plant01'
$a = "$r/short/run01/attempt_1"
& $py -I -S -B setup/review_plant_handoff.py $a --frames 24360 --item A000 --output "$r/handoff_recheck.json"
& $py -I -S -B setup/review_plant_proof.py $a --frames 27666 --item A000 --output "$r/proof_recheck.json"
& $py -I -S -B setup/audit_collector_qa.py $a --prefix 2100 --output "$r/qa_recheck.json"
```
