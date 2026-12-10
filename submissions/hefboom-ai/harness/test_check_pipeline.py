# SPDX-License-Identifier: Apache-2.0
"""Offline check-adapter tests: python3 -B -m unittest harness.test_check_pipeline."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from harness import check_pipeline as adapter
from meaning_round2_heldout import COMPARATORS
from meaning_round2_run import settings_hash

HARNESS = Path(__file__).resolve().parent


class FixtureTransport:
    def __init__(self, *, malformed=False, opposite=False):
        self.seen = []
        self.malformed = malformed
        self.opposite = opposite

    def _key(self):
        return 'synthetic-key-not-a-real-credential'

    def _exchange(self, payload, *, key):
        self.seen.append(payload)
        if self.malformed:
            return {'model': payload['model']}
        choice = 'opposite' if self.opposite else 'expected'
        answers = {k: {'type': 'noul', 'noul': 0.0 if k == 'extra' else 1.0}
                   for k in payload['questions'] if k != 'result'}
        answers['result'] = {'type': 'choice', 'choice': choice, 'confidence': 1.0,
                             'probabilities': {k: float(k == choice) for k in ('expected', 'opposite', 'other')}}
        return {'model': payload['model'], 'impact': {'version': 'fixture'}, 'answers': answers}


class CheckPipelineTest(unittest.TestCase):
    def test_runtime_command_takes_no_input_and_never_transmits(self):
        cli = [sys.executable, '-B', str(HARNESS / 'pipeline.py'), 'check_meaning']
        result = subprocess.run(cli, cwd=HARNESS, capture_output=True, check=True)
        actual = json.loads(result.stdout)
        self.assertEqual((actual['status'], actual['attempts'], actual['render_eligible']), ('unavailable', 0, False))
        self.assertEqual(actual['evidence'], 'offline_no_transport')
        self.assertEqual(actual['source']['facts_sha256'], adapter.FACTS_SHA256)
        self.assertEqual(actual['source']['checker_lock_sha256'], adapter.LOCK_SHA256)
        self.assertEqual(actual['source']['rule_id'], adapter.RULE)
        rejected = subprocess.run([*cli, 'arbitrary input'], cwd=HARNESS, capture_output=True, check=False)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertEqual(rejected.stdout, b'')

    def test_unchanged_checker_with_synthetic_responses_only(self):
        subject, reference = adapter.frozen_probe(HARNESS.parent)
        full = {**subject, 'text': ' '.join([*reference['conditions'], reference['result']])}
        lock = {'design_version': 'synthetic', 'comparators': COMPARATORS, 'mode': 'bundled',
                'thresholds': dict.fromkeys(('cond', 'alt', 'support', 'result', 'extra'), 0.5),
                'settings_sha': settings_hash(), 'design_facts_sha': adapter.FACTS_SHA256,
                'design_rows_sha': 'synthetic', 'design_report_sha': 'synthetic',
                'sealed_heldout_facts_sha': 'synthetic', 'version_pinned': False}
        with tempfile.TemporaryDirectory() as tmp:
            raw = json.dumps(lock).encode()
            path = Path(tmp) / 'lock.json'
            path.write_bytes(raw)
            with patch.object(adapter, 'LOCK_SHA256', sha256(raw).hexdigest()):
                for candidate, fixture, expected in ((full, FixtureTransport(), 'pass'),
                        (subject, FixtureTransport(), 'person'), (full, FixtureTransport(opposite=True), 'person'),
                        (full, FixtureTransport(malformed=True), 'unavailable')):
                    report = adapter.evaluate(candidate, reference, path, fixture_client=fixture)
                    self.assertEqual(report['status'], expected)
                    self.assertEqual((report['evidence'], report['attempts']), ('offline_fixture', 1))
                    self.assertFalse(report['render_eligible'])
                    self.assertEqual(set(fixture.seen[0]), {'model', 'state', 'questions'})
                    self.assertEqual(set(fixture.seen[0]['state']), {'text', 'sentences', 'facts'})
                self.assertEqual(adapter.evaluate(full, reference, path)['reason'], 'no_authorized_transport')
                path.write_bytes(b'{}')
                fixture = FixtureTransport()
                unavailable = adapter.evaluate(full, reference, path, fixture_client=fixture)
                self.assertEqual(unavailable['reason'], 'locked_inputs_unavailable')
                self.assertEqual(fixture.seen, [])
