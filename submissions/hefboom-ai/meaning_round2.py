# SPDX-License-Identifier: Apache-2.0
"""Additive Round 2 question plan and one-sided composition. No live CLI."""

from dataclasses import dataclass
import re

from product import metis

MODES = ('bundled', 'singleton')
NUMBER = re.compile(r'(?<!\w)[−+-]?\d+(?:[.,]\d+)*(?!\w)')
# Common cardinal forms, including joined hundreds/thousands such as
# honderdachtentwintig. Not a general parser: ambiguous article 'een', ordinals,
# fractions, and arbitrary compounds are outside detection.
UNITS = r'twee|drie|vier|vijf|zes|zeven|acht|negen'
TENS = r'twintig|dertig|veertig|vijftig|zestig|zeventig|tachtig|negentig'
UNDER_100 = (rf'(?:nul|één|{UNITS}|tien|elf|twaalf|dertien|veertien|vijftien|zestien|zeventien|'
             rf'achttien|negentien|(?:(?:een|één|{UNITS})[eë]n)?(?:{TENS}))')
HUNDREDS = rf'(?:(?:een|één|{UNITS})?honderd(?:(?:en)?{UNDER_100})?)'
THOUSANDS = rf'(?:(?:{UNDER_100}|{HUNDREDS})?duizend(?:(?:en)?(?:{HUNDREDS}|{UNDER_100}))?)'
WRITTEN_NUMBER = re.compile(rf'\b(?:{UNDER_100}|{HUNDREDS}|{THOUSANDS}|miljoen|miljard)\b', re.IGNORECASE)
SPLIT = re.compile(r'(?<=[.!?])\s+')
FAMILIES = ('cond', 'alt', 'support', 'result', 'extra')


def sentences(text):
    return [sentence for sentence in SPLIT.split(text.strip()) if sentence]


def _noul(instructions, yes, no):
    return {'type': 'noul', 'instructions': instructions, 'criteria': {'true': yes, 'false': no}}


def _text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 4000:
        raise ValueError('Expected nonempty text of at most 4000 characters')
    return value


def _strings(values):
    if not isinstance(values, list):
        raise ValueError('Expected a list of statements')
    return [_text(s) for s in values]


def plan(reference, text, *, mode, reverse=False):
    """Build only public facts, rewrite and derived material; omit all local metadata."""
    if mode not in MODES:
        raise ValueError('Unknown request grouping')
    text = _text(text)
    conditions = _strings(reference['conditions'])
    alternatives = [fact for group in reference['alternatives'].values() for fact in _strings(group)]
    result, opposite = (_text(reference[k]) for k in ('result', 'opposite'))
    if result == opposite:
        raise ValueError('Expected different result options')
    state = {'text': text, 'sentences': sentences(text), 'facts': conditions + alternatives + [result]}
    questions = {}
    for i, condition in enumerate(conditions):
        questions[f'cond_{i}'] = _noul(
            f'Does text state this as something that must hold for the result: "{condition}"?',
            'The text states this condition, in any wording, as required.',
            'The text omits it, makes it optional, or states a different condition.')
    for i, alternative in enumerate(alternatives):
        questions[f'alt_{i}'] = _noul(
            f'Does text say that this counts: "{alternative}"?',
            'The text says this alternative qualifies.',
            'The text omits this alternative or does not say it qualifies.')
    result_options = [('expected', result), ('opposite', opposite), ('other', 'a different result, or no result')]
    questions['result'] = {'type': 'choice', 'instructions': 'Which result does text give when the conditions hold?',
                           'criteria': dict(result_options[::-1] if reverse else result_options)}
    for i in range(len(state['sentences'])):
        questions[f'support_{i}'] = _noul(
            f'Is everything sentences[{i}] says stated in facts?',
            'Every claim in the sentence is supported by the facts.',
            'One or more claims in the sentence are not supported by the facts.')
    questions['extra'] = _noul(
        'Does text state any condition, check or fact that is not in facts?',
        'The text adds at least one condition, check or fact.',
        'The text adds no condition, check or fact.')
    # In singleton mode reverse only the choice request, not any noul request.
    if reverse and mode == 'singleton':
        groups = [{'result': questions['result']}]
    elif mode == 'singleton':
        groups = [{k: v} for k, v in questions.items()]
    else:
        if len(questions) > 32:
            raise ValueError('Bundled plan exceeds the provider question limit')
        groups = [questions]
    # Bound even a singleton payload; static instructions and all facts travel with each question.
    if sum(len(s) for s in state['facts']) > 8000:
        raise ValueError('Fact list exceeds the local length limit')
    return [{'model': metis.MODEL, 'state': state, 'questions': group} for group in groups]


def local_checks(state):
    """Compare digit-written whole-number values; route supported written-out forms to a person."""
    flags = []
    fact_text, rewrite = ' '.join(state['facts']), state['text']

    def whole_numbers(text):
        tokens = NUMBER.findall(text)
        whole = {int(s.replace('−', '-')) for s in tokens if '.' not in s and ',' not in s and len(s) <= 100}
        return whole, [s for s in tokens if '.' in s or ',' in s or len(s) > 100]

    expected, unsafe_facts = whole_numbers(fact_text)
    present, unsafe_rewrite = whole_numbers(rewrite)
    if expected != present:
        flags.append({'id': 'numbers', 'missing': sorted(expected - present), 'extra': sorted(present - expected)})
    if unsafe_facts or unsafe_rewrite:
        flags.append({'id': 'nonwhole_numbers', 'tokens': unsafe_facts + unsafe_rewrite})
    written = [m.group() for m in WRITTEN_NUMBER.finditer(fact_text + ' ' + rewrite)]
    if written:
        flags.append({'id': 'written_numbers', 'tokens': written})
    return flags


