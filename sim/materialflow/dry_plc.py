"""Dry-line PLC (sub-phase R4): image builders, twin witness, encoders, Modbus client and runtime owner.

Register layout: sim/materialflow/dry_io.py. Program: plc/dry_line/DryLineControl.st (setup/gen_dry_plc.py).
`DryTwin` holds the unchanged Python controllers (the R2 CellTwin, two CapControl, two FillerControl, two WeighControl,
HandlingDryChain, OutboundControl) wired exactly as the cycle driver wires them, including its glue:
- block C: outbound step first; the cell's ready bodies from the PICK candidate and that lane's weigh claims (as
  robot.image does); the outbound claims; the cell; the cell's messages handled by the endpoints at once, replies to
  the next scan;
- block K: the capper exit-beam tag hold, then each capper;
- block S: capper permit and availability, weigher, PICK availability per lane; fillers with the feed interlock;
  the inbound transport.
Its encoded state must equal the PLC's output image after every transaction.
"""
from __future__ import annotations

from dataclasses import replace
import json
import math
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import time

from sim.materialflow import cell_plc, dry_io, planned_stop

ROOT = Path(__file__).resolve().parents[2]
PORT = 15205
BODIES = 9
CAP_STATES = ('IDLE', 'CENTER', 'WAIT_LID', 'LOWER_PUSH', 'OPEN_ESCAPE', 'PUSH', 'RELIEVE', 'LIFT_PUSH', 'RETRACT_PUSH',
              'DROP', 'PRESS', 'UNLOAD', 'OPEN_GUIDES', 'LOWER_BODY_STOP', 'DONE', 'FAULT')
FILL_STATES = ('IDLE', 'CLAMP', 'LOWER', 'FILL', 'TAIL', 'RAISE', 'UNCLAMP', 'DONE', 'FAULT')
RES_STATES = {'RESERVED': 1, 'IN_TRANSIT': 2, 'EXPIRED_UNUSED': 3, 'FAULT_HELD': 4, 'CLAIMED_RECEIVED': 5,
              'RECONCILED_RECEIVED': 6, 'RECONCILED_DIVERTED': 7}  # S0-6P
REC_OUTCOMES = {'RECONCILED_RECEIVED': 1, 'RECONCILED_DIVERTED': 2}
CAP_BITS = ('body_present', 'indexed', 'stopped', 'guides_closed', 'guides_open', 'body_stop_up', 'body_stop_down',
            'source_ready', 'source_stop_up', 'source_stop_down', 'pusher_home', 'pusher_feed', 'pusher_relieved',
            'pusher_up', 'pusher_down', 'fingers_in', 'fingers_out', 'head_up', 'head_down', 'lid_at_nest', 'lid_seated')
FILL_BITS = ('indexed', 'stopped', 'clamp_closed', 'clamp_open', 'nozzle_down', 'nozzle_up')
WEIGH_BITS = ('indexed', 'stopped', 'lid_present')
CAP_CMD = ('hold', 'guides_close', 'body_stop_down', 'source_stop_down', 'pusher_down', 'fingers_out', 'head_down', 'creep',
           'source_belt', 'departure')
PUSHER = ('home', 'feed', 'relieve')
LANES = ('A', 'B')
ZONE_FIELDS = ('present', 'fully_inside', 'approach', 'seated', 'stopped')


SLOTS = 64  # S1 W4: identity slots; 49 bodies at most coexist (32 inbound + 16 outbound zones + the cell), margin 15
LOW_SLOTS = 32  # the DWORD zone masks carry slots 1..32; slots 33..64 travel in one high-slot word per zone
HI_FLAG_BITS = 8  # high-slot word: bits 0-6 slot, 7 more than one high slot, 8-12 the ZONE_FIELDS flags, 13-15 reserved
ID_FAULTS = {1: 'unknown_code', 2: 'slots_exhausted', 3: 'bind_refused', 4: 'zone_image_unrepresentable',
             5: 'unbound_slot_in_image', 6: 'exit_refused'}
C_CODE_WORDS = ('CTokItem', 'CQTag', 'CBodyTag', 'CEntryTag', 'CPickCand', 'ORecItem')
S_CODE_WORDS = ('FItem', 'WBody')
MASK_WORDS = ('Pres', 'Fully', 'Appr', 'Seat', 'Stop')


class IdentityFault(Exception):
    def __init__(self, code, value):
        super().__init__(f'{ID_FAULTS[code]} ({value})')
        self.code, self.value = code, value


def lane_code_valid(lane, code):
    """A body code of lane 1 (A) or 2 (B): lane * 1000 + n + 1 with n in 0..998 (cell_plc.item_code)."""
    return lane * 1000 + 1 <= code <= lane * 1000 + 999


