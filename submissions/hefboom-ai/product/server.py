"""Serve the fictional-letter pages of this submission on a private LAN address.

Run from the submission directory:

    python3 -B -m product.server --base-url http://10.5.70.87:8765

The base URL must be an explicit http:// address on a private, link-local or
Tailscale IPv4 interface. That same address and port are used to bind the socket, and the public
case URL in the letter and the QR code is built from the configured base URL only
(never from the request Host header). Only two case files exist, and all of them
run through the same renderer.

With --workbench-url the server also shows the letters the workbench has approved,
at /brief/<case>. It asks the workbench for the letter on every request and keeps
no copy, so a letter that loses its approval disappears here too. A tap on a
sentence plays that sentence: the phone sends the sentence's id, never text.
"""

from __future__ import annotations

import argparse
import ipaddress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener
import sys

from . import metis, qr
from .metis import _NoRedirect
from .cloud_voice import CloudVoice
from .questions import Gate, Questions, load_bank, question_text

ROOT = Path(__file__).resolve().parent.parent

# Fixed slug map, in this order. No other case files are reachable over HTTP.
SLUGS = ('mees', 'bert')
CASE_FILES = {
    'mees': ROOT / 'examples' / 'mees.case.json',
    'bert': ROOT / 'examples' / 'bert-besluit.case.json',
}

READ_ALOUD_PATH = ROOT / 'product' / 'read-aloud.js'
QA_PANEL_PATH = ROOT / 'product' / 'qa-panel.js'
BRIEF_ALOUD_PATH = ROOT / 'product' / 'brief-aloud.js'
BRIEF_ROUTE = re.compile(r'/brief/([a-z]{1,32})(?:/audio/([0-9a-f]{64})/([a-z0-9-]{1,64})\.mp3)?')
MAX_LETTER_BYTES = 1024 * 1024
DEMO_GATE = ROOT / 'product' / 'mees-demo-gate.json'
CLOUD_CONFIG = ROOT / 'product' / 'mees-cloud-voice.json'
LOCAL_QA = ROOT / '.qa-local'
MAX_REQUEST_BYTES = 4096
LEVEL = 'B1'

PRIVATE_NETWORKS = (
    ipaddress.IPv4Network('10.0.0.0/8'),
    ipaddress.IPv4Network('172.16.0.0/12'),
    ipaddress.IPv4Network('192.168.0.0/16'),
    ipaddress.IPv4Network('169.254.0.0/16'),
    ipaddress.IPv4Network('100.64.0.0/10'),  # Tailscale: only this person's own devices, the same address on every network
)


class BaseUrlError(ValueError):
    """The configured base URL is not a reachable private LAN address."""


def checked_base_url(value):
    """Validate and normalise the configured base URL; return (text, ip, port)."""
    if not isinstance(value, str) or not value:
        raise BaseUrlError('base URL is required')
    if any(char.isspace() for char in value):
        raise BaseUrlError('base URL must not contain whitespace')
    try:
        parts = urlsplit(value)
    except ValueError:
        raise BaseUrlError('base URL is malformed') from None
    if parts.scheme != 'http':
        raise BaseUrlError('base URL must start with http://')
    if not parts.netloc or '@' in parts.netloc or parts.username or parts.password:
        raise BaseUrlError('base URL must not contain user information')
    if parts.path not in ('', '/') or '?' in value or '#' in value:
        raise BaseUrlError('base URL must not contain a path, query or fragment')
    host = parts.hostname or ''
    try:
        port = parts.port
    except ValueError:
        raise BaseUrlError('base URL has an invalid port') from None
    if port is None or port == 0:
        raise BaseUrlError('base URL needs an explicit port from 1 to 65535')
    try:
        address = ipaddress.IPv4Address(host)
    except ValueError:
        raise BaseUrlError('base URL needs a literal IPv4 address, not a host name') from None
    if address.is_loopback:
        raise BaseUrlError('base URL must not be a loopback address')
    if address.is_unspecified or address.is_multicast or address.is_reserved or int(address) == 0xFFFFFFFF:
        raise BaseUrlError('base URL must not be unspecified, multicast or a wildcard address')
    if not any(address in network for network in PRIVATE_NETWORKS):
        raise BaseUrlError('base URL must be on a private, link-local or Tailscale IPv4 network')
    return f'http://{address}:{port}', str(address), port


