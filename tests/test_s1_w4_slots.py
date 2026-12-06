"""S1 W4: the dry PLC's recycled identity slots (docs/scenarios/S1_W4_PLC_IDENTITY_SLOTS_20261204_EN.md).

The executed PLC/twin parity and the identity replays are setup/check_s1_w4_slots.py and the W1 replay checkers (WSL);
these tests pin the static parts: the appended register words, the slot table (binding, freeing, faults, the pre-placed
identity of the recorded traces), the high-slot word, the twin's identity gate, the order count 0 and the generator.
"""
from __future__ import annotations

import copy
import json
import re
import sys
import unittest
from pathlib import Path

from sim.materialflow import cell_plc, dry_io, dry_plc
from sim.materialflow.cell_control import CellControl
from sim.materialflow.dry_chain import ZoneReading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'setup'))
import gen_dry_plc  # noqa: E402

R4_MANIFEST = ROOT / 'outputs/dry_plc_r4_20261116/trace_v1/attempt_1/manifest.json'
A, B = 1, 2


def code(item):
    return cell_plc.item_code(item)


class RegisterTests(unittest.TestCase):
    def test_inputs_appended_after_iw522(self):
        self.assertEqual(dry_io.IN['OColPause'], ('w', 1, 522))
        expected = {'IdExit': ('w', 1, 523), 'OHi': ('w', 16, 524), 'IdBind': ('w', 2, 540), 'SHi': ('w', 32, 542)}
        for name, spec in expected.items():
            self.assertEqual(dry_io.IN[name], spec, name)
        self.assertEqual((dry_io.W4_N_IW, dry_io.N_IL), (574, 132))
        self.assertEqual(dry_io.N_IW, 576)  # S1 W5 appended PStopSeq, PStopCmd (IW574..575)

    def test_outputs_appended_after_qw312(self):
        self.assertEqual(dry_io.OUT['OQ502Outside'], ('w', 1, 312))
        expected = {'IdFault': ('w', 1, 313), 'IdFaultCode': ('w', 1, 314), 'IdBinds': ('w', 1, 315), 'IdFrees': ('w', 1, 316),
                    'IdBindSlot': ('w', 2, 317), 'IdOverflow': ('w', 1, 319), 'IdSlotHi': ('w', 46, 320)}
        for name, spec in expected.items():
            self.assertEqual(dry_io.OUT[name], spec, name)
        self.assertEqual((dry_io.W4_N_QW, dry_io.N_QL), (366, 162))
        self.assertEqual(dry_io.N_QW, 372)  # S1 W5 appended PStopState .. PStopWet (QW366..371)

    def test_written_layouts_and_wet_offsets(self):
        self.assertEqual((dry_io.W1_N_IW, dry_io.W1_N_QW), (523, 313))
        self.assertEqual(dry_io.WRITTEN_WORD_LAYOUTS, (519, 522, 523, 574, 576))  # S1 W5: 576
        self.assertLess(dry_io.N_IW, 600)  # the plant programs place the wet line at IW600 / QW400
        self.assertLess(dry_io.N_QW, 400)

    def test_w1_written_image_converts(self):
        words = list(range(1, 524))
        longs = list(range(10001, 10001 + 4 * dry_io.N_IL))
        out = dry_io.from_legacy_written(words + longs)
        self.assertEqual(out[:523], words)
        self.assertEqual(out[523:dry_io.N_IW], [0] * (dry_io.N_IW - 523))
        self.assertEqual(out[dry_io.N_IW:], longs)

    def test_build_sizes_follow_the_register_map(self):
        c = (ROOT / 'plc/dry_line/modbus_io.c').read_text(encoding='utf-8')
        for name in ('N_IW', 'N_IL', 'N_QW', 'N_QL'):
            self.assertEqual(int(re.search(rf'#define {name} (\d+)', c).group(1)), getattr(dry_io, name), name)
        build = (ROOT / 'setup/build_plant_plc.py').read_text(encoding='utf-8')
        self.assertIn(f'dry = {{"N_IW": {dry_io.N_IW}, "N_IL": {dry_io.N_IL}, "N_QW": {dry_io.N_QW}, "N_QL": {dry_io.N_QL},', build)


