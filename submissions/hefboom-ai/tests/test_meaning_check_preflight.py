# SPDX-License-Identifier: Apache-2.0

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import meaning_benchmark as benchmark
import meaning_check_preflight as check
from product import metis


class BenchmarkTest(unittest.TestCase):
    def test_locked_geometry_and_deduplication(self):
        rows = [dict(id=f'{rule}-{label}', rule_id=rule, label=label, rule=f'Rule {rule}',
                     rewrite=f'Example {label}') for rule in benchmark.RULES for label in benchmark.LABELS]
        rows[-1]['id'] = 'joint-rule'
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'manifest.json'

            def write():
                raw = json.dumps({'rows': rows}).encode()
                path.write_bytes(raw)
                return sha256(raw).hexdigest()

            digest = write()
            self.assertEqual(benchmark.load_locked(path, digest), rows)
            rows[-1]['rewrite'] = rows[-2]['rewrite']
            new_digest = write()
            with self.assertRaisesRegex(ValueError, 'locked SHA-256'):
                benchmark.load_locked(path, digest)
            with self.assertRaisesRegex(ValueError, 'Duplicate'):
                benchmark.load_locked(path, new_digest)


    def test_native_batch_uses_same_transport_audit_and_stops_on_first_failure(self):
        fixture = Path(__file__).parent / 'fixtures' / 'meaning-unit1.json'
        rows = benchmark.load_locked(fixture, sha256(fixture.read_bytes()).hexdigest())
        outgoing = []

        class Reply(BytesIO):
            def getcode(self):
                return 200

        def opener(request, *, timeout):
            outgoing.append(json.loads(request.data))
            self.assertEqual(request.full_url, metis.ENDPOINT)
            self.assertEqual(timeout, metis.TIMEOUT)
            response = {'model': metis.MODEL, 'answers': {'meaning': {'type': 'noul', 'noul': 0.25}},
                        'model_version': 'observed-fixture'}
            if len(outgoing) == 2:
                response['answers']['meaning']['noul'] = True
            return Reply(json.dumps(response).encode())

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'audit.jsonl'
            client = metis.Metis(metis.Audit(path), opener=opener,
                                 environ={'GREENPT_API_KEY': 'local-test-credential'})
            result = benchmark.measure(rows, client)
            records = path.read_text()
        self.assertEqual(result, {'status': 'incomplete', 'scores': [{'id': rows[0]['id'], 'probability': 0.25}],
                                  'failed_row': rows[1]['id']})
        self.assertEqual(len(outgoing), 2)
        self.assertEqual([doc['state'] for doc in outgoing], [{k: row[k] for k in ('rule', 'rewrite')} for row in rows[:2]])
        self.assertTrue(all(doc['questions']['meaning']['type'] == 'noul' for doc in outgoing))
        self.assertNotIn('local-test-credential', records)
        events = [json.loads(line) for line in records.splitlines()]
        self.assertEqual([e['event'] for e in events], ['request', 'response'] * 2)
        for i in (0, 2):
            self.assertEqual(events[i]['call_id'], events[i + 1]['call_id'])
            self.assertEqual(events[i]['request'], outgoing[i // 2])
            self.assertEqual(events[i + 1]['response']['model_version'], 'observed-fixture')


class MeaningPreflightTest(unittest.TestCase):
    def test_offline_status_cannot_be_a_model_verdict(self):
        with patch('socket.socket', side_effect=AssertionError('network disabled')):
            result = check.preflight()
        self.assertEqual(result['provider_calls'], 0)
        self.assertIs(result['immutable_model_pin_verified'], False)
        self.assertEqual(result['calibration'], 'not tested')
        self.assertEqual(result['native_meaning_request_type'], 'noul')
        self.assertEqual(result['reviewed_client_request_type'], 'choice')

    def test_fixture_pair_can_use_existing_redacted_audit(self):
        request = check.fixture_request('Invented rule.', 'Invented rewrite.')
        response = {'model': check.FIXTURE_MODEL, 'answers': {'meaning': {'type': 'noul', 'noul': 0.5}}}
        self.assertEqual(request['state'], {'rule': 'Invented rule.', 'rewrite': 'Invented rewrite.'})
        self.assertEqual(set(request['questions']), {'meaning'})
        self.assertEqual(check.fixture_probability(response), 0.5)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'fixture.jsonl'
            audit = metis.Audit(path)
            audit.append({'call_id': 'fixture', 'event': 'request', 'request': request}, secret='local-test-secret')
            audit.append({'call_id': 'fixture', 'event': 'response', 'response': response,
                          'authorization': 'local-test-secret'}, secret='local-test-secret')
            rows = [json.loads(line) for line in path.read_text().splitlines()]
        self.assertEqual(rows[0]['request'], request)
        self.assertEqual(rows[1]['response'], response)
        self.assertNotIn('authorization', rows[1])
        self.assertEqual([row['call_id'] for row in rows], ['fixture', 'fixture'])

    def test_parser_fails_closed_on_bad_probabilities_and_provider_alias(self):
        for value in (True, '0.5', -0.1, 1.1, float('nan'), None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                check.fixture_probability({'model': check.FIXTURE_MODEL,
                                           'answers': {'meaning': {'type': 'noul', 'noul': value}}})
        with self.assertRaises(ValueError):
            check.fixture_probability({'model': metis.MODEL, 'impact': {'version': 'example'},
                                       'answers': {'meaning': {'type': 'noul', 'noul': 0.5}}})
