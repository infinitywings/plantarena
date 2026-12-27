"""In-memory negative controls for bounded live05 progress snapshots."""
from io import BytesIO
import importlib.util
import json
import os
from pathlib import Path
import unittest


SCRIPT = Path(__file__).resolve().parents[1]/'setup/review_wet_progress.py'
spec = importlib.util.spec_from_file_location('progress',SCRIPT)
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class MemoryFile:
    """Simulate append, truncate and replacement independently of acquisition."""
    name = 'read-only.bin'

    def __init__(self, raw):
        self.raw = raw

    def is_file(self):
        return True

    def is_symlink(self):
        return False

    def stat(self):
        return type('Size',(),dict(st_size=len(self.raw)))

    def open(self,mode):
        if mode!='rb':
            raise AssertionError('Unexpected write')
        return BytesIO(self.raw)


class PrefixControls(unittest.TestCase):
    def test_bound_ignores_future_appends(self):
        file = MemoryFile(b'closed\nunfinished')
        probe = p.Prefix(file)
        file.raw += b'\nnext\n'
        self.assertEqual(probe.line(),b'closed\n')
        self.assertEqual(probe.recheck()['bytes'],7)
        with self.assertRaises(ValueError):
            probe.line()

    def test_truncation_and_edit(self):
        for changed in (b'old\n',b'one\nmodified\n'):
            file = MemoryFile(b'one\ntwo\n')
            data = p.Prefix(file)
            data.line()
            data.line()
            file.raw = changed
            with self.assertRaises(ValueError):
                data.recheck()

    def test_checkpoint_identity(self):
        short = b'{"tick":0}\r\n{"tick":100}\r\n'
        observations,n,partial = p.checkpoints(short+b'{"tick":')
        self.assertEqual((list(observations),n,partial),([0,100],len(short),8))
        for bad in (short+b'{"tick":300}\n', short+b'{"tick":100}\n',
                    short+b'{"tick":200,"tick":200}\n', b'{"tick":false}\n', b'open'):
            with self.assertRaises(ValueError):
                p.checkpoints(bad)

    def test_health_categories(self):
        settings = dict(failed=False,closed=False,partial=0,issues=[],age=1.,stale=120.)
        self.assertEqual(p.status(**settings),'observed_prefix')
        for key,val,expected in [('failed',True,'failed_record'),('issues',['changed'],'observed_discrepancy'),
                                 ('age',121.,'stale_checkpoint'),('age',-1.,'stale_checkpoint'),
                                 ('partial',3,'partial_checkpoint'),('closed',True,'closed_requires_final_audit')]:
            self.assertEqual(p.status(**{**settings,key:val}),expected)

    def test_refuse_unconfirmed_or_shifted_publication(self):
        frame = dict(time=0.,phase='commissioning_zero',sequence=1)
        initial = dict(observations={},public_changes=[])
        opened = dict(event='initialized',snapshot=dict(time=0.))
        for stamp,epoch in ((.2,0),(.1,1)):
            snapshot = dict(consumedEpoch=epoch,rejectedCommits=0)
            snapshot.update({f'applied[{j}]':0. for j in range(1,29)})
            message = dict(event='epoch_delivered',target_s=stamp,snapshot=snapshot)
            stream = p.Prefix(MemoryFile(b''.join((json.dumps(z)+'\n').encode() for z in (opened,message))))
            with self.assertRaises(ValueError):
                list(p.deliveries(stream,frame,initial,[],1))

    def test_preserve_gross_meter_and_late_residual(self):
        data = p.heads()
        row = {f'applied[{j}]':0. for j in range(25,29)}
        for lane in data:
            base = f'wet.line[{lane[0]}].fill{lane[1]}.'
            for key in ('massFlow','transferredMass','transferredOrigin[1]','transferredOrigin[2]'):
                row[base+key] = 0.
        row['applied[28]'] = 1.
        p.record_heads(data,row,10,1e-6)
        row['applied[28]'] = 0.
        row['wet.line[2].fillB.transferredMass'] = .25
        row['wet.line[2].fillB.transferredOrigin[1]'] = .01
        p.record_heads(data,row,11,1e-6)
        self.assertEqual(data['2B']['first_open_tick'],9)
        self.assertEqual(data['2B']['first_source_tick'],[11,None])
        self.assertEqual(data['2B']['kg'],.25)
        self.assertFalse(data['2B']['on'])
        self.assertIsNone(data['1A']['first_measured_tick'])


@unittest.skipUnless(os.getenv('PLANTARENA_WET_OBSERVE')=='1','Use registered live05 if available')
class OriginalCheckpoint(unittest.TestCase):
    def test_first_720_seconds(self):
        record = p.monitor(stop=7200)
        self.assertFalse(record['eligible'])
        self.assertFalse(record['verified'])
        self.assertFalse(record['full_startup_match'])
        self.assertEqual(record['identical_shared_rows'],7201)
        self.assertEqual(record['thermal_overlap']['with_both'],268)
        self.assertEqual([x['releases_completed'] for x in record['lines']],[0,0])
        self.assertEqual([x['phase'] for x in record['lines']],['heat','heat'])
        self.assertEqual(record['balance']['failures'],[])
        self.assertEqual(record['first_accepted_source_s'],[None,None])
        self.assertFalse(any(x['kg'] for x in record['heads'].values()))
        json.dumps(record,allow_nan=False)


if __name__=='__main__':
    unittest.main(verbosity=2)
