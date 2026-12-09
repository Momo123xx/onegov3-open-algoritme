"""Static checks for reviewed Q&A copy; no provider calls or routing tests."""

from collections import Counter
import json
from pathlib import Path
import unittest

from resident.walking_skeleton import explain

ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads((ROOT / path).read_text(encoding='utf-8'))


class ApprovedQACopyTest(unittest.TestCase):
    def setUp(self):
        self.bank = read_json('resident/qa/mees.approved.json')
        self.case = read_json('examples/mees.case.json')

    def test_only_reviewed_mees_before_decision_copy(self):
        self.assertEqual(self.bank['status'], 'approved')
        self.assertEqual(self.bank['case_id'], 'mees')
        self.assertIs(self.case['fictional'], True)
        self.assertEqual(self.bank['fixture_id'], self.case['fixture_id'])
        self.assertEqual(self.case['decision']['stage'], 'before_decision')
        self.assertEqual(self.bank['stage'], self.case['decision']['stage'])
        self.assertEqual((self.bank['language'], self.bank['level']), ('nl', 'B1'))
        self.assertIn('nog geen bezwaar', self.bank['intents']['object_now']['answer'][1]['text'])
        self.assertIs(self.case['routes']['objection']['after_decision_only'], True)
        self.assertIn('niet namens de gemeente', self.bank['copy']['disclaimer'])
        self.assertIn('niets naar de gemeente gestuurd', self.bank['copy']['draft_warning'])

    def test_every_answer_is_cited_and_every_action_has_a_url(self):
        original = explain(self.case)['sources']
        self.assertFalse(original.keys() & self.bank['sources'].keys())
        sources = original | self.bank['sources']
        seen = set()
        self.assertEqual(len(self.bank['intents']), 7)
        for intent, entry in self.bank['intents'].items():
            with self.subTest(intent=intent):
                self.assertTrue(entry['label'] and entry['scope'] and entry['answer'])
                for row in entry['answer']:
                    self.assertNotIn(row['id'], seen)
                    seen.add(row['id'])
                    self.assertTrue(row['text'] and row['source_ids'])
                    self.assertLessEqual(set(row['source_ids']), sources.keys())
                if 'action' in entry:
                    self.assertTrue(sources[entry['action']['source_id']]['url'].startswith('https://'))
        authority, = [row for row in self.bank['intents']['who_decides']['answer'] if row['id'] == 'qa-municipal-role']
        self.assertEqual(authority['source_ids'], ['qa-decision-authority'])
        self.assertIn(f"decision.authority = {self.case['decision']['authority']}",
                      sources['qa-decision-authority']['detail'])

    def test_samples_are_fixed_and_cover_three_languages(self):
        samples = read_json('resident/qa/mees.samples.json')['samples']
        self.assertEqual(Counter(s['language'] for s in samples), {'nl': 9, 'en': 3, 'tr': 3})
        self.assertEqual(len({s['id'] for s in samples}), len(samples))
        for sample in samples:
            with self.subTest(sample=sample['id']):
                if sample['expected_branch'] == 'answer':
                    self.assertIn(sample['expected_intent'], self.bank['intents'])
                elif sample['expected_branch'] == 'clarify':
                    self.assertEqual(len(set(sample['expected_option_ids'])), 2)
                    self.assertLessEqual(set(sample['expected_option_ids']), self.bank['intents'].keys())
                else:
                    self.assertEqual(sample['expected_branch'], 'handoff')
