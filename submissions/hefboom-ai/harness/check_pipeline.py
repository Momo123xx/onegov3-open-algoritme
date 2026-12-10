# SPDX-License-Identifier: Apache-2.0
"""Hefboom-Bode's offline adapter to the unchanged, locked Round 2 checker."""
from hashlib import sha256
import json

import meaning_round2 as checker
from meaning_round2_heldout import read_lock
from meaning_round2_run import load

LOCK_SHA256 = 'a05e5b11b176da249e2a051532d0e59e99c4cb51ce5f7061a4e1c9ef70c74ee8'
FACTS_SHA256 = '4a873a991c92fe18e7f1638c083594fd5b9e5b8b012f90235ee473d6ca1e7696'
RULE = 'rni_minor'


def frozen_probe(root):
    """Use the public result sentence alone as a non-renderable check probe."""
    reference = load(root / 'meaning_round2_data/design-facts.json', FACTS_SHA256)[RULE]
    source = {'rule_id': RULE, 'urls': reference['sources'], 'facts_sha256': FACTS_SHA256,
              'checker_lock_sha256': LOCK_SHA256}
    subject = {'case': 'mees', 'text': reference['result'], 'source': source}
    version = sha256(json.dumps(subject, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return {**subject, 'version_sha256': version}, reference


def evaluate(subject, reference, lock_path, *, fixture_client=None):
    """No runtime transport; tests may inject a fixture at the model boundary."""
    evidence = 'offline_fixture' if fixture_client is not None else 'offline_no_transport'
    metadata = {**subject, 'evidence': evidence, 'render_eligible': False, 'attempts': 0}
    try:
        lock, thresholds = read_lock(lock_path, LOCK_SHA256)
        if lock['design_facts_sha'] != subject['source']['facts_sha256']:
            raise ValueError('Wrong source for locked checker')
        requests = checker.plan(reference, subject['text'], mode=lock['mode'])
    except (OSError, KeyError, TypeError, ValueError):
        return {**metadata, 'status': 'unavailable', 'reason': 'locked_inputs_unavailable', 'local_flags': []}
    local_flags = checker.local_checks(requests[0]['state'])
    base = {**metadata, 'local_flags': local_flags, 'mode': lock['mode']}
    if fixture_client is None:
        return {**base, 'status': 'unavailable', 'reason': 'no_authorized_transport'}
    result = checker.collect(requests, fixture_client)
    if result['status'] != 'complete':
        return {**base, 'status': 'unavailable', 'reason': 'incomplete_fixture_response', 'attempts': result['attempts']}
    questions = {key: value for request in requests for key, value in request['questions'].items()}
    verdict = checker.compose(questions, result['answers'], thresholds, local_flags)
    return {**base, 'status': verdict['verdict'], 'flags': verdict['flags'], 'attempts': result['attempts']}


def check_meaning(root):
    subject, reference = frozen_probe(root)
    return evaluate(subject, reference, root / '.qa-local/meaning-round2-heldout-lock.json')
