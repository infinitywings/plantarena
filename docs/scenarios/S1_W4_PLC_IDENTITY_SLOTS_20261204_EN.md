# S1 W4: PLC identity slots (Amendment 1)

4 December 2026. Workstream W4 of the
[S1 prerequisites declaration](S1_PREREQUISITES_DECLARATION_20261203_EN.md), Amendment 1.
It follows the W1 precedent ([W1](S1_W1_PLC_PARITY_20261203_EN.md)). The dry-line PLC
(`plc/dry_line/*.st.in` → `DryLineControl.st`, and the plant programs that embed it) and its
twin `sim/materialflow/dry_plc.py` stop binding body identity to a fixed dense set. Every new
register word is appended, and every recorded identity must replay unchanged.

This section was written and committed before any implementation. Results follow at the end.

## Problem

The [W2 report](S1_W2_BOUNDARY_SUPPLY_20261203_EN.md) lists the fixed tables:
- `dry_plc.BODIES = 9`.
- The modulus in `CodeOf`/`IdxOf`: `IdxOf(1010)` reads A009 as index 10, which is B000.
- `Transport` masks are 32-bit, and per-item arrays hold 32 entries.
- `SLoc`/`OLoc`/`ORState` are 18 words each.
- Capper and filler records hold 16 entries and stop silently at the 17th. Weigher claims hold 16 and set `Overflow`.
- The transport's external entries and the outbound pending entries hold 32 each and are never retired.
- The cell's `Completed` array holds 4, and the order count comes from the manifest.
- `gen_dry_plc` refuses any `bodies_per_lane` other than 9.

`native_robot_cycle.py` therefore refuses container ingress under `plc_dry` and `plc_plant`.

## Design

### 1. Slot count: 64

The most bodies that can coexist in the topology is 49:
- **Zones hold one body each.** The transport starts a transfer only into a zone whose
  `Present` mask is empty (`Transport.Step`). The boundary supplier places a body only on a
  free infeed footprint (W2). The robot delivers only to an outbound entry that is free and
  unreserved (`Outbound.Message`, reasons 4 to 6).
- **The cell holds one body.** It is in the robot or on Q502, never both, because loading
  and unloading are sequential (`CellControl`).
- **Total:** 32 inbound zones + 16 outbound zones + 1 cell = 49.

The slot count is **64**, a margin of 15. It is also the width of `LWORD`, the widest IEC
bit string, so every zone mask stays one machine word in the PLC.

A body in transit between two zones still occupies only one slot. A slot is freed only
when its body has left the testbed, so a free slot never stands for a body still inside.

### 2. Binding and freeing

There is one slot table for the whole dry line, shared by the inbound and outbound
transports, the outbound receiving control and the cell glue.

`IdCode[1..64]` holds the current or last occupant's item code; 0 means the slot was never
bound. `IdBound` is an `LWORD` with one bit per slot.

- **Pre-placed bodies are bound at configuration.** Lane A takes A000 to A(n-1) in slots 1
  to n, then lane B takes B000 to B(n-1) in slots n+1 to 2n, where n is the plan's
  `bodies_per_lane`. With n = 9 this is exactly the old dense index. Every recorded word
  that carries an index (`OPdItem`, `OPItem`, `SPItem`, `OAItem`, `SAItem`) or is indexed
  by one (`ORState`, `OLoc`, `SLoc`, 1 to 18) therefore keeps its value.
- **Boundary entry (block S).** The new input word `IdBind[lane]` carries the item code of a
  body that the external supplier has just placed at the lane's infeed. The PLC processes it
  first in block S, before it decodes any mask. It binds the code to the lowest free slot.
  The driver writes it once, on the first block-S image after the hand-over. W2 showed the
  body first appears in that image.
- **Boundary shipment (block C, `Outbound.Collect`).** When a body is recorded shipped,
  its slot is freed.
- **External exit (block C).** The new input word `IdExit` carries the code of a body that
  has left the testbed by some act other than boundary collection ("exchanged out"). The
  PLC processes it before the outbound step. It frees the slot only when neither transport
  locates the body and neither holds an active transfer of it. Otherwise it faults.
- **Lazy retirement at rebinding.** Per-slot state is cleared when a slot is bound again,
  not when it is freed:
  - the location in both transports;
  - the reservation state, route and departure flag;
  - the outbound pending entries and the inbound external-transfer entries of that slot,
    removed in place with the order of the rest kept.

  Until the slot is rebound, the freed body's records read as before. Freeing therefore
  changes no output word except the new counters. No recorded trace binds a slot at run
  time, so on those traces nothing is ever retired.