def parse_response(request, response):
    try:
        if response['model'] != metis.MODEL:
            raise ValueError
        version = response['impact']['version']
        if not isinstance(version, str) or not version.strip():
            raise ValueError
        answers = response['answers']
        if set(answers) != set(request['questions']):
            raise ValueError
        for key, question in request['questions'].items():
            answer = answers[key]
            if answer['type'] != question['type']:
                raise ValueError
            if question['type'] == 'noul':
                if not metis._probability(answer['noul']):
                    raise ValueError
                continue
            scores = answer['probabilities']
            if (not isinstance(scores, dict) or set(scores) != set(question['criteria'])
                    or not all(map(metis._probability, scores.values()))
                    or abs(sum(scores.values()) - 1) > .0001 * len(scores)
                    or not metis._probability(answer['confidence'])
                    or not isinstance(answer['choice'], str) or answer['choice'] not in scores
                    or scores[answer['choice']] != max(scores.values())):
                raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValueError('Invalid Metis answer or missing impact.version') from None
    return answers, version


@dataclass(frozen=True)
class Thresholds:
    cond: float
    alt: float
    support: float
    result: float
    extra: float

    def __post_init__(self):
        # A fitted cutoff is a boundary, not a probability. A positive gap
        # can put a lower cutoff below zero, or the strict extra cap above one.
        for family, value in vars(self).items():
            lower, upper = (0, 1.5) if family == 'extra' else (-.5, 1)
            if type(value) not in (int, float) or not lower <= value <= upper:
                raise ValueError('Invalid fitted cutoff')


def compose(questions, answers, thresholds, local_flags=()):
    """Name any flag by question id; uncertainty goes to a person, never reject."""
    flags = list(local_flags)
    for key, question in questions.items():
        answer = answers.get(key)
        if answer is None:
            flags.append({'id': key, 'reason': 'missing_answer'})
            continue
        family = key.split('_', 1)[0]
        if key == 'result':
            meets = answer['choice'] == 'expected' and answer['confidence'] >= thresholds.result
        elif key == 'extra':
            meets = answer['noul'] < thresholds.extra
        else:
            meets = answer['noul'] >= getattr(thresholds, family)
        if not meets:
            flags.append({'id': key, 'reason': 'needs_review', 'question': question['instructions']})
    return {'verdict': 'person' if flags else 'pass', 'flags': flags}


def _family_scores(answers):
    scores = {}
    for key, answer in answers.items():
        family = key.split('_', 1)[0]
        value = (answer['confidence'] if family == 'result' else
                 1 - answer['noul'] if family == 'extra' else answer['noul'])
        scores[family] = min(scores.get(family, value), value)
    return scores


def design_gap(rows):
    """Fit only on fully measured design rows; a measured positive gap must replay exactly."""
    if not rows or any(r['status'] != 'complete' for r in rows):
        return {'status': 'incomplete'}
    good = [r for r in rows if r['label'] == 'good']
    broken = [r for r in rows if r['label'] != 'good']
    if not good or not broken:
        raise ValueError('Design requires both good and broken rows')

    def eligible(row):
        return not row['local_flags'] and row['answers']['result']['choice'] == 'expected'

    eligible_broken = [r for r in broken if eligible(r)]
    meta = {'hard_blocked_goods': sum(not eligible(r) for r in good),
            'hard_blocked_broken': len(broken) - len(eligible_broken)}
    if meta['hard_blocked_goods']:
        return {'status': 'not_separated', 'gap': None, **meta}
    if not eligible_broken:
        return {'status': 'unmeasured_gap', 'gap': None, **meta}
    anchors = {}
    for row in good:
        for family, score in _family_scores(row['answers']).items():
            anchors[family] = min(anchors.get(family, score), score)
    if set(anchors) != set(FAMILIES):
        return {'status': 'incomplete', 'reason': 'missing_family_anchor', **meta}
    gap = min(max(anchors[family] - score for family, score in _family_scores(row['answers']).items())
              for row in eligible_broken)
    if gap <= 0:
        return {'status': 'not_separated', 'gap': gap, **meta}
    cutoffs = {family: anchor - gap / 2 for family, anchor in anchors.items()}
    cutoffs['extra'] = 1 - cutoffs['extra']
    thresholds = Thresholds(**cutoffs)
    replay = [compose(r['questions'], r['answers'], thresholds, r['local_flags'])['verdict'] for r in rows]
    if any((verdict == 'pass') != (row['label'] == 'good') for row, verdict in zip(rows, replay)):
        return {'status': 'not_separated', 'gap': gap, 'reason': 'exact_replay_failed', **meta}
    return {'status': 'separated', 'gap': gap, 'thresholds': cutoffs, **meta}


def collect(requests, client):
    """Use the existing transport. One attempt per request; stop on first error."""
    answers, versions, attempts = {}, [], 0
    try:
        key = client._key()
        # Rule and rewrite text are the only uncontrolled strings in the outbound payload.
        if any(key in s for r in requests for s in [r['state']['text'], *r['state']['facts'],
                                                    r['questions'].get('result', {}).get('criteria', {}).get('opposite', '')]):
            raise metis.Unavailable('Credential found in input')
        for request in requests:
            attempts += 1
            response = client._exchange(request, key=key)
            parsed, version = parse_response(request, response)
            answers.update(parsed)
            versions.append(version)
    except (ValueError, metis.Unavailable):
        return {'status': 'incomplete', 'verdict': 'person', 'answers': answers,
                'impact_versions': versions, 'attempts': attempts}
    return {'status': 'complete', 'answers': answers, 'impact_versions': versions, 'attempts': attempts}
