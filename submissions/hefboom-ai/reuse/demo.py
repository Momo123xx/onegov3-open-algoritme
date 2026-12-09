# SPDX-License-Identifier: Apache-2.0
"""Build two fictional v1 case files through one offline, cited reuse panel."""

import argparse
from datetime import date
from hashlib import sha256
from html import escape
import json
from pathlib import Path
from string import Template
from urllib.parse import urlsplit

from generator.engine import CONFIG, STARTER, SUBMISSION, generate, local_path, one, read_json, require

CONFIG_PATH = 'reuse/input/comparison.json'


def check_registration(snapshot):
    record = snapshot['record']
    canonical = json.dumps(record, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    require(sha256(canonical).hexdigest() == snapshot['sha256'], 'Registration snapshot hash mismatch')
    date.fromisoformat(snapshot['retrieved'])
    lars = record['lars']
    api, page = urlsplit(snapshot['source']), urlsplit(snapshot['page'])
    require(isinstance(lars, str) and lars.isdecimal() and isinstance(record['organization'], str)
            and bool(record['organization'].strip())
            and api.scheme == page.scheme == 'https'
            and api.netloc == page.netloc == 'algoritmes.overheid.nl'
            and api.path == f'/api/algoritme/NLD/{lars}' and lars in page.path.split('/'),
            'Registration provenance mismatch')
    return {'owner': record['organization'], 'lars': lars, 'source': snapshot['source'],
            'page': snapshot['page'], 'record_sha256': snapshot['sha256'], 'retrieved': snapshot['retrieved']}


def replay_condition(spec, fixture, snapshot, identity):
    """Replay only the configured condition from explicit fixture values; no positive inference."""
    fields = spec['when']
    observations = fixture['observations']
    require(fixture['fictional'] is True and fixture['subject'] == identity['subject']
            and fixture['fixture_id'] == spec['fixture_id'] and fixture['period'] == spec['period'],
            'Expected the allowlisted fictional fixture and period')
    require(fields and set(observations) == set(fields), 'No outcome: missing or extra condition input')
    for key, expected in fields.items():
        require(type(observations[key]) is type(expected) and observations[key] == expected,
                'No outcome: the scoped condition is not established')
    registration = check_registration(snapshot)
    require((registration['lars'], registration['owner']) == (spec['lars'], spec['owner']),
            'Unexpected condition registration')
    require(spec['rule']['text'] in snapshot['record'][spec['register_evidence_field']],
            'Selected public register evidence changed')
    require(spec['decision']['stage'] == 'before_decision' and spec['decision']['result'] is None
            and 'source_ref' not in spec['decision'], 'The replay must not produce a decision')
    facts = [{'id': key, 'value': observations[key],
              'source': {'label': fixture['label'], 'url': spec['fixture_path']}} for key in fields]
    case = {'schema_version': 1, 'fictional': True, 'fixture_id': fixture['fixture_id'],
            'subject': fixture['subject'], 'decision': spec['decision'],
            'algorithm': {'registration_url': registration['page'], 'rule': spec['rule'],
                          'outcome': {'code': spec['outcome'], 'toelichting': None}},
            'facts': facts, 'routes': spec['routes']}
    audit = {'mode': 'bounded_condition_replay', 'limitations': spec['scope'],
             'fixture': {'id': fixture['fixture_id'], 'source': spec['fixture_path'],
                         'expected_outcome': spec['outcome'], 'period': fixture['period'], 'identity': identity},
             'rule': {'id': spec['rule']['id'], 'source': spec['rule']['url'],
                      'register_field': spec['register_evidence_field'], 'public_sources': spec['rule_evidence']},
             'facts': [{'id': fact['id'], 'source': spec['fixture_path'], 'field': 'observations.' + fact['id']}
                       for fact in facts],
             'decision': {'stage': 'before_decision', 'result': None, 'source': CONFIG_PATH, 'result_field': None}}
    return case, audit


def identity_anchor(source, spec):
    require(source['source']['commit'] == spec['commit'] and source['source']['repository'] == spec['repository'],
            'Fictional identity source drift')
    case = one((row for row in source['scenarios'] if row['id'] == spec['fixture_id']), 'Missing fictional identity fixture')
    require(case['source']['file'] == spec['file'] and any(p['name'] == spec['subject'] for p in case['persons']),
            'Fictional identity did not match the pinned fixture')
    step = one((step for step in case['given'] if step['line'] == spec['adult_line']), 'Missing age-scope evidence')
    require(step.get('subject') == spec['subject'] and step['text'] == spec['adult_text'], 'Fictional adult scope changed')
    return {'subject': spec['subject'], 'fixture_id': case['id'],
            'source': f"{spec['repository']}/blob/{spec['commit']}/{spec['file']}#L{spec['identity_line']}-L{spec['adult_line']}"}


def checked_url(url):
    parsed = urlsplit(url)
    require(parsed.scheme == 'https' and bool(parsed.hostname) and not parsed.username and not parsed.password,
            'Expected an HTTPS evidence link')
    return url


def validate_pair(case, audit, snapshot):
    """Same v1/trace/registration checks for both owners. Nothing domain-specific."""
    reg = check_registration(snapshot)
    require(type(case['schema_version']) is int and case['schema_version'] == 1 and case['fictional'] is True,
            'Only fictional v1 case files are supported')
    require(case['algorithm']['registration_url'] == reg['page'], 'Case registration and snapshot differ')
    decision, rule = case['decision'], case['algorithm']['rule']
    stage, result = decision['stage'], decision['result']
    require((stage == 'before_decision' and result is None and 'source_ref' not in decision)
            or (stage == 'after_decision' and isinstance(result, str) and result.strip()
                and decision['source_ref'] == audit['decision']['source']), 'Unsupported decision provenance')
    require((stage, result) == (audit['decision']['stage'], audit['decision']['result']), 'Decision trace mismatch')
    require(audit['fixture']['id'] == case['fixture_id']
            and audit['fixture']['expected_outcome'] == case['algorithm']['outcome']['code'], 'Fixture trace mismatch')
    require((rule['id'], checked_url(rule['url'])) == (audit['rule']['id'], audit['rule']['source']), 'Rule trace mismatch')
    found = [(f['id'], f['source']['url']) for f in case['facts']]
    traced = [(f['id'], f['source']) for f in audit['facts']]
    require(found and found == traced and len({key for key, _ in found}) == len(found), 'Fact trace mismatch')
    local_sources = {entry['path'] for entry in audit['inputs'].values()}
    for fact in case['facts']:
        url = fact['source']['url']
        require(type(fact['value']) in (str, bool) and bool(fact['source']['label'].strip()), 'Missing fact evidence')
        if url not in local_sources:
            checked_url(url)
    if stage == 'after_decision':
        require(decision['source_ref'] in local_sources, 'Missing separate decision input')
    return reg


def render_panel(template, case, audit, snapshot, copy):
    reg = validate_pair(case, audit, snapshot)
    key = (case['algorithm']['rule']['id'], case['algorithm']['outcome']['code'])
    require(key == (copy['rule_id'], copy['outcome_code']), 'Unapproved template inputs')
    require(set(copy['facts']) == {fact['id'] for fact in case['facts']}, 'Template and deciding facts differ')
    items = []
    for fact, trace in zip(case['facts'], audit['facts']):
        src = fact['source']
        line = copy['facts'][fact['id']]
        require(type(line['value']) is type(fact['value']) and line['value'] == fact['value'], 'Unexpected typed fact value')
        label, ref = escape(src['label']), escape(src['url'], quote=True)
        if urlsplit(src['url']).scheme:
            cite = f'<a href="{ref}">{label}</a>'
        else:
            cite = f'{label}: <code>{ref}</code> → <code>{escape(trace["field"])}</code>'
        items.append(f'<li>{escape(line["text"])} <small>Bron: {cite}</small></li>')
    stage = case['decision']['stage']
    require(copy['stage'] == stage and copy['result'] == case['decision']['result'], 'Template would misstate the decision')
    values = {'product': case['decision']['product'], 'subject': case['subject'], 'registration_url': reg['page'],
              'owner': reg['owner'], 'lars': reg['lars'], 'authority': case['decision']['authority'],
              'decision_status': copy['decision_status'], 'decision_source': audit['decision']['source'],
              'result_summary': copy['result_summary'], 'rule_url': case['algorithm']['rule']['url'], 'scope': copy['scope'],
              'correction_url': checked_url(case['routes']['correction']['url']), 'correction_label': copy['correction_label']}
    return template.substitute(facts=''.join(items), **{key: escape(value, quote=True) for key, value in values.items()})


def build():
    config, config_input = read_json(SUBMISSION, CONFIG_PATH)
    template_path = local_path(SUBMISSION, 'reuse/case-panel.html')
    template = Template(template_path.read_text(encoding='utf-8'))
    baseline, baseline_input = read_json(SUBMISSION, CONFIG)
    baseline_spec = baseline['sources']['registration']
    snapshot, _ = read_json(STARTER, baseline_spec['path'])
    bert, bert_audit = generate(baseline, config['baseline_case'])
    bert_audit['inputs']['configuration'] = baseline_input
    spec = config['comparison']
    reg, reg_input = read_json(SUBMISSION, spec['registration_path'])
    fixture, fixture_input = read_json(SUBMISSION, spec['fixture_path'])
    starter, identity_input = read_json(STARTER, baseline['sources']['scenarios']['path'])
    gerda, gerda_audit = replay_condition(spec, fixture, reg, identity_anchor(starter, spec['identity']))
    gerda_audit['inputs'] = {'configuration': config_input, 'registration': reg_input,
                           'fixture': fixture_input, 'fictional_identity': identity_input}
    rows = [('bert', bert, bert_audit, snapshot), ('gerda', gerda, gerda_audit, reg)]
    registries = [validate_pair(case, audit, registration) for _, case, audit, registration in rows]
    require(len({entry['lars'] for entry in registries}) == len({entry['owner'] for entry in registries}) == 2,
            'The reuse proof needs distinct owners and registrations')
    panels = []
    for slug, case, audit, registration in rows:
        audit['registration'] = check_registration(registration)
        audit['template'] = {'path': 'reuse/case-panel.html', 'sha256': sha256(template_path.read_bytes()).hexdigest()}
        panels.append(render_panel(template, case, audit, registration, config['panels'][slug]))
    page = ('<!doctype html>\n<html lang="nl"><meta charset="utf-8"><title>Hergebruik</title>'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<main><h1>Hetzelfde sjabloon, twee organisaties</h1><p>Fictieve voorbeelden. Geen echte besluiten.</p>'
            + '\n'.join(panels) + '</main></html>\n')
    return rows, page


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True, help='directory for new case, audit and comparison files')
    args = parser.parse_args(argv)
    try:
        rows, page = build()
        results = {'comparison.html': page}
        for slug, case, audit, _ in rows:
            for name, data in (('case', case), ('audit', audit)):
                results[f'{slug}.{name}.json'] = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
        require(not any((args.out / name).exists() or (args.out / name).is_symlink() for name in results),
                'Output already exists')
        args.out.mkdir(parents=True, exist_ok=True)
        for name, content in results.items():
            with (args.out / name).open('x', encoding='utf-8') as stream:
                stream.write(content)
            print(args.out / name)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(2, f'Cannot build reuse proof: {exc}\n')


if __name__ == '__main__':
    main()
