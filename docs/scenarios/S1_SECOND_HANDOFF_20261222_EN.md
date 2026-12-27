# Second package and the planned stop

22 December 2026 · Fixed observation window through 400 simulated seconds

The baseline and the force-driven rail run both transferred B000 from the lane B pickup to Q502. Both reached the same lid decision before the planned stop. The checks end at stop issue. They give no credit for a later restart, customer shipment, controller recovery or whole-plant qualification.

| Observed transition | Frame at 120 Hz | Time in s |
|---|---:|---:|
| First lift from source support | 40,541 | 337.842 |
| First measured destination support | 42,931 | 357.758 |
| No remaining jaw contact | 43,173 | 359.775 |
| Q502 takes ownership | 43,326 | 361.050 |
| Contact proof passes | 47,076 | 392.300 |
| Stop requested | 48,000 | 400.000 |

The [handoff comparison](../evidence/plantarena-checked-20261222/railprefix/handoff01.json) tracks a shell and liquid mass of 1.117696 kg with a maximum mass error of 1.48 × 10⁻⁸ kg. Minimum measured vertical support was 4.465 N per jaw and 10.371 N at the destination during the checked intervals. Contact, release and ownership are different observations. A change of logical owner alone cannot verify a transfer.

The [lid proof](../evidence/plantarena-checked-20261222/railprefix/feedback01.json) reproduces both runs through the same 47,076-frame Q502 prefix. All 121 measured pull endpoints lie between 1.853912 and 2.024294 N. Maximum gap was 49.628 µm. Relative motion stayed within 41.246 µm. Differencing the recorded axis poses yields a peak encoder speed of 0.3004 mm/s. All 21 controller observations met the hold criterion. Substituting raw solver velocities gives a peak of 9.7586 mm/s and zero qualifying scans. The discrepancy remains part of the physical evidence. Agreement at the controller cannot establish that a solver velocity is correct.

The [control comparison](../evidence/plantarena-checked-20261222/railprefix/command01.json) covers 48,000 physical frames, 20,000 dry scans, 33,317 wet transactions and the first eleven product grants. The two runs agree on the compared ROS2 commands, references, applied targets and handling transitions. Peak target error was 1.194 × 10⁻⁷ rad in each. Camera repeats differed, 1,884 versus 1,990. Image count is unsuitable as the production clock.

## Reproduction and limitations

The three reader copies are stored with the evidence. They were executed in outputs/plantarena_checked_20261222/railprefix, relative to the immutable plant01 and live plant02 acquisition folders under outputs/plantarena_plc_20261221. On the acquisition machine use a fresh sibling folder at the same depth, copy the three reader scripts there and invoke them in order. Each output must be new.

~~~powershell
python -B check.py handoff01 43440
python -B proof_feedback_only.py feedback01
python -B command_feedback.py 48000 command01
~~~

This is a bounded comparison. Retain the [prior travel and dwell evidence](S1_FORCE_STARTUP_20261222_EN.md) and [closed baseline](S1_V3_CLOSED_TRIAL_20261222_EN.md). The change to the rail is still subject to the separately registered long dwell control and full paired closeout.
