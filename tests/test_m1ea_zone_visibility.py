"""Goal 2 M1e-a revisions 6 and 12: bodies beyond the line's boundaries are invisible to the zone sensors.

Finding 9 (smoke_v5) rebuilt offline: a body collected at the boundary is parked beyond the dock end, at rest and in
the lane, and its identity slot is freed on shipment; a zone image that still lists it is refused by the dry PLC's
slot encoder. The driver itself starts Isaac at import, so its use of the helper is checked by source text."""
from pathlib import Path
import unittest

from sim.materialflow import boundary_supply as bsup
from sim.materialflow import cell_plc, dry_plc, zone_visibility as zv
from sim.materialflow.dry_chain import ZoneReading

ROOT = Path(__file__).resolve().parents[1]
ROW = {'position_cell_m': [0., 0., 0.]}


def custody(owner, in_transit=None):
    return {'owner': owner, 'in_transit': in_transit}


class ZoneVisibilityTest(unittest.TestCase):
    def setUp(self):
        self.ids = dry_plc.SlotTable(9)
        # A000 shipped at the boundary: the PLC frees its slot (dry_plc.DryTwin.scan_c)
        self.ids.free(self.ids.slot_of(cell_plc.item_code('A000')))
        self.items = {'A000': ROW, 'A001': ROW, 'A009': ROW}
        self.custody = {'A000': custody('GOOD_07'), 'A001': custody('GOOD_06'), 'A009': custody(bsup.SUPPLIER)}

    def image(self, seen):
        return {'GOOD_07': ZoneReading(stopped=tuple(sorted(seen)))}

    def test_revision_6_alone_reproduces_finding_9(self):
        seen = zv.sensed(self.items, self.custody, supplier=bsup.SUPPLIER, removed=())
        self.assertEqual(set(seen), {'A000', 'A001'})  # parked supplier stock filtered, the collected body is not
        with self.assertRaises(cell_plc.ImageRefused):
            dry_plc.zone_fields('O', self.image(seen), ['GOOD_07'], self.ids)

    def test_revision_12_hides_collected_bodies(self):
        seen = zv.sensed(self.items, self.custody, supplier=bsup.SUPPLIER, removed={'A000': {}})
        self.assertEqual(set(seen), {'A001'})
        out = dry_plc.zone_fields('O', self.image(seen), ['GOOD_07'], self.ids)
        self.assertEqual(out['OStop'], [1 << (self.ids.slot_of(cell_plc.item_code('A001')) - 1)])

    def test_supplier_stock_in_transit_is_seen(self):
        self.custody['A009'] = custody(bsup.SUPPLIER, in_transit='boundary_entry_A009')
        self.assertIn('A009', zv.sensed(self.items, self.custody, supplier=bsup.SUPPLIER))

    def test_without_boundary_supply_custody_is_not_read(self):
        seen = zv.sensed(self.items, None, supplier=None, removed={'A000': {}})
        self.assertEqual(set(seen), {'A001', 'A009'})

    def test_driver_builds_images_from_the_sensed_items(self):
        src = (ROOT / 'sim/materialflow/native_robot_cycle.py').read_text(encoding='utf-8')
        body = src[src.index('def instrument_image('):src.index('def witness(')]
        self.assertIn('zone_visibility.sensed(items,', body)
        self.assertIn('removed=boundary_removals', body)
        self.assertIn('for item,row in seen.items():', body)

    def test_block_c_outbound_images_from_the_sensed_items(self):
        # Revision 12b (finding 10): the refused block-C image came from OutboundScene.instruments, not instrument_image.
        src = (ROOT / 'sim/materialflow/native_robot_cycle.py').read_text(encoding='utf-8')
        # The nearest outbound_scene.instruments call before block C (revision 15d put a timer lap between them).
        call = next(l for l in reversed(src[:src.index('d=dry_loop.scan_c(')].split('\n')) if 'outbound_scene.instruments(' in l)
        self.assertIn('outbound_scene.instruments(zone_visibility.sensed(items,None,removed=boundary_removals),', call)


if __name__ == '__main__':
    unittest.main()
