# SPDX-License-Identifier: Apache-2.0
"""Replay one allowlisted fictional starter fixture into a case file and audit."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path


SUBMISSION = Path(__file__).resolve().parents[1]
STARTER = SUBMISSION.parents[1]
CONFIG = 'generator/cases.json'


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def local_path(root, ref):
    path = Path(ref)
    require(path.parts and not path.is_absolute() and '..' not in path.parts
            and ':' not in ref and '\\' not in ref, 'Invalid source reference')
    resolved = (root / path).resolve()
    require(resolved.is_relative_to(root.resolve()), 'Source escapes its root')
    return resolved


def read_json(root, ref):
    raw = local_path(root, ref).read_bytes()
    return json.loads(raw), {'path': ref, 'sha256': sha256(raw).hexdigest()}


def one(items, reason):
    matches = list(items)
    require(len(matches) == 1, reason)
    return matches[0]


def check_title(fixture, evidence):
    require(fixture['source']['line'] == evidence['line']
            and fixture['title'] == evidence['text'], 'Scenario title/line mismatch')


def mapped_fact(fixture, spec, base):
    anchors = []
    for step in spec['evidence']:
        line = step['line']
        if step['kind'] == 'title':
            check_title(fixture, step)
        else:
            require(step['kind'] == 'given', 'Unknown evidence kind')
            found = one((given for given in fixture['given'] if given['line'] == line),
                        f'Expected one source step at line {line}')
            require(found['text'] == step['text'] and found.get('subject') == step.get('subject'),
                    f'Fixture evidence changed at line {line}')
        anchors.append(line)
    require(anchors and type(spec['value']) in (str, bool), 'Invalid fact mapping')
    start, end = min(anchors), max(anchors)
    url = f'{base}#L{start}' + (f'-L{end}' if end != start else '')
    fact = {'id': spec['id'], 'value': spec['value'],
            'source': {'label': spec['source_label'], 'url': url}}
    trace = {'id': spec['id'], 'source': url,
             'evidence': [{'kind': step['kind'], 'line': step['line']} for step in spec['evidence']]}
    return fact, trace


def apply_notice(policy, notice, decision, fixture_id, subject, holders, routes):
    require(notice['fictional'] is True and bool(notice['label']), 'Expected labelled fictional notice')
    require(notice['fixture_id'] == fixture_id and notice['subject'] == subject,
            'Notice does not match fixture and subject')
    require(all(notice[key] == decision[key] for key in ('id', 'product', 'authority', 'legal_basis_url')),
            'Notice does not match decision')
    branch = policy['allowed_branch']
    result_field, reason_field = policy['result_field'], policy['reason_field']
    require(notice[result_field] == branch['result'] and notice[reason_field] == branch['reason_code'],
            'Unsupported notice result or reason')
    receipts = notice[policy['consent_map_field']]
    require(isinstance(receipts, dict) and set(receipts) == set(holders)
            and all(type(value) is bool for value in receipts.values()), 'Invalid receipt evidence')
    missing = [key for key, value in receipts.items() if not value]
    require(len(missing) == branch['expected_false_count'], 'Receipt evidence contradicts result')
    require(notice[policy['replacement_field']] is branch['expected_replacement'],
            'Replacement evidence contradicts result')
    objection = notice[policy['objection_field']]
    require(objection['period_start'] == branch['allowed_period_start'] and
            type(objection['time_limit_weeks']) is int and
            all(objection[field] == routes['objection'][field]
                for field in ('time_limit_weeks', 'contact', 'legal_basis_url')),
            'Objection information does not match policy')
    routes['objection'].update({key: objection[key]
                                for key in ('time_limit_weeks', 'contact', 'legal_basis_url')})
    ref = policy['source_ref']
    decision.update(result=notice[result_field], impact=notice[reason_field], source_ref=ref)
    facts, traces = [], []
    for spec in policy['derived_facts']:
        field = spec['field']
        if spec['kind'] == 'single_false_key' and field == policy['consent_map_field']:
            value = one(missing, 'Expected exactly one missing receipt')
        else:
            require(spec['kind'] == 'boolean_field' and type(notice[field]) is bool,
                    'Unsupported notice fact')
            value = notice[field]
        facts.append({'id': spec['id'], 'value': value,
                      'source': {'label': policy['source_label'], 'url': ref}})
        traces.append({'id': spec['id'], 'source': ref, 'field': field})
    return facts, traces


def assemble(config, name, scenarios, snapshot, notice=None):
    """Build only from explicit inputs. The checked-in case examples are test oracles."""
    require(config['schema_version'] == 1 and name in config['cases'], 'Unsupported case')
    selected = config['cases'][name]
    require(selected['fictional'] is True, 'Only fictional fixtures are supported')
    spec = selected['fixture']
    source = scenarios['source']
    pin = config['sources']['scenarios']
    require(source['commit'] == pin['expected_commit'] and source['repository'] == pin['expected_repository'],
            'Starter source does not match pin')
    fixture = one((row for row in scenarios['scenarios'] if row['id'] == spec['id']),
                  'Expected one starter fixture with the configured id')
    require(not fixture['tags'] and fixture['perspective'] == spec['perspective']
            and fixture['when'] == {'field': spec['when_field'], 'person': spec['subject']},
            'Fixture request mismatch')
    check_title(fixture, spec['title'])
    subject = fixture['when']['person']
    people = {person['name'] for person in fixture['persons']}
    outcome = one(fixture['outcomes'], 'Expected exactly one fixture outcome')
    holders = outcome['parents'] + outcome['third_parties']
    require(outcome['about'] == subject and subject in people and set(holders) <= people
            and sorted(holders) == sorted(spec['outcome']['holders']) and not outcome['unknown_third_party']
            and not outcome['under_investigation'] and outcome['type'] == spec['outcome']['code'],
            'Unexpected fixture outcome')
    rule = spec['rule']
    require(fixture['rule'] == rule['text'] and 0 < rule['verified_line'] < spec['title']['line'],
            'Unexpected fixture rule')
    base = f"{source['repository']}/blob/{source['commit']}/{fixture['source']['file']}"
    rule_url = f"{base}#L{rule['verified_line']}"
    pairs = [mapped_fact(fixture, fact, base) for fact in selected['facts']]
    facts = [fact for fact, _ in pairs]
    traces = [trace for _, trace in pairs]
    decision, routes = deepcopy(selected['decision']), deepcopy(selected['routes'])
    policy = decision.pop('notice', None)
    if decision['stage'] == 'after_decision':
        require(policy is not None and notice is not None, 'Expected separate decision notice')
        extra, extra_traces = apply_notice(policy, notice, decision, fixture['id'], subject, holders, routes)
        facts.extend(extra)
        traces.extend(extra_traces)
    else:
        require(decision['stage'] == 'before_decision' and decision['result'] is None
                and 'source_ref' not in decision and policy is None and notice is None,
                'Invalid pre-decision state')
    require(len({fact['id'] for fact in facts}) == len(facts), 'Duplicate fact id')
    reg_url = snapshot[config['sources']['registration']['url_field']]
    require(isinstance(reg_url, str) and reg_url.startswith('https://'), 'Invalid registration URL')
    case = {
        'schema_version': 1, 'fictional': True, 'fixture_id': fixture['id'], 'subject': subject,
        'decision': decision,
        'algorithm': {'registration_url': reg_url,
                      'outcome': {'code': outcome['type'], 'toelichting': outcome['explanation']},
                      'rule': {'id': rule['id'], 'text': fixture['rule'], 'url': rule_url}},
        'facts': facts, 'routes': routes,
    }
    audit = {
        'mode': 'fixture_replay',
        'fixture': {'id': fixture['id'], 'source': f"{base}#L{spec['title']['line']}",
                    'expected_outcome': outcome['type'], 'commit': source['commit']},
        'rule': {'id': rule['id'], 'source': rule_url,
                 'line_origin': 'verified upstream anchor in case configuration'},
        'facts': traces,
        'decision': {'stage': decision['stage'], 'result': decision['result'],
                     'source': policy['source_ref'] if policy else CONFIG,
                     'result_field': policy['result_field'] if policy else None},
    }
    return case, audit


def generate(config, name, submission=SUBMISSION, starter=STARTER):
    scenarios, sf = read_json(starter, config['sources']['scenarios']['path'])
    snapshot, rf = read_json(starter, config['sources']['registration']['path'])
    policy = config['cases'][name]['decision'].get('notice')
    notice, sources = None, {'scenarios': sf, 'registration': rf}
    if policy:
        notice, sources['municipal_notice'] = read_json(submission, policy['source_ref'])
    case, audit = assemble(config, name, scenarios, snapshot, notice)
    audit['inputs'] = sources
    return case, audit


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', required=True, help='configured case key')
    parser.add_argument('--out', type=Path, required=True, help='directory for new output files')
    args = parser.parse_args(argv)
    try:
        config, config_source = read_json(SUBMISSION, CONFIG)
        require(args.case in config['cases'], 'Unsupported case; choose ' + ', '.join(config['cases']))
        case, audit = generate(config, args.case)
        audit['inputs']['configuration'] = config_source
        stem = config['cases'][args.case]['output_stem']
        require(stem and stem == Path(stem).name and stem not in ('.', '..'), 'Invalid output stem')
        files = [(args.out / f'{stem}.{kind}.json', json.dumps(data, ensure_ascii=False, indent=2) + '\n')
                 for kind, data in (('case', case), ('audit', audit))]
        require(not any(path.exists() or path.is_symlink() for path, _ in files), 'Output already exists')
        args.out.mkdir(parents=True, exist_ok=True)
        for path, content in files:
            with path.open('x', encoding='utf-8') as output:
                output.write(content)
            print(path)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(2, f'Cannot generate case: {exc}\n')


if __name__ == '__main__':
    main()
