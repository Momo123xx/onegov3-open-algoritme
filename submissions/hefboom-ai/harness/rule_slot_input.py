# SPDX-License-Identifier: Apache-2.0
"""Project verified fixture data into the C-56 rule-slot seam, without producing a letter."""
from hashlib import sha256
import json

from generator.engine import generate
from harness.piece_source import JOINT, PIN, digest, joint_source, verified_source
from resident.walking_skeleton import explain

SHARED = ('shared-minority', 'under-18')
DRAFT_SHA256 = 'f7e451e237b7a80311a0cda8d5e343f7363c21735e124fefd0cba19c93d0621d'
# Bron M-673: public drafting clauses and local citation/placeholder contract.
COURT_CLAIMS = {
    'id': 'court-extract-bindings-v3',
    'public_clauses': [
        'Uitspraak gezag met indicatie dat één ouder gezag heeft is opgenomen vanuit het Gezagsregister',
        'Indicatie gezag minderjarige wordt alleen gevuld op basis van een verkregen uittreksel uit het Gezagsregister van de rechtbank',
        'Ouderlijk gezag eenhoofdig: indicatie gezag van de gezagsverhouding bevat de waarde ‘1’ of ’2’.',
    ],
    'rows': [
        {'id': 'record-indicator', 'claim': 'Het persoonsregister vermeldt dat precies één ouder gezag heeft; dit zegt niets over het aantal ouders.',
         'placeholders': [], 'source_ids': ['nathan-indicator-meaning', 'nathan-authority-rule', 'nathan-recorded-indicator']},
        {'id': 'record-origin', 'claim': 'Hetzelfde gegeven is afkomstig uit een uittreksel van het gezagsregister van de rechtbank.',
         'placeholders': [], 'source_ids': ['nathan-indicator-meaning', 'nathan-authority-rule', 'nathan-recorded-indicator']},
        {'id': 'sole-holder', 'claim': 'Volgens het programma heeft de aangeduide houder als enige gezag over het aangeduide kind.',
         'placeholders': ['{sole_holder}', '{subject}'],
         'source_ids': ['nathan-parent-1', 'nathan-authority-rule', 'nathan-recorded-indicator', 'nathan-recorded-outcome']},
    ],
}
# The fourth case's live text: the clause contract of COURT_CLAIMS, for the rule that names both parents.
JOINT_CLAIMS = {
    'id': 'court-extract-joint-bindings-v1',
    'public_clauses': [
        'Uitspraak gezag met indicatie dat beide ouders gezag hebben is opgenomen vanuit het Gezagsregister',
        'Indicatie gezag minderjarige wordt alleen gevuld op basis van een verkregen uittreksel uit het Gezagsregister van de rechtbank',
        'Ouderlijk gezag tweehoofdig: indicatie gezag van de gezagsverhouding bevat de waarde ‘12’.',
    ],
    'rows': [
        {'id': 'record-indicator', 'claim': 'Het persoonsregister vermeldt dat beide ouders gezag hebben.',
         'placeholders': [], 'source_ids': ['samen-indicator-meaning', 'samen-authority-rule', 'samen-recorded-indicator']},
        {'id': 'record-origin', 'claim': 'Hetzelfde gegeven is afkomstig uit een uittreksel van het gezagsregister van de rechtbank.',
         'placeholders': [], 'source_ids': ['samen-indicator-meaning', 'samen-authority-rule', 'samen-recorded-indicator']},
        {'id': 'joint-holders', 'claim': 'Volgens het programma hebben de aangeduide ouders samen gezag over het aangeduide kind.',
         'placeholders': ['{legal_parents}', '{subject}'],
         'source_ids': ['samen-parent-1', 'samen-parent-2', 'samen-authority-rule', 'samen-recorded-indicator', 'samen-recorded-outcome']},
    ],
}
NOTICE = 'Deze voorbeeldbrief legt uit wat het programma in deze fictieve situatie over gezag heeft gevonden. Dit is geen besluit van de gemeente.'
# C-56 M-618/M-624/M-628: explicit applicability; slices preserve the approved baseline order.
LEGACY_RULES = {
    ('rni_minor', 'niet_te_bepalen', 'before_decision', None): {
        'fixture': 'gezag-meerderjarige/meerderjarige-rni:18', 'minor_line': 'L21',
        'facts': {'minor': True, 'residency_registration': 'rni'},
        'slots': [6, 1, 3, 4],
    },
    ('parents_married_during_childhood', 'gezamenlijk_ouderlijk_gezag', 'after_decision', 'refused_missing_consent'): {
        'fixture': 'twee-ouders-met-relatie:19', 'minor_line': 'L20',
        'facts': {'minor': True, 'parents_married_during_childhood': True, 'court_replacement_received': False},
        'slots': [8, 1, 5, 4],
    },
}