- **The twin mirrors the table.** `dry_plc.SlotTable` applies the same rules in the same
  order: binding, then gating, then decoding (§4). The twin frees a slot when
  `OutboundControl.shipped` grows in the same block-C step. In its encoded outputs, an
  outbound pending entry, an external transfer entry or a reservation counts only while
  its item is the current or last occupant of its slot. That is the twin's image of the
  PLC's lazy retirement.

### 3. Widths and structures

Masks and per-slot arrays are sized to the slot count:

| Structure | Before | After |
|---|---|---|
| Zone masks in `Transport` and `Outbound` (`Present`, `Fully`, `Approach`, `Seated`, `Stopped`, `Ready`) | `DWORD`, items 1–32 | `LWORD`, slots 1–64; `BitCount`, `FirstItem` and `HasItem` cover 64 bits |
| `Transport.LocZone` | 32 entries | 64 |
| Transport external entries `XJob`/`XItem`/`XSource`/`XState` | 32, never retired | 64; retired at rebinding; full sets `Overflow` and refuses with reason 12, as before |
| Outbound `RState`/`RRoute`/`RReadyUntil`/`RExpected`/`RDeparted` | 32 | 64 |
| Outbound pending entries | 32, insertion order, never retired | 64; retired at rebinding; full sets `Overflow` and refuses with reason 12, as before |
| Capper claims, filler done records | 16, stop silently | Rings of 16 at `(N-1) MOD 16 + 1`, with a running count `N`. Nothing reads an older entry: the outputs are the count and the last entry. |
| Weigher claims | 16, `Overflow` at the 17th | Per slot: `ClaimCode`/`ClaimGross`/`ClaimTick`/`ClaimLid`/`ClaimOk[slot]`, plus a running count and the last gross. `Claimed(Code, Slot)` compares `ClaimCode[Slot]` with `Code`, so a stale record of a rebound slot never matches. The 64-sample buffer is unchanged. |
| Cell `Completed` | 4; the 5th order is dropped silently | Ring of 4 at `(N-1) MOD 4 + 1`, with a running count. The "already completed" check reads the ring. A body completed more than 4 orders ago is in the outbound line and is never a pick candidate again. |
| Cell outbound claims (`Claimed[1..4]`, built in the program from received pending entries) | The first four received | The four newest received. Membership is unchanged whenever at most four have been received, as in every recorded trace. |

**Overflow flags.** Each bounded structure has a flag, published in the new word
`IdOverflow`:

| Bit | Meaning |
|---|---|
| 0 | outbound pending table full |
| 1 | inbound external-transfer table full |
| 2 | cell `Completed` ring has wrapped (more than 4 orders) |

Bits 0 and 1 also still set the existing `Overflow` word through `O.Overflow` and
`TI.Overflow`, as before. Per-slot records cannot overflow.

**Order count.** It is no longer baked in as a limit.
- A manifest `order_count` of **0 means unbounded**: the cell never enters `COMPLETE`, and
  `NCompleted` is a running order sequence.
- In the dry program the R2 condition `NCompleted >= oc` becomes `NCompleted >= oc AND oc > 0`.
- `CellControl` accepts `order_count=0` with the same meaning.
- `cell_plc.encode_twin(..., completed_ring=True)`, used by the dry twin only, encodes the
  ring instead of refusing a fifth order.
- The R2 template `RobotCellControl.st.in` is **not** edited. The three dry-only changes
  (completed ring, ring-bounded "already completed" loops, unbounded order count) are exact,
  anchor-checked replacements that `gen_dry_plc` applies to the lifted R2 statements. The
  standalone R2 program and `plc_iec` are byte-for-byte unchanged.

**Generator.** `gen_dry_plc` admits `bodies_per_lane` 1 to 32 instead of exactly 9. The
other generators (`gen_plant_plc`, `gen_plant_c2_plc`, `gen_plant_gc_plc`) call
`gen_dry_plc` for the dry part, so they change through it. `gen_plant_gc_plc --plan`
accepts `--order-count 0`; the recorded gate-C manifest path still requires 4.

### 4. Identity gate: an unknown code is a fault, never an alias

`SlotOf(Code)` returns the slot that currently binds `Code`, or 0. `CodeOf(Slot)` returns
the current or last occupant. Both replace `IdxOf`/`CodeOf`.

At the start of each block, after the tick check and before any controller step, the PLC
gates the identity words in a fixed order. The first failure latches the safe state
(`SafeLatched` 1) and records `IdFault` (the code) and `IdFaultCode` (the item code, slot or
zone):

