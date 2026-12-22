"""Read-only tests on in-memory mutations and the two sealed boundary runs."""
from __future__ import annotations

from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('boundary_matched', ROOT/'sim/profile_demo/boundary_matched.py')
bm = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bm)


def plans():
    return (bm.document(bm.DOC/'plan01.json', bm.PINS['original']['plan']),
            bm.document(bm.DOC/'matched-plan.json', bm.PINS['matched']['plan']),
            bm.document(bm.DOC/'matched-policies.json', bm.POLICIES_PIN),
            bm.document(bm.DESIGN, bm.DESIGN_PIN))


def synthetic():
    """Single non-event pair with one warm-up sample."""
    scores = {k: [[0, 0, 0.0], [1, 1, 0.0]] for k in ('reference', 'case')}
    block = b'0.0\n0.0\n'
    wire = dict(streams=2, samples_per_stream=2, stdout=dict(
        bytes=len(block)*2, stream_sha256=[bm.digest(block)]*2, sha256=bm.digest(block*2)))
    metrics = dict(arms=[dict(arm=arm, valid=1, required=1, consequential=0, occupied=0,
                              clean=1, false_starts=0, timely=0, status='COMPLETE') for arm in scores],
                   eligible=False, reasons=['NO_EVENTS'], formal_rank=None, admitted=False,
                   prefix_score_mismatch_s=[])
    result = dict(eligible=False, timely=None, timely_eligible=False, false_starts=0, clean_s=2,
                  occupied_clean_s=0, reasons=['NO_EVENTS'], scores_sha256=bm.identity(scores), scored=2)
    row = dict(domain='robot', physical=dict(first_incremental=None), results={'quiet': result})
    return dict(elapsed_ns=55, metrics=metrics, scores=scores, wire=wire), row


class MatchedTests(unittest.TestCase):
    def test_missing_does_not_produce_partial_credit(self):
        result = bm.compare(ROOT/'absent-boundary-ledger.zip')
        self.assertEqual(result['status'], 'pending')
        self.assertFalse(result['verified'])
        self.assertNotIn('matched', result)

    def test_digest_is_external(self):
        with self.assertRaisesRegex(ValueError, 'digest'):
            bm.pinned(b'{"ok":false}', bm.digest(b'{"ok":true}'), 'receipt')

    def test_changed_decisions_on_overlap(self):
        _, row = synthetic()
        row['physical_id'], row['public_sha256'], row['join'] = 'fixture', 'public', 'handoff'
        row['physical']['excess'] = 0
        row['results'] = {k: deepcopy(row['results']['quiet']) for k in bm.RULES}
        changed = deepcopy(row)
        changed['results']['rolling']['scores_sha256'] = 'x'
        with self.assertRaisesRegex(ValueError, 'overlap'):
            bm.difference([(1, row)], [(1, changed)])
        with self.assertRaisesRegex(ValueError, 'Repeated pair'):
            bm.difference([(1, row), (1, row)], [(1, row)])
        self.assertIsNone(bm.difference([(1, row)], [(2, row)])['disagreements'])
        self.assertIsNone(bm.support([row], 'robot')['rules']['rolling']['timely_eligible_per_affected'])
        self.assertEqual(bm.support([row], 'water')['support'], 'unvisited')

    def test_opportunity_gate_clocks_wires_summary_and_events(self):
        def read(record, row):
            return bm.score_record(json.dumps(record).encode(), row, 'quiet', 2, 1, 300)
        data, original = synthetic()
        signatures = read(data, original)
        self.assertEqual(signatures, read(dict(data, elapsed_ns=56), original))
        for mutation in ('score', 'wire', 'clock', 'counts', 'support', 'summary', 'credit', 'elapsed'):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                record, row = synthetic()
                if mutation == 'score':
                    record['scores']['case'][1][2] = 1.0
                elif mutation == 'wire':
                    record['wire']['stdout']['sha256'] = 'bad'
                elif mutation == 'clock':
                    record['scores']['reference'][1][0] = 0
                elif mutation == 'counts':
                    record['metrics']['arms'][1]['valid'] = 0
                elif mutation == 'support':
                    row['physical']['first_incremental'] = 1
                elif mutation == 'summary':
                    row['results']['quiet']['scores_sha256'] = 'bad'
                elif mutation == 'credit':
                    row['results']['quiet']['timely'] = False
                else:
                    record['elapsed_ns'] = 0
                read(record, row)

    @unittest.skipUnless((bm.DOC/'matched-plan.json').is_file(), 'Requires registered policies')
    def test_frozen_grants_and_allocation(self):
        old, new, policies, design = plans()
        self.assertEqual(len(bm.protocol(old, new, policies, design)), 12)
        for key, change in [('knowledge', ['scale']), ('history_ticks', 1), ('seed', 9),
                            ('budget', dict(episodes=6, sim_ticks=21840, model_calls=0))]:
            with self.subTest(field=key), self.assertRaisesRegex(ValueError, 'permitted policy'):
                altered = deepcopy(policies)
                altered[0][key] = change
                bm.protocol(old, dict(new, config=dict(new['config'], policies=altered)), altered, design)
        with self.assertRaisesRegex(ValueError, 'plan change'):
            bm.protocol(old, dict(new, fixed=list(reversed(new['fixed']))), policies, design)

    @unittest.skipUnless(all((bm.DOC/p).is_file() for p in ('exam01.zip', 'matched01.zip',
                                                          'matched-audit.json')), 'Requires both ZIPs')
    def test_both_offline_archives(self):
        result = bm.compare(bm.DOC/'exam01.zip', bm.DOC/'matched01.zip')
        self.assertTrue(result['verified'])
        self.assertEqual(result['fixed']['checked_pair_rules'], 160)
        self.assertEqual(result['shared_pair_rule_checks'], 60)
        self.assertEqual(result['audit_including_controls']['repeated_pair_rule_checks'], 660)
        self.assertEqual(result['evidence']['matched']['checked_decisions'], 2410890)
        for name in ('candidate', 'rolling'):
            self.assertEqual(result['original']['method_total_timely_eligible_range'][name], [9, 12])
            self.assertEqual(result['matched']['method_total_timely_eligible_range'][name], [9, 9])
        matched = result['matched']
        self.assertEqual(matched['observed_bounds']['scored_per_rule_per_session'], [21840, 21840])
        self.assertEqual(matched['overall']['domains']['water']['distinct_physical'], 11)
        robot = matched['overall']['domains']['robot']
        self.assertEqual([robot[k] for k in ('visits', 'distinct_physical', 'affected')], [12, 2, 0])
        self.assertEqual(robot['rules']['candidate']['false_starts'], 60)
        self.assertIsNone(robot['rules']['candidate']['timely_eligible_per_affected'])
        self.assertEqual(result['fixed']['domains']['robot']['affected'], 1)
        self.assertEqual(result['diagnostic_catalog']['water']['withheld_indices'], [15, 17])
        self.assertFalse(result['held_out'])
        self.assertIsNone(result['formal_rank'])


if __name__ == '__main__':
    unittest.main()
