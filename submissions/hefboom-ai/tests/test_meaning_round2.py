# SPDX-License-Identifier: Apache-2.0

from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import meaning_round2 as check
import meaning_round2_run as batch
from product import metis

FACTS = {'rule_id': 'local-only', 'conditions': ['A vereist 18.'],
         'alternatives': {'route': ['B telt.', 'C telt.']}, 'result': 'D.', 'opposite': 'Niet D.'}
TEXT = 'A vereist 18. B of C telt. Dus D.'


def answers(request, p=.9):
    return {name: ({'type': 'noul', 'noul': 1 - p if name == 'extra' else p} if q['type'] == 'noul'
                   else {'type': 'choice', 'choice': 'expected', 'confidence': p,
                         'probabilities': {'expected': .9, 'opposite': .075, 'other': .025}})
            for name, q in request['questions'].items()}


class MeaningRound2Test(unittest.TestCase):
    def test_both_modes_and_reversed_choice_keep_exact_state(self):
        bundled, = check.plan(FACTS, TEXT, mode='bundled')
        singleton = check.plan(FACTS, TEXT, mode='singleton')
        self.assertEqual(len(singleton), 8)
        self.assertEqual({key: question for req in singleton for key, question in req['questions'].items()},
                         bundled['questions'])
        self.assertEqual(bundled['state'], {'text': TEXT, 'sentences': ['A vereist 18.', 'B of C telt.', 'Dus D.'],
                                            'facts': ['A vereist 18.', 'B telt.', 'C telt.', 'D.']})
        for mode in check.MODES:
            for req in check.plan(FACTS, TEXT, mode=mode, reverse=True):
                self.assertEqual(req['state'], bundled['state'])
                self.assertEqual(list(req['questions']['result']['criteria']), ['other', 'opposite', 'expected'])
                if mode == 'singleton':
                    self.assertEqual(set(req['questions']), {'result'})
                else:
                    self.assertEqual(set(req['questions']), set(bundled['questions']))

    def test_local_checks_and_one_sided_boundaries(self):
        request, = check.plan(FACTS, TEXT, mode='bundled')
        bar = check.Thresholds(.8, .8, .8, .8, .2)
        self.assertEqual(check.compose(request['questions'], answers(request), bar)['verdict'], 'pass')
        changed, = check.plan(FACTS, 'A vereist 16. BRP 5 is extra.', mode='bundled')
        flags = check.local_checks(changed['state'])
        self.assertEqual(flags, [{'id': 'numbers', 'missing': [18], 'extra': [5, 16]}])
        for numeral in ('twee', 'achttien', 'honderdachtentwintig'):
            with self.subTest(numeral=numeral):
                written, = check.plan(FACTS, f'A vereist 18. Er staan ook {numeral} opties.', mode='bundled')
                self.assertEqual(check.local_checks(written['state']),
                                 [{'id': 'written_numbers', 'tokens': [numeral]}])
        judged = answers(request, p=.8)
        judged['extra']['noul'] = .2
        judged['result']['choice'] = 'other'
        del judged['cond_0']
        decision = check.compose(request['questions'], judged, bar, flags)
        self.assertEqual(decision['verdict'], 'person')
        self.assertEqual([f['id'] for f in decision['flags']],
                         ['numbers', 'cond_0', 'result', 'extra'])
        self.assertEqual(check.compose(request['questions'], answers(request), bar, flags)['verdict'], 'person')
        self.assertEqual(check.compose(request['questions'], answers(request), bar)['verdict'], 'pass')

    def test_per_family_gap_uses_good_minima_and_exact_replay(self):
        request, = check.plan(FACTS, TEXT, mode='bundled')

        def row(label, flags=()):
            return {'status': 'complete', 'label': label, 'local_flags': flags,
                    'answers': answers(request), 'questions': request['questions']}

        good, broken = row('good'), row('condition_removed')
        good['answers']['support_0']['noul'] = .6
        broken['answers']['cond_0']['noul'] = .7
        out = check.design_gap([good, broken, row('number_changed', [{'id': 'numbers'}])])
        self.assertEqual(out['status'], 'separated')
        self.assertAlmostEqual(out['gap'], .2)
        self.assertAlmostEqual(out['thresholds']['support'], .5)
        self.assertAlmostEqual(out['thresholds']['cond'], .8)
        self.assertEqual(out['hard_blocked_broken'], 1)
        self.assertEqual(check.design_gap([good, row('number_changed', [{'id': 'numbers'}])])['status'],
                         'unmeasured_gap')
        good['answers']['extra']['noul'] = 1
        out = check.design_gap([good, broken])
        self.assertEqual(out['status'], 'separated')
        self.assertAlmostEqual(out['thresholds']['extra'], 1.1)

    def test_tied_semantic_choice_is_evidence_not_a_parse_error(self):
        for reverse, choice in ((False, 'expected'), (True, 'opposite')):
            request, = check.plan(FACTS, TEXT, mode='bundled', reverse=reverse)
            body = {'model': metis.MODEL, 'impact': {'version': 'fixture'}, 'answers': answers(request)}
            body['answers']['result'].update(choice=choice,
                                             probabilities={'expected': .45, 'opposite': .45, 'other': .1})
            self.assertEqual(check.parse_response(request, body)[0]['result']['choice'], choice)

    def test_approved_design_count_and_bundled_tie_break(self):
        root = Path(__file__).resolve().parents[1]
        facts = json.loads((root / 'meaning_round2_data' / 'design-facts.json').read_bytes())
        rows = json.loads((root / 'resident' / 'meaning_round2_design.json').read_bytes())['rows']
        modes = batch.prepare(facts, rows)
        self.assertEqual([sum(len(row['requests']) for row in m) for m in modes.values()], [23, 184])
        self.assertFalse(any(r['local_flags'] for r in modes['bundled'] if r['label'] == 'good'))
        labels = {r['rewrite']: r['label'] for r in rows}

        def fake_collect(requests, _client):
            is_good = labels[requests[0]['state']['text']] == 'good'
            parsed = {k: v for request in requests for k, v in answers(request, p=.9 if is_good else .4).items()}
            return {'status': 'complete', 'answers': parsed, 'attempts': len(requests), 'impact_versions': ['fixture']}

        with patch('socket.socket', side_effect=AssertionError('network disabled')), patch.object(check, 'collect', fake_collect):
            report = batch.run(modes, object())
        self.assertEqual(report['selected_mode'], 'bundled')
        self.assertEqual(report['design_gaps']['bundled'], report['design_gaps']['singleton'])
        self.assertEqual({row['combined']['verdict'] for row in report['modes']['bundled']}, {'pass', 'person'})
        self.assertTrue(all('model_only' in row and 'combined' in row
                            for mode in report['modes'].values() for row in mode))

    def test_audited_fixture_retains_version_and_stops_without_retry(self):
        outgoing = []
        requests = check.plan(FACTS, TEXT, mode='singleton')

        class Reply(BytesIO):
            def getcode(self):
                return 200

        def opener(req, *, timeout):
            document = json.loads(req.data)
            outgoing.append(document)
            body = {'model': metis.MODEL, 'answers': answers(document)}
            if len(outgoing) == 1:
                body['impact'] = {'version': 'fixture-version'}
            return Reply(json.dumps(body).encode())

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'audit.jsonl'
            client = metis.Metis(metis.Audit(path), opener=opener, environ={'GREENPT_API_KEY': 'fake-test-secret'})
            result = check.collect(requests, client)
            events = path.read_text()
        self.assertEqual(outgoing, requests[:2])
        self.assertEqual((result['status'], result['verdict'], result['impact_versions']),
                         ('incomplete', 'person', ['fixture-version']))
        self.assertNotIn('fake-test-secret', events)
        self.assertIn('fixture-version', events)
        self.assertEqual(len(events.splitlines()), 4)
