"""Offline harness regression: python3 -B -m unittest harness.test_letter_routes."""
from base64 import b64encode
import contextlib
from http.client import HTTPConnection
import io
from pathlib import Path
import re
import shutil
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from harness import pipeline
from product import qr, server
from resident import walking_skeleton

BASE = 'http://10.5.70.87:8765'
INLINED = re.compile(r'<style id="letter-a4-style">.*?</style>\n'
                     r'<script id="letter-a4-script">.*?</script>\n', re.S)


class LetterRoutesTest(unittest.TestCase):
    def test_only_produced_letters_get_a4_presentation(self):
        make_server = server.make_server
        examples = Path(pipeline.ROOT) / 'examples'

        def assert_routes(httpd, out):
            port = httpd.server_address[1]

            def get(path):
                with contextlib.closing(HTTPConnection('127.0.0.1', port, timeout=5)) as conn:
                    conn.request('GET', path)
                    response = conn.getresponse()
                    return response.status, response.read()

            for slug, file in [('mees', 'mees.case.json'), ('bert', 'bert-besluit.case.json')]:
                self.assertEqual(pipeline.letter_pdf_input(slug, BASE, out), {'html': None})
                self.assertEqual(pipeline.letter_pdf_input('nathan', BASE, out), {'html': None})
                for route in (f'/letter/{slug}', f'/case/{slug}', f'/qr/{slug}.png'):
                    self.assertEqual(get(route)[0], 404, route)
                shutil.copyfile(examples / file, out / file)
                explanation = walking_skeleton.explain(server.load_case(slug), level=server.LEVEL)
                case_url, qr_url = f'{BASE}/case/{slug}', f'/qr/{slug}.png'
                plain = walking_skeleton.render_letter(explanation, case_url=case_url, qr_url=qr_url)
                status, body = get(f'/letter/{slug}')
                self.assertEqual(status, 200)
                paged = body.decode('utf-8')
                self.assertEqual(paged.count('id="letter-a4-style"'), 1)
                self.assertEqual(paged.count('id="letter-a4-script"'), 1)
                unpaged, count = INLINED.subn('', paged)
                self.assertEqual(count, 1)
                self.assertEqual(unpaged, plain)
                self.assertEqual(get(f'/case/{slug}'),
                                 (200, walking_skeleton.render_page(explanation).encode('utf-8')))
                self.assertEqual(get(qr_url), (200, qr.png_bytes(case_url)))
                pdf_input = pipeline.letter_pdf_input(slug, BASE + '/', out)['html']
                data = b64encode(qr.png_bytes(case_url)).decode('ascii')
                self.assertEqual(pdf_input, paged.replace(f'src="{qr_url}"', f'src="data:image/png;base64,{data}"', 1))
                self.assertEqual(get(f'/letter/{slug}'), (200, body))

        @contextlib.contextmanager
        def test_server(base, *, renderer_factory):
            self.assertEqual(base, BASE)
            with make_server(base, bind_override=('127.0.0.1', 0), renderer_factory=renderer_factory) as httpd:
                worker = Thread(target=httpd.serve_forever, daemon=True)

                def run_checks():
                    worker.start()
                    try:
                        assert_routes(httpd, out)
                    finally:
                        httpd.shutdown()
                        worker.join(timeout=5)

                with patch.object(httpd, 'serve_forever', run_checks):
                    yield httpd

        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            with patch.object(server, 'CASE_FILES', server.CASE_FILES), patch.object(server, 'make_server', test_server):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    pipeline.serve(BASE + '/', out)

    def test_invalid_base_url_fails_before_binding(self):
        with patch.object(server, 'make_server') as make, contextlib.redirect_stderr(io.StringIO()) as stderr:
            with self.assertRaises(SystemExit) as exit_:
                pipeline.serve('http://127.0.0.1:8771', 'unused')
        self.assertEqual(exit_.exception.code, 2)
        self.assertIn('--base-url', stderr.getvalue())
        make.assert_not_called()
