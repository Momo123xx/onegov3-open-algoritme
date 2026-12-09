# SPDX-License-Identifier: Apache-2.0
import unittest
from unittest.mock import patch

import meaning_round2 as checker
import meaning_round2_heldout as held


class HeldOutTest(unittest.TestCase):
    def plans(self, mode):
        facts = {key: {'conditions': ['A vereist 18.'], 'alternatives': {}, 'result': 'B.',
                       'opposite': 'Niet B.'} for key in ('fixture-a', 'fixture-b')}
        rows = [{'id': f'{key}-{i}', 'rule_id': key, 'label': label, 'rewrite': f'{text}'}
                for key in facts for i, (label, text) in enumerate((('good', 'A vereist 18. B.'),
                    ('good', 'Is er 18? Dan B.'), ('number_changed', 'A vereist 16. B.')))]
        return held.prepare(facts, rows, mode)

    def test_grouping_reversal_and_exact_counts(self):
        for mode, expected in (('bundled', [6, 6, 6]), ('singleton', [30, 30, 6])):
            batches = self.plans(mode)
            self.assertEqual([sum(len(r['requests']) for r in phase) for phase in batches.values()], expected)
            self.assertEqual(batches['first'], batches['repeat'])
            for first, reverse in zip(batches['first'], batches['reverse']):
                self.assertEqual(first['requests'][0]['state'], reverse['requests'][0]['state'])
                self.assertEqual(list(reverse['questions']['result']['criteria']), ['other', 'opposite', 'expected'])
                self.assertEqual(set(reverse['questions']), set(first['questions']) if mode == 'bundled' else {'result'})

    def test_same_cutoffs_report_code_catches_and_order_flip_separately(self):
        batches = self.plans('bundled')

        def fixture(requests, _):
            questions = requests[0]['questions']
            choice = 'opposite' if next(iter(questions['result']['criteria'])) == 'other' else 'expected'
            answers = {k: {'noul': 0 if k == 'extra' else 1} for k in questions}
            answers['result'] = {'choice': choice, 'confidence': .9}
            return {'status': 'complete', 'answers': answers}

        with patch.object(checker, 'collect', fixture):
            report = held.run(batches, None, checker.Thresholds(.5, .5, .5, .5, .5))
        combined, model = (report['criteria'][name] for name in held.VIEWS)
        self.assertTrue(combined['safe'])
        self.assertFalse(model['safe'])
        self.assertTrue(combined['useful'] and model['useful'])
        self.assertFalse(combined['stable'] or model['stable'])
        self.assertEqual(len(combined['choice_changes']), 6)
        self.assertEqual(model['broken_passed'], ['fixture-a-2', 'fixture-b-2'])

    def test_incomplete_does_not_produce_criterion_verdicts(self):
        with patch.object(checker, 'collect', return_value={'status': 'incomplete'}) as collect:
            report = held.run(self.plans('bundled'), None, checker.Thresholds(.5, .5, .5, .5, .5))
        self.assertEqual(collect.call_count, 1)
        self.assertEqual(report['status'], 'incomplete')
        self.assertNotIn('criteria', report)
