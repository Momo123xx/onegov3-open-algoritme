# SPDX-License-Identifier: Apache-2.0
"""Offline checks for two registrations through one case template and provenance validator."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from generator.engine import STARTER, SUBMISSION, read_json
from reuse.demo import CONFIG_PATH, build, check_registration, replay_condition, validate_pair


class ReuseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config, _ = read_json(SUBMISSION, CONFIG_PATH)
        cls.spec = cls.config['comparison']
        cls.fixture, _ = read_json(SUBMISSION, cls.spec['fixture_path'])
        cls.snapshot, _ = read_json(SUBMISSION, cls.spec['registration_path'])
        cls.rows, cls.html = build()

    def test_distinct_actual_owners_use_same_template_and_validate_same_v1_shape(self):
        evidence = [(audit['registration']['owner'], audit['registration']['lars'])
                    for _, _, audit, _ in self.rows]
        self.assertEqual(evidence, [('Rijksdienst voor Identiteitsgegevens', '61781447'), ('Dienst Toeslagen', '39548375')])
        self.assertEqual(set(self.rows[0][1]), set(self.rows[1][1]))
        self.assertEqual(len({row[2]['template']['sha256'] for row in self.rows}), 1)
        self.assertEqual(self.html.count('<article lang="nl">'), 2)
        self.assertEqual(self.html.count('Eigenaar van het programma'), 2)
        for _, case, audit, snapshot in self.rows:
            self.assertEqual(validate_pair(case, audit, snapshot), audit['registration'])
            self.assertIn(snapshot['page'], self.html)
            self.assertIn(case['routes']['correction']['url'], self.html)
        self.assertIn('niet via het CAK verzekerd of meeverzekerd', self.html)
        for field in ('dutch_basic_insurance_active', 'cak_treaty_coverage_active'):
            self.assertIn(f'<code>observations.{field}</code>', self.html)

    def test_gerda_golden_is_not_a_decision_and_all_input_hashes_match_disk(self):
        bert, gerda = self.rows
        self.assertEqual(bert[1], read_json(SUBMISSION, 'examples/bert-besluit.case.json')[0])
        self.assertEqual(gerda[1], read_json(SUBMISSION, 'reuse/golden/gerda.case.json')[0])
        case, audit = gerda[1:3]
        self.assertEqual((case['decision']['stage'], case['decision']['result']), ('before_decision', None))
        self.assertNotIn('source_ref', case['decision'])
        self.assertEqual(case['decision']['legal_basis_url'], 'https://wetten.overheid.nl/BWBR0018451')
        self.assertTrue(case['routes']['objection']['after_decision_only'])
        self.assertEqual(case['routes']['objection']['legal_basis_url'], 'https://wetten.overheid.nl/BWBR0005537')
        self.assertNotIn('bezwaar', self.html.split('<article lang="nl">')[-1].lower())
        self.assertEqual(case['algorithm']['outcome']['code'], 'ineligible_no_qualifying_insurance')
        self.assertEqual([fact['value'] for fact in case['facts']], [False, False])
        self.assertEqual(audit['fixture']['period'], self.fixture['period'])
        for slug, _, audit, _ in self.rows:
            for key, source in audit['inputs'].items():
                root = STARTER if key in ('scenarios', 'fictional_identity') or (slug, key) == ('bert', 'registration') else SUBMISSION
                self.assertEqual(sha256((root / source['path']).read_bytes()).hexdigest(), source['sha256'])
        for document in (case, audit):
            self.assertNotRegex(json.dumps(document), r'\b\d{9}\b')

    def test_dutch_or_cak_coverage_absent_evidence_and_unknown_never_emit_eligibility(self):
        identity = self.rows[1][2]['fixture']['identity']
        for field in self.spec['when']:
            for unknown_or_true in (True, None, 0, 'false'):
                with self.subTest(field=field, value=unknown_or_true):
                    fixture = deepcopy(self.fixture)
                    fixture['observations'][field] = unknown_or_true
                    with self.assertRaisesRegex(ValueError, 'No outcome'):
                        replay_condition(self.spec, fixture, self.snapshot, identity)
            fixture = deepcopy(self.fixture)
            del fixture['observations'][field]
            with self.assertRaisesRegex(ValueError, 'No outcome'):
                replay_condition(self.spec, fixture, self.snapshot, identity)

    def test_drift_in_registration_or_trace_is_rejected_for_either_owner(self):
        for _, case, audit, snapshot in self.rows:
            bad_snapshot = deepcopy(snapshot)
            bad_snapshot['record']['name'] = 'Edited name'
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                check_registration(bad_snapshot)
            bad_trace = deepcopy(audit)
            bad_trace['facts'][0]['source'] = 'unexpected'
            with self.assertRaisesRegex(ValueError, 'Fact trace mismatch'):
                validate_pair(case, bad_trace, snapshot)

    def test_cli_only_writes_the_expected_files_and_never_overwrites(self):
        with TemporaryDirectory() as tmp:
            args = [sys.executable, '-B', '-m', 'reuse.demo', '--out', tmp]
            result = subprocess.run(args, cwd=SUBMISSION, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual({path.name for path in Path(tmp).iterdir()},
                             {'bert.case.json', 'bert.audit.json', 'gerda.case.json', 'gerda.audit.json', 'comparison.html'})
            golden = SUBMISSION / 'reuse' / 'golden' / 'gerda.case.json'
            self.assertEqual((Path(tmp) / 'gerda.case.json').read_bytes(), golden.read_bytes())
            again = subprocess.run(args, cwd=SUBMISSION, capture_output=True, text=True)
            self.assertNotEqual(again.returncode, 0)
            self.assertIn('Output already exists', again.stderr)
