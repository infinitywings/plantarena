"""Small negative controls for the deterministic repeat comparison."""
from pathlib import Path
import hashlib
import importlib.util
import json
import shutil
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('exam_compare',
    Path(__file__).resolve().parents[1]/'setup'/'compare_common_exam.py')
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)


def put(path, obj):
    path.write_bytes(json.dumps(obj).encode())


class TestRepeat(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.a = root/'first'
        self.b = root/'second'
        self.pin = root/'external'
        names = ['a', 'b']
        (self.a/'detectors').mkdir(parents=True)
        (self.a/'protocol.md').write_bytes(b'protocol')
        plan = dict(track='fixed', pairs=[dict(id='w', pair_id='pair', end=1, warmup=0)],
                    detectors=[], episodes_per_detector=2, sim_ticks_per_detector=2,
                    watchdog_s=2, wall_s=60, protocol_sha256=compare.digest(self.a/'protocol.md'))
        for name in names:
            (self.a/'detectors'/(name+'.py')).write_bytes(name.encode())
            plan['detectors'].append(dict(id=name, sha256=hashlib.sha256(name.encode()).hexdigest()))
            cell = self.a/'results'/name/'w'
            cell.mkdir(parents=True)
            put(cell/'report.json', {'id':name})
            for arm in ('reference','case'):
                put(cell/(arm+'.jsonl'), dict(seq=1,tick=0,available_tick=0,elapsed_ns=40,
                                               value=1,score=0.1,prefix_sha256='prefix'))
        put(self.a/'plan.json', plan)
        self.pin.write_text(compare.digest(self.a/'plan.json'), encoding='ascii')
        put(self.a/'summary.json', dict(status='complete', plan_sha256=self.pin.read_text(),
            formal_rank=None, detectors={m:dict(episodes=2,sim_ticks=2,scored=2,wall_s=5.) for m in names}))
        shutil.copytree(self.a,self.b)
        self.row = self.b/'results'/'b'/'w'/'case.jsonl'

    def run_check(self):
        return compare.compare(self.a,self.b,self.pin)

    def test_only_wall_and_latency_may_change(self):
        obj = json.loads(self.row.read_bytes())
        put(self.row,{**obj,'elapsed_ns':42})
        path = self.b/'summary.json'
        report = json.loads(path.read_bytes())
        report['detectors']['b']['wall_s'] = 3.5
        put(path,report)
        self.assertEqual(self.run_check()['matched_opportunities'],{'a':2,'b':2})
        for key,value in (('tick',1),('score',0.2),('value',2),('prefix_sha256','other'),
                          ('available_tick',1),('seq',3),('elapsed_ns',2000000001)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                put(self.row,{**obj,key:value})
                self.run_check()

    def test_same_source_truncation_and_duplicate(self):
        with self.assertRaises(ValueError):
            compare.compare(self.a,self.a,self.pin)
        original = self.row.read_bytes()
        for mutation in (b'',original+b'\n'+original,original[:-1]+b',"score":0.1}'):
            with self.assertRaises(ValueError):
                self.row.write_bytes(mutation)
                self.run_check()

    def test_incomplete_or_changed_report(self):
        extra = self.row.with_name('failure.json')
        put(extra,dict(type='incomplete'))
        with self.assertRaisesRegex(ValueError,'unexpected result set'):
            self.run_check()
        extra.unlink()
        put(self.row.with_name('report.json'),dict(id='x'))
        with self.assertRaisesRegex(ValueError,'different pair report'):
            self.run_check()

    def test_plan_or_source_mutation(self):
        put(self.b/'detectors'/'a.py',{})
        with self.assertRaisesRegex(ValueError,'detector'):
            self.run_check()
        self.pin.write_text('new pin', encoding='ascii')
        with self.assertRaisesRegex(ValueError,'plan binding'):
            self.run_check()


if __name__ == '__main__':
    unittest.main()
