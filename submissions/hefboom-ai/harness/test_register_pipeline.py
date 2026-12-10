# SPDX-License-Identifier: Apache-2.0
"""Offline: python3 -B -m unittest harness.test_register_pipeline."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from harness import register_pipeline

HARNESS = Path(__file__).resolve().parent


class RegistrationPipelineTest(unittest.TestCase):
    def command(self, *args):
        return subprocess.run([sys.executable, '-B', str(HARNESS / 'pipeline.py'), *args],
                              cwd=HARNESS, capture_output=True, text=True, check=False)

    def test_fixed_commands_check_provenance_and_keep_reviewed_draft_exact(self):
        def result(command):
            response = self.command(command)
            self.assertEqual(response.returncode, 0, response.stderr)
            return json.loads(response.stdout)

        check = result('check_registration')
        self.assertNotIn('draft', check)
        self.assertIn('geen live controle', check['scope'])
        self.assertEqual(check['lars'], '61781447')
        self.assertEqual(check['owner'], 'Rijksdienst voor Identiteitsgegevens')
        self.assertEqual(check['finding'], {'code': 'R08', 'status': 'ontbreekt',
                                            'field': 'record.objection_procedure', 'value': None})
        self.assertEqual(check['provenance']['snapshot_sha256'], register_pipeline.SNAPSHOT_SHA256)
        self.assertEqual(check['provenance']['record_sha256'], register_pipeline.RECORD_SHA256)
        approved = (HARNESS.parent / 'tests/fixtures/registration-signal.txt').read_text(encoding='utf-8')
        self.assertEqual(result('draft_owner_signal'), {
            **check, 'status': 'CONCEPT — NIET VERSTUURD', 'sent': False, 'draft': approved,
        })

    def test_changed_snapshot_fails_closed_before_reviewed_draft(self):
        with patch.object(Path, 'read_bytes', return_value=b'{"unexpected": true}'), \
                patch.object(register_pipeline, 'draft') as draft:
            with self.assertRaisesRegex(ValueError, 'momentopname is gewijzigd'):
                register_pipeline.draft_owner_signal()
        draft.assert_not_called()

    def test_register_commands_reject_arguments_and_send_is_not_a_command(self):
        for args in (('check_registration', '/tmp/other.json'), ('draft_owner_signal', 'recipient'),
                     ('send_owner_signal',)):
            with self.subTest(args=args):
                response = self.command(*args)
                self.assertNotEqual(response.returncode, 0)
                self.assertEqual(response.stdout, '')
