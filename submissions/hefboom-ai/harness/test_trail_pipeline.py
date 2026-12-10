# SPDX-License-Identifier: Apache-2.0
"""Offline trail provenance tests: python3 -B -m unittest harness.test_trail_pipeline."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HARNESS = Path(__file__).resolve().parent


class TrailPipelineTest(unittest.TestCase):
    def run_pipeline(self, command, case, out):
        return subprocess.run([sys.executable, '-B', str(HARNESS / 'pipeline.py'), command, case, out],
                              cwd=HARNESS, text=True, capture_output=True, check=False)

    def test_replay_shows_pinned_input_but_not_human_actions(self):
        with tempfile.TemporaryDirectory() as out:
            for slug, kind in [('mees', 'before_decision'), ('bert', 'fictional_municipal_notice')]:
                blank = json.loads(self.run_pipeline('read_trail', slug, out).stdout)
                self.assertEqual(blank, {'case': slug, 'status': 'not_produced', 'input': None,
                                         'rule': None, 'fixture_decision': None})
                made = self.run_pipeline('make', slug, out)
                self.assertEqual(made.returncode, 0, made.stderr)
                evidence = json.loads(self.run_pipeline('read_trail', slug, out).stdout)
                self.assertEqual(evidence['status'], 'available')
                self.assertEqual(evidence['input']['kind'], 'fictional_fixture_replay')
                for ref in evidence['input']['artifacts'].values():
                    self.assertEqual(sha256((Path(out) / ref['file']).read_bytes()).hexdigest(), ref['sha256'])
                audit = json.loads((Path(out) / evidence['input']['artifacts']['audit']['file']).read_bytes())
                self.assertEqual(evidence['input']['files'], audit['inputs'])
                self.assertEqual(evidence['input']['facts'], audit['facts'])
                self.assertEqual(evidence['rule'], {**audit['rule'], 'commit': audit['fixture']['commit']})
                self.assertEqual(evidence['fixture_decision'], {'kind': kind, **audit['decision']})
                self.assertNotIn('human_decisions', evidence)
                self.assertNotIn('system_actions', evidence)

    def test_unknown_case_or_partial_artifacts_do_not_return_a_trail(self):
        with tempfile.TemporaryDirectory() as out:
            self.assertNotEqual(self.run_pipeline('read_trail', '../mees', out).returncode, 0)
            made = self.run_pipeline('make', 'mees', out)
            self.assertEqual(made.returncode, 0, made.stderr)
            (Path(out) / 'mees.audit.json').write_text('{}', encoding='utf-8')
            failed = self.run_pipeline('read_trail', 'mees', out)
            self.assertNotEqual(failed.returncode, 0)
            self.assertEqual(failed.stdout, '')
