"""Preflight the S1 two-station slot-33/34 boundary before any native rerun."""
import unittest
from types import SimpleNamespace

from sim.materialflow import dry_plc,cell_plc,zone_visibility as zv
from sim.materialflow.dry_chain import ZoneReading


class LocalStop(unittest.TestCase):
    def setUp(self):
        self.slots=dry_plc.SlotTable(16)
        self.assertEqual(self.slots.bind(2,cell_plc.item_code('B016')),33)
        self.assertEqual(self.slots.bind(1,cell_plc.item_code('A017')),34)

    def image(self,stopped,present=()):
        return dry_plc.zone_fields('O',{'GOOD_00':ZoneReading(stopped=stopped,present=present)},
                                   ['GOOD_00'],self.slots)

    def gate(self,fields):
        dry_plc.DryTwin._gate(SimpleNamespace(ids=self.slots),fields,'O',1,())

    def test_overlap_on_either_travel_axis(self):
        for sign in (1,-1):
            start,end=sorted((sign*.45,sign*1.05))
            for a,b,expected in [(.67,.83,True),(5.16,5.32,False),(.20,.45,False),(1.05,1.20,False),
                                 (.44,.46,True),(.45,1.05,True),(.4,1.15,True)]:
                self.assertEqual(zv.overlaps_zone(*sorted((sign*a,sign*b)),start,end),expected)

    def test_distinct_high_slot_ids_on_one_lane(self):
        with self.assertRaises(dry_plc.IdentityFault) as exc:
            self.gate(self.image(('B016',),('A017',)))
        self.assertEqual((exc.exception.code,exc.exception.value),(4,1))
        local=self.image((),('A017',))
        self.assertEqual(local['OHi'],[34+256])
        self.gate(local)
        self.gate(self.image(('B016',),('B016',)))

    def test_real_same_zone_conflict_is_not_hidden(self):
        with self.assertRaises(dry_plc.IdentityFault) as exc:
            self.gate(self.image(('B016','A017'),('B016','A017')))
        self.assertEqual(exc.exception.code,4)

    def test_beyond_boundary_still_rejected(self):
        self.slots.free(33)
        with self.assertRaises(cell_plc.ImageRefused):
            self.image(('B016',),('B016',))
