# SPDX-License-Identifier: Apache-2.0
"""Offline and loopback-only Step 1 tests; no live provider or delivery."""

from contextlib import redirect_stderr, redirect_stdout
import http.client
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from product import check_questions, server
from product.metis import Audit, Choice, Metis, Unavailable
from product.questions import Gate, Questions, load_bank


BASE = 'http://10.5.70.87:8765'


class Replay:
    def __init__(self):
        self.choice = None
        self.calls = []

    def choose(self, question, scopes):
        self.calls.append((question, scopes))
        if self.choice is None:
            raise Unavailable('provider response contained private details')
        return self.choice


class StepOneTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.outbox = self.path / 'outbox.jsonl'
        case = server.load_case('mees')
        self.bank = {'status': 'approved', 'case_id': 'mees', 'fixture_id': case['fixture_id'],
                     'stage': 'before_decision', 'language': 'nl', 'level': 'B1', 'copy': {},
                     'intents': {'one': {'scope': 'one'}, 'two': {'scope': 'two'}}}
        bank_file = self.path / 'mees.approved.json'
        bank_file.write_text(json.dumps(self.bank))
        self.enterContext(patch('product.questions.APPROVED', {'mees': bank_file}))
        self.fake = Replay()
        # Illustrative test parameters, not calibrated thresholds for the runtime.
        self.qa = Questions(provider=self.fake, outbox=self.outbox, gate=Gate(0.75, 0.20), budget=3, environ={})

    def test_bank_is_restricted_to_the_exact_case_fixture_and_stage(self):
        case = server.load_case('mees')
        self.assertEqual(load_bank('mees', case), self.bank)
        self.assertIsNone(load_bank('bert', case))
        self.assertIsNone(load_bank('mees', {**case, 'fixture_id': 'different'}))
        self.assertIsNone(load_bank('mees', {**case, 'decision': {'stage': 'after_decision'}}))
        self.assertIsNone(load_bank('mees', {**case, 'fictional': False}))

    def test_answer_clarify_handoff_and_exhausted_budget(self):
        for choice, expected in (
                (Choice('one', {'one': 0.8, 'two': 0.15, 'none': 0.05}), {'state': 'answer', 'intent_id': 'one'}),
                (Choice('two', {'one': 0.4, 'two': 0.5, 'none': 0.1}), {'state': 'clarify', 'option_ids': ['two', 'one']}),
                (Choice('none', {'one': 0.075, 'two': 0.075, 'none': 0.85}), {'state': 'handoff'})):
            self.fake.choice = choice
            self.assertEqual(self.qa.classify(self.bank, 'Een voorbeeldvraag'), expected)
        self.assertEqual(self.qa.classify(self.bank, 'Nog een voorbeeldvraag'), {'state': 'unavailable'})
        self.assertEqual(len(self.fake.calls), 3)
        self.assertFalse(self.outbox.exists())

    def test_no_gate_no_key_and_provider_error_fail_closed(self):
        qa = Questions(provider=self.fake, outbox=self.outbox, budget=2, environ={})
        self.assertEqual(qa.classify(self.bank, 'Een voorbeeldvraag'), {'state': 'unavailable'})
        self.assertFalse(self.fake.calls)
        self.assertEqual(self.qa.classify(self.bank, 'Een voorbeeldvraag'), {'state': 'unavailable'})
        self.assertEqual(len(self.fake.calls), 1)
        audit = self.path / 'audit.jsonl'
        def unreachable(*args, **kwargs):
            self.fail('No key must never call the network')
        qa = Questions(provider=Metis(Audit(audit), opener=unreachable, environ={}), outbox=self.outbox,
                       gate=Gate(0.75, 0.20), budget=1, environ={})
        self.assertEqual(qa.classify(self.bank, 'Een voorbeeldvraag'), {'state': 'unavailable'})
        self.assertFalse(audit.exists())

    def test_outbox_requires_explicit_action_and_never_calls_provider(self):
        self.assertEqual(self.qa.save_draft(self.bank, '  Een voorbeeldvraag  '), {'state': 'unsent'})
        self.assertFalse(self.fake.calls)
        row = json.loads(self.outbox.read_text())
        self.assertEqual(row['case_id'], 'mees')
        self.assertIs(row['fictional_demo'], True)
        self.assertEqual(row['delivery'], 'never_sent')
        self.assertEqual(row['question'], 'Een voorbeeldvraag')

    def test_product_check_captures_then_replays_without_new_calls(self):
        batch = [{'id': 'nl-demo', 'question': 'Een voorbeeldvraag', 'language': 'nl',
                  'expected_branch': 'answer', 'expected_intent': 'one'}]
        self.fake.choice = Choice('one', {'one': 0.8, 'two': 0.15, 'none': 0.05})
        scores = check_questions.measure(batch, self.bank, self.qa)
        self.assertEqual(len(self.fake.calls), 1)
        rows = check_questions.decision_report(batch, self.bank, scores, self.qa.gate)
        self.assertTrue(rows[0]['match'])
        self.assertEqual(rows[0]['actual'], {'state': 'answer', 'intent_id': 'one'})
        self.assertEqual(len(self.fake.calls), 1)
        with self.assertRaises(ValueError):
            check_questions.decision_report(batch, self.bank, [], self.qa.gate)

    def test_explicit_demo_warns_when_live_answers_cannot_run(self):
        warnings = StringIO()
        with patch.dict(os.environ, clear=True), patch.object(server, 'make_server') as make:
            with redirect_stderr(warnings), redirect_stdout(StringIO()):
                server.main(['--base-url', BASE, '--qa-demo'])
            questions = make.call_args.kwargs['questions']
            self.assertEqual(questions.gate, Gate(0.75, 0.77))
            self.assertEqual(questions.budget.left, 0)
        for name in ('--qa-max-calls', 'GREENPT_API_KEY'):
            self.assertIn(name, warnings.getvalue())

    def test_same_origin_json_api_and_existing_routes(self):
        httpd = server.make_server(BASE, bind_override=('127.0.0.1', 0), questions=self.qa)
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        def cleanup():
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=3)
        self.addCleanup(cleanup)

        def request(path, method='POST', origin=BASE, body=None):
            conn = http.client.HTTPConnection('127.0.0.1', httpd.server_address[1], timeout=3)
            try:
                conn.request(method, path, body=body, headers={'Origin': origin, 'Content-Type': 'application/json'})
                response = conn.getresponse()
                return response.status, response.read()
            finally:
                conn.close()

        prefix = '/api/case/mees/'
        valid = json.dumps({'question': 'Een voorbeeldvraag'})
        for path, origin, body, status in ((prefix+'intent', 'https://other.test', valid, 403),
                 (prefix+'intent', BASE, '{', 400), (prefix+'intent', BASE, ' '*4097, 413),
                 (prefix+'intent', BASE, json.dumps({'question': 'a'*501}), 400),
                 ('/api/case/bert/intent', BASE, valid, 404)):
            self.assertEqual(request(path, origin=origin, body=body)[0], status)
        self.assertFalse(self.fake.calls)
        self.fake.choice = Choice('one', {'one': 0.8, 'two': 0.15, 'none': 0.05})
        status, response = request(prefix+'intent', body=valid)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(response), {'state': 'answer', 'intent_id': 'one'})
        self.assertFalse(self.outbox.exists())
        self.assertEqual(json.loads(request(prefix+'draft', body=valid)[1]), {'state': 'unsent'})
        self.assertEqual(len(self.fake.calls), 1)
        for path in ('/letter/mees', '/case/mees', '/case/bert', '/read-aloud.js'):
            self.assertEqual(request(path, method='GET')[0], 200)
        self.assertEqual(request('/.qa-local/outbox.jsonl', method='GET')[0], 404)