class SlotTableTests(unittest.TestCase):
    def test_pre_placed_identity_is_the_old_dense_index(self):
        t = dry_plc.SlotTable(9)
        for lane, L in enumerate('AB'):
            for n in range(9):
                item = f'{L}{n:03d}'
                self.assertEqual(t.idx(item), lane * 9 + n + 1, item)
                self.assertEqual(dry_plc.idx(item), lane * 9 + n + 1, item)
                self.assertEqual(t.item_of(lane * 9 + n + 1), item)
        self.assertEqual(t.bound, (1 << 18) - 1)
        self.assertEqual((t.binds, t.frees, t.bind_slot, t.fault), (0, 0, [0, 0], None))
        # the module helpers (recorded traces) refuse a body beyond the pre-placed set instead of aliasing it
        with self.assertRaises(cell_plc.ImageRefused):
            dry_plc.idx('A009')
        self.assertNotEqual(code('A009'), code('B000'))

    def test_bind_takes_the_lowest_free_slot_and_free_recycles(self):
        t = dry_plc.SlotTable(9)
        self.assertEqual(t.bind(A, code('A009')), 19)
        self.assertEqual(t.bind(B, code('B009')), 20)
        self.assertEqual(t.bind_slot, [19, 20])
        t.free(t.slot_of(code('A003')))
        self.assertEqual(t.slot_of(code('A003')), 0)
        self.assertEqual(t.slot_any(code('A003')), 4)  # records stay readable until the slot is bound again
        self.assertEqual(t.idx('A003'), 4)
        self.assertEqual(t.bind(A, code('A010')), 4)
        self.assertEqual(t.slot_any(code('A003')), 0)
        self.assertEqual(t.item_of(4), 'A010')
        self.assertEqual((t.binds, t.frees), (3, 1))

    def test_bind_refusals(self):
        t = dry_plc.SlotTable(9)
        for lane, item in ((A, 'A000'), (B, 'A009'), (A, 'B009')):  # already bound; wrong lane (twice)
            with self.assertRaises(dry_plc.IdentityFault) as cm:
                t.bind(lane, code(item))
            self.assertEqual((cm.exception.code, cm.exception.value), (3, code(item)))
        with self.assertRaises(dry_plc.IdentityFault):
            t.bind(A, 0)

    def test_exhaustion_is_an_explicit_fault(self):
        t = dry_plc.SlotTable(9)
        for n in range(9, 9 + dry_plc.SLOTS - 18):
            t.bind(A, code(f'A{n:03d}'))
        self.assertEqual(t.bound, (1 << dry_plc.SLOTS) - 1)
        self.assertEqual(t.free_slot(), 0)
        with self.assertRaises(dry_plc.IdentityFault) as cm:
            t.bind(B, code('B100'))
        self.assertEqual((cm.exception.code, cm.exception.value), (2, code('B100')))

    def test_preview_matches_bind_lane_a_first(self):
        t = dry_plc.SlotTable(9)
        t.free(2)
        preview = t.preview([code('A009'), code('B009')])
        self.assertEqual(preview, {code('A009'): 2, code('B009'): 19})
        self.assertEqual(t.preview([code('A000'), code('A009')]), {})  # bound code; wrong lane
        self.assertEqual([t.bind(A, code('A009')), t.bind(B, code('B009'))], [2, 19])

    def test_pre_placed_range(self):
        for bpl in (0, 33, 9.0):
            with self.assertRaises(ValueError):
                dry_plc.SlotTable(bpl)
        self.assertEqual(dry_plc.SlotTable(32).bound, (1 << 64) - 1)

    def test_slot_count_declaration(self):
        # 32 inbound + 16 outbound zones each hold one body at most, plus the cell's: 49 coexisting bodies, margin 15
        self.assertEqual((dry_plc.SLOTS, dry_plc.LOW_SLOTS), (64, 32))
        self.assertEqual(dry_io.IN['SHi'][1], 32)
        self.assertEqual(dry_io.IN['OHi'][1], 16)
        self.assertEqual(dry_io.OUT['IdSlotHi'][1], dry_plc.SLOTS - 18)


