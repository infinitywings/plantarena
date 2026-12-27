# Production stop, controller restart and the parked carriage

22 December 2026 · Second two-order V3 rehearsal · PlantArena S1

**The controllers recovered and the two commissioned packages reached their destinations. The carriage still failed its parked-motion check.** The [closed study](../evidence/plantarena-bridge-20261222/plant02/closed01/report.json) comprises 11 readbacks. The [comparison to the joint drive](../evidence/plantarena-bridge-20261222/plant02/paired_closed01.json) found no differences in the nine prescribed streams or customer disposition. The test ends at 679.2 simulated seconds. It cannot qualify the 56-order production campaign.

## Why the plant took 268 seconds to stop

A stop request at 400 s blocked new admissions. Ten packages were already filled. The dry controller allowed in-process work to finish. The two wet lines had to complete existing cleaning steps. The [raw stop comparison](../evidence/plantarena-bridge-20261222/stop/cut_6792_v2.json) records the sequence.

| Time in s | Observed transition |
|---:|---|
| 400.00 | Stop requested, four inbound transfers and one outbound transfer active. |
| 473.95 | First transient dry clearance. Wet permission still absent. |
| 486.95 | A000 confirmed in rejection following its weak closure. |
| 499.60 | Wet line A entered hold. Line B continued the third cleaning cycle. |
| 569.85 | Dry mask stayed clear while wet work continued. |
| 634.95 | B000 requested collection with positive terminal support. |
| 645.00 | B000 reached QA slot 1 following the held request and a separate absence acknowledgement. |
| 668.00 | Wet line B entered hold. |
| 668.05 | The dry controller consumed wet consent and entered STOPPED. |
| 668.60 | The dry and wet controller journal was replayed to a fresh runtime. |
| 678.05 | Resume requested after the full ten-second hold. |
| 678.10 | Both wet lines began the next charge. |
| 678.15 | Both lines acknowledged and the controller returned to RUN. |

The stop took 268.05 seconds. Of 5,361 waiting scans, 2,419 had only the wet interlock outstanding. Dry work and wet work overlapped on the other 2,942 scans. During the hold, all 200 dry observations and 100 wet intervals remained quiet. Restart took 715.79 wall seconds while the simulation clock stayed fixed. The two owners agreed across 33,430 dry and 36,003 wet journal records with no mismatch and zero physical transfer events issued during replay.

The [original stop reader](../evidence/plantarena-bridge-20261222/stop/reader01.py) recorded the first permission only while the new state was still STOPPING. The successful transition therefore left that field null in the [first full readback](../evidence/plantarena-bridge-20261222/stop/cut_6792.json). The [corrected reader](../../setup/review_plant_stop_prefix.py) records input consumption before applying the state change. The sole change to each arm's measurements is the first wet consent tick, 400830. The count of waiting scans is unchanged.

## What was physically accounted for

The point run had 81,504 confirmed controller updates. Thirteen packages held 13.064066 kg in the fill ledger, with 255.742 g diverted into the startup collection path. The maximum absolute global residuals were 2.76 × 10⁻⁸ kg of mass, 1.09 × 10⁻¹³ kg of marker and 0.464 J of energy. The two completed inspections yielded one rejection and one QA hold. Eleven packages remained in process. An inspection pass supplies no chemical assay or customer release.

All 33,960 dry entries per compared stream, all 6,792 entries per wet or packaging stream and all 81,504 rail targets agreed. Travel integration errors fell to 0.00724 mm and 0.05992 mm in the new run. During 77,952 consecutive steps at home, displacement was zero. The integrated Y velocity implied −55.03 mm for the original joint and −84.73 mm for the sampled force. The force drive fails the additional 2 mm parked criterion.

## Separate mechanical control

The [isolated experiment](../evidence/plantarena-bridge-20261222/dwell01/review.json) matched the plant's first 3,720 Y position and velocity endpoints. With 245 matched liquid updates, a 20 g heel and 120 seconds after clearance, the point arm reproduced the failure at frame 5,393 and reached 15.65 mm of discrepancy. Suppressing the spring term only at repeated seated targets within 10 µm retained passive damping. Its maximum cumulative discrepancy was below 10⁻²⁰ m. All 14,400 velocity observations remained unmodified and nonzero. Movement, impulse and freeboard criteria passed in both isolated arms. The [quantization analysis](S1_RAIL_QUANTIZATION_20261222_EN.md) explains why the observed pose can remain fixed despite the reported speed.

The [registered coupled comparison](S1_BAND_PLAN_20261222_EN.md) now tests the same law in the full scene. The [new manifest](../evidence/plantarena-bridge-20261222/band_preflight.json) pins 128 inputs. No earlier parked failure has been relabeled.

## Reproduction

Run on the acquisition machine with the original evidence. The first command requires a fresh filename inside the stop study directory. The second checks both original preflight snapshots and the prior control verdict.

~~~powershell
$py = 'C:/cps-envs/robot-platform/.pixi/envs/default/python.exe'
& $py -I -S -B setup/review_plant_stop_prefix.py --intervals 6792 --output outputs/plantarena_bridge_20261222/stop/alternate6792.json
& $py -I -B setup/review_band_campaign.py --preflight
~~~

The second command checks the registration only. The full comparison must use the closed series and all physical, process and timing records.
