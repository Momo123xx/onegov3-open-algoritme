# SPDX-License-Identifier: Apache-2.0
"""Optional OpenRouter MP3 for already-approved text (a demo answer, a letter sentence), never a typed question."""

from hashlib import sha256
from http.client import HTTPException
import json
import os
import re
from tempfile import NamedTemporaryFile
from threading import Lock
from urllib.error import HTTPError
from urllib.request import Request, build_opener
from uuid import uuid4

from .metis import Audit, Unavailable, _NoRedirect

ENDPOINT = 'https://openrouter.ai/api/v1/audio/speech'
ALLOWED = frozenset({'adam', 'bill', 'matilda', 'sarah'})
MAX_BYTES = 2 * 1024 * 1024
TIMEOUT = 8


def _is_mp3(body):
    return len(body) >= 10 and (body.startswith(b'ID3') or body[0] == 0xff and body[1] & 0xe0 == 0xe0)


class CloudVoice:
    def __init__(self, config, directory, *, opener=None, environ=None):
        if not isinstance(config, dict) or set(config) != {'model', 'voices', 'default'}:
            raise ValueError('Invalid cloud voice configuration')
        model, voices, default = config['model'], config['voices'], config['default']
        if (not isinstance(model, str) or not re.fullmatch(r'elevenlabs/eleven-v4-[0-9]{8}', model)
                or not isinstance(voices, list) or any(not isinstance(v, str) for v in voices)
                or len(voices) != len(ALLOWED) or set(voices) != ALLOWED
                or not isinstance(default, str) or default not in ALLOWED):
            raise ValueError('Invalid cloud voice configuration')
        self.model, self.voices, self.default = model, tuple(voices), default
        self.cache = directory / 'audio'
        self.audit = Audit(directory / 'speech.jsonl')
        self.opener = opener or build_opener(_NoRedirect()).open
        self.environ = os.environ if environ is None else environ
        # At most one synthesis per simultaneous cache miss in this local demo process.
        self._lock = Lock()

    def options(self):
        return {'voices': list(self.voices), 'default': self.default}

    def _key(self):
        key = self.environ.get('OPENROUTER_API_KEY', '').strip()
        if not key or '\r' in key or '\n' in key:
            raise Unavailable('Cloud voice not configured')
        return key

    def synthesize(self, bank, intent_id, voice):
        if not isinstance(intent_id, str) or not isinstance(voice, str) or voice not in self.voices:
            raise ValueError('Invalid answer or voice')
        if bank.get('status') != 'approved' or bank.get('case_id') != 'mees':
            raise ValueError('No approved voice answers')
        intent = bank['intents'].get(intent_id)
        if not intent:
            raise ValueError('Invalid answer or voice')
        text = ' '.join(sentence['text'] for sentence in intent['answer'])
        if not text.strip():
            raise ValueError('Missing approved answer text')
        return self.speak(text, voice)

    def speak(self, text, voice):
        """MP3 of one approved text. The caller looks the text up; a browser never supplies it."""
        if not isinstance(text, str) or not text.strip() or voice not in self.voices:
            raise ValueError('Invalid text or voice')
        key = self._key()  # No cloud playback without a key, including cache hits.
        if key in text:
            raise Unavailable('Cloud voice unavailable')
        payload = {'model': self.model, 'input': text, 'voice': voice, 'response_format': 'mp3'}
        wire = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode('utf-8')
        target = self.cache / (sha256(wire).hexdigest() + '.mp3')
        with self._lock:
            try:
                try:
                    with target.open('rb') as cached:
                        audio = cached.read(MAX_BYTES + 1)
                    if len(audio) <= MAX_BYTES and _is_mp3(audio):
                        return audio
                except FileNotFoundError:
                    pass
                self.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
                audio = self._request(payload, wire, key)
                tmp = None
                try:
                    with NamedTemporaryFile(dir=self.cache, delete=False) as temporary:
                        tmp = temporary.name
                        temporary.write(audio)
                    os.replace(tmp, target)
                finally:
                    if tmp and os.path.exists(tmp):
                        os.unlink(tmp)
                return audio
            except OSError:
                raise Unavailable('Local audio cache unavailable') from None

    def _request(self, payload, wire, key):
        tags = {'call_id': uuid4().hex, 'model': self.model, 'voice': payload['voice']}
        self.audit.append({**tags, 'event': 'request', 'request': payload}, secret=key)
        request = Request(ENDPOINT, data=wire, method='POST', headers={
            'Content-Type': 'application/json', 'Accept': 'audio/mpeg', 'Authorization': f'Bearer {key}',
        })
        status, audio, error = None, None, None
        try:
            with self.opener(request, timeout=TIMEOUT) as response:
                status = response.getcode()
                if status != 200 or response.headers.get_content_type() != 'audio/mpeg':
                    error = 'unexpected_response'
                else:
                    audio = response.read(MAX_BYTES + 1)
                    if len(audio) > MAX_BYTES or not _is_mp3(audio):
                        error = 'invalid_audio'
        except HTTPError as exc:
            status, error = exc.code, 'provider_error'
            exc.close()
        except (OSError, HTTPException, ValueError):
            error = 'transport'
        self.audit.append({**tags, 'event': 'response', 'status': status, 'error': error}, secret=key)
        if error:
            raise Unavailable('Cloud voice unavailable')
        return audio