class HighSlotWordTests(unittest.TestCase):
    def table(self):
        t = dry_plc.SlotTable(9)
        for n in range(9, 9 + 20):
            t.bind(A, code(f'A{n:03d}'))  # A009..A028 -> slots 19..38
        return t

    def test_low_slots_in_masks_high_slot_in_word(self):
        t = self.table()
        self.assertEqual(t.slot_of(code('A022')), 32)
        self.assertEqual(t.slot_of(code('A023')), 33)
        images = {'Z1': ZoneReading(present=('A022', 'A023'), fully_inside=('A023',), stopped=('A022',)),
                  'Z2': ZoneReading(), 'Z3': ZoneReading(present=('A024', 'A025'))}
        out = dry_plc.zone_fields('S', images, ['Z1', 'Z2', 'Z3'], t)
        self.assertEqual(out['SPres'], [1 << 31, 0, 0])
        self.assertEqual(out['SStop'], [1 << 31, 0, 0])
        self.assertEqual(out['SFully'], [0, 0, 0])
        self.assertEqual(out['SHi'][0], 33 | 1 << 8 | 1 << 9)
        self.assertEqual(out['SHi'][1], 0)
        self.assertEqual(out['SHi'][2], 34 | 128 | 1 << 8)  # two high slots: 'more' is set (fault 4 at the gate)
        v = {**out, 'SEnc': [0] * 3, 'SBelt': [0] * 3}
        back = dry_plc.zone_view('S', v, ['Z1', 'Z2', 'Z3'], 7, ZoneReading, t)
        self.assertEqual(set(back['Z1'].present), {'A022', 'A023'})
        self.assertEqual(back['Z1'].fully_inside, ('A023',))
        self.assertEqual(back['Z1'].stopped, ('A022',))

    def test_unslotted_body_is_refused_and_same_block_binds_are_used(self):
        t = dry_plc.SlotTable(9)
        images = {'Z1': ZoneReading(present=('A009',))}
        with self.assertRaises(cell_plc.ImageRefused):
            dry_plc.zone_fields('S', images, ['Z1'], t)
        out = dry_plc.zone_fields('S', images, ['Z1'], t, t.preview([code('A009'), 0]))
        self.assertEqual(out['SPres'], [1 << 18])

    def test_recorded_images_have_zero_high_words(self):
        images = {'Z1': ZoneReading(present=('A000', 'B008'), seated=('B008',))}
        out = dry_plc.zone_fields('O', images, ['Z1'])
        self.assertEqual(out['OHi'], [0])
        self.assertEqual(out['OPres'], [1 | 1 << 17])


