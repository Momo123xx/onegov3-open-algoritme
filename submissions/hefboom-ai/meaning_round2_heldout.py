# SPDX-License-Identifier: Apache-2.0
"""Plan and report a locked Round 2 held-out run without tuning its checker."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path

import meaning_round2 as check
from meaning_round2_run import DESIGN_RULES, LABELS, load, settings_hash
from product import metis

PASSES = ('first', 'repeat', 'reverse')
VIEWS = ('combined', 'model_only')
LOCK_KEYS = {'design_version', 'mode', 'thresholds', 'comparators', 'settings_sha', 'design_facts_sha',
             'design_rows_sha', 'design_report_sha', 'sealed_heldout_facts_sha', 'version_pinned'}
COMPARATORS = {'alt': '>=', 'cond': '>=', 'extra': '<', 'result': 'expected and confidence >=', 'support': '>='}


def read_lock(path, digest):
    lock = load(path, digest)
    if (not isinstance(lock, dict) or set(lock) != LOCK_KEYS or lock['settings_sha'] != settings_hash()
            or lock['mode'] not in check.MODES or lock['version_pinned'] is not False
            or lock['comparators'] != COMPARATORS):
        raise ValueError('Lock does not match the reviewed checker settings')
    return lock, check.Thresholds(**lock['thresholds'])


def current_runner_hash():
    return sha256(Path(__file__).read_bytes()).hexdigest()


def prepare(facts, rows, mode):
    if not isinstance(facts, dict) or len(facts) != 2 or set(facts) & DESIGN_RULES:
        raise ValueError('Expected exactly two new rule references')
    if not isinstance(rows, list) or not rows:
        raise ValueError('Expected held-out rows')
    ids, pairs = set(), set()
    counts = Counter()
    batches = {phase: [] for phase in PASSES}
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {'id', 'rule_id', 'label', 'rewrite'}
                or any(not isinstance(v, str) or not v.strip() for v in row.values())
                or row['rule_id'] not in facts or row['label'] not in LABELS):
            raise ValueError('Invalid held-out row')
        pair = row['rule_id'], row['rewrite']
        if row['id'] in ids or pair in pairs:
            raise ValueError('Duplicate held-out ID or payload')
        ids.add(row['id'])
        pairs.add(pair)
        counts[row['rule_id'], row['label']] += 1
        for phase in PASSES:
            requests = check.plan(facts[row['rule_id']], row['rewrite'], mode=mode, reverse=phase == 'reverse')
            questions = {key: q for req in requests for key, q in req['questions'].items()}
            batches[phase].append({'id': row['id'], 'rule_id': row['rule_id'], 'label': row['label'],
                                   'requests': requests, 'questions': questions,
                                   'local_flags': check.local_checks(requests[0]['state'])})
    for rule in facts:
        if counts[rule, 'good'] != 2 or not any(r == rule and label != 'good' for r, label in counts):
            raise ValueError('Each rule requires two goods and labelled controls')
    return batches


def run(batches, client, thresholds):
    observations = {phase: [] for phase in PASSES}
    for phase in PASSES:
        for row in batches[phase]:
            captured = check.collect(row['requests'], client)
            item = {k: row[k] for k in ('id', 'rule_id', 'label', 'local_flags')} | captured
            observations[phase].append(item)
            if captured['status'] != 'complete':
                return {'status': 'incomplete', 'observations': observations}
            if phase != 'reverse':
                item['combined'] = check.compose(row['questions'], item['answers'], thresholds, row['local_flags'])
                item['model_only'] = check.compose(row['questions'], item['answers'], thresholds)
    return {'status': 'complete', 'observations': observations, 'criteria': summarize(observations)}


def summarize(observations):
    first, repeat, reverse = (observations[phase] for phase in PASSES)
    if not first or not ([r['id'] for r in first] == [r['id'] for r in repeat] == [r['id'] for r in reverse]):
        raise ValueError('Missing or misordered held-out evidence')
    paired = list(zip(first, repeat, reverse))
    choice_changes = [a['id'] for a, b, c in paired if len({r['answers']['result']['choice'] for r in (a, b, c)}) != 1]
    criteria = {}
    for view in VIEWS:
        verdict_changes, broken_passed, good_passed_twice = [], [], []
        per_repeat = []
        for a, b, _ in paired:
            passed = [r[view]['verdict'] == 'pass' for r in (a, b)]
            if passed[0] != passed[1]:
                verdict_changes.append(a['id'])
            if a['label'] != 'good' and any(passed):
                broken_passed.append(a['id'])
            if a['label'] == 'good' and all(passed):
                good_passed_twice.append(a['id'])
        for rows in (first, repeat):
            per_repeat.append({label: [r['id'] for r in rows if (r['label'] == 'good') == (label == 'good')
                                        and r[view]['verdict'] == 'pass'] for label in ('good', 'broken')})
        goods = sum(r['label'] == 'good' for r in first)
        criteria[view] = {'safe': not broken_passed, 'useful': goods > 0 and 2 * len(good_passed_twice) >= goods,
                          'stable': not (choice_changes or verdict_changes), 'rows': len(first),
                          'rules': len({r['rule_id'] for r in first}), 'goods': goods,
                          'broken_passed': broken_passed, 'good_passed_twice': good_passed_twice,
                          'verdict_changes': verdict_changes, 'choice_changes': choice_changes,
                          'passed_by_repeat': per_repeat}
    return criteria


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lock', type=Path, required=True)
    parser.add_argument('--lock-sha', required=True)
    parser.add_argument('--facts', type=Path, required=True)
    parser.add_argument('--rows', type=Path, required=True)
    parser.add_argument('--rows-sha', required=True)
    parser.add_argument('--measure', action='store_true')
    parser.add_argument('--runner-sha', help='Required when measuring')
    parser.add_argument('--counts', type=int, nargs=3, metavar=('FIRST', 'REPEAT', 'REVERSE'))
    parser.add_argument('--audit', type=Path, help='Fresh local JSONL; parent directory must exist')
    args = parser.parse_args(argv)
    try:
        lock, thresholds = read_lock(args.lock, args.lock_sha)
        fact_rows = load(args.facts, lock['sealed_heldout_facts_sha'])['rules']
        facts = {reference['rule_id']: reference for reference in fact_rows}
        if len(fact_rows) != len(facts):
            raise ValueError('Duplicate sealed rule ID')
        rows = load(args.rows, args.rows_sha)['rows']
        batches = prepare(facts, rows, lock['mode'])
        counts = {phase: sum(len(row['requests']) for row in batches[phase]) for phase in PASSES}
        info = {'mode': lock['mode'], 'counts': counts, 'total': sum(counts.values()), 'rows': len(rows),
                'lock_sha': args.lock_sha, 'facts_sha': lock['sealed_heldout_facts_sha'], 'rows_sha': args.rows_sha,
                'runner_sha': current_runner_hash(), 'retries': 0, 'version_pinned': False}
        if not args.measure:
            if any(v is not None for v in (args.runner_sha, args.counts, args.audit)):
                parser.error('The offline planner takes no live flags')
            print(json.dumps({'status': 'planned_offline', 'provider_calls': 0, **info}))
            return 0
        if args.runner_sha != info['runner_sha'] or args.counts != list(counts.values()) or args.audit is None:
            parser.error('Live mode requires the reviewed runner SHA, all three exact counts and a fresh audit')
        client = metis.Metis(metis.Audit(args.audit))
        client._key()
        os.close(os.open(args.audit, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        report = run(batches, client, thresholds)
    except (OSError, TypeError, KeyError, AttributeError, ValueError, metis.Unavailable) as exc:
        parser.exit(2, f'Held-out batch unavailable: {exc}\n')
    print(json.dumps({**info, 'model': metis.MODEL, **report}, ensure_ascii=False))
    return 0 if report['status'] == 'complete' else 1


if __name__ == '__main__':
    raise SystemExit(main())
