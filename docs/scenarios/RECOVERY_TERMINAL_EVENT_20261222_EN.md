# Registered terminal event check

22 December 2026 · Before a new 1,200 second run · Local simulation

The [first 1,200 s attempt](../evidence/plantarena-recovery-20261222/joint/live03/rejected.json) failed its phase endpoint requirement. Its solver recorded phase scans 0 to 5,999. The last physical observer step ended exactly at 1,200 s. Repeated addition of the 0.2 s sample period in binary64 places event 6,000 at 1,200.0000000001357 s. The maximum difference between this prediction and the 6,000 recorded scan times was 4.55 × 10⁻¹³ s. The preceding three 200 ms events were published after their nominal grid points on the way to the next physical observation. Closing the stream without a subsequent request omitted the final event.

## Single change for the repeat

Keep the same binary, latch, payload, recipe, source materials, control periods, integer cycle policy, horizon and public observations. Keep the first real zero publication. Once the last wet observation has been delivered and all command receipts verified, allow at most one native event-only request if the scheduled phase scan falls strictly after the final grid point by more than 10⁻¹² s and no more than the native clock tolerance of 10⁻⁸ s. Predict it only from the declared period and number of scans. No plant observation may choose the number of requests.

The only admissible return is that predicted event within 10⁻¹² s. Also require the native timestamp within 10⁻⁸ s of the last public sample, no further controller write, unchanged applied commands, and the same consumed epoch. Retain its actual time. A subsequent wet interval, a different transaction, a missing scan, an unconfirmed command or a gap is a failure. The result has exactly 12,001 public rows including zero. The additional record is solely a raw terminal witness. It cannot be used to improve timing, score, delivered counts or inventory.

Require the original [physical and controller gates](../../configs/design/recovery_wet_control_v1.json), the original 6,001 distinct recovery scan indices, the shared measured heat and vapor witness, and an exact byte comparison against the original 12,001 physical observations. Preserve every failure. Require the same rule under any longer wet trial. Do not extrapolate the 1,200 s result to concentration yield or custody.