class GateTests(unittest.TestCase):
    """DryTwin.admit on a bare twin (the gate reads only the slot table, the zone order and the exit predicate)."""

    def twin(self, blocked=False):
        tw = object.__new__(dry_plc.DryTwin)
        tw.ids = dry_plc.SlotTable(9)
        tw.layout = type('L', (), {'outbound': ['O1', 'O2'], 'inbound': ['S1', 'S2', 'S3']})()
        tw._exit_blocked = lambda item: blocked
        return tw

    def c_block(self, **kw):
        v = {'Block': [1], 'IdExit': [0], 'OHi': [0, 0], **{'O' + f: [0, 0] for f in dry_plc.MASK_WORDS}}
        v.update({w: [0, 0] if w in ('CEntryTag', 'CPickCand') else [0] for w in dry_plc.C_CODE_WORDS})
        v.update(kw)
        return v

    def s_block(self, **kw):
        v = {'Block': [3], 'IdBind': [0, 0], 'SHi': [0, 0, 0], 'FItem': [0, 0], 'WBody': [0, 0],
             **{'S' + f: [0, 0, 0] for f in dry_plc.MASK_WORDS}}
        v.update(kw)
        return v

    def test_clean_images_pass(self):
        tw = self.twin()
        self.assertIsNone(tw.admit(self.c_block(OPres=[1, 1 << 17], CTokItem=[code('B004')])))
        self.assertIsNone(tw.admit({'Block': [2], 'KBody': [code('A001'), 0]}))
        self.assertIsNone(tw.admit(self.s_block(SPres=[2, 0, 0])))

    def test_bind_then_image_in_the_same_block(self):
        tw = self.twin()
        self.assertIsNone(tw.admit(self.s_block(IdBind=[code('A009'), code('B009')], SPres=[1 << 18, 1 << 19, 0],
                                                FItem=[code('A009'), 0])))
        self.assertEqual((tw.ids.binds, tw.ids.bind_slot), (2, [19, 20]))

    def test_unknown_code_latches(self):
        tw = self.twin()
        self.assertEqual(tw.admit(self.c_block(CQTag=[code('A009')])), (1, code('A009')))
        self.assertTrue(tw.halted)
        self.assertEqual(tw.admit(self.c_block()), (1, code('A009')))  # latched: later blocks are not admitted
        self.assertEqual(self.twin().admit({'Block': [2], 'KBody': [0, code('B009')]}), (1, code('B009')))
        self.assertEqual(self.twin().admit(self.s_block(WBody=[0, code('B010')])), (1, code('B010')))

    def test_codes_are_checked_before_masks_and_high_words(self):
        tw = self.twin()
        fault = tw.admit(self.c_block(CPickCand=[0, code('B011')], OPres=[1 << 30, 0], OHi=[160, 0]))
        self.assertEqual(fault, (1, code('B011')))

    def test_high_word_fault_before_mask_fault(self):
        tw = self.twin()
        self.assertEqual(tw.admit(self.s_block(SHi=[0, 33 | 128, 0], SPres=[1 << 30, 0, 0])), (4, 2))
        for word in (20, 65, 33 | 1 << 13, 1 << 8):
            self.assertEqual(self.twin().admit(self.s_block(SHi=[word, 0, 0])), (4, 1), word)

    def test_unbound_mask_bit_or_high_slot(self):
        self.assertEqual(self.twin().admit(self.c_block(OFully=[0, 1 << 18])), (5, 19))
        self.assertEqual(self.twin().admit(self.s_block(SHi=[0, 0, 40 | 1 << 8])), (5, 40))

    def test_bind_refusal_and_exhaustion(self):
        self.assertEqual(self.twin().admit(self.s_block(IdBind=[code('A005'), 0])), (3, code('A005')))
        self.assertEqual(self.twin().admit(self.s_block(IdBind=[0, code('A050')])), (3, code('A050')))
        tw = self.twin()
        for n in range(9, 9 + dry_plc.SLOTS - 18):
            tw.ids.bind(B, code(f'B{n:03d}'))
        self.assertEqual(tw.admit(self.s_block(IdBind=[code('A009'), 0])), (2, code('A009')))

    def test_exit(self):
        tw = self.twin()
        self.assertIsNone(tw.admit(self.c_block(IdExit=[code('A002')])))
        self.assertEqual((tw.ids.slot_of(code('A002')), tw.ids.frees), (0, 1))
        self.assertEqual(self.twin(blocked=True).admit(self.c_block(IdExit=[code('A002')])), (6, code('A002')))
        self.assertEqual(self.twin().admit(self.c_block(IdExit=[code('A009')])), (6, code('A009')))
        # the exit is applied before the image: the freed body may no longer appear in it
        self.assertEqual(self.twin().admit(self.c_block(IdExit=[code('A002')], OPres=[1 << 2, 0])), (5, 3))


