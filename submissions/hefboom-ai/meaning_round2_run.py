# SPDX-License-Identifier: Apache-2.0
"""Plan or measure one SHA-locked Round 2 design version; Toets only for live use."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path

import meaning_round2 as check
from product import metis

ROOT = Path(__file__).resolve().parent
DESIGN_RULES = {'rni_minor', 'parents_married_during_childhood'}
LABELS = {'good', 'condition_removed', 'alternative_removed', 'condition_optional', 'condition_reversed',
          'number_changed', 'result_negated', 'result_swapped', 'fact_added_sentence', 'fact_added_inline'}


def settings_hash():
    digest = sha256()
    for name in ('meaning_round2.py', 'meaning_round2_run.py', 'product/metis.py'):
        digest.update(sha256((ROOT / name).read_bytes()).digest())
    return digest.hexdigest()


def load(path, expected):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError('Input SHA-256 mismatch')
    return json.loads(raw)


def prepare(facts, rows):
    if not isinstance(facts, dict) or set(facts) != DESIGN_RULES or not isinstance(rows, list) or not rows:
        raise ValueError('Expected the two design references and their rows')
    ids, pairs = set(), set()
    counts = Counter()
    modes = {mode: [] for mode in check.MODES}
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {'id', 'rule_id', 'label', 'rewrite'}
                or any(not isinstance(value, str) or not value.strip() for value in row.values())
                or row['rule_id'] not in facts or row['label'] not in LABELS):
            raise ValueError('Invalid design row')
        pair = (row['rule_id'], row['rewrite'])
        if row['id'] in ids or pair in pairs:
            raise ValueError('Duplicate design ID or payload')
        ids.add(row['id'])
        pairs.add(pair)
        counts[row['rule_id'], row['label']] += 1
        for mode in modes:
            requests = check.plan(facts[row['rule_id']], row['rewrite'], mode=mode)
            questions = {key: question for request in requests for key, question in request['questions'].items()}
            modes[mode].append({'id': row['id'], 'label': row['label'], 'requests': requests,
                                'questions': questions, 'local_flags': check.local_checks(requests[0]['state'])})
    for rule in DESIGN_RULES:
        if counts[rule, 'good'] != 2 or not any(key[0] == rule and key[1] != 'good' for key in counts):
            raise ValueError('Each design rule needs two goods and labelled controls')
    return modes


def run(modes, client):
    observations = {}
    for mode in check.MODES:
        observations[mode] = []
        for row in modes[mode]:
            report = check.collect(row['requests'], client)
            observations[mode].append({k: row[k] for k in ('id', 'label', 'questions', 'local_flags')} | report)
            if report['status'] != 'complete':
                return {'status': 'incomplete', 'modes': observations}
    gaps = {mode: check.design_gap(rows) for mode, rows in observations.items()}
    eligible = [mode for mode in check.MODES if gaps[mode]['status'] == 'separated']
    selected = max(eligible, key=lambda mode: gaps[mode]['gap']) if eligible else None
    for mode in eligible:
        thresholds = check.Thresholds(**gaps[mode]['thresholds'])
        for row in observations[mode]:
            row['combined'] = check.compose(row['questions'], row['answers'], thresholds, row['local_flags'])
            row['model_only'] = check.compose(row['questions'], row['answers'], thresholds)
    return {'status': 'complete', 'modes': observations, 'design_gaps': gaps, 'selected_mode': selected}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--facts', type=Path, required=True)
    parser.add_argument('--facts-sha', required=True)
    parser.add_argument('--rows', type=Path, required=True)
    parser.add_argument('--rows-sha', required=True)
    parser.add_argument('--measure', action='store_true')
    parser.add_argument('--settings-sha', help='Required when measuring')
    parser.add_argument('--counts', type=int, nargs=2, metavar=('BUNDLED', 'SINGLETON'))
    parser.add_argument('--version', type=int, choices=(1, 2, 3), help='1 initial; at most 2 approved rewordings')
    parser.add_argument('--audit', type=Path, help='Fresh local audit; parent directory must exist')
    args = parser.parse_args(argv)
    try:
        references = load(args.facts, args.facts_sha)
        rows_doc = load(args.rows, args.rows_sha)
        modes = prepare(references, rows_doc['rows'])
        counts = {mode: sum(len(row['requests']) for row in batch) for mode, batch in modes.items()}
        settings = settings_hash()
        info = {'counts': counts, 'total': sum(counts.values()), 'settings_sha': settings,
                'facts_sha': args.facts_sha, 'rows_sha': args.rows_sha, 'retries': 0}
        if not args.measure:
            if any(x is not None for x in (args.settings_sha, args.counts, args.version, args.audit)):
                parser.error('The offline planner takes no live flags')
            print(json.dumps({'status': 'planned_offline', 'provider_calls': 0, **info}))
            return 0
        if (args.settings_sha != settings or args.counts != list(counts.values())
                or args.audit is None or args.version is None):
            parser.error('Live mode requires the locked settings SHA, both exact counts, a version and a fresh audit')
        client = metis.Metis(metis.Audit(args.audit))
        client._key()
        os.close(os.open(args.audit, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        report = run(modes, client)
    except (AttributeError, KeyError, OSError, TypeError, ValueError, metis.Unavailable) as exc:
        parser.exit(2, f'Design batch unavailable: {exc}\n')
    print(json.dumps({**info, 'model': metis.MODEL, 'version_pinned': False,
                      'design_version': args.version, **report}, ensure_ascii=False))
    return 0 if report['status'] == 'complete' else 1


if __name__ == '__main__':
    raise SystemExit(main())