def _require(condition):
    if not condition:
        raise ValueError('Vastgelegde bron of toepasselijkheid wijkt af.')


def _legacy(root, config, slug, *, trail=False):
    case, audit = generate(config, slug, submission=root, starter=root.parents[1])
    algorithm, decision = case['algorithm'], case['decision']
    rule, outcome = algorithm['rule']['id'], algorithm['outcome']['code']
    key = (rule, outcome, decision['stage'], decision['result'])
    policy = LEGACY_RULES.get(key)
    _require(policy is not None and case['fixture_id'] == policy['fixture'] and audit['fixture']['commit'] == PIN)
    facts = {row['id']: row for row in case['facts']}
    _require(all(type(facts[k]['value']) is type(v) and facts[k]['value'] == v for k, v in policy['facts'].items()))
    bindings = {'subject': case['subject']}
    if decision['stage'] == 'after_decision':
        _require(decision.get('source_ref') == 'examples/input/bert-gemeentelijk-besluit.json')
        parents, holder = facts['legal_parents']['value'], facts['missing_consent_holder']['value']
        _require(isinstance(parents, str) and isinstance(holder, str))
        names = parents.split(' en ')
        _require(len(names) == 2 and len(set(names)) == 2 and holder in names)
        bindings.update(legal_parents=parents, missing_consent_holder=holder)
    explanation = explain(case)
    minor_url = facts['minor']['source']['url']
    _require(minor_url == explanation['sources']['minor']['url'] and minor_url.endswith('#' + policy['minor_line'])
             and f'/blob/{PIN}/' in minor_url)
    if trail:
        result = {'kind': 'fictional_municipal_notice' if decision['stage'] == 'after_decision' else 'before_decision',
                  **audit['decision']}
        return {'case': slug, 'status': 'available', 'input': {'kind': 'fictional_fixture_replay',
                'fixture': audit['fixture'], 'files': audit['inputs'], 'artifacts': {}, 'facts': audit['facts'],
                'registration_url': algorithm['registration_url'], 'projection_sha256': digest({'case': case, 'audit': audit})},
                'rule': {**audit['rule'], 'commit': PIN}, 'fixture_decision': result}
    rows = [*explanation['answer'], *explanation['reasons']]
    answer_ids = [row['id'] for row in explanation['answer']]
    _require(len(rows) == sum(policy['slots']) and rows[policy['slots'][0]]['id'] == 'minor-fact')
    target = {'case': slug, 'rule_id': rule, 'outcome': outcome, 'stage': decision['stage'], 'fixture_id': case['fixture_id'],
              'commit': PIN, 'case_sha256': digest({'case': case, 'audit': audit}), 'bindings': bindings}
    blocks = []
    start = 0
    for slot, count in zip(['initial-explanation', SHARED[1], 'rule-and-facts', 'next-steps'], policy['slots']):
        sentences = rows[start:start + count]
        blocks.append((SHARED if slot == SHARED[1] else (rule, slot), _target(target, slot, sentences, explanation['sources'], answer_ids)))
        start += count
    return blocks, explanation['heading']


def _target(target, slot, sentences, sources, answer_ids):
    return {**target, 'slot_id': slot, 'sentences': sentences,
            'sources': {key: sources[key] for key in dict.fromkeys(ref for row in sentences for ref in row['source_ids'])},
            'answer_ids': [row['id'] for row in sentences if row['id'] in answer_ids]}


