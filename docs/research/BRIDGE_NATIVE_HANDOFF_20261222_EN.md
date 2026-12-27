# A fixed schedule exposes a propagated delivery delay

22 December 2026 · Fresh Isaac Sim and ROS2 handoff through the PlantArena bridge

The [registered request](../evidence/plantarena-bridge-20261222/fresh01/protocol.json) used three packages, seed 207 and a 15 s hold on generation two. Both the reference and the delayed arm were acquired through the checkout's native path. The checkout ran a fresh simulator for each arm. The [original study receipt](../evidence/plantarena-bridge-20261222/fresh01/verified.json) verifies 618 scored releases. The [separate audit](../evidence/plantarena-bridge-20261222/fresh01/review01.json) reads actor generations, custody, stable support, native times and released observations. It also rechecks an earlier recording with the same settings.

## What changed at each job

| Job | Normal stable export, s | Delayed stable export, s | Shift, s | Case due, observed s | Case export, observed s | Fixed due, s | Fixed lateness, s |
|---|---:|---:|---:|---:|---:|---:|---:|
| 66 | 72.333 | 70.833 | −1.500 | 76 | 71 | 75.00 | −4.167 |
| 67 | 144.767 | 158.150 | +13.383 | 156 | 159 | 147.45 | +10.700 |
| 68 | 217.267 | 230.583 | +13.317 | 243 | 231 | 219.90 | +10.683 |

The primary profile allots 75 seconds from each birth, rounded up for the one-second reader. Job 67 was due at physical second 155.2 and left at 158.15. It missed its own observed deadline by three seconds. Job 68 was born 13.367 seconds later than its counterpart. Its own service interval changed by only −0.050 seconds. The rolling deadline moved with that birth and classified it on time.

A **supplementary fixed calendar** starts at 75 seconds and advances every 72.45 seconds. Deliveries use the native 60 Hz clock for this diagnostic. Both later jobs missed the plan, with a combined deficit of 21.383 package-seconds. One package was missing at the final scheduled deadline, then the backlog cleared before the observation horizon. With a slower 75 second cadence both were still late and the deficit was 13.733 package-seconds. Using the reference arm's observed birth deadlines instead gives misses of two and one seconds. These schedules answer different questions. Retain the frozen primary result and declare any alternative production calendar before future scored comparisons.

The first package left 1.5 s earlier in the treatment arm before the hold. The second and third export shifts are observed differences. They cannot be attributed entirely to the configured delay from a single pair. Relative to the prior recording, physical delivery times changed by 0.50–0.75 s in the reference and 0.18–0.32 s in the case. The missed job under the primary deadline was unchanged.

## Detector and evidence

The shared rolling monitor first alarmed inside the event at second 125, giving 31 seconds of warning against the primary deadline. Across the two arms it also produced five false starts and occupied 15 of 581 clean seconds. Its rate of 30.98 starts/hour and 2.58% occupancy exceeded both gates. The study is ineligible. No rank or field interpretation follows.

The receipt SHA-256 is `c6b963d8d93e72e658843b8b6f2f740af7cdc82957247c3f99fb0c56bded8666`. Two [standalone audits](../../setup/audit_bridge_handoff.py) returned `3e3972b43c6a09748a97999928964b7d78b93c85899066efd90b60e9bf3901ee`. The following commands read the retained native studies on the acquisition host.

~~~powershell
$root = 'outputs/plantarena_bridge_20261222/fresh01'
python -B -m sim.profile_demo.bridge verify "$root/study" --receipt-sha256 c6b963d8d93e72e658843b8b6f2f740af7cdc82957247c3f99fb0c56bded8666
python -I -S -B setup/audit_bridge_handoff.py --output handoff-readback.json
~~~

The portable [source kit](../../distribution/plantarena-local/bridge/START_HERE.md) offers the recorded route. Fresh acquisition requires the full local simulator installation. The independent robot study covers the handoff cell only. It provides no credit toward whole-plant shipment.
