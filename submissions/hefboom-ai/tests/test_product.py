"""Product tests: base-URL validation, routing, QR bytes, speech script.

Run from the submission directory:

    python3 -B -m unittest discover -s tests -p test_product.py
"""

import http.client
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest

SUBMISSION = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SUBMISSION))

from product import qr, server  # noqa: E402

BASE = 'http://10.5.70.87:8765'


class FakeRenderer:
    """Route mechanics only: record calls instead of building pages."""

    def __init__(self):
        self.calls = []

    def explain(self, case, level='B1'):
        self.calls.append(('explain', case['fixture_id'], level))
        return {'heading': 'fake', 'fixture': case['fixture_id'], 'level': level}

    def render_page(self, explanation):
        self.calls.append(('render_page', explanation['fixture']))
        return '<html>page ' + explanation['fixture'] + '</html>'

    def render_letter(self, explanation, *, case_url, qr_url):
        self.calls.append(('render_letter', explanation['fixture'], case_url, qr_url))
        return '<html>letter ' + case_url + ' ' + qr_url + '</html>'


class ServerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.renderer = FakeRenderer()
        cls.httpd = server.make_server(BASE, bind_override=('127.0.0.1', 0),
                                       renderer_factory=lambda: cls.renderer)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)

    def request(self, path, host='10.5.70.87:8765'):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        try:
            conn.request('GET', path, headers={'Host': host})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def test_root_redirects_relative(self):
        status, headers, _ = self.request('/')
        self.assertEqual(status, 302)
        self.assertEqual(headers['Location'], '/letter/mees')

    def test_letter_and_case_use_same_computed_url_ignoring_host(self):
        for slug in ('mees', 'bert'):
            status, headers, body = self.request(f'/letter/{slug}', host='evil.example')
            self.assertEqual(status, 200)
            self.assertEqual(headers['Content-Type'], 'text/html; charset=utf-8')
            self.assertEqual(headers['Cache-Control'], 'no-store')
            text = body.decode('utf-8')
            self.assertIn(f'letter {BASE}/case/{slug} /qr/{slug}.png', text)
            self.assertNotIn('evil.example', text)
            status, _, body = self.request(f'/case/{slug}', host='evil.example')
            self.assertEqual(status, 200)
            expected = server.load_case(slug)['fixture_id']
            self.assertIn(f'page {expected}', body.decode('utf-8'))

    def test_both_slugs_go_through_the_same_seam(self):
        before = list(self.renderer.calls)
        self.request('/letter/mees')
        self.request('/case/mees')
        self.request('/letter/bert')
        self.request('/case/bert')
        calls = self.renderer.calls[len(before):]
        self.assertEqual([c[0] for c in calls], ['explain', 'render_letter', 'explain', 'render_page',
                                                 'explain', 'render_letter', 'explain', 'render_page'])
        self.assertTrue(all(c[2] == 'B1' for c in calls if c[0] == 'explain'))

    def test_qr_png_is_grayscale_8bit_with_quiet_zone(self):
        status, headers, body = self.request('/qr/mees.png')
        self.assertEqual(status, 200)
        self.assertEqual(headers['Content-Type'], 'image/png')
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertTrue(body.startswith(b'\x89PNG\r\n\x1a\n'))
        width, height, depth, colour = struct.unpack('>IIBB', body[16:26])
        self.assertEqual((depth, colour), (8, 0))
        self.assertEqual(width, height)
        self.assertEqual(width % 8, 0)
        self.assertEqual(width, (qr.encode(f'{BASE}/case/mees').get_size() + 8) * 8)

    def test_qr_differs_per_slug(self):
        _, _, mees = self.request('/qr/mees.png')
        _, _, bert = self.request('/qr/bert.png')
        self.assertNotEqual(mees, bert)

    def test_read_aloud_script_is_local_and_click_only(self):
        status, headers, body = self.request('/read-aloud.js')
        self.assertEqual(status, 200)
        self.assertEqual(headers['Content-Type'], 'text/javascript; charset=utf-8')
        text = body.decode('utf-8')
        self.assertIn("[data-read-aloud]", text)
        self.assertIn('[data-sentence-text]', text)
        self.assertIn('localService === true', text)
        self.assertIn("'voiceschanged'", text)
        self.assertNotIn('fetch(', text)

    def test_unknown_and_source_paths_are_404(self):
        for path in ('/letter/unknown', '/case/unknown', '/qr/unknown.png', '/examples/mees.case.json',
                     '/product/server.py', '/../examples/mees.case.json', '/read-aloud.js?x=1',
                     '/letter/mees.png', '/qr/mees', '/tests/test_product.py'):
            status, headers, body = self.request(path)
            self.assertEqual(status, 404, path)
            self.assertEqual(headers['Content-Type'], 'text/plain; charset=utf-8')
            self.assertNotIn(b'/Users/', body)
            self.assertNotIn(b'Traceback', body)

    @unittest.skipUnless(sys.platform == 'darwin' and shutil.which('swift'),
                         'Swift Vision decoding only runs on macOS with Swift')
    def test_mees_then_bert_served_pngs_decode_to_case_urls(self):
        helper = SUBMISSION / 'tests' / 'support' / 'decode_qr.swift'
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for slug in ('mees', 'bert'):
                status, _, body = self.request(f'/qr/{slug}.png', host='ignored.example')
                self.assertEqual(status, 200)
                path = Path(tmp) / f'{slug}.png'
                path.write_bytes(body)
                paths.append(str(path))
            out = subprocess.run([shutil.which('swift'), str(helper), *paths],
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertEqual(out.stdout.splitlines(), [f'{BASE}/case/mees', f'{BASE}/case/bert'])


class FailingExplain(FakeRenderer):
    def explain(self, case, level='B1'):
        raise RuntimeError('secret /Users/moo/case.json detail')


class FailingServerCase(unittest.TestCase):
    def test_explain_failure_is_generic(self):
        httpd = server.make_server(BASE, bind_override=('127.0.0.1', 0),
                                   renderer_factory=FailingExplain)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection('127.0.0.1', httpd.server_address[1], timeout=10)
            conn.request('GET', '/letter/mees')
            response = conn.getresponse()
            body = response.read()
            status = response.status
            conn.close()
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)
        self.assertEqual(status, 500)
        self.assertNotIn(b'secret', body)
        self.assertNotIn(b'/Users/', body)


