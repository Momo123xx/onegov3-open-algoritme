# SPDX-License-Identifier: Apache-2.0
"""Read-only harness adapter for the reviewed registration signal."""
from hashlib import sha256
import json

from registration_signal import RECORD_SHA256, SNAPSHOT, STARTER, draft

SNAPSHOT_SHA256 = '03806d2f9ba5d349e5bbcd6b2c7c5c2d83588b5ae1b041946638b9144e145b46'


def registration_result(*, include_draft=False):
    raw = (STARTER / SNAPSHOT).read_bytes()
    if sha256(raw).hexdigest() != SNAPSHOT_SHA256:
        raise ValueError('De vastgelegde momentopname is gewijzigd.')
    snapshot = json.loads(raw)
    # The reviewed operation validates the record, source URLs and exact R08 condition.
    owner_draft = draft(snapshot)
    record = snapshot['record']
    result = {
        'scope': 'Vastgelegde momentopname, geen live controle.',
        'lars': record['lars'],
        'registration': record['name'],
        'owner': record['organization'],
        'finding': {'code': 'R08', 'status': 'ontbreekt', 'field': 'record.objection_procedure',
                    'value': record['objection_procedure']},
        'provenance': {'page': snapshot['page'], 'source': snapshot['source'], 'retrieved': snapshot['retrieved'],
                       'snapshot_sha256': SNAPSHOT_SHA256, 'record_sha256': RECORD_SHA256},
    }
    if include_draft:
        result.update({'status': 'CONCEPT — NIET VERSTUURD', 'sent': False, 'draft': owner_draft})
    return result


def check_registration():
    return registration_result()


def draft_owner_signal():
    return registration_result(include_draft=True)
