import json
from html.parser import HTMLParser
from pathlib import Path
import unittest

from resident.render import UnsupportedCase
from resident.walking_skeleton import explain, render_letter, render_page


ROOT = Path(__file__).resolve().parents[1]
CASE_URL = 'http://192.0.2.1:8000/case/mees'


def fixture(name):
    return json.loads((ROOT / 'examples' / name).read_text(encoding='utf-8'))


class Markup(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.ids, self.fragments, self.sentences = [], [], []
        self.has_text = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        if tag == 'a' and attrs.get('href', '').startswith('#'):
            self.fragments.append(attrs['href'][1:])
        self.has_text = 'data-sentence-text' in attrs

    def handle_endtag(self, tag):
        self.has_text = False

    def handle_data(self, data):
        if self.has_text:
            self.sentences.append(data)


class SharedPresentationTest(unittest.TestCase):
    def assert_shared_sentences(self, explanation, page, letter):
        sentences = explanation['answer'] + explanation['reasons']
        expected_fragments = [f'source-{ref}' for row in sentences for ref in row['source_ids']]
        for html in (page, letter):
            parsed = Markup(html)
            self.assertEqual(parsed.sentences, [row['text'] for row in sentences])
            self.assertEqual(parsed.fragments, expected_fragments)
            self.assertEqual(len(parsed.ids), len(set(parsed.ids)))
            self.assertTrue(set(parsed.fragments) <= set(parsed.ids))
        for row in sentences:
            self.assertTrue(row['source_ids'])

    def test_mees_shared_letter_and_page(self):
        explanation = explain(fixture('mees.case.json'))
        page = render_page(explanation)
        letter = render_letter(explanation, case_url=CASE_URL, qr_url='/qr/mees.png')
        self.assert_shared_sentences(explanation, page, letter)
        for html in (page, letter):
            self.assertIn('nog geen besluit genomen', html)
            self.assertIn('de termijn is nog niet begonnen', html)
            self.assertIn('Iemand kan wel gezag hebben', html)
            self.assertIn('niet als inwoner', html)
            self.assertIn('Fictief voorbeeld', html)
        for field in ('decision.stage = before_decision', 'decision.result = null',
                      'decision.impact = consent_requires_manual_check', 'routes.objection.after_decision_only = true'):
            self.assertIn(field, page)
        self.assertIn('/features/specs/README.md#L3-L5', page)
        self.assertIn('<details id="reasons">', page)
        for attr in ('data-read-aloud-status', 'data-unavailable', 'data-speaking', 'data-error'):
            self.assertIn(attr, page)
        self.assertIn('/read-aloud.js', page)
        self.assertIn('id="reason-heading"', letter)
        self.assertIn(f'href="{CASE_URL}"', letter)
        self.assertIn('src="/qr/mees.png"', letter)
        self.assertNotIn('/read-aloud.js', letter)

    def test_bert_shared_letter_and_page(self):
        explanation = explain(fixture('bert-besluit.case.json'))
        page = render_page(explanation)
        letter = render_letter(explanation, case_url=CASE_URL.replace('mees', 'bert'), qr_url='/qr/bert.png')
        self.assert_shared_sentences(explanation, page, letter)
        for html in (page, letter):
            self.assertIn('De gemeente heeft de aanvraag voor het paspoort afgewezen.', html)
            self.assertIn('geen toestemming van Aart ontvangen', html)
            self.assertIn('geen toestemming van de rechter', html)
            self.assertIn('binnen zes weken bezwaar maken', html)
            self.assertIn('testgegevens voor het persoonsregister', html)
            self.assertIn('result = refused_missing_consent', html)
            self.assertIn('consent_received.Aart = false', html)
            self.assertIn('replacement_consent_received = false', html)
            self.assertIn('objection.time_limit_weeks = 6', html)
            self.assertNotIn('href="examples/input/', html)
            self.assertNotIn('nog geen besluit genomen', html)

    def test_rejects_an_outsider_as_consent_holder(self):
        case = fixture('bert-besluit.case.json')
        next(f for f in case['facts'] if f['id'] == 'missing_consent_holder')['value'] = case['subject']
        with self.assertRaises(UnsupportedCase):
            explain(case)

    def test_rejects_unknown_level_and_external_qr(self):
        case = fixture('mees.case.json')
        with self.assertRaises(UnsupportedCase):
            explain(case, level='A2')
        with self.assertRaises(UnsupportedCase):
            render_letter(explain(case), case_url=CASE_URL, qr_url='https://external.invalid/qr.png')


if __name__ == '__main__':
    unittest.main()
