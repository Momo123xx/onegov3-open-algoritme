# SPDX-License-Identifier: Apache-2.0
"""Verify or run the fixed Unit 1 benchmark via the existing Metis client."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path

from meaning_check_preflight import meaning_probability, meaning_request
from product import metis

RULES = ('rni_minor', 'parents_married_during_childhood')
LABELS = ('good', 'condition_removed', 'non_rule_fact_added', 'negation_flipped', 'probe')
COUNT = len(RULES) * len(LABELS)
FIELDS = {'id', 'rule_id', 'label', 'rule', 'rewrite'}


def load_locked(path, expected_hash):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected_hash:
        raise ValueError('Benchmark bytes differ from the locked SHA-256')
    document = json.loads(raw)
    rows = document.get('rows') if isinstance(document, dict) else None
    if not isinstance(rows, list) or set(document) != {'rows'} or len(rows) != COUNT:
        raise ValueError(f'Expected exactly {COUNT} benchmark rows')
    for row in rows:
        if (not isinstance(row, dict) or set(row) != FIELDS
                or any(not isinstance(v, str) or not v.strip() for v in row.values())):
            raise ValueError('Invalid benchmark row')
    labels = Counter((r['rule_id'], r['label']) for r in rows)
    if labels != Counter((rule, label) for rule in RULES for label in LABELS):
        raise ValueError('Each rule requires one row of each locked label')
    if (len({r['id'] for r in rows}) != COUNT
            or len({(r['rule'], r['rewrite']) for r in rows}) != COUNT):
        raise ValueError('Duplicate benchmark row ID or payload')
    for rule in RULES:
        if len({r['rule'] for r in rows if r['rule_id'] == rule}) != 1:
            raise ValueError('Rule text differs across rows for the same rule')
    if len({r['rule'] for r in rows}) != len(RULES):
        raise ValueError('The two rule texts must be distinct')
    if not any(r['id'] == 'joint-rule' and r['rule_id'] == RULES[1] and r['label'] == 'probe' for r in rows):
        raise ValueError('The named joint-rule row must be the excluded marriage probe')
    for row in rows:
        meaning_request(row['rule'], row['rewrite'], model=metis.MODEL)
    return rows


def measure(rows, client):
    key = client._key()
    requests = [meaning_request(r['rule'], r['rewrite'], model=metis.MODEL) for r in rows]
    if any(key in text for request in requests for text in request['state'].values()):
        raise metis.Unavailable('Credential found in benchmark input')
    scores = []
    for row, request in zip(rows, requests):
        try:
            response = client._exchange(request, key=key)
            probability = meaning_probability(response, model=metis.MODEL)
        except (ValueError, metis.Unavailable):
            return {'status': 'incomplete', 'scores': scores, 'failed_row': row['id']}
        scores.append({'id': row['id'], 'probability': probability})
    return {'status': 'complete', 'scores': scores}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--sha256', required=True, help='SHA-256 locked by the Rule keeper')
    parser.add_argument('--measure', action='store_true', help='make the authorized unpinned batch; otherwise verify only')
    parser.add_argument('--count', type=int, help='explicit live-attempt ceiling')
    parser.add_argument('--audit', type=Path, help='fresh JSONL path; the parent directory must exist')
    args = parser.parse_args(argv)
    try:
        rows = load_locked(args.manifest, args.sha256)
        if not args.measure:
            if args.audit is not None or args.count is not None:
                parser.error('offline validation takes neither --count nor --audit')
            print(json.dumps({'status': 'verified_offline', 'count': len(rows), 'provider_calls': 0}))
            return 0
        if args.count != COUNT or args.audit is None:
            parser.error(f'live measurement requires --count {COUNT} and a fresh --audit path')
        client = metis.Metis(metis.Audit(args.audit))
        client._key()
        # Refuse to append more attempts to an existing batch, even when empty or incomplete.
        os.close(os.open(args.audit, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        result = measure(rows, client)
    except (OSError, ValueError, metis.Unavailable) as exc:
        parser.exit(2, f'Benchmark unavailable: {exc}\n')
    print(json.dumps({'model': metis.MODEL, 'version_pinned': False, 'retries': 0,
                      'manifest_sha256': args.sha256, **result}, indent=2))
    return 0 if result['status'] == 'complete' else 1


if __name__ == '__main__':
    raise SystemExit(main())