class TokenAfterDepartureTests(unittest.TestCase):
    """M1e-a revision 16 (S1_M1EA_SMOKE "Seventh continuation"): the motion-token item word CTokItem may keep naming the
    body of the robot's last motion after that body left (TokLeft in DryLineProgram.st.in, tok_left in DryTwin)."""
    twin, c_block, s_block = GateTests.twin, GateTests.c_block, GateTests.s_block

    def ship(self, tw, *items):
        """The twin's shipment step (DryTwin._free_shipped) for bodies the outbound side reports shipped."""
        tw.outbound = type('O', (), {'shipped': [{'item_id': i} for i in items]})()
        tw.n_shipped = 0
        tw._free_shipped()

    def test_token_after_exit_is_admitted_also_after_slot_reuse(self):
        tw = self.twin()
        tw.ids.bind(B, code('B009'))
        slot = tw.ids.slot_of(code('B009'))
        self.assertIsNone(tw.admit(self.c_block(CTokItem=[code('B009')])))
        self.assertIsNone(tw.admit(self.c_block(IdExit=[code('B009')], CTokItem=[code('B009')])))
        self.assertEqual((tw.ids.slot_of(code('B009')), tw.tok_left), (0, code('B009')))
        self.assertIsNone(tw.admit(self.c_block(CTokItem=[code('B009')])))
        self.assertIsNone(tw.admit(self.s_block(IdBind=[0, code('B010')])))
        self.assertEqual(tw.ids.slot_of(code('B010')), slot)  # the freed slot is reused by a new body
        self.assertIsNone(tw.admit(self.c_block(CTokItem=[code('B009')])))
        self.assertFalse(tw.halted)

    def test_token_after_shipment_is_admitted(self):
        tw = self.twin()
        self.assertIsNone(tw.admit(self.c_block(CTokItem=[code('B004')])))  # B004 still bound
        self.ship(tw, 'A003', 'B004')
        self.assertEqual((tw.ids.slot_of(code('B004')), tw.ids.frees, tw.tok_left), (0, 2, code('B004')))
        for _ in range(3):
            self.assertIsNone(tw.admit(self.c_block(CTokItem=[code('B004')])))
        self.assertFalse(tw.halted)

    def test_shipment_of_another_body_does_not_exempt(self):
        tw = self.twin()
        self.assertIsNone(tw.admit(self.c_block(CTokItem=[code('B004')])))
        self.ship(tw, 'A003')
        self.assertEqual(tw.tok_left, 0)
        self.assertEqual(tw.admit(self.c_block(CTokItem=[code('A003')])), (1, code('A003')))

    def test_genuinely_unknown_token_is_refused(self):
        self.assertEqual(self.twin().admit(self.c_block(CTokItem=[code('A030')])), (1, code('A030')))
        tw = self.twin()  # with a departed token on record
        tw.admit(self.c_block(IdExit=[code('A002')], CTokItem=[code('A002')]))
        self.assertEqual(tw.tok_left, code('A002'))
        self.assertEqual(tw.admit(self.c_block(CTokItem=[code('A030')])), (1, code('A030')))

    def test_departed_code_refused_after_the_token_moved_on(self):
        tw = self.twin()
        self.assertIsNone(tw.admit(self.c_block(CTokItem=[code('B004')])))
        self.ship(tw, 'B004')
        self.assertIsNone(tw.admit(self.c_block(CTokItem=[code('B004')])))
        self.assertIsNone(tw.admit(self.c_block(CTokItem=[code('B001')])))  # the next motion: cleared
        self.assertEqual(tw.tok_left, 0)
        self.assertEqual(tw.admit(self.c_block(CTokItem=[code('B004')])), (1, code('B004')))

    def test_departed_code_in_any_other_word_is_refused(self):
        for word, value in (('CQTag', [code('B004')]), ('CPickCand', [0, code('B004')]), ('ORecItem', [code('B004')])):
            tw = self.twin()
            tw.admit(self.c_block(CTokItem=[code('B004')]))
            self.ship(tw, 'B004')
            self.assertEqual(tw.admit(self.c_block(CTokItem=[code('B004')], **{word: value})), (1, code('B004')), word)

    def test_plc_source(self):
        program = (ROOT / 'plc/dry_line/DryLineProgram.st.in').read_text(encoding='utf-8')
        lines = [ln.strip() for ln in program.splitlines()]
        self.assertIn('TokLeft : INT := 0;', lines)
        self.assertIn('IF VIdExit[1] = VCTokItem[1] THEN TokLeft := VIdExit[1]; END_IF;', lines)
        clear = lines.index('IF VCTokItem[1] <> TokLeft THEN TokLeft := 0; END_IF;')
        gate = lines.index('IF IdF = 0 AND NOT Ids.Known(C := VCTokItem[1]) AND (TokLeft = 0 OR VCTokItem[1] <> TokLeft) '
                           'THEN IdF := 1; IdV := VCTokItem[1]; END_IF;')
        self.assertEqual(gate, clear + 1)
        self.assertIn('IF IdF = 0 AND NOT Ids.Known(C := VCQTag[1]) THEN IdF := 1; IdV := VCQTag[1]; END_IF;', lines)
        ship = lines.index('FOR M := 1 TO O.ShipN DO')
        self.assertEqual(lines[ship + 1:ship + 5], [
            'IF VCTokItem[1] <> 0 AND Ids.IsBound(Slot := O.ShipSlot[M]) AND Ids.CodeOf(Slot := O.ShipSlot[M]) = VCTokItem[1] THEN',
            'TokLeft := VCTokItem[1];', 'END_IF;', 'Ids.Free(Slot := O.ShipSlot[M]);'])
        for path in ('plc/dry_line/DryLineControl.st', 'plc/plant/PlantControl.st', 'plc/plant_c2/PlantControl.st',
                     'plc/plant_gc/PlantControl.st'):
            text = (ROOT / path).read_text(encoding='utf-8')
            self.assertIn('IF VCTokItem[1] <> TokLeft THEN TokLeft := 0; END_IF;', text, path)