def checked_public_url(value):
    """Validate the https origin a reverse proxy serves this server at; return its normalised text."""
    if not isinstance(value, str) or not value or any(char.isspace() for char in value):
        raise BaseUrlError('public URL is required and must not contain whitespace')
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise BaseUrlError('public URL is malformed') from None
    if parts.scheme != 'https' or not parts.hostname or '@' in parts.netloc:
        raise BaseUrlError('public URL must be https:// with a host name and no user information')
    if parts.path not in ('', '/') or '?' in value or '#' in value:
        raise BaseUrlError('public URL must not contain a path, query or fragment')
    return f'https://{parts.hostname}' + (f':{port}' if port else '')


def case_url(base, slug):
    """The public case URL, built only from the validated configured base."""
    return f'{base}/case/{slug}'


def brief_url(base, slug):
    """The public address of an approved workbench letter, built only from the validated configured base."""
    return f'{base}/brief/{slug}'


class Workbench:
    """Reads approved letters from the workbench on this computer, one request per read."""

    def __init__(self, url, *, opener=None):
        parts = urlsplit(url) if isinstance(url, str) else None
        try:
            ok = (parts is not None and parts.scheme == 'http' and parts.path in ('', '/') and not parts.query
                  and ipaddress.ip_address(parts.hostname or '').is_loopback and parts.port)
        except ValueError:
            ok = False
        if not ok:
            raise ValueError('workbench URL must be http:// on a loopback address with an explicit port')
        self.base = f'http://{parts.hostname}:{parts.port}'
        self.opener = opener or build_opener(ProxyHandler({}), _NoRedirect()).open

    def letter(self, slug):
        """The approved letter (page, sentence texts, assembly hash), or None while it is not approved."""
        try:
            with self.opener(f'{self.base}/api/letters/{slug}/digital', timeout=5) as response:
                body = response.read(MAX_LETTER_BYTES + 1)
        except HTTPError as error:
            error.close()
            if error.code == 404:
                return None
            raise
        letter = json.loads(body[:MAX_LETTER_BYTES].decode('utf-8')) if len(body) <= MAX_LETTER_BYTES else None
        if (not isinstance(letter, dict) or not isinstance(letter.get('html'), str)
                or not isinstance(letter.get('assembly_sha256'), str) or not isinstance(letter.get('sentences'), dict)):
            raise ValueError('unexpected letter from the workbench')
        return letter


def load_case(slug):
    """Read the approved fictional case file for a known slug."""
    path = CASE_FILES.get(slug)
    if path is None:
        raise KeyError(slug)
    with path.open(encoding='utf-8') as handle:
        case = json.load(handle)
    if case.get('fictional') is not True:
        raise ValueError('expected a fictional case')
    return case


def default_renderer():
    """Import the resident renderer lazily so route mechanics stay testable."""
    from resident import walking_skeleton
    return walking_skeleton


def _sent_body(value):
    if isinstance(value, str):
        return value.encode('utf-8')
    return value


