# SPDX-License-Identifier: Apache-2.0
"""Read provenance for produced letters or the pinned Nathan piece fixture."""
from hashlib import sha256
import json
from pathlib import Path


def read_trail_input(root, case, out):
    if case == 'nathan':
        from harness.piece_source import verified_source
        return verified_source(root, trail=True)
    config = json.loads((root / 'generator/cases.json').read_bytes())
    if case not in config['cases']:
        raise ValueError('Onbekende fictieve casus.')
    spec = config['cases'][case]
    stem = spec['output_stem']
    paths = {kind: Path(out) / f'{stem}.{kind}.json' for kind in ('case', 'audit')}
    if not any(path.exists() or path.is_symlink() for path in paths.values()):
        return {'case': case, 'status': 'not_produced', 'input': None, 'rule': None, 'fixture_decision': None}

    data = {kind: path.read_bytes() for kind, path in paths.items()}
    case_file, audit = (json.loads(data[kind]) for kind in ('case', 'audit'))
    fixture, rule, decision = (audit[key] for key in ('fixture', 'rule', 'decision'))
    algorithm = case_file['algorithm']
    pin = config['sources']['scenarios']
    commit = pin['expected_commit']
    prefix = f"{pin['expected_repository']}/blob/{commit}/"
    if (case_file['fictional'] is not True or audit['mode'] != 'fixture_replay'
            or fixture['id'] != case_file['fixture_id'] or fixture['commit'] != commit
            or rule['id'] != algorithm['rule']['id'] or rule['source'] != algorithm['rule']['url']
            or not all(url.startswith(prefix) for url in (fixture['source'], rule['source']))
            or fixture['expected_outcome'] != algorithm['outcome']['code']
            or any(decision[field] != case_file['decision'][field] for field in ('stage', 'result'))):
        raise ValueError('Casusbestand en audit komen niet overeen.')
    return {
        'case': case,
        'status': 'available',
        'input': {
            'kind': 'fictional_fixture_replay',
            'fixture': fixture,
            'files': audit['inputs'],
            'artifacts': {kind: {'file': paths[kind].name, 'sha256': sha256(raw).hexdigest()}
                          for kind, raw in data.items()},
            'registration_url': algorithm['registration_url'],
            'facts': audit['facts'],
        },
        'rule': {**rule, 'commit': commit},
        'fixture_decision': {'kind': 'fictional_municipal_notice' if decision['stage'] == 'after_decision'
                             else 'before_decision', **decision},
    }
