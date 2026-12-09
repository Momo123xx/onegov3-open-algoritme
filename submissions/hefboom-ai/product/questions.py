# SPDX-License-Identifier: Apache-2.0
"""Case-scoped approved choices and an unsent local demo outbox."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
from threading import Lock

from .metis import Audit, MAX_QUESTION_CHARS, NONE, Unavailable

APPROVED = {
    'mees': Path(__file__).resolve().parents[1] / 'resident' / 'qa' / 'mees.approved.json',
}


def question_text(value):
    if not isinstance(value, str) or len(value) > MAX_QUESTION_CHARS or not value.strip():
        raise ValueError('Missing or oversized fictional question')
    return value.strip()


def load_bank(case_id, case):
    path = APPROVED.get(case_id)
    if path is None:
        return None
    try:
        with path.open(encoding='utf-8') as stream:
            bank = json.load(stream)
        intents = bank['intents']
        if (case['fictional'] is True and bank['status'] == 'approved' and bank['case_id'] == case_id
                and bank['fixture_id'] == case['fixture_id']
                and bank['stage'] == case['decision']['stage']
                and bank['language'] == 'nl' and bank['level'] == 'B1'
                and isinstance(bank['copy'], dict) and NONE not in intents
                and 1 <= len(intents) <= 254
                and all(isinstance(intent['scope'], str) and intent['scope'] for intent in intents.values())):
            return bank
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None  # A missing or mismatched answer bank never hides the underlying case.
    return None


@dataclass(frozen=True)
class Gate:
    minimum: float
    margin: float

    def __post_init__(self):
        for value in (self.minimum, self.margin):
            if type(value) not in (float, int) or not 0 < value <= 1:
                raise ValueError('Gate must use measured probability and margin in (0, 1]')

    def resolve(self, choice, intents):
        scores = choice.probabilities
        if set(scores) != (set(intents) | {NONE}) or choice.intent_id not in scores:
            return {'state': 'unavailable'}
        ordered = sorted(scores, key=lambda key: (-scores[key], key))
        top = choice.intent_id
        runner = next(key for key in ordered if key != top)
        if scores[top] >= self.minimum and scores[top] - scores[runner] >= self.margin:
            if top == NONE:
                return {'state': 'handoff'}
            return {'state': 'answer', 'intent_id': top}
        if NONE not in ordered[:2]:
            return {'state': 'clarify', 'option_ids': ordered[:2]}
        return {'state': 'handoff'}


class CallBudget:
    """Fixed upper bound for one demo process or one finite check batch."""

    def __init__(self, count):
        if type(count) is not int or not 0 <= count <= 50:
            raise ValueError('Demo provider call budget must be between 0 and 50')
        self.left = count
        self.lock = Lock()

    def take(self):
        with self.lock:
            if self.left <= 0:
                raise Unavailable('Demo call budget exhausted')
            self.left -= 1


class Questions:
    def __init__(self, *, provider, outbox, gate=None, budget=0, environ=None):
        self.provider = provider
        self.outbox = Audit(outbox)
        self.gate = gate
        self.budget = CallBudget(budget)
        self.environ = os.environ if environ is None else environ

    def _guard(self, value):
        question = question_text(value)
        secret = self.environ.get('GREENPT_API_KEY', '').strip()
        if secret and secret in question:
            raise Unavailable('Invalid demo question')
        return question, secret

    def score(self, bank, value):
        """Same single choice used by the live route and the fixed product check."""
        question, _ = self._guard(value)
        scopes = {key: intent['scope'] for key, intent in bank['intents'].items()}
        self.budget.take()
        return self.provider.choose(question, scopes)

    def classify(self, bank, value):
        if self.gate is None:  # No guesses at cutoffs before the small measured run.
            return {'state': 'unavailable'}
        try:
            return self.gate.resolve(self.score(bank, value), bank['intents'])
        except Unavailable:
            return {'state': 'unavailable'}

    def save_draft(self, bank, value):
        try:
            question, secret = self._guard(value)
            self.outbox.append({'case_id': bank['case_id'], 'question': question,
                                'delivery': 'never_sent', 'fictional_demo': True}, secret=secret)
        except Unavailable:
            return {'state': 'unavailable'}
        return {'state': 'unsent'}