class Handler(BaseHTTPRequestHandler):
    server_version = 'hefboom-ai'
    sys_version = ''
    protocol_version = 'HTTP/1.1'

    base = ''
    renderer_factory = None
    questions = None
    cloud_voice = None
    workbench = None
    letter_voice = None

    def log_message(self, fmt, *args):  # keep the request log plain, no body content
        sys.stderr.write('%s - %s\n' % (self.address_string(), fmt % args))

    def _send(self, status, body, content_type, headers=()):
        payload = _sent_body(body)
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(payload)))
        for name, value in headers:
            self.send_header(name, value)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(payload)

    def _redirect(self, location):
        self.send_response(302)
        self.send_header('Location', location)
        self.send_header('Content-Length', '0')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()

    def _not_found(self):
        self._send(404, 'Deze pagina bestaat niet.\n', 'text/plain; charset=utf-8')

    def _failed(self):
        self._send(500, 'Er ging iets mis. Probeer het later opnieuw.\n', 'text/plain; charset=utf-8')

    def _renderer(self):
        if self.renderer_factory is None:
            raise RuntimeError('no renderer configured')
        return type(self).renderer_factory()

    def _json(self, status, document):
        self._send(status, json.dumps(document), 'application/json; charset=utf-8')

    def do_POST(self):
        self.close_connection = True  # Do not reuse a connection after rejecting an unread body.
        path = '/api/case/mees/'
        speech = self.path == path + 'speech'
        unavailable = {'state': 'unavailable'}
        if (self.path not in (path + 'intent', path + 'draft', path + 'speech')
                or self.questions is None or (speech and self.cloud_voice is None)):
            self._not_found()
            return
        if self.headers.get_all('Origin') != [self.base]:
            self._json(403, unavailable)
            return
        if self.headers.get('Transfer-Encoding') or self.headers.get_content_type() != 'application/json':
            self._json(415, unavailable)
            return
        lengths = self.headers.get_all('Content-Length', [])
        if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdecimal():
            self._json(400, unavailable)
            return
        if len(lengths[0]) > 4 or int(lengths[0]) > MAX_REQUEST_BYTES:
            self._json(413, unavailable)
            return
        try:
            self.connection.settimeout(5)
            body = self.rfile.read(int(lengths[0]))
            obj = json.loads(body.decode('utf-8'))
            expected = {'intent_id', 'voice'} if speech else {'question'}
            if not isinstance(obj, dict) or set(obj) != expected:
                raise ValueError
            if not speech:
                question = question_text(obj['question'])
        except (OSError, ValueError, RecursionError):
            self._json(400, unavailable)
            return
        if speech:
            self._serve_speech(obj)
            return
        try:
            bank = load_bank('mees', load_case('mees'))
            if bank is None:
                result = unavailable
            elif self.path == path + 'intent':
                result = self.questions.classify(bank, question)
            else:
                result = self.questions.save_draft(bank, question)
        except Exception:  # No exception, request or provider payload reaches the browser.
            result = unavailable
        self._json(200, result)

    def _serve_speech(self, obj):
        unavailable = {'state': 'unavailable'}
        try:
            bank = load_bank('mees', load_case('mees'))
            if bank is None:
                raise metis.Unavailable('No approved answer bank')
            audio = self.cloud_voice.synthesize(bank, obj['intent_id'], obj['voice'])
        except ValueError:
            self._json(400, unavailable)
            return
        except Exception:
            self._json(503, unavailable)  # A provider error never reaches the browser verbatim.
            return
        self._send(200, audio, 'audio/mpeg')

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            self._route()
        except Exception:  # generic failure, no internal detail leaves the server
            self._failed()

    def _route(self):
        parts = urlsplit(self.path)
        if parts.query or parts.fragment:
            self._not_found()
            return
        path = parts.path
        if path == '/':
            self._redirect('/letter/mees')
            return
        if path == '/read-aloud.js':
            self._send(200, READ_ALOUD_PATH.read_bytes(), 'text/javascript; charset=utf-8')
            return
        if path == '/qa-panel.js' and self.questions is not None and QA_PANEL_PATH.is_file():
            self._send(200, QA_PANEL_PATH.read_bytes(), 'text/javascript; charset=utf-8')
            return
        brief = BRIEF_ROUTE.fullmatch(path) if self.workbench is not None else None
        if brief:
            self._serve_brief(*brief.groups())
            return
        if path == '/brief-aloud.js' and self.letter_voice is not None:
            self._send(200, BRIEF_ALOUD_PATH.read_bytes(), 'text/javascript; charset=utf-8')
            return
        for prefix, kind in (('/letter/', 'letter'), ('/case/', 'case'), ('/qr/', 'qr')):
            if path.startswith(prefix):
                rest = path[len(prefix):]
                if kind == 'qr':
                    if not rest.endswith('.png'):
                        break
                    rest = rest[:-len('.png')]
                if rest not in CASE_FILES:
                    break
                self._serve_case(kind, rest)
                return
        self._not_found()

    def _serve_brief(self, slug, assembly, sentence):
        html, plain = 'text/html; charset=utf-8', 'text/plain; charset=utf-8'
        try:
            letter = self.workbench.letter(slug)
        except Exception:  # The workbench is down or answered something else; no detail leaves the server.
            self._send(503, 'Deze brief is nu niet beschikbaar. Probeer het later opnieuw.\n', plain)
            return
        if letter is None:
            self._send(404, 'Deze brief is nog niet klaar.\n', plain)
            return
        if assembly is None:
            page = letter['html']
            if self.letter_voice is not None:
                tag = f'<script src="/brief-aloud.js" data-audio="/brief/{slug}/audio/{letter["assembly_sha256"]}/" defer></script>'
                page = page.replace('</body>', tag + '</body>')
            self._send(200, page, html)
            return
        if self.letter_voice is None:
            self._not_found()
            return
        if assembly != letter['assembly_sha256']:  # The letter changed after the phone loaded it.
            self._send(409, 'Deze brief is veranderd. Laad de pagina opnieuw.\n', plain)
            return
        text = letter['sentences'].get(sentence)
        if not isinstance(text, str):
            self._not_found()
            return
        try:
            audio = self.letter_voice.speak(text, self.letter_voice.default)
        except Exception:
            self._send(503, 'Voorlezen lukt nu niet.\n', plain)  # A provider error never reaches the browser verbatim.
            return
        # Phones ask for audio in byte ranges and do not play without a ranged answer.
        span = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers.get('Range', ''))
        start = int(span[1]) if span else 0
        end = min(int(span[2]), len(audio) - 1) if span and span[2] else len(audio) - 1
        if not span or start > end:
            self._send(200, audio, 'audio/mpeg', [('Accept-Ranges', 'bytes')])
            return
        self._send(206, audio[start:end + 1], 'audio/mpeg',
                   [('Accept-Ranges', 'bytes'), ('Content-Range', f'bytes {start}-{end}/{len(audio)}')])

    def _serve_case(self, kind, slug):
        if kind == 'qr':
            self._send(200, qr.png_bytes(case_url(self.base, slug)), 'image/png')
            return
        try:
            renderer, case = self._renderer(), load_case(slug)
            explanation = renderer.explain(case, level=LEVEL)
        except Exception:
            self._failed()
            return
        if kind == 'case':
            qa = load_bank(slug, case) if self.questions is not None and QA_PANEL_PATH.is_file() else None
            if qa and self.cloud_voice is not None:
                qa = {**qa, 'cloud_voice': self.cloud_voice.options()}
            page = renderer.render_page(explanation, qa=qa) if qa else renderer.render_page(explanation)
            self._send(200, page, 'text/html; charset=utf-8')
            return
        page = renderer.render_letter(explanation, case_url=case_url(self.base, slug),
                                      qr_url=f'/qr/{slug}.png')
        self._send(200, page, 'text/html; charset=utf-8')