class SlotTable:
    """S1 W4: the dry PLC's identity table (DryLineProgram.st.in IdTable), mirrored for the twin and the image builders.

    `code[s]` is the current or last occupant of slot s (0 never bound); `bound` has bit s-1 set while s is bound.
    Pre-placed bodies are bound at configuration, lane A then lane B, so with 9 bodies per lane slot = the old dense
    index. A boundary entry binds the lowest free slot; shipment or an external exit frees it. A slot's records are
    retired when it is bound again (lazily), so a freed body reads as before until then."""

    def __init__(self, bodies_per_lane=9):
        if type(bodies_per_lane) is not int or not 1 <= bodies_per_lane <= SLOTS // 2:
            raise ValueError('Pre-placed bodies per lane must be 1..32')
        self.bodies_per_lane = bodies_per_lane
        self.code = [0] * (SLOTS + 1)
        self.bound = 0
        for k in range(2 * bodies_per_lane):
            self.code[k + 1] = (k // bodies_per_lane + 1) * 1000 + k % bodies_per_lane + 1
            self.bound |= 1 << k
        self.binds = self.frees = 0
        self.bind_slot = [0, 0]
        self.fault = None  # (fault code, offending code/slot/zone) once the table has faulted

    def is_bound(self, s):
        return 1 <= s <= SLOTS and bool(self.bound >> (s - 1) & 1)

    def slot_of(self, code):
        """The slot that currently binds `code`, else 0."""
        if code <= 0:
            return 0
        for s in range(1, SLOTS + 1):
            if self.code[s] == code and self.bound >> (s - 1) & 1:
                return s
        return 0

    def slot_any(self, code):
        """The slot whose current or last occupant is `code`, else 0 (the slot's records are still that body's)."""
        if code <= 0:
            return 0
        for s in range(1, SLOTS + 1):
            if self.code[s] == code:
                return s
        return 0

    def item_of(self, s):
        return cell_plc.item_name(self.code[s]) if 1 <= s <= SLOTS and self.code[s] else None

    def idx(self, item):
        return 0 if item is None else self.slot_any(cell_plc.item_code(item))

    def free_slot(self, taken=0):
        for s in range(1, SLOTS + 1):
            if not (self.bound | taken) >> (s - 1) & 1:
                return s
        return 0

    def preview(self, codes):
        """code -> slot that binding `codes` (lane A first) would assign, for the image builders of the same block."""
        out, taken = {}, 0
        for lane, code in enumerate(codes, 1):
            if code and lane_code_valid(lane, code) and not self.slot_of(code) and code not in out:
                s = self.free_slot(taken)
                if s:
                    out[code] = s
                    taken |= 1 << (s - 1)
        return out

    def bind(self, lane, code):
        if not lane_code_valid(lane, code) or self.slot_of(code):
            raise IdentityFault(3, code)
        s = self.free_slot()
        if not s:
            raise IdentityFault(2, code)
        self.code[s] = code
        self.bound |= 1 << (s - 1)
        self.binds += 1
        self.bind_slot[lane - 1] = s
        return s

    def free(self, s):
        self.bound &= ~(1 << (s - 1))
        self.frees += 1


_DEFAULT_IDS = SlotTable(9)


def idx(item):
    """Pre-placed identity of the recorded traces (9 bodies per lane): slot = the dense index."""
    if item is None:
        return 0
    s = _DEFAULT_IDS.slot_of(cell_plc.item_code(item))
    if not s:
        raise cell_plc.ImageRefused(f'body outside the pre-placed 2 x {BODIES} identities: {item}')
    return s


def item_of(i):
    return _DEFAULT_IDS.item_of(i)


def mask(items):
    m = 0
    for item in items:
        m |= 1 << (idx(item) - 1)
    return m


def unmask(m):
    return tuple(item_of(k + 1) for k in range(32) if m >> k & 1)


def bits(obj, names):
    return sum(1 << i for i, n in enumerate(names) if getattr(obj, n))


Q = cell_plc.quantize
DQ = cell_plc.dequantize
FIX = cell_plc.out_fixed


def _t(x):
    return -1 if x is None else x


class Layout:
    def __init__(self, constants):
        self.inbound = constants['zone_order']['inbound']
        self.outbound = constants['zone_order']['outbound']
        self.bodies_per_lane = constants.get('constants', {}).get('bodies_per_lane', BODIES)
        self.ids = SlotTable(self.bodies_per_lane)  # S1 W4: replaced by a fresh table for each DryTwin


# ------------------------------------------------------------------------------------------------- input builders
def block_c(tick, hi, proof_image, entries, out_images, pick_candidates, layout, decision=None, collection_paused=False,
            exit_item=None, planned_stop=None):
    """Cell + outbound inputs. `hi.ready_bodies` is ignored: the PLC builds ready bodies from its own weigh claims.

    `decision` (S0-6P): the ORecSeq/ORecItem/ORecOutcome words of a reconciliation decided by DryTwin.reconcile; omitted
    means none (zeros). `collection_paused` (S1 W1): the OColPause word (external boundary collection paused).
    `exit_item` (S1 W4): the IdExit word, a body exchanged out of the testbed (its slot is freed).
    `planned_stop` (S1 W5): the (PStopSeq, PStopCmd) words; omitted means none (zeros)."""
    v = cell_plc.build_inputs(tick, replace(hi, ready_bodies=()), proof_image, entries, set(), [], [])
    out = {'Block': [1], 'Tick': [tick], 'CFlags': [v['flags']], 'CTokKind': [v['tok_kind']], 'CTokState': [v['tok_state']],
           'CTokItem': [v['tok_item']], 'CQTag': [v['q_tag']], 'CBodyTag': [v['body_tag']], 'CLidTag': [v['lid_tag']],
           'CScrap': [v['scrap_count']], 'CEntryTag': [v['entry_tag_good'], v['entry_tag_reject']],
           'CPickCand': [cell_plc.item_code(pick_candidates.get(L)) for L in LANES],
           'CGripLoad': [v['grip_load']], 'CQLoad': [v['q_load']],
           'CProof': [v[k] for k in cell_plc.IL_FIELDS[7:28]], 'CEntryLoad': [v['entry_load_good'], v['entry_load_reject']]}
    out.update(zone_fields('O', out_images, layout.outbound, layout.ids))
    out['OAvail'] = [sum(1 << k for k, z in enumerate(layout.outbound) if out_images[z].available)]
    if decision:
        out.update(decision)
    if collection_paused:
        out['OColPause'] = [1]
    if exit_item is not None:
        out['IdExit'] = [cell_plc.item_code(exit_item)]
    if planned_stop is not None and any(planned_stop):
        out['PStopSeq'], out['PStopCmd'] = [planned_stop[0]], [planned_stop[1]]
    return out


def zone_fields(prefix, images, order, ids=None, extra=None):
    """Zone masks over slots 1..32 and, per zone, the high-slot word of a body in slots 33..64 (S1 W4).

    `ids` defaults to the pre-placed table; `extra` maps codes bound in this same block (SlotTable.preview) to slots."""
    ids = ids or _DEFAULT_IDS
    extra = extra or {}

    def slot(item):
        code = cell_plc.item_code(item)
        s = ids.slot_of(code) or extra.get(code, 0)
        if not s:
            raise cell_plc.ImageRefused(f'body without an identity slot in a zone image: {item}')
        return s

    out = {prefix + f: [] for f in MASK_WORDS}
    out[prefix + 'Hi'] = []
    for z in order:
        img = images[z]
        sets = [{slot(item) for item in getattr(img, key)} for key in ZONE_FIELDS]
        for f, s in zip(MASK_WORDS, sets):
            out[prefix + f].append(sum(1 << (k - 1) for k in s if k <= LOW_SLOTS))
        high = sorted(set().union(*sets) - set(range(1, LOW_SLOTS + 1)))
        word = 0
        if high:
            h = high[0]
            word = h | (128 if len(high) > 1 else 0) | sum(1 << (HI_FLAG_BITS + j) for j, s in enumerate(sets) if h in s)
        out[prefix + 'Hi'].append(word)
    out[prefix + 'Enc'] = [Q(images[z].encoder_m) for z in order]
    out[prefix + 'Belt'] = [Q(images[z].belt_speed_m_s) for z in order]
    return out


def block_k(tick, raw, exit_blocked):
    return {'Block': [2], 'Tick': [tick], 'KBody': [cell_plc.item_code(raw[L].body_id) for L in LANES],
            'KSrcLid': [cell_plc.lid_code(raw[L].source_lid_id) for L in LANES], 'KLid': [cell_plc.lid_code(raw[L].lid_id) for L in LANES],
            'KBits': [bits(raw[L], CAP_BITS) for L in LANES], 'KExit': [int(bool(exit_blocked[L])) for L in LANES],
            'KPress': [Q(raw[L].press_force_N) for L in LANES]}


def block_s(tick, images, fill, weigh, pick_clear, layout, binds=None):
    """`binds` (S1 W4): lane -> body entering at that lane's boundary in this block (the IdBind words)."""
    out = {'Block': [3], 'Tick': [tick]}
    codes = [cell_plc.item_code((binds or {}).get(L)) for L in LANES]
    out.update(zone_fields('S', images, layout.inbound, layout.ids, layout.ids.preview(codes)))
    out['SAvail'] = [sum(1 << k for k, z in enumerate(layout.inbound) if images[z].available)]
    out.update(FItem=[cell_plc.item_code(fill[L].item_id) for L in LANES], FBits=[bits(fill[L], FILL_BITS) for L in LANES],
               FLoad=[Q(fill[L].load_kg) for L in LANES], FFlow=[Q(fill[L].nozzle_flow_kg_s) for L in LANES],
               FValve=[Q(fill[L].valve_position) for L in LANES],
               WBody=[cell_plc.item_code(weigh[L].body_id) for L in LANES], WBits=[bits(weigh[L], WEIGH_BITS) for L in LANES],
               WGross=[Q(weigh[L].gross_kg) for L in LANES], PickClear=[int(pick_clear['A']) | int(pick_clear['B']) << 1])
    if any(codes):
        out['IdBind'] = codes
    return out


# ------------------------------------------------------------------------------------------------------ twin views
def view_c(v, layout):
    from sim.materialflow.dry_chain import ZoneReading
    named = {'flags': v['CFlags'][0], 'tok_kind': v['CTokKind'][0], 'tok_state': v['CTokState'][0], 'tok_item': v['CTokItem'][0],
             'q_tag': v['CQTag'][0], 'body_tag': v['CBodyTag'][0], 'lid_tag': v['CLidTag'][0], 'scrap_count': v['CScrap'][0],
             'entry_tag_good': v['CEntryTag'][0], 'entry_tag_reject': v['CEntryTag'][1], 'n_ready': 0,
             'grip_load': v['CGripLoad'][0], 'q_load': v['CQLoad'][0], 'entry_load_good': v['CEntryLoad'][0],
             'entry_load_reject': v['CEntryLoad'][1], 'n_out_replies': 0, 'n_in_replies': 0}
    for k in range(1, 5):
        named.update({f'ready{k}': 0, f'gross{k}': 0, f'claimed{k}': 0})
    named.update(dict(zip(cell_plc.IL_FIELDS[7:28], v['CProof'])))
    hi, proof, entries, _, _, _ = cell_plc.twin_view(named)
    images = zone_view('O', v, layout.outbound, v['OAvail'][0], ZoneReading, layout.ids)
    cands = {L: cell_plc.item_name(c) for L, c in zip(LANES, v['CPickCand'])}
    paused = bool(v.get('OColPause', [0])[0])
    return hi, proof, entries, images, cands, paused


def view_pstop(v):
    """S1 W5: the planned-stop command words of a block C image (zeros when absent)."""
    return v.get('PStopSeq', [0])[0], v.get('PStopCmd', [0])[0]


def zone_view(prefix, v, order, avail, ZoneReading, ids=None):
    """Decode the zone masks (slots 1..32) and high-slot words (33..64) against the slot table (after its binds)."""
    ids = ids or _DEFAULT_IDS
    his = v.get(prefix + 'Hi') or [0] * len(order)
    out = {}
    for k, z in enumerate(order):
        h = his[k]
        sets = {}
        for j, (f, key) in enumerate(zip(MASK_WORDS, ZONE_FIELDS)):
            m = v[prefix + f][k]
            slots = [s + 1 for s in range(LOW_SLOTS) if m >> s & 1]
            if h & 127 and h >> (HI_FLAG_BITS + j) & 1:
                slots.append(h & 127)
            sets[key] = tuple(ids.item_of(s) for s in slots)
        out[z] = ZoneReading(**sets, encoder_m=DQ(v[prefix + 'Enc'][k]), belt_speed_m_s=DQ(v[prefix + 'Belt'][k]),
                             available=bool(avail >> k & 1))
    return out


def view_k(v):
    from sim.materialflow.capping import CapReading
    raw = {}
    for i, L in enumerate(LANES):
        b = v['KBits'][i]
        raw[L] = CapReading(body_id=cell_plc.item_name(v['KBody'][i]), source_lid_id=cell_plc.lid_name(v['KSrcLid'][i]),
                            lid_id=cell_plc.lid_name(v['KLid'][i]), press_force_N=DQ(v['KPress'][i]),
                            **{n: bool(b >> j & 1) for j, n in enumerate(CAP_BITS)})
    return raw, {L: bool(v['KExit'][i]) for i, L in enumerate(LANES)}


def view_s(v, layout):
    from sim.materialflow.dry_chain import ZoneReading
    from sim.materialflow.filling import FillerReading
    from sim.materialflow.weighing import WeighReading
    images = zone_view('S', v, layout.inbound, v['SAvail'][0], ZoneReading, layout.ids)
    fill = {L: FillerReading(item_id=cell_plc.item_name(v['FItem'][i]), load_kg=DQ(v['FLoad'][i]),
                             nozzle_flow_kg_s=DQ(v['FFlow'][i]), valve_position=DQ(v['FValve'][i]),
                             **{n: bool(v['FBits'][i] >> j & 1) for j, n in enumerate(FILL_BITS)}) for i, L in enumerate(LANES)}
    weigh = {L: WeighReading(body_id=cell_plc.item_name(v['WBody'][i]), gross_kg=DQ(v['WGross'][i]),
                             **{n: bool(v['WBits'][i] >> j & 1) for j, n in enumerate(WEIGH_BITS)}) for i, L in enumerate(LANES)}
    clear = {L: bool(v['PickClear'][0] >> i & 1) for i, L in enumerate(LANES)}
    return images, fill, weigh, clear


# ------------------------------------------------------------------------------------------------------------ twin
class DryTwin:
    pstop = pstop_key = None  # S1 W5 class defaults: twins pickled before W5 (C3 checkpoints) restore without them
    pstop_wet = 3
    # M1e-a revision 16 (S1_M1EA_SMOKE "Seventh continuation"; DryLineProgram.st.in TokLeft): tok_word is the CTokItem
    # word of the block-C image last admitted; tok_left the code of a body that left (exit or shipment) while that word
    # named it, admitted in the token word for as long as the word keeps naming it. Class defaults: earlier pickled twins
    # and bare test twins start without a departed token.
    tok_word = tok_left = 0

    def __init__(self, m, layout):
        from sim.materialflow.capping import CapControl
        from sim.materialflow.dry_chain import ZoneSpec
        from sim.materialflow.filling import FillerControl
        from sim.materialflow.handling import HandlingDryChain
        from sim.materialflow.receiving import OutboundControl
        from sim.materialflow.weighing import WeighControl
        plan = m['plan']
        design = json.loads((ROOT / 'configs/design/material_chain_v2.json').read_text())
        self.layout = layout
        self.cell = cell_plc.CellTwin(m['robot_transfer_plan'], m['unload_plan'], m['q502_proof_plan'], m['order_count'])
        self.caps = {L: CapControl(m['capper_plan']) for L in LANES}
        self.fills = {L: FillerControl(plan) for L in LANES}
        self.weighs = {L: WeighControl(m['package']['nominal_sealed_gross_kg'], plan['weigh_gross_tolerance_kg'], plan['weigh_settle_s'])
                       for L in LANES}
        self.inbound = HandlingDryChain([ZoneSpec(**z) for z in m['zones']], m['lane_paths'], body_length=design['package']['body_size_m'][0],
                                        acceleration=design['mechanical_rules']['acceleration_limit_m_s2'], scan_s=plan['control_period_s'],
                                        anchor_distance=plan['encoder_anchor_distance_m'])
        self.outbound = OutboundControl(m['outbound_plan'])
        self.out_replies, self.in_replies = [], []
        self.cap_cmd = {L: None for L in LANES}
        self.cap_image = {L: None for L in LANES}
        self.weigh_permit = {L: False for L in LANES}
        self.fill_cmd = {L: None for L in LANES}
        self.feed = {L: 0. for L in LANES}
        self.out_cmd = {}
        self.cell_encoded = None
        self.last = {}
        self.rec_seq = 0  # S0-6P: last reconciliation decision written to the PLC
        self.dock_scan = (0, 0)  # S1 W1: (outbound events counted, dock_full refusals among them)
        # S1 W4: a fresh identity table for this twin, shared with the image builders through the layout
        layout.ids = SlotTable(layout.bodies_per_lane)
        self.ids = layout.ids
        self.n_shipped = 0
        # S1 W5: the planned stop (opt-in by the plan key); pstop_wet stands for PStopWetHeld + 2 * PStopWetFree (the dry
        # program's constants TRUE, TRUE; a plant driver sets it from the wet statements)
        self.pstop_key = planned_stop.from_plan(plan)
        self.pstop = planned_stop.new_state() if self.pstop_key is not None else None
        self.pstop_wet = 3

    # ---------------------------------------------------------------------------------------- S1 W4 identity gate
    @property
    def halted(self):
        return self.ids.fault is not None

    def _exit_blocked(self, item):
        """IdExit refusal (fault 6) besides an unbound code: the body is still somewhere the controllers track it."""
        o, tr, tin = self.outbound, self.outbound.transport, self.inbound
        if item in tin.locations or item in tr.locations:
            return True
        if any(r['item_id'] == item for t in (tin, tr) for r in t.active.values()):
            return True
        if any(p.item == item for t in (tin, tr) for p in t.positioners.values()):
            return True
        rows = {r.item_id: r for r in o.robot_book.records.values()}
        if item in rows and rows[item].state in ('RESERVED', 'IN_TRANSIT', 'FAULT_HELD'):
            return True
        if any(r['item_id'] == item and r['state'] == 'STARTED' for r in tin.external.values()):
            return True
        return (any(r['item_id'] == item for r in o.collect_requests.values())
                or any(v[0] == item for v in o.rest_start.values()))

    def _gate(self, v, prefix, n_zones, code_words, tok_left=0):
        ids = self.ids
        for name in code_words:
            for code in v.get(name, ()):
                if code and not ids.slot_of(code) and not (name == 'CTokItem' and tok_left and code == tok_left):
                    raise IdentityFault(1, code)
        his = v.get(prefix + 'Hi') or [0] * n_zones
        for z, h in enumerate(his, 1):
            s, more, flags, reserved = h & 127, h >> 7 & 1, h >> HI_FLAG_BITS & 31, h >> 13
            if h and (more or reserved or not LOW_SLOTS < s <= SLOTS or (flags and not s)):
                raise IdentityFault(4, z)
        for z in range(n_zones):
            m = 0
            for f in MASK_WORDS:
                m |= v[prefix + f][z]
            if his[z]:
                m |= 1 << ((his[z] & 127) - 1)
            bad = m & ~ids.bound
            if bad:
                raise IdentityFault(5, (bad & -bad).bit_length())

    def admit(self, values):
        """The PLC's identity gate for one block image, before any controller step (DryLineProgram.st.in): bindings
        (block S) and an exit (block C), then the body codes, the high-slot words and every mask bit. The first failure
        latches the PLC; the twin halts there. Returns the fault (code, value) or None."""
        if self.halted:
            return self.ids.fault
        ids, block = self.ids, values['Block'][0]
        try:
            if block == 1:
                code = values.get('IdExit', [0])[0]
                tok = self.tok_word = values.get('CTokItem', [0])[0]
                if code:
                    s = ids.slot_of(code)
                    if not s or self._exit_blocked(cell_plc.item_name(code)):
                        raise IdentityFault(6, code)
                    ids.free(s)
                    if code == tok:  # revision 16, step 1: the token names the body that just left
                        self.tok_left = code
                if tok != self.tok_left:  # revision 16, step 2: the token moved on
                    self.tok_left = 0
                self._gate(values, 'O', len(self.layout.outbound), C_CODE_WORDS, self.tok_left)
            elif block == 2:
                for code in values.get('KBody', ()):
                    if code and not ids.slot_of(code):
                        raise IdentityFault(1, code)
            elif block == 3:
                for lane, code in enumerate(values.get('IdBind', [0, 0]), 1):
                    if code:
                        ids.bind(lane, code)
                self._gate(values, 'S', len(self.layout.inbound), S_CODE_WORDS)
        except IdentityFault as f:
            ids.fault = (f.code, f.value)
        return ids.fault

    def _free_shipped(self):
        """S1 W4: a body shipped at the boundary frees its slot (after the outbound step, as the PLC after O.Step).
        Revision 16, step 1: if the admitted block-C image's token word names the shipped body, tok_left takes its code."""
        for row in self.outbound.shipped[self.n_shipped:]:
            code = cell_plc.item_code(row['item_id'])
            s = self.ids.slot_of(code)
            if s:
                if self.tok_word and code == self.tok_word:
                    self.tok_left = code
                self.ids.free(s)
        self.n_shipped = len(self.outbound.shipped)

    def reconcile(self, tick, item_id, witness):
        """S0-6P: decide the held delivery of item_id on a native witness (OutboundControl.reconcile_held) and return the
        block-C decision words for the PLC. A refused witness raises ValueError: nothing changes and nothing is written."""
        row = self.outbound.reconcile_held(item_id, witness, tick)
        self.rec_seq += 1
        return {'ORecSeq': [self.rec_seq], 'ORecItem': [cell_plc.item_code(item_id)], 'ORecOutcome': [REC_OUTCOMES[row['state']]]}

    def scan_c(self, tick, hi, proof_image, entries, out_images, cands, paused=False, pstop=(0, 0)):
        from sim.materialflow.handling import ReadyBody
        if self.pstop is not None:  # S1 W5: the command, at the top of block C
            planned_stop.apply_command(self.pstop, *pstop)
        if self.outbound.collection is not None:  # S1 W1: as the PLC reads OColPause before its outbound step
            self.outbound.set_collection(not paused)
        self.out_cmd = self.outbound.step(tick, out_images, entries)
        self._free_shipped()
        claimed = {row['item_id'] for row in self.outbound.pending.values() if row['reported_received_tick'] is not None}
        ready = tuple(ReadyBody(c, L, float(self.weighs[L].claims[c]['reported_gross_kg']))
                      for L, c in cands.items() if c and c in self.weighs[L].claims)
        if self.pstop is not None:  # S1 W5: the ready list is withheld while stopping or stopped
            if planned_stop.withholding(self.pstop):
                self.pstop['held_orders'] = len(ready)
                ready = ()
            else:
                self.pstop['held_orders'] = 0
        command, proof_command, inbound, outbound = self.cell.scan(tick, replace(hi, ready_bodies=ready), proof_image, entries,
                                                                   claimed, self.out_replies, self.in_replies)
        self.cell_encoded = cell_plc.encode_twin(self.cell, command, proof_command, inbound, outbound, tick, completed_ring=True)
        for msg in (*inbound, *outbound):  # S1 W4: the endpoints take slots; a message of an unbound body faults
            code = cell_plc.item_code(msg['payload']['item_id'])
            if not self.ids.slot_of(code):
                self.ids.fault = (1, code)
                self.in_replies = self.out_replies = []
                self.last['c'] = (command, proof_command, inbound, outbound)
                return command, proof_command, inbound, outbound
        self.in_replies = [self.inbound.external_endpoint.handle(msg) for msg in inbound]
        self.out_replies = [self.outbound.endpoint.handle(msg) for msg in outbound]
        self.last['c'] = (command, proof_command, inbound, outbound)
        if self.pstop is not None:  # S1 W5: in-flight mask and transitions, at the end of block C
            self.pstop['mask'] = self.pstop_mask()
            planned_stop.transition(self.pstop, self.pstop_wet)
        return command, proof_command, inbound, outbound

    def pstop_mask(self):
        return planned_stop.in_flight(bool(self.inbound.active), bool(self.outbound.transport.active),
                                      [self.caps[L].state for L in LANES], [self.fills[L].state for L in LANES],
                                      [(self.weighs[L].item, bool(self.weigh_permit[L])) for L in LANES],
                                      planned_stop.robot_busy(self.cell.cell))

    def scan_k(self, tick, raw, exit_blocked):
        for L in LANES:
            image = raw[L]
            cap = self.caps[L]
            if cap.state == 'DONE' and exit_blocked[L]:
                image = replace(image, body_id=cap.body, body_present=True)
            self.cap_image[L] = image
            self.cap_cmd[L] = cap.step(tick, image)
        return self.cap_cmd

    def scan_s(self, tick, images, fill, weigh, pick_clear):
        from sim.materialflow.filling import protect_feed
        images = dict(images)
        permits = {}
        for L in LANES:
            ci = self.cap_image[L]
            permits['CAP_' + L] = self.cap_cmd[L]['departure'] if self.cap_cmd[L] else None
            available = bool(ci is not None and self.caps[L].state == 'IDLE' and ci.head_up and ci.body_stop_up and ci.pusher_up
                             and ci.pusher_home and ci.fingers_in and ci.source_ready)
            images['CAP_' + L] = replace(images['CAP_' + L], available=available)
            self.weigh_permit[L] = self.weighs[L].step(tick, weigh[L])
            permits['WEIGH_' + L] = self.weigh_permit[L]
            images['PICK_' + L] = replace(images['PICK_' + L], available=bool(pick_clear[L]))
        for L in LANES:
            cmd = self.fills[L].step(tick, fill[L])
            self.fill_cmd[L] = cmd
            permits['FILL_' + L] = cmd['departure']
            self.feed[L] = protect_feed(cmd['valve'], fill[L])
        permits = {k: v for k, v in permits.items() if v is not None}
        if self.pstop is not None:  # S1 W5: departure gating after the station permits
            planned_stop.gate_permits(self.pstop, permits, ['EXT_' + L for L in LANES], self.layout.inbound)
        self.in_cmd = self.inbound.step(tick, images, permits)
        return self.in_cmd, self.fill_cmd, self.feed


def encode_s1_w1(twin):
    """S1 W1 appended outputs: boundary collection, dock_full back-pressure and the Q502 v9 outside-seated flag."""
    o, e = twin.outbound, {}
    collect = {r['route']: r['item_id'] for r in o.collection_requests()}
    e['OColReq'] = [cell_plc.item_code(collect.get(route)) for route in ('GOOD', 'REJECT')]
    e['OColRest'] = [cell_plc.item_code(o.rest_start[route][0]) if route in o.rest_start else 0 for route in ('GOOD', 'REJECT')]
    e['OShipped'] = [len(o.shipped)]
    e['OColPaused'] = [int(o.collection is not None and not o.collection_enabled)]
    seen, refusals = twin.dock_scan  # dock_full refusals counted from the outbound event log, incrementally
    refusals += sum(1 for ev in o.events[seen:] if ev.get('operation') == 'dock_full_refusal')
    twin.dock_scan = (len(o.events), refusals)
    e['ODockRefusals'] = [refusals]
    unl = twin.cell.cell.unloading
    e['OUDockHold'] = [int(unl is not None and unl.dock_full_since is not None)]
    e['OQ502Outside'] = [int(twin.cell.proof.outside_seated)]
    return e


def encode(twin):
    """Every compared output field from the twin's controllers (cf. setup/gen_dry_plc.py status_lines)."""
    lay = twin.layout
    zi = {z: k + 1 for k, z in enumerate(lay.inbound)}
    zo = {z: k + 1 for k, z in enumerate(lay.outbound)}
    o, tr, tin = twin.outbound, twin.outbound.transport, twin.inbound
    e = {}
    cq = twin.cell_encoded or {}
    e['CellQ'] = [cq.get(f, 0) for f in cell_plc.QW_FIELDS[3:]]
    e['CellL'] = [cq.get(f, 0) for f in cell_plc.QL_FIELDS[1:]]
    if twin.cell_encoded is None:
        e['CellQ'] = e['CellL'] = None
    ids = twin.ids
    idx_, item_of_ = ids.idx, ids.item_of
    # S1 W4: the PLC retires a slot's pending and external-transfer entries when the slot is bound again; until then a
    # freed body's entries read as before. An entry is live while its body is the current or last occupant of a slot.
    live = lambda item: bool(idx_(item))
    rows = {r.item_id: r for r in o.robot_book.records.values()}
    e['ORState'] = [RES_STATES[rows[item_of_(i)].state] if item_of_(i) in rows else 0 for i in range(1, 19)]
    pend = [(t, r) for t, r in o.pending.items() if live(r['item_id'])]
    e['ONPending'] = [len(pend)]
    e['OPdItem'] = [idx_(r['item_id']) if k < len(pend) else 0 for k, (_, r) in enumerate(pend + [(None, {})] * 4) if k < 4]
    e['OPdRoute'] = [(1 if r['route'] == 'GOOD' else 2) if k < len(pend) else 0 for k, (_, r) in enumerate(pend + [(None, {})] * 4) if k < 4]
    e['OPdStable'] = [_t(o.stable.get(t)) if k < len(pend) else 0 for k, (t, _) in enumerate(pend + [(None, {})] * 4) if k < 4]
    e['OPdRecv'] = [_t(r.get('reported_received_tick')) if k < len(pend) else 0 for k, (_, r) in enumerate(pend + [(None, {})] * 4) if k < 4]
    e['OLoc'] = [zo.get(tr.locations.get(item_of_(i)), 0) for i in range(1, 19)]
    e['SLoc'] = [zi.get(tin.locations.get(item_of_(i)), 0) for i in range(1, 19)]
    for prefix, t, zmap, order, n_act in (('O', tr, zo, lay.outbound, 4), ('S', tin, zi, lay.inbound, 8)):
        act = list(t.active.values())
        e[prefix + 'NActive'] = [len(act)]
        e[prefix + 'AItem'] = [idx_(act[k]['item_id']) if k < len(act) else 0 for k in range(n_act)]
        e[prefix + 'ASender'] = [zmap[act[k]['sender']] if k < len(act) else 0 for k in range(n_act)]
        e[prefix + 'AReceiver'] = [zmap[act[k]['receiver']] if k < len(act) else 0 for k in range(n_act)]
        e[prefix + 'Transfers'] = [t.transfer_count]
        e[prefix + 'PItem'] = [idx_(t.positioners[z].item) for z in order]
        e[prefix + 'PBits'] = [int(t.positioners[z].parked) + 2 * int(t.positioners[z].released) + 4 * int(t.positioners[z].remaining is not None)
                               for z in order]
    e['OTransfers'] = [tr.transfer_count]
    e['OLastSeq'] = [o.endpoint.last_sequence]
    requests = o.reconciliation_requests()
    e['ORecReq'] = [cell_plc.item_code(requests.get(route)) for route in ('GOOD', 'REJECT')]
    e['ORecAck'] = [twin.rec_seq]
    e['ORecReason'] = [0]
    e.update(encode_s1_w1(twin))
    e['OCmd'] = [FIX(twin.out_cmd.get(z, 0.)) for z in lay.outbound]
    e['SCmd'] = [FIX(tin.commands.get(z, 0.)) for z in lay.inbound]
    e['SPParkTick'] = [_t(tin.positioners[z].park_tick) for z in lay.inbound]
    e['SPRem'] = [FIX(tin.positioners[z].remaining) if tin.positioners[z].remaining is not None else 0 for z in lay.inbound]
    ext = [r for r in tin.external.values() if live(r['item_id'])]
    e['SNExt'] = [len(ext)]
    e['SXState'] = [({'STARTED': 1, 'REPORTED_RECEIVED': 2}[ext[k]['state']] if k < len(ext) else 0) for k in range(4)]
    e['SXLastSeq'] = [tin.external_endpoint.last_sequence]
    e['Overflow'] = [0]
    for i, L in enumerate(LANES):
        cap, cmd = twin.caps[L], twin.cap_cmd[L]
        e.setdefault('KState', []).append(CAP_STATES.index(cap.state) + 1)
        e.setdefault('KCBody', []).append(cell_plc.item_code(cap.body))
        e.setdefault('KCLid', []).append(cell_plc.lid_code(cap.lid))
        e.setdefault('KPusher', []).append(PUSHER.index(cmd['pusher_position']) + 1 if cmd else 1)
        e.setdefault('KNClaims', []).append(len(cap.claims))
        e.setdefault('KCmd', []).append(sum(1 << j for j, n in enumerate(CAP_CMD) if cmd and cmd[n]))
        e.setdefault('KSince', []).append(_t(cap.since))
        e.setdefault('KStateSince', []).append(cap.state_since)
        e.setdefault('KClaimTick', []).append(list(cap.claims.values())[-1]['tick'] if cap.claims else -1)
        f, fc = twin.fills[L], twin.fill_cmd[L]
        e.setdefault('FState', []).append(FILL_STATES.index(f.state) + 1)
        e.setdefault('FCItem', []).append(cell_plc.item_code(f.item))
        e.setdefault('FNDone', []).append(len(f.completed))
        e.setdefault('FCmd', []).append((int(fc['clamp_close']) + 2 * int(fc['nozzle_lower']) + 4 * int(fc['valve'] == 1.)
                                         + 8 * int(fc['departure']) + 16 * int(twin.feed[L] == 1.)) if fc else 0)
        e.setdefault('FFiltered', []).append(FIX(f.filtered_load))
        e.setdefault('FSince', []).append(_t(f.clamp_since))
        e.setdefault('FSettle', []).append(_t(f.settle_since))
        e.setdefault('FDoneLoad', []).append(FIX(list(f.completed.values())[-1]['reported_load_kg']) if f.completed else 0)
        w = twin.weighs[L]
        e.setdefault('WItem', []).append(cell_plc.item_code(w.item))
        e.setdefault('WNSamples', []).append(len(w.samples))
        e.setdefault('WPermit', []).append(int(bool(twin.weigh_permit[L])))
        e.setdefault('WNClaims', []).append(len(w.claims))
        e.setdefault('WSince', []).append(_t(w.since))
        e.setdefault('WClaimGross', []).append(FIX(list(w.claims.values())[-1]['reported_gross_kg']) if w.claims else 0)
    e.update(encode_s1_w4(twin, zi, zo, rows))
    pst = twin.pstop  # S1 W5
    e.update(planned_stop.outputs(pst, twin.pstop_wet) if pst is not None else planned_stop.ZERO_OUTPUTS)
    return e


def encode_s1_w4(twin, zi, zo, rows):
    """S1 W4 appended outputs: the identity table, its fault, overflow flags and the status of slots 19..64."""
    ids, tr, tin = twin.ids, twin.outbound.transport, twin.inbound
    fault = ids.fault or (0, 0)
    hi = []
    for s in range(19, SLOTS + 1):
        item = ids.item_of(s)
        hi.append(zi.get(tin.locations.get(item), 0) + 64 * zo.get(tr.locations.get(item), 0)
                  + 2048 * (RES_STATES[rows[item].state] if item in rows else 0))
    return {'IdFault': [fault[0]], 'IdFaultCode': [fault[1]], 'IdBinds': [ids.binds], 'IdFrees': [ids.frees],
            'IdBindSlot': list(ids.bind_slot), 'IdOverflow': [4 * int(len(twin.cell.cell.completed) > 4)], 'IdSlotHi': hi}


SKIP = {'Ack', 'BlockEcho', 'SafeLatched', 'ClockFault', 'TickEcho'}


def compare(plc, twin_encoded):
    diff = {}
    for name, _, _ in dry_io.OUTPUTS:
        if name in SKIP:
            continue
        want = twin_encoded.get(name)
        if want is None:
            continue
        if list(plc[name]) != list(want):
            diff[name] = (list(plc[name]), list(want))
    return diff


# ---------------------------------------------------------------------------------------------- client and runtime
class DryPLCClient:
    def __init__(self, port=PORT, timeout=5., relay=None):
        self.socket = relay if relay is not None else socket.create_connection(('127.0.0.1', port), timeout=timeout)
        if relay is None:
            self.socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.socket.settimeout(timeout)
        self.transaction = self.sequence = self.polls = 0

    _read = cell_plc.CellPLCClient._read
    request = cell_plc.CellPLCClient.request
    read = cell_plc.CellPLCClient.read
    write = cell_plc.CellPLCClient.write

    def exchange(self, values, timeout=5.):
        self.sequence = self.sequence % 65535 + 1
        words, lints = dry_io.pack_inputs({**values, 'Req': [0]})
        regs = dry_io.registers(words, lints)
        total = len(regs)
        # words in chunks of up to 123 registers, LINTs in whole 4-register words (120 registers per write)
        for start in range(1, dry_io.N_IW, 123):
            self.write(start, regs[start:min(start + 123, dry_io.N_IW)])
        for start in range(dry_io.N_IW, total, 120):
            self.write(start, regs[start:min(start + 120, total)])
        self.write(0, [self.sequence])
        deadline = time.monotonic() + timeout
        while True:
            head = self.read(2048, 1)
            self.polls += 1
            if head[0] == self.sequence:
                break
            if time.monotonic() >= deadline:
                raise TimeoutError('PLC did not acknowledge the committed image')
            time.sleep(.0005)
        qw = []
        for start in range(0, dry_io.N_QW, 125):
            qw += self.read(2048 + start, min(125, dry_io.N_QW - start))
        raw = []
        for start in range(0, 4 * dry_io.N_QL, 124):
            raw += self.read(4096 + start, min(124, 4 * dry_io.N_QL - start))
        ql = [struct.unpack('>q', struct.pack('>4H', *raw[4 * i:4 * i + 4]))[0] for i in range(dry_io.N_QL)]
        return dry_io.unpack_outputs(qw, ql), qw, ql, regs

    def close(self):
        self.socket.close()


class DryPLCRuntime(cell_plc.CellPLCRuntime):
    """Same owner as the R2 runtime, for the dry-line library."""

    LIBS = ('libplc_dry.so', 'cps_modbus.so')

    def __init__(self, build, run_dir, port=PORT):
        super().__init__(build, run_dir, port)

    def start(self):
        import hashlib
        receipt = json.loads((self.build / 'build_receipt.json').read_text())
        for record in receipt['files']:
            if hashlib.sha256((ROOT / record['path']).read_bytes()).hexdigest() != record['sha256']:
                raise RuntimeError('PLC build receipt mismatch: ' + record['path'])
        if cell_plc.CONTROL_SOCKET.exists():
            probe = socket.socket(socket.AF_UNIX)
            try:
                probe.connect(str(cell_plc.CONTROL_SOCKET))
            except (ConnectionRefusedError, FileNotFoundError):
                pass
            else:
                raise RuntimeError('Another OpenPLC runtime owns this distro')
            finally:
                probe.close()
        cell_plc.CONTROL_SOCKET.parent.mkdir(parents=True, exist_ok=True)
        self.dir.mkdir(parents=True, exist_ok=False)
        (self.dir / 'build').mkdir()
        for lib in self.LIBS:
            shutil.copyfile(self.build / 'build' / lib, self.dir / 'build' / lib)
        for f in ('plugins.conf', 'build_receipt.json'):
            shutil.copyfile(self.build / f, self.dir / f)
        self.log = (self.dir / 'runtime.log').open('w')
        self.process = subprocess.Popen(
            [ROOT / 'external/openplc-runtime/build/plc_main', '--print-logs'], cwd=self.dir, stdout=self.log,
            stderr=subprocess.STDOUT,
            env=os.environ | {'LD_LIBRARY_PATH': '/opt/cps-modelica/python/cpython-3.13.13-linux-x86_64-gnu/lib',
                              'CPS_PLC_PORT': str(self.port)})
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and self.process.poll() is None:
            status = socket.socket(socket.AF_UNIX)
            try:
                status.settimeout(1)
                status.connect(str(cell_plc.CONTROL_SOCKET))
                status.sendall(b'STATUS\n')
                if b'STATUS:RUNNING' in status.recv(1024):
                    (self.dir / 'ready.json').write_text(json.dumps({'pid': self.process.pid, 'port': self.port,
                                                                     'runtime_revision': receipt['runtime_revision']}))
                    return receipt
            except OSError:
                pass
            finally:
                status.close()
            time.sleep(.1)
        self.stop()
        raise RuntimeError('Official PLC did not enter RUNNING')


class PlantPLCRuntime(DryPLCRuntime):
    """Phase C1: the plant program (dry line + wet line) with both Modbus plugins (15205 dry, 15206 wet)."""
    LIBS = ('libplc_plant.so', 'cps_modbus.so', 'cps_wet.so')