| Block | Order |
|---|---|
| S | 1. `IdBind[1]`, `IdBind[2]` (bind); 2. body codes `FItem[1..2]`, `WBody[1..2]`; 3. high-slot entries `SHi[1..32]`; 4. every decoded inbound mask bit |
| K | body codes `KBody[1..2]` |
| C | 1. `IdExit`; 2. body codes `CTokItem`, `CQTag`, `CBodyTag`, `CEntryTag[1..2]`, `CPickCand[1..2]`, `ORecItem`; 3. `OHi[1..16]`; 4. every decoded outbound mask bit |

Lid codes (`KSrcLid`, `KLid`, `CLidTag`) are a separate identity space and are not gated.

**Fault codes** (`IdFault`, new):

| Code | Name | `IdFaultCode` |
|---|---|---|
| 1 | `unknown_code`: a nonzero body code in a gated word is not bound | the code |
| 2 | `slots_exhausted`: `IdBind` with no free slot | the code |
| 3 | `bind_refused`: `IdBind` of a code already bound, or not a body code of that lane (lane digit ≠ lane, or number outside 0–998) | the code |
| 4 | `zone_image_unrepresentable`: a high-slot entry with its "more" bit, flags without a slot, a slot outside 33–64, or reserved bits set | the zone index |
| 5 | `unbound_slot_in_image`: a mask bit, or a high-slot entry, for a slot that is not bound | the slot |
| 6 | `exit_refused`: `IdExit` of an unbound code, or of a body still located or in transfer | the code |

The twin's `SlotTable.gate` applies the same checks in the same order and halts the twin at
the first fault. The driver raises the existing `DryPLCDivergence` on any safe latch.

The image builders never alias. A body in a zone image without a bound slot, or two
high-slot bodies in one zone, is encoded as such (the "more" bit, or refused with
`ImageRefused` when it has no slot at all). The PLC then faults.

### 5. Register additions

**Why a compact encoding.** Every earlier word and LINT keeps its offset. Widening the 10
mask arrays (48 zones × 5 flags) to 64 bits would append 480 input words, giving 1,003. In
the plant builds the wet line's located inputs start at IW600 and its outputs at QW400,
and the image tables end at 1,024. Moving them would change the wet program. W4 therefore
keeps the existing 32-bit masks for slots 1 to 32 and appends one word per zone for slots
33 to 64:
- Bits 0–6 hold the slot number (33–64; 0 = none).
- Bit 7 is "more": a second high slot is present in the zone.
- Bits 8–12 are the flags present, fully_inside, approach, seated, stopped.
- Bits 13–15 are reserved and must be 0.

One body per zone holds in every reachable state (§1). A second high-slot body in a zone is
not dropped silently: it sets "more", and the PLC faults with code 4.

**Inputs, appended after IW522 (W1):**

| Word | Name | Block | Meaning |
|---|---|---|---|
| IW523 | `IdExit` | C | Code of a body exchanged out (0 none) |
| IW524–539 | `OHi[1..16]` | C | High-slot entry of each outbound zone |
| IW540–541 | `IdBind[1..2]` | S | Code of the body entering at each lane's infeed (0 none) |
| IW542–573 | `SHi[1..32]` | S | High-slot entry of each inbound zone |

`N_IW` goes from 523 to 574, below the plant's wet IW600. `N_IL` stays 132.

**Outputs, appended after QW312 (W1):**

| Word | Name | Meaning |
|---|---|---|
| QW313 | `IdFault` | Identity fault code (§4); 0 none |
| QW314 | `IdFaultCode` | Offending code, slot or zone |
| QW315 | `IdBinds` | Boundary bindings since start; pre-placed bodies are not counted |
| QW316 | `IdFrees` | Slots freed since start (shipments and exits) |
| QW317–318 | `IdBindSlot[1..2]` | Slot of each lane's last boundary binding (0 none) |
| QW319 | `IdOverflow` | Overflow flags (§3) |
| QW320–365 | `IdSlotHi[1..46]` | Status of slots 19–64, packed: inbound location (bits 0–5), outbound location (bits 6–10) and reservation state (bits 11–13); the words `SLoc`/`OLoc`/`ORState` keep slots 1–18 |

`N_QW` goes from 313 to 366, below the plant's wet QW400. `N_QL` stays 162. No LINT is
added.

On every recorded trace each appended word is 0:
- no code is ever bound, freed or faulted;
- slots 19 to 64 are never bound;
- no structure overflows.

`dry_io.from_legacy_written` gains the W1 layout (523 words). `legacy_qw` still projects
the first 300 output words. Every replay checker therefore runs unchanged: appended
outputs must stay zero, and its expected hash is not touched.

