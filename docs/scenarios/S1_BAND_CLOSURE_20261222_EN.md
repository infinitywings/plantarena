# Coupled endpoint damping through restart and receiving

22 December 2026 · S1 commissioning · One closed matched pair

**The registered actuator passed the two-order component test.** The [full comparison](../evidence/plantarena-band-20261222/closed01/report.json) checked the [preregistered criteria](S1_BAND_PLAN_20261222_EN.md) through 679.2 seconds. The original stationary integration failure is still present in the control. Neither trial establishes whole-plant qualification or a customer shipment.

## Mechanical result

The two [original position and velocity streams](../evidence/plantarena-band-20261222/closed01/motion.zip) include the initial state and 81,504 physical steps apiece. The controller target at each frame was identical. The candidate suppresses spring force at a stationary goal only inside a 10 µm band. It continues damping. The position, reported speed and force at every step remain part of the record.

| Absolute integration error at window end | Point control | Endpoint damping |
|---|---:|---:|
| Outbound, 240 steps | 0.00724 mm | 0.01381 mm |
| Seated fill hold, 1,800 steps | 0.77311 mm | Below 10⁻¹⁴ mm |
| Return, 360 steps | 0.06068 mm | 0.01420 mm |
| Drain, 1,140 steps | 1.23908 mm | Below 10⁻¹⁴ mm |
| Cleared and parked, 77,952 steps | **84.72667 mm** | **Below 10⁻¹⁴ mm** |

Each entry uses the larger endpoint discrepancy of the two integration rules. The [independent calculation](../evidence/plantarena-band-20261222/closed01/exact.json) also checks every prefix. With point actuation the first breach was frame 5,393. Reported Y velocity remained −0.000130429 m/s for the entire parked interval, even though the position was constant. With endpoint damping the final signed integral was approximately 9.99 × 10⁻²² m. Both final position changes were zero. The measured rail seats differed by 3.815 µm. The slightly larger outbound error is retained.

The [force audit](../evidence/plantarena-band-20261222/closed01/force.json) checked 245 mass updates, 175 and 252 free-motion increments on the two legs, and 80,973 damping selections. No force reached the clamp. The largest measured free-motion residual was 3.32 × 10⁻⁷ N against the 0.001 N limit. Peak speed discrepancy was 0.0002245 m/s against 0.005 m/s. Peak stationary error was 9.06 µm. This is one numerical model and one duty cycle.

## What remained the same

- Each dry input, output and command stream matched for 33,960 entries. Both controller directions, commands, product endpoints and package stations matched for 6,792 wet intervals each. Every rail target and all 81,504 robot commands matched. There were no extra, missing or unconfirmed entries. Peak controller evidence wait increased from 18.24 to 82.14 ms. The camera steps had 3,256 versus 3,260 extra clock publications. Neither difference added a physical step.
- The [wet and packaging reader](../evidence/plantarena-band-20261222/closed01/physical.json) reconstructed 36,111 wet endpoints and 1,011,052 applied values. Maximum absolute residuals were 2.76 × 10⁻⁸ kg mass, 1.09 × 10⁻¹³ kg marker, 0.464 J energy and zero utility water drift.
- The [shutdown record](../evidence/plantarena-band-20261222/closed01/stop.json) retained the 400.00 s stop request, STOPPED at 668.05 s, 200 quiet dry and 100 quiet wet observations, a 678.05 s resume request and RUN at 678.15 s. PLC replay took 715.47 wall seconds with the simulation clock fixed. It restored 33,430 dry and 36,003 wet images, including the 6,686 collector observations, with zero mismatches and no physical event replay. Both runtimes exited normally. Repeated logging socket errors remained in the local originals.
- Both [pickup A](../evidence/plantarena-band-20261222/closed01/hand02.json) and [pickup B](../evidence/plantarena-band-20261222/closed01/handB01.json) have measured source, jaw and inspection-table support. The [weak lid](../evidence/plantarena-band-20261222/closed01/proof01.json) failed. A000 was received in rejection at 486.95 s. The [other lid](../evidence/plantarena-band-20261222/closed01/proofB01.json) passed mechanical inspection. B000 reached QA slot 1 at 645.00 s. The two destination tracks and their support records matched the control exactly.

## Count the products once

The [controller and QA ledger](../evidence/plantarena-band-20261222/closed01/qa.json) has seven completions at each head. One on B belongs to the 255.742 g priming draw. Only thirteen physical package grants were issued. The [package ledger](../evidence/plantarena-band-20261222/closed01/product.json) accounts for 13.064066 kg, two mechanical exits and 11 units in process carrying 11.051908 kg. GOOD on B describes routing to QA. The measured stock share of 58.93035% is a simulated evaluator value. No assay was performed and neither unit was released.

## Reproduce the finding

From the checkout with Python 3.11 or later, run the [independent reader](../../setup/check_recorded_carriage.py). It verifies both original file hashes and uses integer sums at a common binary scale for the two integral rules. It credits only the measured carriage motion, including the failing control.

~~~powershell
python -I -S -B setup/check_recorded_carriage.py
~~~

For the wider [closure comparison](../../setup/review_band_campaign.py), use the original point and band raw acquisition directories on the research host, the registered source snapshots, the robot environment and a fresh destination. The motion archive alone cannot attest to the rest of the factory.

~~~powershell
& 'C:/cps-envs/robot-platform/.pixi/envs/default/python.exe' -I -B setup/review_band_campaign.py --closed --output outputs/plantarena_plc_20261221/plant03/closed_repeat
~~~

The result retains the historical failed parked check. The passing component is eligible for further development under a separately registered build. Production substitution, sustained capacity, repeatability across workloads, complete recovery routing and the [long-run guard](../research/PHASE_REUSE_AUDIT_20261222_EN.md) remain open. No proof extends past 679.2 seconds.