class BaseUrlTests(unittest.TestCase):
    def test_accepts_private_addresses(self):
        for url in ('http://10.5.70.87:8765', 'http://172.16.4.9:80',
                    'http://192.168.1.20:8000', 'http://169.254.10.10:9000', 'http://100.64.0.1:8765'):
            self.assertTrue(server.checked_base_url(url)[0].startswith('http://'))

    def test_trailing_slash_is_normalised(self):
        self.assertEqual(server.checked_base_url('http://10.5.70.87:8765/')[0], BASE)

    def test_rejects_unreachable_or_ambiguous_urls(self):
        bad = (
            '', 'https://10.5.70.87:8765', 'http://127.0.0.1:8765', 'http://localhost:8765',
            'http://0.0.0.0:8765', 'http://10.5.70.87', 'http://10.5.70.87:8765/path',
            'http://10.5.70.87:8765/?q=1', 'http://10.5.70.87:8765/#frag',
            'http://user:pw@10.5.70.87:8765', 'http://8.8.8.8:8765', 'http://100.128.0.1:8765', 'http://10.5.70.87:8765 extra',
            'http://[::1]:8765', 'http://example.com:8765', 'http://10.5.70.87:0',
            'http://10.5.70.87:8765?', 'http://10.5.70.87:8765#', 'http://10.5.\t70.87:8765',
        )
        for url in bad:
            with self.assertRaises(server.BaseUrlError, msg=url):
                server.checked_base_url(url)

    def test_bind_override_must_be_loopback(self):
        with self.assertRaises(server.BaseUrlError):
            server.make_server(BASE, bind_override=('10.5.70.87', 0), renderer_factory=FakeRenderer)


class QrTests(unittest.TestCase):
    def test_png_dimensions_follow_scale_and_quiet_zone(self):
        text = f'{BASE}/case/mees'
        size = qr.encode(text).get_size()
        width, height = struct.unpack('>II', qr.png_bytes(text)[16:24])
        self.assertEqual(width, (size + 8) * 8)
        self.assertEqual(height, width)

    def test_corner_modules_are_white_quiet_zone(self):
        rows = qr.grayscale_rows(qr.encode(f'{BASE}/case/mees'))
        self.assertEqual(rows[0][:4 * 8], b'\xff' * (4 * 8))
        self.assertEqual(rows[0][-4 * 8:], b'\xff' * (4 * 8))


@unittest.skipUnless(shutil.which('node'), 'node not available, voice test pending for reviewer')
class VoiceScriptTests(unittest.TestCase):
    def test_fake_dom_uses_only_a_local_dutch_voice_after_a_click(self):
        helper = SUBMISSION / 'tests' / 'support' / 'test_read_aloud.cjs'
        out = subprocess.run([shutil.which('node'), str(helper)], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr[-800:])
        self.assertIn('read-aloud checks passed', out.stdout)


class RendererSmokeTests(unittest.TestCase):
    """Optional: the real resident renderer, only when it has landed."""

    def test_real_renderer_output_when_available(self):
        try:
            import resident.walking_skeleton as skeleton
        except Exception as exc:  # renderer still landing
            self.skipTest(f'real renderer not available: {exc}')
        self.assertTrue(hasattr(skeleton, 'explain'))
        for slug in ('mees', 'bert'):
            case = json.loads(server.CASE_FILES[slug].read_text(encoding='utf-8'))
            explanation = skeleton.explain(case, level='B1')
            self.assertEqual(skeleton.render_page(explanation).count('<html'), 1)
            letter = skeleton.render_letter(explanation, case_url=server.case_url(BASE, slug),
                                            qr_url=f'/qr/{slug}.png')
            self.assertIn(f'{BASE}/case/{slug}', letter)
            self.assertIn('/qr/' + slug + '.png', letter)
            self.assertIsNone(re.search('raw BRP', letter))


if __name__ == '__main__':
    unittest.main()