**Opt-in keys.** None. The run-time binding is driven by the `IdBind`/`IdExit` words, which
are 0 unless a driver writes them. The only new manifest value is `order_count` 0.

### 6. Driver hook

In `native_robot_cycle.py` the refusal of container ingress is lifted for `plc_dry` and
`plc_plant`. Nothing changes for `plc_iec`, which W2 already admits: its cell stops at the
order count, at most 4, and the dry line stays in Python. The edit stays inside the supply
section:
- The refusal is removed.
- After the supplier places a body, `supply_step` calls `dry_loop.bind_entry(lane, item)`.
- `DryPLCLoop.scan_s` writes the queued code in that block's `IdBind` and clears it.

A second queued entry for the same lane before a block S raises an error. No admission,
horizon or provenance line is touched; W3a owns those.

### 7. Acceptance, declared before the run

The launcher is `docs/evidence/s1-w4-20261204/launch_w4_v1.ps1`. It is modelled on W1's,
logs every step's exit and continues on failure. Raw outputs go to
`outputs/s1_w4_20261204/`; summaries are copied into the evidence directory.

1. **Unit tests.**
   - New `tests/test_s1_w4_slots.py`: register offsets, slot table rules and fault order,
     the high-slot encoding, twin retirement, the cell ring and the unbounded order count,
     generator checks, and the anchors of the R2 replacements.
   - Kept passing: `test_materialflow_*`, `test_s1_w1_parity` and `test_s06p_registers`,
     with their total-count assertions moved to the W1 layout constants as W1 did for
     S0-6P; and `test_s01n_v4`.
2. **Regeneration.** Every program is regenerated from its recorded manifest: cell (R1c),
   dry (R4), plant (C1), plant C2, and plant gate C.
   - The R2 cell program must equal the committed one.
   - The dry and plant programs change, because the templates change. Their new hashes are
     recorded here.
   - The default dry program and the parity variant program are compiled and built, and so
     are plant C2 and plant gate C.
3. **PLC/twin parity with more than 9 bodies per lane** (`setup/check_s1_w4_slots.py`).
   - **Setup.** Open loop on the admitted R4-0 trace. The build comes from W1's declared
     variant manifest, which adds boundary collection; the R4 manifest is otherwise
     unchanged. W1's `collect` intervention ships A000.
   - **Synthetic overlays.** They are declared. They edit only the new words and the zone
     masks and entries, so the PLC and the twin see identical inputs. Each body is shown
     present, fully inside, seated and stopped in a zone of its own. No PICK zone is used.
     Overlays start after tick 216000, once both recorded picks are done, so the recorded
     cell flow is undisturbed.
   - **Pass rule.** Every transaction is compared, and 0 mismatches are required.

   | Variant | What it drives | Expected |
   |---|---|---|
   | `stream` | A009–A023 and B009–B023 bound by `IdBind`, alternating lanes from tick 216000. Each is shown from its binding on, in a zone of its own. B021 is bound but never shown and exits by `IdExit` at tick 270000. A023 is bound after the exit; B023 is bound after A000's shipment. | No fault. `IdBinds` 30, `IdFrees` 2. Binding slots: 19–46 in order; A023 reuses B021's slot (44); B023 reuses A000's slot (1). Slots 33–46 are in use. A000's pending and external entries are retired when slot 1 is rebound. |
   | `unknown` | An unbound code (A030) in `WBody[1]` | Fault 1 with 1031 |
   | `exhaust` | 46 bindings (A009–A031, B009–B031), then A032 | Slots 19–64 filled, then fault 2 with 1033 |
   | `double_bind` | A009 bound twice | Fault 3 with 1010 |
   | `zone_overflow` | Two high-slot bodies in one inbound zone | Fault 4 with that zone |
   | `unbound_bit` | The `Present` bit of free slot 20 in an inbound zone | Fault 5 with 20 |
   | `exit_located` | `IdExit` of a body the inbound transport locates | Fault 6 with its code |

   In every fault variant the twin's predicted `IdFault`/`IdFaultCode` must equal the PLC's,
   and the PLC must latch. A fault variant ends 300 transactions after its fault.