def make_server(base_url, *, bind_override=None, renderer_factory=None, questions=None, cloud_voice=None,
                workbench=None, letter_voice=None, public_url=None):
    """Build a server bound to the configured address, or a loopback override for tests.

    With public_url the links and QR codes carry that https origin and the server binds the
    loopback (host, port) in bind_override, behind a reverse proxy."""
    if public_url is None:
        base, host, port = checked_base_url(base_url)
    else:
        base, host, port = checked_public_url(public_url), None, None
        if not isinstance(bind_override, tuple):
            raise BaseUrlError('a public URL needs a loopback (host, port) to bind')
    bind_host, bind_port = host, port
    if bind_override is not None:
        if isinstance(bind_override, str):
            bind_host, bind_port = bind_override, port
        else:
            bind_host, bind_port = bind_override
        if not ipaddress.ip_address(bind_host).is_loopback:
            raise BaseUrlError('the bind override may only be a loopback address')
    handler = type('BoundHandler', (Handler,), {
        'base': base,
        'renderer_factory': renderer_factory or default_renderer,
        'questions': questions,
        'cloud_voice': cloud_voice,
        'workbench': workbench,
        'letter_voice': letter_voice,
    })
    return ThreadingHTTPServer((bind_host, bind_port), handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url',
                        help='private LAN base URL with explicit port, e.g. http://10.5.70.87:8765')
    parser.add_argument('--public-url',
                        help='https origin a reverse proxy serves this at, e.g. https://brief.hefboom.ai; needs --bind-port')
    parser.add_argument('--bind-port', type=int, help='loopback port to listen on behind --public-url')
    parser.add_argument('--qa-demo', action='store_true', help='enable the fictional Mees question panel')
    parser.add_argument('--qa-cloud-voice', action='store_true', help='offer optional cloud speech for approved answers')
    parser.add_argument('--qa-gate', type=Path, help='override the reviewed Mees demo gate with a local JSON file')
    parser.add_argument('--qa-max-calls', type=int, default=0, help='fixed number of live demo calls (0–50)')
    parser.add_argument('--workbench-url', help='show the letters this local workbench approved, e.g. http://127.0.0.1:8770')
    args = parser.parse_args(argv)
    questions = cloud_voice = workbench = letter_voice = None
    if args.workbench_url:
        try:
            workbench = Workbench(args.workbench_url)
            letter_voice = CloudVoice(json.loads(CLOUD_CONFIG.read_text(encoding='utf-8')), LOCAL_QA)
        except (OSError, ValueError):
            parser.error('invalid --workbench-url or local cloud voice configuration')
        if not os.environ.get('OPENROUTER_API_KEY', '').strip():
            print('Letter read-aloud disabled; missing OPENROUTER_API_KEY. The letter page still works.', file=sys.stderr)
            letter_voice = None
    if (args.qa_gate or args.qa_max_calls or args.qa_cloud_voice) and not args.qa_demo:
        parser.error('Q&A options require --qa-demo')
    if args.qa_cloud_voice:
        try:
            config = json.loads(CLOUD_CONFIG.read_text(encoding='utf-8'))
            cloud_voice = CloudVoice(config, LOCAL_QA)
        except (OSError, ValueError):
            parser.error('invalid local cloud voice configuration')
        if not os.environ.get('OPENROUTER_API_KEY', '').strip():
            print('Cloud speech disabled; missing OPENROUTER_API_KEY. On-device voice still works when available.',
                  file=sys.stderr)
    if args.qa_demo:
        try:
            gate_path = args.qa_gate or DEMO_GATE
            gate = Gate(**json.loads(gate_path.read_text(encoding='utf-8')))
            questions = Questions(provider=metis.Metis(metis.Audit(LOCAL_QA / 'metis.jsonl')),
                                  outbox=LOCAL_QA / 'outbox.jsonl', gate=gate, budget=args.qa_max_calls)
        except (OSError, ValueError, TypeError):
            parser.error('invalid local Q&A gate or call budget')
        missing = []
        if args.qa_max_calls == 0:
            missing.append('--qa-max-calls of at least 1')
        if not os.environ.get('GREENPT_API_KEY', '').strip():
            missing.append('GREENPT_API_KEY in the environment')
        if missing:
            print('Q&A answers disabled; missing ' + ', '.join(missing) + '. The case still works.',
                  file=sys.stderr)
    if (args.base_url is None) == (args.public_url is None) or (args.public_url is None) != (args.bind_port is None):
        parser.error('give either --base-url, or --public-url with --bind-port')
    try:
        if args.public_url is None:
            base, host, port = checked_base_url(args.base_url)
            public = None
        else:
            base, host, port = checked_public_url(args.public_url), '127.0.0.1', args.bind_port
            public = base
    except BaseUrlError as exc:
        parser.exit(2, f'ongeldige --base-url of --public-url: {exc}\n')
    try:
        server = make_server(base if public is None else None, questions=questions, cloud_voice=cloud_voice,
                             workbench=workbench, letter_voice=letter_voice, public_url=public,
                             bind_override=None if public is None else (host, port))
    except OSError as exc:
        parser.exit(1, f'kan niet luisteren op {host}:{port} ({exc.strerror or exc}). '
                       'Controleer of dit adres op een netwerkkaart van deze computer staat.\n')
    where = '(alleen op dit netwerk)' if public is None else f'(luistert op {host}:{port})'
    print(f'Beschikbaar op {base}/letter/mees {where}.', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