def _nathan(root):
    item = verified_source(root, slot_bindings=True)
    _require(item['minor'] is True and item['rule_id'] == 'court_record_one_parent_authority'
             and item['outcome'] == 'eenhoofdig_ouderlijk_gezag')
    target = {'case': 'nathan', 'rule_id': item['rule_id'], 'outcome': item['outcome'], 'stage': 'before_decision',
              'fixture_id': item['fixture_id'], 'commit': PIN, 'case_sha256': item['source']['projection_sha256'],
              'bindings': {'subject': item['subject'], 'sole_holder': item['sole_holder']}}
    catalog = {id: {'label': id, 'detail': '', 'url': url} for id, url in item['source']['catalog'].items()}
    catalog['minor'] = catalog['nathan-minor']
    rows = item['sentences']
    age = {'id': 'minor-fact', 'text': rows[0]['text'], 'source_ids': ['minor']}
    court = [{'id': id, **row} for id, row in zip(('record-indicator', 'record-origin', 'sole-holder'), rows[1:])]
    key = (item['rule_id'], 'court-record-and-sole-holder')
    return [(SHARED, _target(target, SHARED[1], [age], catalog, [])),
            (key, _target(target, key[1], court, catalog, []))], 'Uitleg over het gezag van Nathan'


def _joint(root, age_draft):
    """The fourth case's own two blocks. It shares none: a new target on an approved block would reopen that block's approvals."""
    item = joint_source(root)
    rule = item['rule_id']
    target = {'case': JOINT['case'], 'rule_id': rule, 'outcome': item['outcome'], 'stage': 'before_decision',
              'fixture_id': item['fixture_id'], 'commit': PIN, 'case_sha256': item['projection_sha256'],
              'bindings': {'subject': item['subject'], 'legal_parents': item['legal_parents']}}
    catalog = {**item['catalog'], 'minor': item['catalog']['samen-minor']}
    age = {'id': 'minor-fact', 'text': f"{item['subject']} is jonger dan 18 jaar.", 'source_ids': ['minor']}
    # No reviewed text exists for the live block: only its sentence ids and citations are fixed.
    court = [{'id': row['id'], 'text': '', 'source_ids': row['source_ids']} for row in JOINT_CLAIMS['rows']]
    return [{'rule_id': rule, 'slot_id': SHARED[1], 'targets': [_target(target, SHARED[1], [age], catalog, [])], 'draft': age_draft},
            {'rule_id': rule, 'slot_id': 'court-record-and-joint-holders', 'authoring': JOINT_CLAIMS,
             'targets': [_target(target, 'court-record-and-joint-holders', court, catalog, [])]}]


def read_rule_slot_trail(root, slug):
    if slug == JOINT['case']:
        return joint_source(root, trail=True)
    if slug == 'nathan':
        return verified_source(root, trail=True)
    _require(slug in ('mees', 'bert'))
    config = json.loads((root / 'generator/cases.json').read_bytes())
    return _legacy(root, config, slug, trail=True)


def read_rule_slot_input(root):
    config = json.loads((root / 'generator/cases.json').read_bytes())
    block_index, profiles = {}, []
    for slug in ('mees', 'bert', 'nathan'):
        blocks, heading = _nathan(root) if slug == 'nathan' else _legacy(root, config, slug)
        profile = {'case': slug, 'heading': heading, 'keys': [{'rule_id': k[0], 'slot_id': k[1]} for k, _ in blocks]}
        if slug == 'nathan':
            profile['notice'] = NOTICE
        profiles.append(profile)
        for (rule, slot), target in blocks:
            block_index.setdefault((rule, slot), {'rule_id': rule, 'slot_id': slot, 'targets': []})['targets'].append(target)
    drafts = (root / 'harness/piece-data/rule-slot-drafts.json').read_bytes()
    _require(sha256(drafts).hexdigest() == DRAFT_SHA256)
    for row in json.loads(drafts)['blocks']:
        block = block_index[(row['rule_id'], row['slot_id'])]
        _require('draft' not in block)
        block['draft'] = row['sentences']
    _require(all('draft' in block for block in block_index.values()))
    court = block_index[('court_record_one_parent_authority', 'court-record-and-sole-holder')]
    _require(len(court['targets']) == 1)
    expected = [(row['id'], row['source_ids']) for row in court['targets'][0]['sentences']]
    _require(expected == [(row['id'], row['source_ids']) for row in COURT_CLAIMS['rows']])
    court['authoring'] = COURT_CLAIMS
    # Keep the reviewed copy artifact frozen but do not expose the former court draft as a live fallback.
    del court['draft']
    joint = _joint(root, block_index[SHARED]['draft'])
    profiles.append({'case': JOINT['case'], 'heading': 'Uitleg over het gezamenlijk gezag over Nathan', 'notice': NOTICE,
                     'keys': [{'rule_id': block['rule_id'], 'slot_id': block['slot_id']} for block in joint]})
    return {'blocks': [*block_index.values(), *joint], 'profiles': profiles}