4. **Identity replays on the default programs.** Each must reproduce the earlier identity
   exactly, with the appended words at zero and no reader or expected hash changed:

   | Replay | Expected |
   |---|---|
   | R4-P1 replay | legacy projection `7795f3dd…` |
   | R4-P1 gap | `dcbbc4c7…` |
   | R4-P1 repeat | `8ce16b66…` |
   | S0-6P e2e received, diverted, refused | as recorded |
   | C2-P1 chain | `91acad…` |
   | C2-P1d | `2b779e…` |
   | C2-P1d2 | `b123a5…` |
   | C3-P1 six-restart replay | `61221753…`, on the C2 build |

   If an identity cannot be preserved, W4 stops and reports. It does not change a reader or
   an expected hash.

A failure is preserved. A fix is a declared revision, recorded here before it is applied.

## Revision 1 (4 December, before the acceptance run)

Written while building the checker, before any acceptance step ran. Development runs
preceded it, outside the launcher and not acceptance results:
- one compile, build and R4-P1 replay of the default program, to confirm that STruC++
  accepts the `LWORD` operations (passed, legacy projection `7795f3dd…`);
- a twin-only run of each of the seven variants (all as declared below);
- one PLC run of `stream` on the parity build (0 mismatches, every check passed). Nothing in the implementation changes. The revision concerns the
`stream` show plan, how fault variants are compared, and four refinements of the design
text that the implementation already has.

### R1.1 The `stream` show plan

The declared plan was: "Each is shown from its binding on, in a zone of its own." The R4-0
trace cannot hold that.
- **Free zones are too few.** After tick 216000 the recorded images leave 16 inbound and 6
  outbound zones empty, 22 in all. The plan shows 29 bodies (30 bound, less B021).
- **Some empty zones are off limits.** `GOOD_04`–`GOOD_07` are storage zones. W1's
  `dock_full` variant showed that occupying them holds B000's unload, so using them would
  change the recorded flow.

The checker therefore shows bodies as follows. All of it is synthetic and declared, and the
code is `setup/check_s1_w4_slots.py`.

**Binding** is unchanged: a pair per 600 ticks from tick 216000, lane A first in its block.

**Residents.** A016–A020 and B016–B020 hold slots 33–42.
- From its binding on, each is shown in the free external-source zones `STAGE04`–`STAGE08`
  of its lane, nearest the line first. It stays there.
- The inbound transport discovers and locates each one. Every receiver ahead of it is
  occupied: `STAGE03` holds a recorded body, and each farther stage holds the previous
  resident. So no transfer starts.
- This exercises `SHi` and the inbound-location bits of `IdSlotHi`.

**Rotating bodies.** The others are shown for 1500 ticks from their binding:
- A009–A015, A021 and A023 rotate through `CAP_A`, `WEIGH_A` and `ACC1_A`.
- B009–B015 rotate through `CAP_B`, `WEIGH_B` and `ACC1_B`.
- A022 (slot 45) and B022 (slot 46) go in `REJECT_00` and `REJECT_01`. A000 left those
  zones before tick 216000. This exercises `OHi`.
- B023 (slot 1) goes in `CAP_B` from its binding, 600 ticks after A000's shipment.

None of these zones is located by a transport, so a body disappearing from its image is
harmless.

**Unchanged:** B021 is never shown and exits at tick 270000. A023 is bound at tick 271200.

**Added checks:**
- every resident's `IdSlotHi` inbound location equals its stage;
- both `OHi` and `SHi` carry a nonzero word in some transaction;
- the recorded flow is kept: the twin completes A000 and B000; A000 is shipped, 30 ticks
  after it is hidden, as in W1.

### R1.2 Fault variants

**Exact inputs:**

| Variant | Input |
|---|---|
| `unknown` | `WBody[1]` = A030 from the first block S at or after tick 216000 |
| `exhaust` | One pair per block S from tick 216000; A032 in the block after B031 |
| `double_bind` | A009 in two consecutive blocks S |
| `zone_overflow` | A009–A016 and B009–B016 bound; A016 and B016 both shown in `CAP_A` from the next block. Expected fault 4 with `CAP_A`'s inbound index, 12. |
| `unbound_bit` | `SPres[CAP_A]` bit 19 (slot 20) |
| `exit_located` | `IdExit` = A008 at the first block C at or after tick 216000; A008 is located on `STAGE03_A` |

**Comparison:**
- Up to the fault, every word is compared.
- From the fault on, the PLC skips its controllers and the twin halts, so only `IdFault`
  and `IdFaultCode` are compared. `SafeLatched` must be 1.
- The variant stops 300 transactions after the fault.

### R1.3 Design text, made exact

These describe the implementation as it already was.
- **`IdExit` refusal (§2, §4).** Besides an unbound code, the exit is refused whenever the
  body is still tracked:
  - `Transport.Holds`: located, in an active transfer, held by a positioner, or a
    `STARTED` external pick;
  - `Outbound.Holds`: an open reservation (`RESERVED`, `IN_TRANSIT`, `FAULT_HELD`), or a
    collection request or rest timer.

  The twin's `DryTwin._exit_blocked` checks the same.
