# SPDX-License-Identifier: Apache-2.0
"""The approved workbench letter on the phone: the page, and one sentence of audio per tap."""

from email.message import Message
import http.client
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError

from harness import pipeline
from product import server
from product.cloud_voice import CloudVoice

BASE = 'http://10.5.70.87:8765'
AUDIO = b'ID3' + bytes(17)  # Fixture for transport, not an audible clip.
SHA = 'a' * 64
LETTER = {'assembly_sha256': SHA, 'html': '<html><body><section data-slot="s"><p id="first">Een zin.</p></section></body></html>',
          'sentences': {'first': 'Een zin.'}}


class Response(io.BytesIO):
    def __init__(self, body, content_type):
        super().__init__(body)
        self.headers = Message()
        self.headers['Content-Type'] = content_type

    def getcode(self):
        return 200


class BriefTest(unittest.TestCase):
    def setUp(self):
        self.letter, self.asked, self.spoken = LETTER, [], []

    def workbench(self):
        def opener(url, *, timeout):
            self.asked.append(url)
            if self.letter is None:
                raise HTTPError(url, 404, 'Not Found', Message(), io.BytesIO())
            if isinstance(self.letter, Exception):
                raise self.letter
            return Response(json.dumps(self.letter).encode(), 'application/json')
        return server.Workbench('http://127.0.0.1:8770', opener=opener)

    def voice(self, env=None):
        def opener(request, *, timeout):
            self.spoken.append(json.loads(request.data))
            return Response(AUDIO, 'audio/mpeg')
        directory = Path(self.enterContext(TemporaryDirectory()))
        return CloudVoice(json.loads(server.CLOUD_CONFIG.read_text()), directory, opener=opener,
                          environ={'OPENROUTER_API_KEY': 'fictional-test-key'} if env is None else env)

    def serve(self, *, workbench=True, voice=True):
        httpd = server.make_server(BASE, bind_override=('127.0.0.1', 0), workbench=self.workbench() if workbench else None,
                                   letter_voice=voice if isinstance(voice, CloudVoice) else self.voice() if voice else None)
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (httpd.shutdown(), httpd.server_close(), thread.join(timeout=3)))
        def get(path, headers=None):
            conn = http.client.HTTPConnection('127.0.0.1', httpd.server_address[1], timeout=3)
            try:
                conn.request('GET', path, headers=headers or {})
                response = conn.getresponse()
                return response.status, response.getheader('Content-Type'), response.getheader('Content-Range'), response.read()
            finally:
                conn.close()
        return get

    def test_workbench_address_must_be_a_loopback_http_address_with_a_port(self):
        for bad in (None, 'https://127.0.0.1:8770', 'http://127.0.0.1', 'http://10.5.70.87:8770', 'http://localhost:8770',
                    'http://127.0.0.1:8770/api', 'http://127.0.0.1:8770?x=1'):
            with self.assertRaises(ValueError, msg=bad):
                server.Workbench(bad)
        self.assertEqual(server.Workbench('http://127.0.0.1:8770/').base, 'http://127.0.0.1:8770')

    def test_page_is_the_workbench_letter_and_carries_the_script_only_with_a_voice(self):
        tag = f'<script src="/brief-aloud.js" data-audio="/brief/nathan/audio/{SHA}/" defer></script></body>'
        status, kind, _, body = self.serve()('/brief/nathan')
        self.assertEqual((status, kind), (200, 'text/html; charset=utf-8'))
        self.assertEqual(body.decode(), LETTER['html'].replace('</body>', tag))
        self.assertEqual(self.asked, ['http://127.0.0.1:8770/api/letters/nathan/digital'])
        silent = self.serve(voice=False)
        self.assertEqual(silent('/brief/nathan')[3].decode(), LETTER['html'])
        self.assertEqual(silent('/brief-aloud.js')[0], 404)
        self.assertEqual(silent(f'/brief/nathan/audio/{SHA}/first.mp3')[0], 404)
        self.assertEqual(self.serve()('/brief-aloud.js')[0], 200)

    def test_without_a_workbench_or_an_approved_letter_there_is_no_page(self):
        self.assertEqual(self.serve(workbench=False)('/brief/nathan')[0], 404)
        self.assertEqual(self.asked, [])
        get = self.serve()
        for path in ('/brief/Nathan', '/brief/nathan/', '/brief/../x', '/brief/nathan?x=1'):
            self.assertEqual(get(path)[0], 404, path)
        self.assertEqual(self.asked, [])
        self.letter = None
        self.assertEqual(get('/brief/nathan')[0], 404)
        self.assertEqual(get(f'/brief/nathan/audio/{SHA}/first.mp3')[0], 404)
        for broken in (OSError('down'), {'html': 1}):
            self.letter = broken
            self.assertEqual(get('/brief/nathan')[0], 503)
        self.assertEqual(self.spoken, [])

    def test_audio_speaks_only_the_approved_sentence_of_the_current_letter_once(self):
        get = self.serve()
        path = f'/brief/nathan/audio/{SHA}/first.mp3'
        self.assertEqual(get(f'/brief/nathan/audio/{"b" * 64}/first.mp3')[0], 409)
        self.assertEqual(get(f'/brief/nathan/audio/{SHA}/other.mp3')[0], 404)
        self.assertEqual(get(f'/brief/nathan/audio/{SHA}/Een%20zin..mp3')[0], 404)
        self.assertEqual(self.spoken, [])
        self.assertEqual(get(path), (200, 'audio/mpeg', None, AUDIO))
        self.assertEqual(get(path, {'Range': 'bytes=0-1'}), (206, 'audio/mpeg', f'bytes 0-1/{len(AUDIO)}', AUDIO[:2]))
        self.assertEqual(get(path, {'Range': 'bytes=4-'}), (206, 'audio/mpeg', f'bytes 4-{len(AUDIO) - 1}/{len(AUDIO)}', AUDIO[4:]))
        self.assertEqual([call['input'] for call in self.spoken], ['Een zin.'])
        self.assertEqual(self.spoken[0]['voice'], 'adam')

    def test_a_voice_without_a_key_or_a_provider_failure_only_says_unavailable(self):
        status, _, _, body = self.serve(voice=self.voice(env={}))(f'/brief/nathan/audio/{SHA}/first.mp3')
        self.assertEqual((status, body.decode()), (503, 'Voorlezen lukt nu niet.\n'))
        self.assertEqual(self.spoken, [])

    def test_the_letter_link_is_the_brief_address_on_the_validated_base(self):
        link = pipeline.letter_link('nathan', BASE + '/')
        self.assertEqual(link['url'], BASE + '/brief/nathan')
        self.assertTrue(link['qr'].startswith('data:image/png;base64,iVBOR'))
        with self.assertRaises(server.BaseUrlError):
            pipeline.letter_link('nathan', 'http://127.0.0.1:8765')


if __name__ == '__main__':
    unittest.main()
