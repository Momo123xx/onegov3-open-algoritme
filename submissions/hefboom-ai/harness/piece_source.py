# SPDX-License-Identifier: Apache-2.0
"""Read Nathan's reviewed fictional evidence and review sample, never a decision or approval."""
from hashlib import sha256
import json

PIN = '1d736060ff14bb912c5e970ef6de4f07db2c1597'
REPOSITORY = 'https://github.com/BRP-API/brp-api-gezag'
FEATURE = 'features/specs/gezag-minderjarige/3.2-indicatie-gezag-minderjarige.feature'
FIELD = 'indicatie gezag minderjarige (32.10)'
SAMPLE_SHA256 = 'aa57e029279344509e06a98d96e67eb1cf3eda0288a948262d249ef017f4603f'
# The fourth case: the scenario above Nathan's in the same feature file, where the court record names both parents.
# It has no reviewed text: its tekstvakken start empty in the workbench.
JOINT = {
    'case': 'nathansamen', 'fixture': 'gezag-minderjarige/3.2-indicatie-gezag-minderjarige:51',
    'rule_id': 'court_record_both_parents_authority',
    'projection_sha256': 'a161afd674a59c75b7ee4422218696a6286fd25269f58e3148245e0cc81911b2',
    'sources': {
        'samen-minor': ('L43', 'Leeftijd in de test'),
        'samen-parent-1': ('L46', 'Eerste ouder in de test'),
        'samen-parent-2': ('L47', 'Tweede ouder in de test'),
        'samen-indicator-meaning': ('L15-L23', 'Uitleg over het gezagsgegeven'),
        'samen-authority-rule': ('L49', 'Toegepaste regel over gezag'),
        'samen-recorded-indicator': ('L52-L54', 'Gezagsgegeven in de test'),
        'samen-recorded-outcome': ('L56', 'Uitkomst van de gezagscheck in de test'),
    },
}