- **Message identity (§4).** In block C, a cell message about an unbound body faults with
  code 1 (the code) and latches. Two such messages are possible: the inbound
  external-pick message and the outbound delivery message. The program checks this before
  its endpoints handle the message. `DryTwin.scan_c` mirrors it.
- **The gate in the twin (§4).** It is `DryTwin.admit(values)`, not `SlotTable.gate`.
  `DryPLCLoop` calls it after every exchange and raises `DryPLCDivergence` on a fault,
  recording the twin's and the PLC's fault.
- **`IdOverflow` bit 1** is the transport's external-table flag `TI.XOverflow`.

### R1.4 Regeneration

`setup/gen_plant_gc_plc.py --manifest` resolved the manifest path with `Path.resolve()`.
In a worktree whose `outputs/` directories are junctions, that path leaves the repository
root, and `relative_to` fails. It now uses `Path.absolute()`. The recorded string
(`source_manifest`) is unchanged.

## Revision 2 (4 December, during the acceptance run): W1's `collect`/`pause` checker

**Failure, preserved.** In `launch_w4_v1.ps1`, item 2 runs W1's six parity variants as a
regression on the W4 variant build. `w1_parity_collect` and `w1_parity_pause` exited 1 and
wrote no summary. Their logs are `acc/w1_parity_collect.log` and `acc/w1_parity_pause.log`,
both ending in:

```
ImageRefused: body without an identity slot in a zone image: A000
```

No PLC/twin mismatch was reached.

**Cause: the checker, not the program.**
- W1's `setup/check_s1_w1_parity.py` hides the requested body (A000) by first building the
  block-C image from the *recorded* outbound images, which still contain A000 after it is
  shipped. Only then does it clear A000's bit (slot 1) in the five masks of every zone.
- Under W4, A000's shipment frees slot 1. The image builder (`dry_plc.zone_fields`)
  correctly refuses to encode a body that has no slot. This is §4: the builders never
  alias. So the checker stops at the first block C after the shipment, before writing to
  the PLC.
- The PLC program is not involved. A shipped body still present in a zone image is meant
  to be an identity fault (code 5).

**Fix.**
- The checker removes the hidden body from the outbound zone images *before* building
  the block-C image, as `check_s1_w4_slots.py` does. Its removal intervention and its
  checks are otherwise unchanged.
- While A000 holds slot 1, removing it from the images gives the same mask words as
  clearing its bit. The PLC therefore receives the same inputs W1 declared.
- No reader, expected hash, PLC program or twin rule changes.

**Rerun.** `collect` and `pause` are rerun on the same variant build, after `launch_w4_v1.ps1`
finishes, so that only one PLC runtime runs at a time. The launcher is
`docs/evidence/s1-w4-20261204/launch_w4_v1_r2.ps1`; the outputs are
`acc/w1_parity_{collect,pause}_r2`. The other four W1 variants never ship a body, so they
are unaffected.

## Result (4 December 2026): S1 W4 PASS, after Revision 2

- Acceptance: `launch_w4_v1.ps1` at `00e789b`, 4 December 02:20 to 04:26 (UTC−5). W1's `collect` and
  `pause` failed in it (Revision 2). They were rerun with `launch_w4_v1_r2.ps1` at `084f22e`,
  4 December 04:26 to 04:35.
- Logs (local paths masked), build receipts, the variant manifest and every summary are in
  [`docs/evidence/s1-w4-20261204/`](../evidence/s1-w4-20261204/). Raw outputs are under
  `outputs/s1_w4_20261204/` (git-ignored).

