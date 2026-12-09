# SPDX-License-Identifier: Apache-2.0
"""Replay the pinned R08 finding and prove it creates only a local draft."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import registration_signal as signal


class RegistrationSignalTest(unittest.TestCase):
    def setUp(self):
        self.path = signal.STARTER / signal.SNAPSHOT
        self.snapshot = signal.load_snapshot(self.path)

    def test_golden_draft_replays_without_network_or_snapshot_writes(self):
        before = self.path.read_bytes()
        fixture = Path(__file__).parent / 'fixtures' / 'registration-signal.txt'
        output = StringIO()
        with patch('socket.socket', side_effect=AssertionError('network is disabled')), redirect_stdout(output):
            signal.main([])
            signal.main([])
        golden = fixture.read_text(encoding='utf-8')
        self.assertEqual(output.getvalue(), golden * 2)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertIn('CONCEPT — NIET VERSTUURD', golden)
        self.assertIn('R08', golden)
        self.assertIn('`record.objection_procedure` de waarde `null`', golden)
        self.assertIn('elk met een officiële link', golden)
        self.assertIn('controleren en vragen om verbetering', golden)
        self.assertIn('organisatie die het besluit nam', golden)
        self.assertIn(self.snapshot['page'], golden)
        self.assertIn(self.snapshot['source'], golden)
        self.assertNotIn('@', golden)

    def test_changed_record_cannot_produce_a_signal_even_with_updated_metadata_hash(self):
        self.snapshot['record']['objection_procedure'] = 'Er staat nu een route.'
        self.snapshot['sha256'] = signal.record_hash(self.snapshot['record'])
        with self.assertRaisesRegex(ValueError, 'vastgelegde registratiehash'):
            signal.draft(self.snapshot)

    def test_changed_public_provenance_is_rejected(self):
        self.snapshot['page'] = self.snapshot['source']
        with self.assertRaisesRegex(ValueError, 'bronlinks'):
            signal.draft(self.snapshot)

    def test_cli_has_no_send_command(self):
        result = subprocess.run([sys.executable, '-B', '-m', 'registration_signal', '--send'],
                                cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, '')
        self.assertIn('unrecognized arguments: --send', result.stderr)
