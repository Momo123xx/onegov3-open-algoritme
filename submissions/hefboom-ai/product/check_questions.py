# SPDX-License-Identifier: Apache-2.0
"""Measure a fixed fictional batch via the product scorer, or replay captured scores offline."""

import argparse
import json
import os
from pathlib import Path
import sys

from . import metis
from .questions import Gate, Questions, load_bank
from .server import LOCAL_QA, ROOT, load_case

SAMPLES = ROOT / 'resident' / 'qa' / 'mees.samples.json'


def measure(samples, bank, qa):
    rows = []
    for sample in samples:
        row = {'id': sample['id'], 'language': sample['language'], 'choice': None}
        try:
            choice = qa.score(bank, sample['question'])
        except metis.Unavailable:
            pass
        else:
            row.update(choice=choice.intent_id, probabilities=choice.probabilities)
        rows.append(row)
    return rows


def decision_report(samples, bank, scores, gate):
    if [sample['id'] for sample in samples] != [score['id'] for score in scores]:
        raise ValueError('Capture and fixed sample IDs do not match')
    rows = []
    for sample, score in zip(samples, scores):
        intents = bank['intents']
        if score['choice'] is None:
            result = {'state': 'unavailable'}
        else:
            result = gate.resolve(metis.Choice(score['choice'], score['probabilities']), intents)
        expected = {'state': sample['expected_branch']}
        if expected['state'] == 'answer':
            expected['intent_id'] = sample['expected_intent']
        elif expected['state'] == 'clarify':
            expected['option_ids'] = sorted(sample['expected_option_ids'])
            if result['state'] == 'clarify':
                result = {**result, 'option_ids': sorted(result['option_ids'])}
        rows.append({**score, 'expected': expected, 'actual': result, 'match': result == expected})
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--measure', action='store_true', help='call GreenPT once per fixed demo sample')
    mode.add_argument('--replay', type=Path, help='read measured scores without a provider call')
    parser.add_argument('--count', type=int, help='confirm the fixed live call count before sending')
    parser.add_argument('--gate', type=Path, help='local JSON with measured minimum and margin, replay only')
    args = parser.parse_args(argv)
    catalog = json.loads(SAMPLES.read_text(encoding='utf-8'))
    bank = load_bank(catalog['case_id'], load_case(catalog['case_id']))
    if bank is None:
        parser.error('the approved fictional bank is unavailable')
    samples = catalog['samples']
    if args.measure:
        if args.gate or args.count != len(samples) or not 0 < len(samples) <= 50:
            parser.error(f'live measurement requires --count {len(samples)} and no --gate')
        if not os.environ.get('GREENPT_API_KEY', '').strip():
            parser.error('GREENPT_API_KEY is not set; no requests made')
        print(f'Fixed batch: {len(samples)} fictional questions, no retries.', file=sys.stderr, flush=True)
        qa = Questions(provider=metis.Metis(metis.Audit(LOCAL_QA / 'metis.jsonl')),
                       outbox=LOCAL_QA / 'outbox.jsonl', budget=args.count)
        rows = measure(samples, bank, qa)
        print(json.dumps(rows, indent=2))
        return 0 if all(row['choice'] is not None for row in rows) else 1
    if not args.gate or args.count is not None:
        parser.error('offline replay requires --gate and no --count')
    try:
        gate = Gate(**json.loads(args.gate.read_text(encoding='utf-8')))
        scores = json.loads(args.replay.read_text(encoding='utf-8'))
        rows = decision_report(samples, bank, scores, gate)
    except (OSError, ValueError, TypeError, KeyError):
        parser.error('invalid capture or gate file')
    print(json.dumps(rows, indent=2))
    return 0 if all(row['match'] for row in rows) else 1


if __name__ == '__main__':
    raise SystemExit(main())