| Item | Verdict |
|---|---|
| Unit tests | **PASS.** 146 tests OK: test_s1_w4_slots (30), test_s1_w1_parity, test_s06p_registers, test_s01n_v4, test_s01n_v3, test_s02n, receiving, transfers. Separately, 206 `test_materialflow_*` tests OK. The same 146 pass again at `084f22e`. |
| Regenerate | **PASS.** Every program regenerated from its recorded manifest equals the committed one (`git diff --ignore-cr-at-eol` empty, in both launchers). The R2 cell program is unchanged. The dry and plant programs changed with the templates; see "Program hashes". |
| Compile and build | **PASS.** Pinned STruC++ 0.7.0 (`fcccfbd`) and OpenPLC v4 (`8d69d93`), for four builds: dry parity variant, dry default, plant C2 and plant gate C. |
| Slots: stream | **PASS.** 0 mismatches in 25,490 transactions (K 10,196, C 10,196, S 5,098). No fault. `IdBinds` 30, `IdFrees` 2. Slots 19–46 bound in order from tick 216,000; B021 exits by `IdExit` at 270,000 and A023 takes its slot 44 at 271,200. A000 is hidden at 292,200 and shipped at 292,230, as in W1; B023 takes its slot 1 at 292,860. Slots 1–46 are bound at the end. `OHi` is nonzero in 49 transactions and `SHi` in 1,429; every resident's `IdSlotHi` inbound location equals its stage. Rebinding slot 1 retires A000's outbound pending entry (`ONPending` 2 → 1) and its external entry (`SNExt` 2 → 1). The twin completes A000 and B000 and ships A000, as recorded. Rows `37a2facb…`. |
| Slots: unknown | **PASS.** Fault 1 `unknown_code` with 1031 (A030) at 216,000 (block S). Twin and PLC agree; `SafeLatched` 1; 0 mismatches. |
| Slots: exhaust | **PASS.** 46 bindings fill slots 19–64; A032 then faults 2 `slots_exhausted` with 1033 at 217,380. 0 mismatches. |
| Slots: double_bind | **PASS.** Fault 3 `bind_refused` with 1010 (A009) at 216,060. 0 mismatches. |
| Slots: zone_overflow | **PASS.** Fault 4 `zone_image_unrepresentable` with zone 12 (`CAP_A`) at 216,480, after 16 bindings. 0 mismatches. |
| Slots: unbound_bit | **PASS.** Fault 5 `unbound_slot_in_image` with slot 20 at 216,000. 0 mismatches. |
| Slots: exit_located | **PASS.** Fault 6 `exit_refused` with 1009 (A008, located on `STAGE03_A`) at 216,000 (block C). 0 mismatches. |
| W1 regression: dock_full, dock_full_timeout, loose_lid, loose_lid_far | **PASS.** 0 mismatches in 25,490 transactions each, every W1 check passing, on the W4 variant build. |
| W1 regression: collect, pause | **FAIL in `launch_w4_v1.ps1`** (checker; Revision 2). **Rerun: PASS.** 0 mismatches in 25,490 transactions each. Timelines and checks are field-for-field equal to W1's: collect rests A000 on REJECT from 256,200, requests at 292,200, hides it then and ships it at 292,230; pause reads paused through 299,970, requests on the resume at 300,000 and ships at 300,030. The default program regenerated afterwards equals the committed one. |
| R4-P1 identity | **PASS.** See "Identity replays". |
| S0-6P end to end | **PASS.** received, diverted and refused: 0 mismatches each (7,087 K, 7,087 C, 3,543 S), every check passing. |
| Plant C2 / C3-P1 | **PASS.** See "Identity replays". |

Fault transactions are compared in full up to the fault and on `IdFault`/`IdFaultCode` for
300 transactions after it (R1.2). In every fault variant the twin's prediction equals the
PLC's and `SafeLatched` is 1.

Identity replays on the default programs (0 mismatches and appended words all zero):

| Replay | Transactions | Identity | Equal to recorded |
|---|---|---|---|
| R4-P1 replay | 25,490 | legacy projection `7795f3dd…` | yes |
| R4-P1 gap | 1,104 | `dcbbc4c7…` | yes |
| R4-P1 repeat | 1,104 | `8ce16b66…` | yes |
| C2-P1 | | chain `91acad49…` | yes |
| C2-P1d | | `2b779e59…` | yes |
| C2-P1d2 | | `b123a5a7…` | yes |
| C3-P1 | 54,284 (25,490 dry, 28,794 wet) | `61221753…` | yes; six restarts, every re-drive 0 mismatches |

Apart from the program hash, the build receipt and process ids, each of these summaries is field-for-field
equal to W1's. The only other field that differs is the hash over the *full* rows
(`plc_trace_sha256_of_rows` for R4-P1, `rows_sha256` for S0-6P e2e and the W1 parity
variants), because a W4 row is longer: 574 input and 366 output words instead of 523 and
313. These row hashes are not identities and no reader uses them.

**Supplementary check (not declared before the run).** To show that the *register images*
are unchanged and not only the projected hashes, `setup/check_s1_w4_projection.py` drops
the W4 words from every row of the three W4 R4-P1 traces and compares the result with W1's
recorded traces (`outputs/s1_w1_20261203/r4p1_*/plc_trace.jsonl.gz`):

