# Shared heating during dual production and concentration

22 December 2026 · Closed 1,200 s component trial and matched failure

**The same hot circuit supplied both reactors and the evaporator for 506.8 seconds.** In 546.1 seconds of simultaneous evaporator and reactor heating, the solver also recorded 323.39 g of vapor transfer and 323.51 g of condenser liquid gain including extraction. The independent [full readback](../evidence/plantarena-recovery-20261222/joint/live04/review.json) passed this stage. Both lines remained in heating at the end. The result cannot establish sustained output, packaging or recovery into S102.

## What changed during the run

The [registered wet controller](../../configs/design/recovery_wet_control_v1.json) runs the existing two recipes on one solver clock. B switches to heating at 653.8 s and A at 693.1 s. The first interval with both endpoints above the flow threshold begins at 653.9 s on B and 693.2 s on A. The hot reservoir reached a minimum of 341.013 K at 979.4 s. The shared supply was actively circulating. An observed temperature change during this trial cannot be attributed exclusively to evaporator demand without a separate matched no-load run.

| Positive shared duty | Measured intervals at 100 ms | Integrated heat in qualifying intervals |
|---|---:|---:|
| Evaporator and A | 5,068 | 2.24443 MJ to A |
| Evaporator and B | 5,461 | 2.21947 MJ to B |
| Evaporator and at least one reactor | 5,461 | 0.74688 MJ to E300 |
| Both reactors and E300 | 5,068 | Counted once in the union |

The [independent thermal reader](../../setup/review_recovery_heat.py) checks both branch-end flow readings above 1 g/s and an increase above 0.1 mJ on each heat meter over the same interval. Positive increments cannot be inferred from the sign of an accumulated meter. It also checks negative heat transfer at the condenser, positive transferred vapor and positive liquid gain including actual condensate withdrawals. The liquid and steam measurements differ because the condenser contains vapor as well as liquid. At the endpoint 562.42 g had crossed the steam valve and 476.80 g had entered the separate condensate receiver.

Mass, chemical marker and whole-system energy residuals peaked at 1.22 × 10⁻⁷ kg, 3.07 × 10⁻¹⁵ kg and 1.84091 J. The original limits remain 10⁻⁶ kg, 10⁻¹¹ kg and 2 J. Energy is close to the limit. Retain that margin when judging longer evidence.

## One raw event at the edge of the horizon

The [first attempt](../evidence/plantarena-recovery-20261222/joint/live03/rejected.json) ended at 1,200 s with all physical grid observations, 23 applied payload changes and a positive thermal witness. The last recorded recovery scan was 5,999. Its missing endpoint invalidated the full phase review. The [follow-up protocol](RECOVERY_TERMINAL_EVENT_20261222_EN.md) bound the next trigger using only the original scan period and integer count. Both the prior data and the original reader remain available.

| Measurement | First attempt | Registered repeat |
|---|---:|---:|
| Public observations | 12,001 | 12,001 |
| Raw solver rows | 24,004 | 24,006 |
| Native low-level returns | 17,962 | 17,963 |
| Distinct 200 ms scans including zero | 6,000 | 6,001 |
| Wall time | 1,527.66 s | 1,322.49 s |
| Endpoint credit | Failed | Passed |

The [observed event](../evidence/plantarena-recovery-20261222/joint/live04/terminal.json) was at 1,200.0000000001357 s, exactly the predicted binary64 time. The extra low-level return was recorded without another controller call or scored observation. The full 12,001-row instrument file, recipe histories and progress records matched the original hashes. No wall-clock acceleration is inferred.

## Inspect and reproduce the two histories

The [archive](../evidence/plantarena-recovery-20261222/joint/shared.zip) preserves both solver files using their common prefix, the earlier last row and the new event tail. The [checkout reader](../../setup/replay_shared_heat.py) verifies each original receipt before reconstructing heat use, phase clocks, plant balances and commanded inputs. It requires a Python 3.12 installation with standard ZIP/LZMA support. Run from the repository root.

~~~powershell
python -I -S -B setup/replay_shared_heat.py
~~~

The [saved checkout review](../evidence/plantarena-recovery-20261222/joint/live04/checkout_review.json) can be compared with a fresh result. The complete low-level owner journal and compiled simulation remain separate acquisition-host records. Their reader command is below.

~~~powershell
python -I -S -B setup/audit_recovered_plant.py live04 --receipt 97410a136cb2a99ce86e4b8ce29185ec451997c3e6f3e48e025f63dc6f5e8b3a
~~~

## Next registered scope

The [finite stand protocol](../../configs/design/recovery_stand_protocol_v1.json) requires a separate 11,500 s trial using measured control feedback. The [production registration](../evidence/plantarena-recovery-20261222/joint/live05/registration.json) binds its immediate prerequisite to the closed repeat. It keeps both water/stock recipe sequences, the scheduled second charges, three rinse drains per line, the two phase origins, measured closing tails, 38 product slots per line and a separate first B diversion. No new order can be credited on the strength of a completed state alone. Earlier material in the receiver, rejected liquid and late intake must remain visible. The first 1,200 s must agree byte for byte with the original controls. This stage still uses liquid collection stands. Dry package motion, physical closure, robot custody and the 56-order production criteria need their own evidence.
