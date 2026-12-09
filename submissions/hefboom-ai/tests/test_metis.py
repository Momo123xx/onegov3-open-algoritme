# SPDX-License-Identifier: Apache-2.0
"""Provider contract replay for the typed intent path. No network or real keys."""

import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError

from product.metis import Audit, ENDPOINT, MAX_RESPONSE_BYTES, Metis, Unavailable


class Response(io.BytesIO):
    def getcode(self):
        return 200


class MetisTest(unittest.TestCase):
    key = 'fictional-test-key'
    scopes = {'sample': 'An approved demo question'}

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'audit.jsonl'
        self.calls = []
        self.choice = {'type': 'choice', 'choice': 'sample', 'confidence': 0.6,
                       'probabilities': {'sample': 0.8, 'none': 0.2}}
        self.result = {'model': 'metis', 'answers': {'intent': self.choice},
                       'model_version': 'fixture-revision', 'unexpected': self.key,
                       'Authorization': 'should not be recorded'}
        self.client = self.adapter()

    def adapter(self, env=None, opener=None):
        return Metis(Audit(self.path), opener=opener or self.open,
                     environ={'GREENPT_API_KEY': self.key} if env is None else env)

    def open(self, request, *, timeout):
        self.calls.append(request)
        self.assertEqual(request.get_method(), 'POST')
        self.assertEqual(request.full_url, ENDPOINT)
        self.assertGreater(timeout, 0)
        return Response(json.dumps(self.result).encode('utf-8'))

    def read_log(self):
        return [json.loads(line) for line in self.path.read_text().splitlines()]

    def test_exactly_one_systemone_choice_with_credential_free_audit(self):
        choice = self.client.choose('Is dit een voorbeeld?', self.scopes)
        self.assertEqual(choice.intent_id, 'sample')
        self.assertEqual(choice.probabilities, {'sample': 0.8, 'none': 0.2})
        self.assertEqual(len(self.calls), 1)
        request = self.calls[0]
        self.assertEqual(request.get_header('Authorization'), f'Bearer {self.key}')
        payload = json.loads(request.data)
        self.assertEqual(payload['state'], {'question': 'Is dit een voorbeeld?'})
        self.assertEqual(set(payload['questions']), {'intent'})
        self.assertEqual(payload['questions']['intent']['type'], 'choice')
        self.assertEqual(set(payload['questions']['intent']['criteria']), {'sample', 'none'})
        before, after = self.read_log()
        self.assertEqual(before['request'], payload)
        self.assertEqual(before['call_id'], after['call_id'])
        self.assertEqual(after['response']['model_version'], 'fixture-revision')
        self.assertNotIn('Authorization', self.path.read_text())
        self.assertNotIn(self.key, self.path.read_text())

    def test_no_key_or_typed_key_never_calls_provider(self):
        for client, question in ((self.adapter(env={}), 'Een voorbeeldvraag'),
                                 (self.client, self.key)):
            with self.assertRaises(Unavailable):
                client.choose(question, self.scopes)
        self.assertFalse(self.calls)
        self.assertFalse(self.path.exists())

    def test_rejects_invalid_provider_choice(self):
        for overwrite in ({'choice': 'unknown'}, {'choice': 'none'}, {'type': 'score'},
                          {'probabilities': {'sample': 0.8}}, {'confidence': True},
                          {'probabilities': {'sample': float('nan'), 'none': 0.2}},
                          {'probabilities': {'sample': 0.8, 'none': 0.8}}):
            with self.subTest(overwrite=overwrite):
                self.result['answers']['intent'] = {**self.choice, **overwrite}
                with self.assertRaises(Unavailable):
                    self.client.choose('Een voorbeeldvraag', self.scopes)
        self.assertEqual(len(self.calls), 7)
        self.assertEqual(len(self.read_log()), 14)

    def test_transport_error_http_error_and_response_size_do_not_retry(self):
        def fail(request, *, timeout):
            self.calls.append(request)
            if len(self.calls) == 1:
                raise TimeoutError(self.key)
            if len(self.calls) == 2:
                raise HTTPError(ENDPOINT, 429, self.key, {}, io.BytesIO(b'{"error":"limited"}'))
            return Response(b' ' * (MAX_RESPONSE_BYTES + 1))

        client = self.adapter(opener=fail)
        for _ in range(3):
            with self.assertRaises(Unavailable):
                client.choose('Een voorbeeldvraag', self.scopes)
        self.assertEqual(len(self.calls), 3)
        responses = self.read_log()[1::2]
        self.assertEqual(responses[0]['error'], 'transport')
        self.assertEqual(responses[1]['response'], {'error': 'limited'})
        self.assertEqual(responses[2]['error'], 'response_too_large')
        self.assertNotIn(self.key, self.path.read_text())