| Trace | Rows | Rows differing from W1 | Rows with a nonzero W4 word |
|---|---|---|---|
| replay | 25,490 | 0 | 0 |
| gap | 1,104 | 0 | 0 |
| repeat | 1,104 | 0 | 0 |

Every written input word, every output word and every long word is identical to W1's in
every transaction.

Program hashes (sha256, LF):

| Program | W4 | W1 |
|---|---|---|
| robot cell (R2) | `4d096e87…` | `4d096e87…` (unchanged) |
| dry | `72745eeb…` | `a63da293…` |
| dry parity variant | `5277d2b2…` | |
| plant | `21f83a70…` | `df9e64dc…` |
| plant C2 | `c9d8bc58…` | `3d84b83d…` |
| plant gate C | `6b3db641…` | `a59912cb…` |

`plan_constants.json` `templates_sha256` changes for the four dry templates only.

What this shows:

- The dry PLC and its twin agree in every transaction on a stream of 48 bodies (24 per
  lane), with slot reuse after an exit and after a shipment, the high-slot words and the
  lazy retirement of a shipped body's records.
- Each of the six identity faults is raised by both, at the same transaction, with the same
  code and the same offending value, and latches the PLC. No code is ever aliased.
- With no `IdBind`/`IdExit` written, the programs reproduce W1's register images exactly on
  R4-P1, and the R4, S0-6P, C2 and C3 identities are unchanged.

## Notes and disagreements

- **The register budget shaped the encoding.** Widening `SLoc`/`OLoc`/`ORState` to 64
  words each would not fit the remaining output words, so slots 19–64 share one packed word
  each (`IdSlotHi`), and high-slot zone masks use one extra input word per zone
  (`OHi`/`SHi`). Slots 1–18 keep their old words, which is what lets every recorded trace
  replay unchanged.
- **`order_count` is 2 in the R4 manifest, not 4.** The "4" in the W2 report is the cell's
  `Completed` array size. W4 makes 0 mean unbounded; no recorded manifest uses 0.
- **`plc_iec` was never refused.** The container-ingress refusal in `native_robot_cycle.py`
  covered `plc_dry` and `plc_plant` only; `plc_iec` was already admitted by W2. W4 leaves it
  unchanged.
- **W3a's admission still requires `order_count >= 1` at run level.** An unbounded run
  (`order_count` 0) is therefore possible in the PLC and the twin but not yet admitted by a
  run plan. That is W3a's decision.
- **plc/plant_c3 not regenerated**, as in W1 and S0-6P. C3-P1 is replayed on the C2 build.
- **`gen_plant_gc_plc` path fix** (R1.4) is a worktree-only issue; the recorded
  `source_manifest` string is unchanged.

## Not claimed

- **No native run.** No Isaac Sim, ROS 2 or closed-loop run with boundary supply under
  `plc_dry`/`plc_plant`. The `native_robot_cycle.py` hook (`bind_entry` after a placement)
  is unit-checked only; M1e exercises it.
- **The stream is synthetic and open loop.** Bodies A009–A023/B009–B023 are bound and shown
  by the checker on the recorded R4-0 trace. They are never transferred, filled or picked;
  the PLC's transport moves none of them.
- **Not exercised in a PLC run:** `IdOverflow` bits 0–2 (pending table full, external
  table full, cell `Completed` ring wrapped) and an unbounded order count. No recorded or
  synthetic trace completes more than two orders. The ring and the unbounded patch are
  checked in the generated program text and in `CellControl` only.
- **`plc_iec` and the standalone R2 program are unchanged.**
- **No whole-testbed gate.**

## Amendment (6 December): M1e-a revision 16, the motion-token item after its body leaves

The M1e-a completion run complete_v1 found a gap in the block-C identity gate described here. The gate refuses the
motion-token item word `CTokItem` as soon as the body it names has left the testbed, by shipment or by `IdExit`. This
happens when the robot makes no further motion before that body leaves, which is always true of the last body.
Revision 16 changes that one gate rule, in the PLC (`plc/dry_line/DryLineProgram.st.in`, one word `TokLeft`) and in
`DryTwin` identically: the token item word is also admitted when it equals the code of the body that left while the
token named it, until the token names anything else. Every other code word, mask bit, high-slot word and fault is
unchanged. A genuinely unknown code in the token word is still fault 1. Four declared parity variants are added to
`setup/check_s1_w4_slots.py` (`token_shipped`, `token_exited`, `token_unknown`, `token_returns`); the seven variants
above are unchanged. The declaration, the options considered, the acceptance and its results are in
`docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md`, "Seventh continuation" and after. No result above is edited.
