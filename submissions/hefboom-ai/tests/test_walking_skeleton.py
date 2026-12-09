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
        self.cards, self.disclosures, self.print_titles, self.visible_text = {}, {}, [], []
        self.canonical, self.print_marks = {}, {}
        self.stack = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get('class', '').split()
        ancestors = [a for _, a in self.stack]
        parent = ancestors[-1] if ancestors else {}
        claim = next((a['id'] for a in reversed(ancestors) if 'claim' in a.get('class', '').split()), None)
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        if tag == 'a' and attrs.get('href', '').startswith('#'):
            self.fragments.append(attrs['href'][1:])
        if tag == 'details' and 'source-row' in classes:
            self.disclosures.setdefault(claim, []).append({'open': 'open' in attrs, 'summary': None})
        if tag == 'summary' and 'source-row' in parent.get('class', '').split():
            self.disclosures[claim][-1]['summary'] = attrs.get('aria-describedby')
        if tag == 'li' and 'source-card' in classes:
            ref = attrs['data-source']
            if claim is not None:
                self.cards.setdefault(claim, []).append(ref)
            if 'id' in attrs:
                self.canonical[attrs['id']] = ref
        if tag not in {'meta', 'link', 'img', 'br', 'hr', 'input', 'source', 'area', 'wbr', 'col'}:
            self.stack.append((tag, attrs))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if any('data-sentence-text' in attrs for _, attrs in self.stack):
            self.sentences.append(data)
        if not any(tag in {'style', 'script', 'template'} for tag, _ in self.stack):
            self.visible_text.append(data)
        if any('print-marks' in attrs.get('class', '').split() for _, attrs in self.stack):
            claim = next(a['id'] for _, a in self.stack if 'claim' in a.get('class', '').split())
            self.print_marks.setdefault(claim, []).append(data)
        if self.stack and 'source-title' in self.stack[-1][1].get('class', '').split():
            if any(tag == 'ol' and 'source-list' in attrs.get('class', '').split() for tag, attrs in self.stack):
                self.print_titles.append(data)


class SharedPresentationTest(unittest.TestCase):
    def assert_shared_sentences(self, explanation, page, letter):
        sentences = explanation['answer'] + explanation['reasons']
        expected_fragments = [f'source-{ref}' for row in sentences for ref in row['source_ids']]
        screen, paper = Markup(page), Markup(letter)
        for parsed in (screen, paper):
            self.assertEqual(parsed.sentences, [row['text'] for row in sentences])
            self.assertEqual(len(parsed.ids), len(set(parsed.ids)))
            self.assertTrue(set(parsed.fragments) <= set(parsed.ids))
        self.assertEqual(screen.fragments, [])
        self.assertEqual(paper.fragments, expected_fragments)
        expected_cards = {f'sentence-{row["id"]}': list(dict.fromkeys(row['source_ids'])) for row in sentences}
        self.assertTrue(all(expected_cards.values()))
        self.assertEqual(screen.cards, expected_cards)
        self.assertEqual(screen.disclosures, {f'sentence-{row["id"]}': [
            {'open': False, 'summary': f'sentence-text-{row["id"]}'}] for row in sentences})
        expected_canonical = {f'source-{ref}': ref for refs in expected_cards.values() for ref in refs}
        self.assertEqual(screen.canonical, expected_canonical)
        ordered = [f'source-{ref}' for ref in explanation['sources'] if f'source-{ref}' in expected_fragments]
        self.assertEqual([i for i in paper.ids if i.startswith('source-') and i != 'source-heading'], ordered)
        self.assertEqual(screen.print_titles, paper.print_titles)
        self.assertEqual(len(paper.print_titles), len(ordered))
        number = {ref: n for n, ref in enumerate(ordered, 1)}
        self.assertEqual(screen.print_marks, {claim: [f'Bron {number[f"source-{ref}"]}' for ref in refs]
                                              for claim, refs in expected_cards.items()})
        for html in (page, letter):
            self.assertNotIn('data-audit=', html)
        for n, title in enumerate(paper.print_titles, 1):
            self.assertTrue(title.startswith(f'Bron {n}: '))
        self.assertNotIn('source-registration', paper.ids)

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
            self.assertNotIn(field, ''.join(Markup(page).visible_text))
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
            text = ''.join(Markup(html).visible_text)
            for field in ('result = refused_missing_consent', 'consent_received.Aart = false',
                          'replacement_consent_received = false', 'objection.time_limit_weeks = 6'):
                self.assertNotIn(field, text)
            self.assertNotIn('href="examples/input/', html)
            self.assertNotIn('nog geen besluit genomen', html)

    def test_qa_fragments_keep_unique_canonical_source_cards(self):
        from product.questions import load_bank

        case = fixture('mees.case.json')
        explanation = explain(case)
        bank = load_bank('mees', case)
        self.assertIsNotNone(bank)
        parsed = Markup(render_page(explanation, qa=bank))
        expected = [f'source-{ref}' for intent in bank['intents'].values()
                    for row in intent['answer'] for ref in row['source_ids']]
        self.assertEqual(parsed.fragments, expected)
        self.assertTrue(set(expected) <= set(parsed.canonical))
        self.assertEqual(len(parsed.ids), len(set(parsed.ids)))
        self.assertEqual(parsed.sentences, [row['text'] for row in explanation['answer'] + explanation['reasons']])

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
