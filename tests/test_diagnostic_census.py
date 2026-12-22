"""Independent exhaustive diagnostic boundary checks on the evidence host."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('review',ROOT/'setup/audit_diagnostic_census.py')
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)
SOURCE = ROOT/'outputs/plantarena_diag_20261221'
TRIAL = SOURCE/'census01'


class TestDiagnosticCensus(unittest.TestCase):
    def test_grants_are_identical_except_for_budget_and_id(self):
        self.assertEqual(review.r.sha(review.MAT),review.APPROVED)
        plan = review.r.read(review.MAT)
        complete, cutoff = plan['sessions']
        self.assertEqual(complete['budget'],dict(episodes=14,sim_ticks=43820,wall_s=120,model_calls=0))
        self.assertEqual(cutoff,dict(complete,id='one_tick_short',budget=dict(complete['budget'],sim_ticks=43819)))

    def test_archived_exact_boundary(self):
        receipt = review.r.read(ROOT/'docs/evidence/plantarena-diagnostic-20261221/session_review/census01.json')
        self.assertEqual(receipt['status'],'verified')
        self.assertEqual(receipt['reader'],review.r.sha(Path(review.__file__)))
        self.assertEqual(receipt['session_reader'],review.r.sha(Path(review.r.__file__)))
        self.assertEqual(receipt['additional_physical_pairs'],0)
        self.assertEqual(receipt['remaining_budget'],7199)
        full,short = (receipt['sessions'][s] for s in ('census','one_tick_short'))
        self.assertEqual(full['order'][:-1],short['order'])
        self.assertEqual(full['used']-short['used'],7200)
        self.assertEqual(len(set(full['order'])),7)

    @unittest.skipUnless((TRIAL/'summary.json').exists(),'Full transcripts on evidence host')
    def test_recompute(self):
        result = review.audit(TRIAL,SOURCE/'census01.sha256',SOURCE/'source_review/full01.json')
        self.assertEqual(result,review.r.read(SOURCE/'session_review/census01.json'))

    @unittest.skipUnless((TRIAL/'summary.json').exists(),'Full transcripts on evidence host')
    def test_mixed_assignments_refused(self):
        with self.assertRaisesRegex(ValueError,'Census pin'):
            review.audit(TRIAL,SOURCE/'plan01.sha256',SOURCE/'source_review/full01.json')
        saved = review.r.read

        def substitute(path):
            value = saved(path)
            if path==TRIAL/'plan.json':
                value['cells'][0]['end'] -= 1
            return value

        with patch.object(review.r,'read',side_effect=substitute):
            with self.assertRaisesRegex(ValueError,'Changed eligibility'):
                review.audit(TRIAL,SOURCE/'census01.sha256',SOURCE/'source_review/full01.json')


if __name__=='__main__':
    unittest.main()
