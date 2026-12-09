# SPDX-License-Identifier: Apache-2.0
"""Approved-answer speech contract, test MP3 bytes only; no synthesis calls."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from email.message import Message
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from product import server
from product.cloud_voice import CloudVoice, ENDPOINT, MAX_BYTES, Unavailable
from product.questions import load_bank

BASE = 'http://10.5.70.87:8765'
AUDIO = b'ID3' + bytes(17)  # Fixture for transport, not an audible clip.


class Response(io.BytesIO):
    def __init__(self, audio=AUDIO, content_type='audio/mpeg'):
        super().__init__(audio)
        self.headers = Message()
        self.headers['Content-Type'] = content_type

    def getcode(self):
        return 200


class CloudVoiceTest(unittest.TestCase):
    key = 'fictional-opener-test-key'

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.config = json.loads(server.CLOUD_CONFIG.read_text())
        self.bank = load_bank('mees', server.load_case('mees'))
        self.calls = []
        self.status = 'application_status'

    def opener(self, request, *, timeout):
        self.calls.append(request)
        self.assertGreater(timeout, 0)
        return Response()

    def voice(self, *, config=None, opener=None, env=None):
        return CloudVoice(self.config if config is None else config, self.directory,
                          opener=opener or self.opener,
                          environ={'OPENROUTER_API_KEY': self.key} if env is None else env)

    def test_configuration_only_allows_the_four_presets_and_a_dated_model(self):
        self.assertEqual(self.voice().options(), {'voices': ['adam', 'bill', 'matilda', 'sarah'], 'default': 'adam'})
        for change in ({'model': 'elevenlabs/eleven-v4'}, {'model': 'other/model-11111111'},
                       {'voices': ['adam', 'bill', 'matilda', 'custom']}, {'default': 'device'},
                       {'voices': ['adam', 'bill', 'matilda', 'adam']}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.voice(config={**self.config, **change})
        self.assertEqual(self.voice(config={**self.config, 'default': 'sarah'}).options()['default'], 'sarah')

    def test_exact_wire_request_audit_and_persistent_cache_separators(self):
        voice = self.voice()
        self.assertEqual(voice.synthesize(self.bank, self.status, 'adam'), AUDIO)
        self.assertEqual(self.voice().synthesize(self.bank, self.status, 'adam'), AUDIO)
        self.assertEqual(len(self.calls), 1)
        request = self.calls[0]
        self.assertEqual((request.full_url, request.get_method()), (ENDPOINT, 'POST'))
        self.assertEqual(request.get_header('Authorization'), f'Bearer {self.key}')
        expected = ' '.join(s['text'] for s in self.bank['intents'][self.status]['answer'])
        self.assertEqual(json.loads(request.data), {'model': self.config['model'], 'input': expected,
                                                   'voice': 'adam', 'response_format': 'mp3'})
        audit = (self.directory / 'speech.jsonl').read_text()
        first, second = map(json.loads, audit.splitlines())
        self.assertEqual(first['request'], json.loads(request.data))
        self.assertEqual(first['call_id'], second['call_id'])
        self.assertEqual(second['status'], 200)
        self.assertNotIn(self.key, audit)
        self.assertNotIn('Authorization', audit)
        voice.synthesize(self.bank, self.status, 'bill')  # Different voice.
        use_new_model = self.voice(config={**self.config, 'model': 'elevenlabs/eleven-v4-11111111'})
        use_new_model.synthesize(self.bank, self.status, 'adam')  # Different model.
        modified = deepcopy(self.bank)
        modified['intents'][self.status]['answer'][0]['text'] += ' '  # Exact text affects the key.
        voice.synthesize(modified, self.status, 'adam')
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(len(list(voice.cache.glob('*.mp3'))), 4)
        self.assertEqual((self.directory / 'speech.jsonl').stat().st_mode & 0o777, 0o600)
        for path in voice.cache.glob('*.mp3'):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_no_key_cannot_speak_even_an_existing_cached_answer(self):
        self.voice().synthesize(self.bank, self.status, 'adam')
        with self.assertRaises(Unavailable):
            self.voice(env={}).synthesize(self.bank, self.status, 'adam')
        self.assertEqual(len(self.calls), 1)

    def test_timeout_error_and_bad_audio_fail_closed_without_retry(self):
        for response in (TimeoutError(self.key), HTTPError(ENDPOINT, 429, self.key, {}, None),
                         Response(b'not audio', 'application/json'), Response(b'not an MP3'),
                         Response(b'ID3' + bytes(MAX_BYTES))):
            calls = []
            def opener(request, timeout):
                calls.append(request)
                if isinstance(response, Exception):
                    raise response
                return response
            with self.assertRaises(Unavailable):
                self.voice(opener=opener).synthesize(self.bank, self.status, 'adam')
            self.assertEqual(len(calls), 1)
        self.assertEqual(list((self.directory / 'audio').iterdir()), [])
        audit = (self.directory / 'speech.jsonl').read_text()
        endings = [json.loads(row) for row in audit.splitlines()][1::2]
        self.assertEqual([r['status'] for r in endings], [None, 429, 200, 200, 200])
        self.assertNotIn(self.key, audit)

    def test_redirect_never_forwards_the_bearer_or_retries(self):
        hits = []

        class Redirect(BaseHTTPRequestHandler):
            def respond(self):
                hits.append((self.command, self.path, self.headers.get('Authorization')))
                self.send_response(302)
                self.send_header('Location', '/different')
                self.end_headers()

            do_POST = do_GET = respond

            def log_message(self, *args):
                pass

        with HTTPServer(('127.0.0.1', 0), Redirect) as httpd:
            worker = Thread(target=httpd.serve_forever, daemon=True)
            worker.start()
            try:
                endpoint = f'http://127.0.0.1:{httpd.server_address[1]}/speech'
                with patch('product.cloud_voice.ENDPOINT', endpoint), patch.dict(os.environ, {'no_proxy': '*'}):
                    voice = CloudVoice(self.config, self.directory, environ={'OPENROUTER_API_KEY': self.key})
                    with self.assertRaises(Unavailable):
                        voice.synthesize(self.bank, self.status, 'sarah')
            finally:
                httpd.shutdown()
                worker.join(timeout=3)
        self.assertEqual(hits, [('POST', '/speech', f'Bearer {self.key}')])

    def test_cli_requires_questions_and_advises_when_speech_key_is_missing(self):
        warnings = io.StringIO()
        launch = ['--base-url', BASE, '--qa-cloud-voice']
        with patch.dict(os.environ, clear=True), patch.object(server, 'make_server') as make:
            with redirect_stderr(warnings), redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    server.main(launch)
                self.assertEqual(error.exception.code, 2)
                make.assert_not_called()
                server.main([*launch, '--qa-demo'])
                service = make.call_args.kwargs['cloud_voice']
        self.assertIsInstance(service, CloudVoice)
        self.assertIn('missing OPENROUTER_API_KEY', warnings.getvalue())

    def loopback(self, voice):
        httpd = server.make_server(BASE, bind_override=('127.0.0.1', 0), questions=object(), cloud_voice=voice)
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        def cleanup():
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=3)
        self.addCleanup(cleanup)
        def send(path, method, payload=None, origin=BASE):
            conn = http.client.HTTPConnection('127.0.0.1', httpd.server_address[1], timeout=3)
            try:
                conn.request(method, path, None if payload is None else json.dumps(payload),
                             headers={'Content-Type': 'application/json', 'Origin': origin})
                response = conn.getresponse()
                return response.status, response.getheader('Content-Type'), response.read()
            finally:
                conn.close()
        return send

    def test_http_validates_case_approved_id_voice_origin_and_exact_keys(self):
        send = self.loopback(self.voice())
        path = '/api/case/mees/speech'
        valid = {'intent_id': self.status, 'voice': 'sarah'}
        forbidden = [('/api/case/bert/speech', valid, BASE, 404),
                     (path, valid, 'https://unrelated.test', 403),
                     (path, {**valid, 'text': 'private typed transcript'}, BASE, 400),
                     (path, {**valid, 'intent_id': 'unapproved'}, BASE, 400),
                     (path, {**valid, 'voice': 'custom'}, BASE, 400)]
        for target, payload, origin, status in forbidden:
            self.assertEqual(send(target, 'POST', payload, origin=origin)[0], status)
        self.assertEqual(self.calls, [])
        self.assertEqual(send(path, 'POST', valid), (200, 'audio/mpeg', AUDIO))
        self.assertEqual(send(path, 'POST', valid), (200, 'audio/mpeg', AUDIO))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(send('/.qa-local/speech.jsonl', 'GET')[0], 404)

    def test_http_no_key_no_flag_and_provider_error_only_signal_fallback(self):
        path = '/api/case/mees/speech'
        valid = {'intent_id': self.status, 'voice': 'sarah'}
        self.assertEqual(self.loopback(None)(path, 'POST', valid)[0], 404)
        def timeout(request, *, timeout):
            self.calls.append(request)
            raise TimeoutError(self.key)
        for voice in (self.voice(env={}), self.voice(opener=timeout)):
            status, _, body = self.loopback(voice)(path, 'POST', valid)
            self.assertEqual(status, 503)
            self.assertEqual(json.loads(body), {'state': 'unavailable'})
        self.assertEqual(len(self.calls), 1)