class OrderCountTests(unittest.TestCase):
    def test_zero_is_unbounded_and_negative_refused(self):
        for bad in (-1, 1.0, None):
            with self.assertRaises(ValueError):
                CellControl(None, {}, order_count=bad)
        self.assertEqual(CellControl(None, {}, order_count=0).order_count, 0)

    def test_completed_ring_and_unbounded_patch(self):
        ring, unbounded, loops = gen_dry_plc.cell_patches(0)
        self.assertIn('NCompleted := NCompleted + 1; Completed[(NCompleted - 1) MOD 4 + 1] := U.Item;', ring[1])
        self.assertIn('IF 0 > 0 AND NCompleted >= 0 THEN', unbounded[1])  # never true: no COMPLETE
        self.assertIn('FOR J := 1 TO MIN(NCompleted, 4) DO', loops[1])


class GeneratorTests(unittest.TestCase):
    def test_cell_patch_anchors(self):
        patches = gen_dry_plc.cell_patches(2)
        self.assertEqual([p[2] for p in patches], [1, 1, 2])
        self.assertIn('2 > 0 AND NCompleted >= 2', patches[1][1])
        with self.assertRaises(ValueError):
            gen_dry_plc.patch_cell('no anchors here', 2)

    def test_status_lines(self):
        text = gen_dry_plc.status_lines()
        for needle in ('Ids.CodeOf(Slot := O.RecReq[1])', 'IdFault_1 := INT_TO_UINT(Ids.Fault)', 'IdBindSlot_2',
                       'IdOverflow_1 :=', 'IdSlotHi_1 := INT_TO_UINT(TI.LocZone[19]', 'IdSlotHi_46 := INT_TO_UINT(TI.LocZone[64]',
                       '.LastClaim]', '.LastDone]', '.LastGross'):
            self.assertIn(needle, text)
        self.assertNotIn('CodeOf(Idx', text)
        self.assertNotIn('IdSlotHi_47', text)

    def test_templates_have_no_dense_identity(self):
        program = (ROOT / 'plc/dry_line/DryLineProgram.st.in').read_text(encoding='utf-8')
        self.assertNotIn('FUNCTION IdxOf', program)
        self.assertNotIn('FUNCTION CodeOf', program)
        self.assertIn('FUNCTION_BLOCK IdTable', program)
        self.assertIn('Ids.Configure(PerLane := $bodies_per_lane$)', program)

    @unittest.skipUnless(R4_MANIFEST.exists(), 'R4 manifest (outputs) not present')
    def test_manifest_validation_and_committed_program(self):
        m = json.loads(R4_MANIFEST.read_text())
        text = gen_dry_plc.assemble(m)[0]
        committed = (ROOT / 'plc/dry_line/DryLineControl.st').read_text(encoding='utf-8').replace('\r\n', '\n')
        self.assertEqual(text, committed)
        for key, value in (('bodies_per_lane', 33), ('bodies_per_lane', 0)):
            bad = copy.deepcopy(m)
            bad['plan'][key] = value
            with self.assertRaises(ValueError):
                gen_dry_plc.assemble(bad)
        bad = copy.deepcopy(m)
        bad['order_count'] = -1
        with self.assertRaises(ValueError):
            gen_dry_plc.assemble(bad)


class LoopHookTests(unittest.TestCase):
    def test_one_binding_per_lane_and_one_exit_per_block(self):
        from sim.materialflow.dry_plc_loop import DryPLCLoop
        loop = object.__new__(DryPLCLoop)
        loop.pending_binds, loop.pending_exit = {}, None
        loop.bind_entry('A', 'A009')
        loop.bind_entry('B', 'B009')
        with self.assertRaises(ValueError):
            loop.bind_entry('A', 'A010')
        with self.assertRaises(ValueError):
            loop.bind_entry('C', 'C000')
        loop.exit_body('A003')
        with self.assertRaises(ValueError):
            loop.exit_body('A004')
        self.assertEqual((loop.pending_binds, loop.pending_exit), ({'A': 'A009', 'B': 'B009'}, 'A003'))


if __name__ == '__main__':
    unittest.main()
