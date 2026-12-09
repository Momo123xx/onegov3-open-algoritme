# SPDX-License-Identifier: Apache-2.0
"""Offline generator checks. Starter files are required, not skipped."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from generator.engine import CONFIG, STARTER, SUBMISSION, assemble, local_path, read_json


class GeneratorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config, _ = read_json(SUBMISSION, CONFIG)
        cls.dataset, _ = read_json(STARTER, cls.config['sources']['scenarios']['path'])
        cls.snapshot, _ = read_json(STARTER, cls.config['sources']['registration']['path'])
        policy = cls.config['cases']['bert']['decision']['notice']
        cls.notice, _ = read_json(SUBMISSION, policy['source_ref'])

    def build(self, key='bert', dataset=None, notice=None):
        return assemble(self.config, key, self.dataset if dataset is None else dataset,
                        self.snapshot, (self.notice if notice is None else notice) if key == 'bert' else None)

    def test_approved_examples_and_provenance(self):
        for key, stem in [('mees', 'mees'), ('bert', 'bert-besluit')]:
            with self.subTest(case=key):
                case, audit = self.build(key)
                approved, _ = read_json(SUBMISSION, f'examples/{stem}.case.json')
                self.assertEqual(case, approved)
                self.assertEqual(audit['rule']['source'], case['algorithm']['rule']['url'])
                self.assertEqual([fact['source']['url'] for fact in case['facts']],
                                 [entry['source'] for entry in audit['facts']])
                self.assertEqual(audit['decision']['result'], case['decision']['result'])
                self.assertEqual(audit['decision']['source'], case['decision'].get('source_ref', CONFIG))
                self.assertEqual(audit['decision']['result_field'], 'result' if key == 'bert' else None)
                self.assertNotRegex(json.dumps(audit), r'\b\d{9}\b')

    def test_fixture_drift_fails_closed(self):
        def remove_evidence(fixture):
            fixture['given'] = [step for step in fixture['given'] if step['line'] != 20]

        for mutate in (remove_evidence, lambda fixture: fixture.update(title='Changed'),
                       lambda fixture: fixture.update(rule='Changed'),
                       lambda fixture: fixture['outcomes'][0].update(type='Changed')):
            with self.subTest(mutation=mutate):
                dataset = deepcopy(self.dataset)
                fixture = next(row for row in dataset['scenarios'] if row['id'] == self.notice['fixture_id'])
                mutate(fixture)
                with self.assertRaises(ValueError):
                    self.build(dataset=dataset)

    def test_notice_mismatch_fails_closed(self):
        for mutate in (lambda notice: notice.update(result='changed'),
                       lambda notice: notice.update(subject='other'),
                       lambda notice: notice['consent_received'].update(Aart=True),
                       lambda notice: notice['consent_received'].update(Other=False),
                       lambda notice: notice['consent_received'].update(Aart=0),
                       lambda notice: notice.update(replacement_consent_received=True),
                       lambda notice: notice['objection'].update(period_start='changed')):
            with self.subTest(mutation=mutate):
                notice = deepcopy(self.notice)
                mutate(notice)
                with self.assertRaises(ValueError):
                    self.build(notice=notice)
        with self.assertRaisesRegex(ValueError, 'Expected separate decision notice'):
            assemble(self.config, 'bert', self.dataset, self.snapshot)

    def test_refuses_unsafe_source_paths(self):
        for path in ('../outside.json', '/outside.json', 'https://outside.test/notice.json'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                local_path(SUBMISSION, path)

    def run_cli(self, key, out):
        return subprocess.run([sys.executable, '-B', '-m', 'generator.engine', '--case', key, '--out', out],
                              cwd=SUBMISSION, capture_output=True, text=True)

    def test_cli_deterministic_and_no_overwrite(self):
        with TemporaryDirectory() as first, TemporaryDirectory() as second:
            for out in (first, second):
                run = self.run_cli('bert', out)
                self.assertEqual(run.returncode, 0, run.stderr)
            for name in ('bert-besluit.case.json', 'bert-besluit.audit.json'):
                self.assertEqual((Path(first) / name).read_bytes(), (Path(second) / name).read_bytes())
            audit = json.loads((Path(first) / 'bert-besluit.audit.json').read_text(encoding='utf-8'))
            self.assertEqual(set(audit['inputs']), {'scenarios', 'registration', 'configuration', 'municipal_notice'})
            for entry in audit['inputs'].values():
                self.assertFalse(Path(entry['path']).is_absolute())
                self.assertRegex(entry['sha256'], r'^[0-9a-f]{64}$')
            refused = self.run_cli('bert', first)
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn('Output already exists', refused.stderr)

    def test_generated_bert_reaches_b1_letter_and_case_page(self):
        from resident.walking_skeleton import explain, render_letter, render_page

        with TemporaryDirectory() as out:
            run = self.run_cli('bert', out)
            self.assertEqual(run.returncode, 0, run.stderr)
            case, _ = read_json(Path(out), 'bert-besluit.case.json')
            audit, _ = read_json(Path(out), 'bert-besluit.audit.json')
            self.assertEqual(audit['mode'], 'fixture_replay')
            self.assertEqual(audit['fixture']['expected_outcome'], case['algorithm']['outcome']['code'])
            self.assertEqual(audit['decision']['source'], case['decision']['source_ref'])
            self.assertEqual(audit['decision']['result'], self.notice['result'])
            for source, entry in audit['inputs'].items():
                root = STARTER if source in ('scenarios', 'registration') else SUBMISSION
                self.assertEqual(entry['sha256'], sha256((root / entry['path']).read_bytes()).hexdigest())

            explanation = explain(case, level='B1')
            self.assertEqual(explanation['stage'], 'after_decision')
            page = render_page(explanation)
            letter = render_letter(explanation, case_url='http://192.168.1.20:8765/case/bert',
                                   qr_url='/qr/bert.png')
            claims = r'data-sentence-text>([^<]*)</span>'
            self.assertTrue(re.findall(claims, page))
            self.assertEqual(re.findall(claims, letter), re.findall(claims, page))
            for html in (letter, page):
                self.assertIn(case['algorithm']['rule']['url'], html)
            if 'class="source-row"' in page:
                # The working-tree source-card view names the notice without exposing its file path.
                for html in (letter, page):
                    self.assertIn('Fictieve besluitbrief: afwijzing', html)
                    self.assertNotIn(case['decision']['source_ref'], html)
            else:
                for html in (letter, page):
                    self.assertIn(case['decision']['source_ref'], html)

    def test_unknown_case_writes_nothing(self):
        with TemporaryDirectory() as out:
            run = self.run_cli('unsupported', out)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn('Unsupported case', run.stderr)
            self.assertEqual(list(Path(out).iterdir()), [])