def digest(body):
    return sha256(json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def verified_source(root, *, trail=False, slot_bindings=False):
    raw = (root / 'harness/piece-data/nathan-review.json').read_bytes()
    if sha256(raw).hexdigest() != SAMPLE_SHA256:
        raise ValueError('Beoordeelde voorbeeldtekst wijkt af van de vastgelegde versie.')
    sample = json.loads(raw)
    document = json.loads((root.parents[1] / 'data/rvig-gezag/scenarios.json').read_bytes())
    fixture, = (row for row in document['scenarios'] if row['id'] == sample['fixture'])
    if (document['source']['commit'] != PIN or document['source']['repository'] != REPOSITORY
            or fixture['tags'] or fixture['source'] != {'file': FEATURE, 'line': 60}):
        raise ValueError('Fictieve broncasus wijkt af van de vastgelegde versie.')
    selected = []
    for line in (43, 46, 61):
        row, = (row for row in fixture['given'] if row['line'] == line)
        selected.append(row)
    indicator, = selected[2]['table']
    outcome, = fixture['outcomes']
    projection = {'fixture': fixture['id'], 'source': fixture['source'], 'pin': PIN, 'rule': fixture['rule'],
                  'given': [{k: row[k] for k in ('line', 'text', 'subject') if k in row} for row in selected],
                  'indicator': indicator[FIELD],
                  'outcome': {k: outcome[k] for k in ('type', 'parents', 'third_parties', 'unknown_third_party',
                                                     'under_investigation', 'about')}}
    projection_sha = digest(projection)
    if projection_sha != sample['projection_sha256'] or str(indicator[FIELD]) != '1':
        raise ValueError('Bronfeiten, gezagsindicatie of uitkomst wijken af.')

    base = f'{REPOSITORY}/blob/{PIN}/{FEATURE}'
    catalog = {key: f'{base}#{anchor}' for key, anchor in sample['anchors'].items()}
    provenance = {'fixture': fixture['id'], 'commit': PIN, 'projection_sha256': projection_sha, 'catalog': catalog}
    if trail:
        facts = [
            {'id': 'nathan-minor', 'value': True, 'source': catalog['nathan-minor'], 'evidence': selected[0]['text']},
            {'id': 'nathan-parent-1', 'value': outcome['parents'][0], 'source': catalog['nathan-parent-1'],
             'evidence': selected[1]['text']},
            {'id': 'nathan-recorded-indicator', 'value': indicator[FIELD], 'source': catalog['nathan-recorded-indicator'],
             'field': FIELD, 'evidence': selected[2]['text']},
        ]
        return {'case': sample['case'], 'status': 'available',
                'input': {'kind': 'fictional_fixture_replay', 'fixture': {
                    'id': fixture['id'], 'commit': PIN, 'source': f'{base}#L60',
                    'expected_outcome': outcome['type']}, 'projection_sha256': projection_sha,
                    'files': {}, 'artifacts': {}, 'facts': facts},
                'rule': {'id': sample['rule_id'], 'commit': PIN, 'source': catalog['nathan-authority-rule'],
                         'line_origin': 58},
                'fixture_decision': {'kind': 'before_decision', 'stage': 'before_decision', 'result': None}}
    if slot_bindings:
        return {'fixture_id': fixture['id'], 'subject': outcome['about'], 'sole_holder': outcome['parents'][0],
                'minor': True, 'source': provenance, 'rule_id': sample['rule_id'], 'outcome': outcome['type'],
                'sentences': sample['sentences']}
    return {'case': sample['case'], 'rule_id': sample['rule_id'], 'outcome': outcome['type'], 'level': sample['level'],
            'fictional': True, 'decision_stage': 'before_decision', 'decision_result': None,
            'source_version': digest(provenance), 'source': provenance, 'review_sample': sample['sentences'],
            'review_sample_classification': sample['classification']}


def joint_source(root, *, trail=False):
    document = json.loads((root.parents[1] / 'data/rvig-gezag/scenarios.json').read_bytes())
    fixture, = (row for row in document['scenarios'] if row['id'] == JOINT['fixture'])
    if (document['source']['commit'] != PIN or document['source']['repository'] != REPOSITORY
            or fixture['tags'] or fixture['source'] != {'file': FEATURE, 'line': 51}):
        raise ValueError('Fictieve broncasus wijkt af van de vastgelegde versie.')
    selected = []
    for line in (43, 46, 47, 52):
        row, = (row for row in fixture['given'] if row['line'] == line)
        selected.append(row)
    indicator, = selected[3]['table']
    outcome, = fixture['outcomes']
    projection = {'fixture': fixture['id'], 'source': fixture['source'], 'pin': PIN, 'rule': fixture['rule'],
                  'given': [{k: row[k] for k in ('line', 'text', 'subject') if k in row} for row in selected],
                  'indicator': indicator[FIELD],
                  'outcome': {k: outcome[k] for k in ('type', 'parents', 'third_parties', 'unknown_third_party',
                                                     'under_investigation', 'about')}}
    projection_sha = digest(projection)
    if (projection_sha != JOINT['projection_sha256'] or str(indicator[FIELD]) != '12' or len(outcome['parents']) != 2
            or outcome['type'] != 'gezamenlijk_ouderlijk_gezag'):
        raise ValueError('Bronfeiten, gezagsindicatie of uitkomst wijken af.')

    base = f'{REPOSITORY}/blob/{PIN}/{FEATURE}'
    catalog = {key: {'label': label, 'detail': '', 'url': f'{base}#{anchor}'}
               for key, (anchor, label) in JOINT['sources'].items()}
    if trail:
        facts = [
            {'id': 'samen-minor', 'value': True, 'source': catalog['samen-minor']['url'], 'evidence': selected[0]['text']},
            {'id': 'samen-parent-1', 'value': outcome['parents'][0], 'source': catalog['samen-parent-1']['url'],
             'evidence': selected[1]['text']},
            {'id': 'samen-parent-2', 'value': outcome['parents'][1], 'source': catalog['samen-parent-2']['url'],
             'evidence': selected[2]['text']},
            {'id': 'samen-recorded-indicator', 'value': indicator[FIELD], 'source': catalog['samen-recorded-indicator']['url'],
             'field': FIELD, 'evidence': selected[3]['text']},
        ]
        return {'case': JOINT['case'], 'status': 'available',
                'input': {'kind': 'fictional_fixture_replay', 'fixture': {
                    'id': fixture['id'], 'commit': PIN, 'source': f'{base}#L51',
                    'expected_outcome': outcome['type']}, 'projection_sha256': projection_sha,
                    'files': {}, 'artifacts': {}, 'facts': facts},
                'rule': {'id': JOINT['rule_id'], 'commit': PIN, 'source': catalog['samen-authority-rule']['url'],
                         'line_origin': 49},
                'fixture_decision': {'kind': 'before_decision', 'stage': 'before_decision', 'result': None}}
    return {'fixture_id': fixture['id'], 'subject': outcome['about'], 'legal_parents': ' en '.join(outcome['parents']),
            'rule_id': JOINT['rule_id'], 'outcome': outcome['type'], 'projection_sha256': projection_sha, 'catalog': catalog}
