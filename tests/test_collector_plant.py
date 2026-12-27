"""S1 collector scheduling, clocks and handoff on local data. No service calls."""
import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sim.materialflow import collector_line as worker
from sim.materialflow.collector_station import CONFIG, JOIN, Station, trajectory
from sim.materialflow.collector_custody import ReceiptRouter


class Handoff(unittest.TestCase):
    def test_schedule_starts_only_after_command(self):
        cfg = json.loads(CONFIG.read_bytes())
        for i in range(13):
            self.assertEqual(trajectory(cfg, i, None, None), 0.)
        targets = [trajectory(cfg, i, 12, 2500 if i >= 2500 else None) for i in range(3000)]
        self.assertEqual(targets[12], 0.)
        self.assertGreater(targets[13], 0.)
        self.assertTrue(all(x == .27 for x in targets[228:2501]))
        self.assertEqual(targets[-1], 0.)
        self.assertLess(max(abs(x-y)*120 for x, y in zip(targets, targets[1:])), .35)

    def test_both_requests_and_echo_on_reconnect(self):
        cases = [(1,0,1,1), (0,1,0,1), (0,0,1,0), (1,0,0,0)]
        for permit, dose, request, expected in cases:
            with self.subTest(permit=permit, dose=dose, request=request):
                line = SimpleNamespace(signals={}, request=dict(A=1., B=float(request)))
                link = worker.ProductionLink(SimpleNamespace(sequence=401), line)
                raw = [0]*108
                raw[14] = 402
                qw = [0]*122
                qw[0], qw[28], qw[30], qw[47] = 402, dose, permit, 402
                with patch.object(worker,'image',return_value=raw), \
                     patch.object(worker,'wet_drive',return_value=(qw, [402]+[0]*20)):
                    link.exchange(402, None, {})
                self.assertEqual(line.request, {'A':1., 'B':float(expected)})
                self.assertEqual(link.sequence, 402)
                self.assertEqual(line.last_image['qw'], qw)

    def test_reject_shifted_response(self):
        line = SimpleNamespace(signals={},request=dict(A=0.,B=0.))
        link = worker.ProductionLink(SimpleNamespace(sequence=420), line)
        with patch.object(worker,'image',return_value=[0]*108), \
             patch.object(worker,'wet_drive',return_value=([0]*122,[0]*21)):
            with self.assertRaisesRegex(ValueError,'different time'):
                link.exchange(421, None, {})

    def test_observation_before_s_is_mandatory(self):
        station = Station.__new__(Station)
        station.frame, station.last = 12, None
        dry = SimpleNamespace(station=dict(A=dict(feed=True), B=dict(feed=False)))
        with self.assertRaisesRegex(ValueError, 'contradictory'):
            station.advance(None, dry, dict(A=0.,B=0.), 12, 60)

    def test_receipts_and_no_qa_for_cup(self):
        station = Station.__new__(Station)
        station.last = JOIN
        station.frame = 12
        station.command = dict(destination=1, permit=0, drain=0)
        station.signals = dict(up=True, clear=True)
        station.contents = [0., 0., 0.]
        station.waste = None
        station.router = ReceiptRouter(JOIN)
        station.stable_aperture = station.at_fill = True
        station.mirror = lambda: 0.
        station.weight = lambda: .12+station.contents[0]
        station.routes = io.StringIO()
        q = [0]*122
        q[50],q[74],q[66],q[91] = 1,1,2,2
        wet = SimpleNamespace(image=dict(qw=q),snapshot={'B':{'nozzleDensity':1000.}},
                              last_grant={k:dict(batch=1,granted=True) for k in 'AB'})
        dry = SimpleNamespace(station=dict(A=dict(item='A000',feed=True),B=dict(item=None,feed=False)))
        grants = []
        quality = SimpleNamespace(grant=lambda *x:grants.append(x))
        packets = dict(A=[.01,.005,2000.],B=[.02,.011,4000.])
        self.assertTrue(station.receive(wet,dry,quality,dict(A='A000',B=None),packets,60))
        self.assertEqual(station.inventory(),packets['B'])
        self.assertTrue(grants[0][1]['A']['granted'])
        self.assertFalse(grants[0][1]['B']['granted'])
        self.assertEqual(grants[0][2],dict(A='A000',B=None))
        self.assertEqual(json.loads(station.routes.getvalue())['measured']['B'],'CUP_B')
        with self.assertRaisesRegex(ValueError,'Simultaneous'):
            station.receive(wet,dry,quality,dict(A='A000',B='B000'),packets,60)


if __name__ == '__main__':
    unittest.main()
