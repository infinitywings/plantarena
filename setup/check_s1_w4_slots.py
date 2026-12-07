"""S1 W4 PLC/twin identity-slot parity (docs/scenarios/S1_W4_PLC_IDENTITY_SLOTS_20261204_EN.md). Run inside CPS WSL.

Open loop on the admitted R4-0 trace (`trace_v1`), PLC and twin side by side as setup/check_s1_w1_parity.py, on the parity
build of W1's declared variant manifest (R4 + the three D2 opt-in keys; boundary collection is what ships a body). W1's
`collect` intervention runs in every variant: once the PLC raises its first boundary collection request, the requested body
(A000) is hidden from every outbound zone image, and it is shipped.

Declared synthetic overlays (Revision 1 of the report, section 7) edit only the new words (IdBind, IdExit), the zone
images and, for two fault variants, one input word; the PLC and the twin see identical inputs. They start at tick 216000,
after both recorded picks; no PICK zone, no zone of a recorded body and no outbound storage zone is used.

- stream: A009..A022 and B009..B022 are bound in pairs (lane A first in the block, so A0nn -> 19 + 2 (nn - 9), B0nn -> one
  more), one pair per BIND_PERIOD from tick 216000. A016..A020 / B016..B020 (slots 33..42) are shown from their binding on
  in the free external-source zones STAGE04..STAGE08 of their lane, nearest first, and stay (the inbound transport
  discovers and locates them; every receiver ahead of them is occupied). The other shown bodies are shown for SHOW_TICKS
  from their binding in a rotating zone of their lane (CAP, WEIGH, ACC1; A022 and B022 in REJECT_00 / REJECT_01).
  B021 is never shown and exits by IdExit at EXIT_TICK; A023 is bound after it (B021's slot 44); B023 is bound after A000's
  shipment (A000's slot 1, which retires A000's pending and external-transfer entries).
- unknown: WBody[1] = A030 (unbound) at the first block S from tick 216000 -> fault 1 (1031).
- exhaust: 46 bindings (A009..A031, B009..B031), not shown, then A032 -> fault 2 (1033).
- double_bind: A009 bound, then bound again in the next block S -> fault 3 (1010).
- zone_overflow: A009..A016 / B009..B016 bound (A016 -> 33, B016 -> 34), then both shown in CAP_A -> fault 4 (CAP_A).
- unbound_bit: the Present bit of slot 20 (never bound) in CAP_A -> fault 5 (20).
- exit_located: IdExit of A008, which the inbound transport locates on STAGE03_A -> fault 6 (1009).

M1e-a revision 16 (docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md, "Seventh continuation"): the motion-token item word
CTokItem after the body it names has left. The cell reaches ORDERS_COMPLETE at tick 282720, so from TOKEN_TICK the overlay
of CTokItem (only the item; kind and state stay as recorded) does not touch the cell's motions.
- token_shipped: CTokItem = A000 from TOKEN_TICK; A000 ships (collect) while the token names it -> no fault.
- token_exited: B009 bound at START, never shown; CTokItem = B009 from TOKEN_TICK; IdExit B009 at TOKEN_EXIT_TICK; B010
  bound at TOKEN_REBIND_TICK (B009's slot 19) -> no fault.
- token_unknown: CTokItem = A030 (never bound) from TOKEN_TICK -> fault 1 (1031) at TOKEN_TICK.
- token_returns: CTokItem = A000 from TOKEN_TICK, B000 from A000's shipment + RETURN_OTHER, A000 again from the shipment
  + RETURN_AGAIN -> fault 1 (1001) there.

Every transaction before a fault is compared in full (0 mismatches required). From the fault on the PLC must be latched
and its IdFault / IdFaultCode must equal the twin's; a fault variant ends FAULT_TAIL transactions after the fault.
`--twin-only` (development) runs the twin alone.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'setup'))
from sim.materialflow import cell_plc, dry_plc  # noqa: E402
from check_dry_plc_replay import transactions, r2_named  # noqa: E402
from check_s1_w1_parity import TwinOnly, variant_manifest  # noqa: E402

VARIANTS = ('stream', 'unknown', 'exhaust', 'double_bind', 'zone_overflow', 'unbound_bit', 'exit_located',
            'token_shipped', 'token_exited', 'token_unknown', 'token_returns')
TOKEN_VARIANTS = VARIANTS[7:]
TOKEN_TICK = 285000
TOKEN_EXIT_TICK = 288000
TOKEN_REBIND_TICK = 291000
RETURN_OTHER = 600
RETURN_AGAIN = 1200
START = 216000
BIND_PERIOD = 600
SHOW_TICKS = 1500
EXIT_TICK = 270000
A023_TICK = 271200
B023_AFTER_SHIP = 600
FAULT_TAIL = 300
ID_WORDS = ('IdFault', 'IdFaultCode', 'IdBinds', 'IdFrees', 'IdBindSlot', 'IdOverflow')
RESIDENT_ZONES = ('STAGE04_{}', 'STAGE05_{}', 'STAGE06_{}', 'STAGE07_{}', 'STAGE08_{}')
ROTATING_ZONES = ('CAP_{}', 'WEIGH_{}', 'ACC1_{}')
EXPECTED_FAULT = {'unknown': (1, 1031), 'exhaust': (2, 1033), 'double_bind': (3, 1010), 'zone_overflow': (4, 'CAP_A'),
                  'unbound_bit': (5, 20), 'exit_located': (6, 1009), 'token_unknown': (1, 1031), 'token_returns': (1, 1001)}


def token_item(variant, tick, shipped_tick):
    """The declared CTokItem overlay of a revision-16 variant at a block-C tick (None: the recorded word)."""
    if tick < TOKEN_TICK:
        return None
    if variant == 'token_returns' and shipped_tick is not None and \
            shipped_tick + RETURN_OTHER <= tick < shipped_tick + RETURN_AGAIN:
        return 'B000'
    return {'token_shipped': 'A000', 'token_exited': 'B009', 'token_unknown': 'A030', 'token_returns': 'A000'}[variant]


def body(lane, n):
    return f'{lane}{n:03d}'


def stream_plan():
    """(binds: list of (tick, lane, item) in order, shows: item -> (zone, t0, t1 or None), exits: list of (tick, item))."""
    binds, shows = [], {}
    rot = {L: 0 for L in 'AB'}
    for k, n in enumerate(range(9, 23)):
        t = START + k * BIND_PERIOD
        for L in 'AB':
            item = body(L, n)
            binds.append((t, L, item))
            if 16 <= n <= 20:
                shows[item] = (RESIDENT_ZONES[n - 16].format(L), t, None)
            elif item == 'B021':
                continue
            elif n == 22:
                shows[item] = ('REJECT_00' if L == 'A' else 'REJECT_01', t, t + SHOW_TICKS)
            else:
                shows[item] = (ROTATING_ZONES[rot[L] % 3].format(L), t, t + SHOW_TICKS)
                rot[L] += 1
    binds.append((A023_TICK, 'A', 'A023'))
    shows['A023'] = ('CAP_A', A023_TICK, A023_TICK + SHOW_TICKS)
    return binds, shows, [(EXIT_TICK, 'B021')]


def expected_bind_slots():
    slots = [19 + k for k in range(28)]
    return slots + [44, 1]


def show(images, item, zone):
    img = images[zone]
    return {**images, zone: replace(img, present=img.present + (item,), fully_inside=img.fully_inside + (item,),
                                    seated=img.seated + (item,), stopped=img.stopped + (item,))}


def hide(images, item):
    out = {}
    for z, img in images.items():
        out[z] = replace(img, **{k: tuple(i for i in getattr(img, k) if i != item) for k in dry_plc.ZONE_FIELDS})
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument('case', type=Path)
    p.add_argument('--manifest', type=Path, required=True, help="W1's declared parity variant manifest")
    p.add_argument('--build', type=Path)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--variant', choices=VARIANTS, required=True)
    p.add_argument('--twin-only', action='store_true')
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=False)
    m = json.loads(a.manifest.read_text())
    if m != variant_manifest(a.case):
        raise SystemExit("The manifest is not W1's declared parity variant of this case")
    constants = json.loads((ROOT / 'plc/dry_line/plan_constants.json').read_text())
    layout = dry_plc.Layout(constants)
    result = {'case': str(a.case), 'variant': a.variant, 'manifest': str(a.manifest), 'twin_only': a.twin_only,
              'interventions': 'synthetic_declared', 'program_sha256': constants['program_sha256'],
              'plan_constants_source_manifest': constants['source_manifest']}
    runtime = client = None
    if not a.twin_only:
        runtime = dry_plc.DryPLCRuntime(a.build, a.output / 'runtime')
        result['build_receipt'] = runtime.start()
    binds, shows, exits = stream_plan() if a.variant == 'stream' else ([], {}, [])
    if a.variant == 'exhaust':
        binds = [(START + k * 60, L, body(L, n)) for k, n in enumerate(range(9, 32)) for L in 'AB'] + [(START + 23 * 60, 'A', 'A032')]
    elif a.variant == 'double_bind':
        binds = [(START, 'A', 'A009'), (START + 60, 'A', 'A009')]
    elif a.variant == 'zone_overflow':
        binds = [(START + k * 60, L, body(L, n)) for k, n in enumerate(range(9, 17)) for L in 'AB']
        shows = {'A016': ('CAP_A', START + 8 * 60, None), 'B016': ('CAP_A', START + 8 * 60, None)}
    elif a.variant == 'exit_located':
        exits = [(START, 'A008')]
    elif a.variant == 'token_exited':
        binds = [(START, 'B', 'B009'), (TOKEN_REBIND_TICK, 'B', 'B010')]
        exits = [(TOKEN_EXIT_TICK, 'B009')]
    timeline = {'binds': [], 'exits': [], 'retire': {}}
    token = {'overlaid': 0, 'after_departure': 0, 'items': {}}
    departed = {}  # item -> tick of its exit (block C) or shipment
    try:
        twin = dry_plc.DryTwin(m, layout)
        if not a.twin_only:
            client = dry_plc.DryPLCClient()
        stand_in = TwinOnly(twin)
        counts = {'K': 0, 'C': 0, 'S': 0}
        mismatched, first, digest = 0, [], hashlib.sha256()
        hidden, fault_at, plc_fault, tail = None, None, None, 0
        bind_q, exit_q = list(binds), list(exits)
        hi_words = {'OHi': 0, 'SHi': 0}
        shipped_tick, b023_tick, last_o = None, None, None
        bound_now = {}
        for frame, block, d in transactions(a.case):
            if block == 'K':
                values = dry_plc.block_k(d['tick'], d['raw'], d['exit'])
            elif block == 'C':
                named = r2_named(d['regs'])
                hi, proof, entries, _, _, _ = cell_plc.twin_view(named)
                cands = {}
                for i in range(1, 5):
                    code = named[f'ready{i}']
                    if code:
                        cands[cell_plc.item_name(code)[0]] = cell_plc.item_name(code)
                tick = d['tick']
                images = d['images'] if hidden is None else hide(d['images'], hidden)
                for item, (zone, t0, t1) in shows.items():
                    if zone in images and item in bound_now and t0 <= tick and (t1 is None or tick < t1):
                        images = show(images, item, zone)
                exit_item = None
                if exit_q and exit_q[0][0] <= tick:
                    exit_item = exit_q.pop(0)[1]
                    timeline['exits'].append({'tick': tick, 'item': exit_item})
                values = dry_plc.block_c(tick, hi, proof, entries, images, cands, layout, exit_item=exit_item)
                if exit_item is not None:
                    departed[exit_item] = tick
                tok = token_item(a.variant, tick, shipped_tick) if a.variant in TOKEN_VARIANTS else None
                if tok is not None and fault_at is None:
                    values['CTokItem'] = [cell_plc.item_code(tok)]
                    token['overlaid'] += 1
                    token['items'][tok] = token['items'].get(tok, 0) + 1
                    token['after_departure'] += tok in departed and departed[tok] < tick
            else:
                tick = d['tick']
                if shipped_tick is not None and b023_tick is None and a.variant == 'stream':
                    b023_tick = shipped_tick + B023_AFTER_SHIP
                    bind_q.append((b023_tick, 'B', 'B023'))
                    shows['B023'] = ('CAP_B', b023_tick, b023_tick + SHOW_TICKS)
                now = {}
                while bind_q and bind_q[0][0] <= tick and bind_q[0][1] not in now:
                    _, L, item = bind_q.pop(0)
                    now[L] = item
                images = d['images']
                pending = {**bound_now, **{item: True for item in now.values()}}
                for item, (zone, t0, t1) in shows.items():
                    if zone in images and item in pending and t0 <= tick and (t1 is None or tick < t1):
                        images = show(images, item, zone)
                values = dry_plc.block_s(tick, images, d['fill'], d['weigh'], d['clear'], layout, binds=now)
                if a.variant == 'unknown' and tick >= START and fault_at is None:
                    values['WBody'][0] = cell_plc.item_code('A030')
                if a.variant == 'unbound_bit' and tick >= START:
                    values['SPres'][layout.inbound.index('CAP_A')] |= 1 << 19
                for item in now.values():
                    bound_now[item] = True
            for w in hi_words:
                if any(values.get(w, ())):
                    hi_words[w] += 1
            tick = values['Tick'][0]
            if a.twin_only:
                regs = qw = ql = None
            else:
                o, qw, ql, regs = client.exchange(values)
            counts[block] += 1
            was_halted = twin.halted
            fault = twin.admit(values)
            if not twin.halted:
                if block == 'K':
                    twin.scan_k(tick, *dry_plc.view_k(values))
                elif block == 'C':
                    twin.scan_c(tick, *dry_plc.view_c(values, layout))
                else:
                    twin.scan_s(tick, *dry_plc.view_s(values, layout))
            if twin.halted and not was_halted:
                fault_at = {'frame': frame, 'block': block, 'tick': tick, 'fault': list(twin.ids.fault),
                            'name': dry_plc.ID_FAULTS[twin.ids.fault[0]]}
            if a.twin_only:
                o = stand_in.outputs()
                o['SafeLatched'] = [int(twin.halted)]
            enc = dry_plc.encode(twin)
            if fault_at is None:
                diff = {} if a.twin_only else dry_plc.compare(o, enc)
                bad = bool(diff) or o['SafeLatched'][0]
            else:
                diff = {k: [list(o[k]), list(enc[k])] for k in ('IdFault', 'IdFaultCode') if list(o[k]) != list(enc[k])}
                bad = bool(diff) or not o['SafeLatched'][0]
                plc_fault = [o['IdFault'][0], o['IdFaultCode'][0]]
            if bad:
                mismatched += 1
                if len(first) < 10:
                    first.append({'frame': frame, 'block': block, 'tick': tick, 'safe_latched': o['SafeLatched'][0],
                                  'diff': {k: [list(v[0])[:24], list(v[1])[:24]] for k, v in diff.items()}})
            if not a.twin_only:
                digest.update(json.dumps({'block': block, 'tick': tick, 'written': regs, 'qw': qw, 'ql': ql}, separators=(',', ':')).encode())
            if block == 'S' and values.get('IdBind') and fault_at is None:
                codes = values['IdBind']
                for lane, code in enumerate(codes):
                    if code:
                        timeline['binds'].append({'tick': tick, 'item': cell_plc.item_name(code), 'slot': o['IdBindSlot'][lane]})
                if 'B023' in [cell_plc.item_name(c) for c in codes]:
                    timeline['retire']['after'] = {'ONPending': o['ONPending'][0], 'OPdItem': list(o['OPdItem']),
                                                   'SNExt': o['SNExt'][0], 'SXState': list(o['SXState'])}
                    if last_o is not None:
                        timeline['retire']['before'] = last_o
            if block == 'S':
                last_o = {'ONPending': o['ONPending'][0], 'OPdItem': list(o['OPdItem']), 'SNExt': o['SNExt'][0],
                          'SXState': list(o['SXState'])}
            if block == 'C':
                req = [cell_plc.item_name(c) for c in o['OColReq']]
                if hidden is None and req[1] and fault_at is None:
                    hidden = req[1]
                    timeline['hidden'] = {'tick': tick, 'item': hidden}
                if o['OShipped'][0] and shipped_tick is None:
                    shipped_tick = tick
                    timeline['shipped_tick'] = tick
                    if hidden is not None:
                        departed.setdefault(hidden, tick)
            if fault_at is not None:
                tail += 1
                if tail > FAULT_TAIL:
                    break
        result['final'] = {k: list(o[k]) for k in ID_WORDS}
        result['final']['SafeLatched'] = o['SafeLatched'][0]
        result['final']['IdSlotHi'] = list(o['IdSlotHi'])
        result.update(transactions=counts, mismatched_transactions=mismatched, first_mismatches=first, timeline=timeline,
                      fault_at=fault_at, plc_fault=plc_fault, high_word_transactions=hi_words,
                      twin_bound_slots=[s for s in range(1, dry_plc.SLOTS + 1) if twin.ids.is_bound(s)],
                      twin_completed=list(twin.cell.cell.completed), twin_shipped=[r['item_id'] for r in twin.outbound.shipped],
                      rows_sha256=None if a.twin_only else digest.hexdigest())
        checks = {'zero_mismatches': mismatched == 0}
        result['token'] = {**token, 'departed': departed}
        if a.variant in ('token_shipped', 'token_exited'):
            fin = result['final']
            checks.update(no_fault=fault_at is None and fin['IdFault'] == [0] and fin['SafeLatched'] == 0,
                          a000_shipped_by_collect=result['twin_shipped'] == ['A000']
                          and timeline.get('shipped_tick') == timeline.get('hidden', {}).get('tick', -1) + 30)
            if a.variant == 'token_shipped':
                checks.update(frees=fin['IdFrees'] == [1], token_named_a000_after_its_shipment=token['after_departure'] >= 400)
            else:
                b010 = [b['slot'] for b in timeline['binds'] if b['item'] == 'B010']
                checks.update(binds_and_frees=fin['IdBinds'] == [2] and fin['IdFrees'] == [2],
                              exit_then_reuse=[e['item'] for e in timeline['exits']] == ['B009']
                              and [b['slot'] for b in timeline['binds'] if b['item'] == 'B009'] == [19] and b010 == [19],
                              token_named_b009_after_its_exit=token['after_departure'] >= 400)
        elif a.variant == 'stream':
            fin = result['final']
            zi = {z: k + 1 for k, z in enumerate(layout.inbound)}
            resident = {s: zi[RESIDENT_ZONES[(s - 33) // 2].format('AB'[(s - 33) % 2])] for s in range(33, 43)}
            ret = timeline['retire']
            checks.update(
                no_fault=fault_at is None and fin['IdFault'] == [0] and fin['SafeLatched'] == 0,
                binds_and_frees=fin['IdBinds'] == [30] and fin['IdFrees'] == [2],
                bind_slots_in_order=[b['slot'] for b in timeline['binds']] == expected_bind_slots()
                and [b['item'] for b in timeline['binds']][-2:] == ['A023', 'B023'],
                exit_then_reuse=[e['item'] for e in timeline['exits']] == ['B021'],
                slots_1_to_46_bound=result['twin_bound_slots'] == list(range(1, 47)),
                high_slots_located=all(fin['IdSlotHi'][s - 19] & 63 == z for s, z in resident.items()),
                high_words_used=hi_words['OHi'] > 0 and hi_words['SHi'] > 0,
                a000_retired_at_rebind=bool(ret.get('before')) and 1 in ret['before']['OPdItem'] and 1 not in ret['after']['OPdItem']
                and ret['after']['ONPending'] == ret['before']['ONPending'] - 1,
                recorded_flow_kept=result['twin_completed'] == ['A000', 'B000'] and result['twin_shipped'] == ['A000']
                and timeline.get('shipped_tick') == timeline.get('hidden', {}).get('tick', -1) + 30)
        else:
            exp = EXPECTED_FAULT[a.variant]
            value = layout.inbound.index(exp[1]) + 1 if isinstance(exp[1], str) else exp[1]
            checks.update(twin_fault_as_declared=bool(fault_at) and fault_at['fault'] == [exp[0], value],
                          plc_fault_equal=plc_fault == [exp[0], value] if not a.twin_only else True,
                          tail_compared=tail > FAULT_TAIL)
            if a.variant == 'token_unknown':
                checks['fault_at_token_tick'] = bool(fault_at) and fault_at['block'] == 'C' and fault_at['tick'] == TOKEN_TICK
            elif a.variant == 'token_returns':
                due = None if timeline.get('shipped_tick') is None else timeline['shipped_tick'] + RETURN_AGAIN
                checks['fault_when_a000_returns'] = bool(fault_at) and due is not None and fault_at['block'] == 'C' \
                    and due <= fault_at['tick'] < due + 30 and token['items'].get('B000', 0) == RETURN_AGAIN // 30 - RETURN_OTHER // 30
        result.update(checks=checks, passed=all(checks.values()))
    finally:
        if client:
            client.close()
        if runtime:
            result['runtime_exit'] = runtime.stop()
    (a.output / 'summary.json').write_text(json.dumps(result, indent=2, default=str))
    print(json.dumps({k: v for k, v in result.items() if k not in ('timeline',)}, indent=2, default=str))
    sys.exit(0 if result.get('passed') else 1)


if __name__ == '__main__':
    main()
