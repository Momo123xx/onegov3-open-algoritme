"""Resident rendering tests against fictional case files only."""

from copy import deepcopy
import json
import re
from pathlib import Path
import unittest

from resident.render import UnsupportedCase, render_fragment


EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'


class ResidentRendererTest(unittest.TestCase):
    def setUp(self):
        self.case = json.loads((EXAMPLES / 'mees.case.json').read_text(encoding='utf-8'))

    def test_pre_decision_keeps_application_and_algorithm_separate(self):
        page = render_fragment(self.case)
        self.assertIn('De gemeente heeft nog geen besluit genomen', page)
        self.assertIn('Het computerprogramma kon niet bepalen wie gezag heeft over Mees', page)
        self.assertIn('Iemand kan wel gezag hebben, ook als het programma dat niet kan zien.', page)
        self.assertIn('U kunt nu nog geen bezwaar maken.', page)
        self.assertNotIn('zes weken', page)
        self.assertNotIn(self.case['algorithm']['outcome']['toelichting'], page)
        self.assertNotIn(self.case['algorithm']['rule']['text'], page)
        primary_copy = re.sub(r'<[^>]+>', ' ', page.split('<details')[0])
        self.assertNotRegex(primary_copy, r'\b(?:BRP|RNI|BSN)\b')
        self.assertIn(self.case['routes']['follow_up']['url'], page)
        self.assertIn(self.case['routes']['correction']['url'], page)
        for fact in self.case['facts']:
            self.assertIn(fact['source']['url'], page)
        self.assertIn(self.case['algorithm']['rule']['url'], page)
        self.assertNotIn(self.case['routes']['objection']['legal_basis_url'], page)

    def test_mismatched_rule_facts_and_stage_fail_closed(self):
        mutations = (
            lambda case: case['algorithm']['outcome'].update(code='tijdelijk_geen_gezag'),
            lambda case: case['facts'].pop(),
            lambda case: case['facts'].append(deepcopy(case['facts'][0])),
            lambda case: case['facts'][1].update(value=1),
            lambda case: case['decision'].update(stage='after_decision'),
            lambda case: case['decision'].update(result='refused'),
            lambda case: case['routes']['follow_up'].update(code='unapproved'),
            lambda case: case.update(fictional=False),
        )
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                case = deepcopy(self.case)
                mutate(case)
                with self.assertRaises(UnsupportedCase):
                    render_fragment(case)

    def test_completed_decision_displays_reason_and_route_without_inference(self):
        case = json.loads((EXAMPLES / 'bert-besluit.case.json').read_text(encoding='utf-8'))
        page = render_fragment(case)
        for sentence in (
            'Fictief voorbeeld — geen echt besluit van een gemeente',
            'De gemeente heeft de aanvraag afgewezen',
            'geen toestemming van Aart ontvangen',
            'ook geen toestemming van de rechter in plaats van Aart ontvangen',
            'Volgens het computerprogramma hebben Aart en Gerda samen gezag over Bert.',
            'Bron: testgegevens voor het persoonsregister',
            'Daarom was toestemming nodig van Aart en Gerda. Dit besluit gaat over de ontbrekende toestemming van Aart.',
            'Het programma heeft niet over het paspoort beslist. Dat deed de gemeente.',
            'binnen zes weken bezwaar maken bij de gemeente die dit besluit nam',
            'In een echte brief met het besluit leest u hoe u bezwaar maakt en tot wanneer dat kan.',
            'Daarmee maakt u geen bezwaar tegen het besluit.',
        ):
            self.assertIn(sentence, page)
        self.assertNotIn('Aart heeft geweigerd', page)
        self.assertNotIn('nog geen besluit', page)
        self.assertNotRegex(page, r'\b\d{4}-\d{2}-\d{2}\b')
        self.assertIn(case['decision']['source_ref'], page)
        self.assertIn(case['routes']['follow_up']['url'], page)
        self.assertIn(case['routes']['correction']['url'], page)
        self.assertIn(case['routes']['objection']['legal_basis_url'], page)

    def test_completed_decision_rejects_inconsistent_stage_source_and_facts(self):
        original = json.loads((EXAMPLES / 'bert-besluit.case.json').read_text(encoding='utf-8'))
        mutations = (
            lambda case: case['decision'].pop('source_ref'),
            lambda case: case['decision'].update(source_ref='../case.json'),
            lambda case: case['decision'].update(result=None),
            lambda case: case['facts'][3]['source'].update(url='examples/input/another.json'),
            lambda case: case['facts'][3].update(value=case['subject']),
            lambda case: case['facts'][4].update(value=True),
            lambda case: case['routes']['objection'].update(time_limit_weeks=0),
        )
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                case = deepcopy(original)
                mutate(case)
                with self.assertRaises(UnsupportedCase):
                    render_fragment(case)

    def test_raw_source_labels_do_not_leak_into_the_body(self):
        self.case['facts'][0]['source']['label'] = 'Private diagnostic label'
        self.assertNotIn('Private diagnostic label', render_fragment(self.case))


if __name__ == '__main__':
    unittest.main()
