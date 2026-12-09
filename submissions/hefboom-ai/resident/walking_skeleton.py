"""One offline B1 explanation, shown as a printable letter or a web page."""

from html import escape
from urllib.parse import urlsplit

from .render import MUNICIPAL_FACTS, checked_facts, checked_local_ref, require

PROCEDURE = 'data/besluiten/reisdocument-minderjarige.yaml'


def _source(label, detail, url=None):
    d = {'label': label, 'detail': detail}
    if url is not None:
        parts = urlsplit(url)
        require(parts.scheme == 'https' and bool(parts.hostname), 'expected an HTTPS source')
        d['url'] = url
    return d


def _sentence(id, text, *source_ids):
    return {'id': id, 'text': text, 'source_ids': source_ids}


def _common_sources(case):
    decision, algorithm = case['decision'], case['algorithm']
    return {
        'rule': _source('Regel van het programma',
                        'Dit is de openbare regel in de versie die voor dit voorbeeld is gebruikt.',
                        algorithm['rule']['url']),
        'authority-definition': _source('Wat betekent gezag?',
                                        'De Rijksdienst voor Identiteitsgegevens legt uit wat gezag inhoudt.',
                                        algorithm['rule']['url'].split('/features/specs/')[0] + '/features/specs/README.md#L3-L5'),
        'passport-law': _source('Paspoortwet, artikel 34',
                                'Voor het paspoort van een kind onder de 18 jaar is toestemming nodig van iedereen met gezag. '
                                'De rechter kan toestemming geven in plaats van een ouder.',
                                decision['legal_basis_url']),
        'registration': _source('Het programma in het Algoritmeregister',
                                'De overheid beschrijft hier het programma en welke gegevens het gebruikt.',
                                algorithm['registration_url']),
    }


def _fact_source(fact, label, text):
    return _source(label, text + ' Bron in dit voorbeeld: testgegevens voor het persoonsregister.', fact['source']['url'])


def _before_registration(case):
    subject = case['subject']
    decision, routes = case['decision'], case['routes']
    require((decision['stage'], decision['result'], decision['impact'], routes['follow_up']['code']) ==
            ('before_decision', None, 'consent_requires_manual_check', 'request_custody_register_extract') and
            'source_ref' not in decision, 'unsupported decision or follow-up for this rule')
    require((routes['follow_up']['contact'], routes['correction']['contact']) == ('rechtbank', 'RNI-loket') and
            routes['objection']['after_decision_only'] is True, 'unexpected contact or objection timing')
    facts = checked_facts(case, 'rni_minor')
    minor = f'{subject} is jonger dan 18 jaar.'
    registration = f'{subject} staat in het register voor mensen die niet als inwoner van Nederland zijn ingeschreven.'
    outcome = f'Het computerprogramma kon niet bepalen wie gezag heeft over {subject}.'
    sources = _common_sources(case)
    sources.update({
        'status': _source('Stand van de aanvraag in dit voorbeeld',
                          'Er is nog geen besluit. Dit staat in het fictieve dossier, niet in de test van het programma: '
                          'decision.stage = before_decision; decision.result = null.'),
        'manual-check': _source('Toestemming nog controleren',
                                'De gemeente moet nog nagaan wie toestemming moet geven. In het fictieve dossier: '
                                'decision.impact = consent_requires_manual_check.'),
        'not-yet-objection': _source('Nog geen bezwaar',
                                     'Er is nog geen besluit en bezwaar kan pas na een besluit. In het fictieve dossier: '
                                     'decision.stage = before_decision; decision.result = null; '
                                     'routes.objection.after_decision_only = true.'),
        'minor': _fact_source(facts['minor'], 'Leeftijd', minor),
        'resident-register': _fact_source(facts['residency_registration'], 'Inschrijving', registration),
        'outcome': _source('Uitkomst van de test', outcome + ' Dit is geen vaststelling dat niemand gezag heeft.',
                           case['algorithm']['rule']['url'].split('#')[0] + '#L27'),
        'extract-policy': _source('Vervolgstap in deze voorbeeldprocedure',
                                 f'{PROCEDURE} → gevolg.niet_te_bepalen: vraag om een uittreksel uit het gezagsregister.'),
        'extract': _source('Uittreksel opvragen bij de rechtbank',
                           'Dit is de uitleg van de rechtbank over het opvragen van het uittreksel.',
                           routes['follow_up']['url']),
        'correction': _source('Gegevens laten aanpassen',
                              'Uitleg over het aanpassen van gegevens in het register voor niet-inwoners.',
                              routes['correction']['url']),
    })
    return [
        _sentence('pending', 'De gemeente heeft nog geen besluit genomen over het paspoort.', 'status'),
        _sentence('unknown', outcome, 'outcome'),
        _sentence('next-step', 'Vraag bij de rechtbank een uittreksel uit het gezagsregister op.', 'extract-policy', 'extract'),
        _sentence('no-objection', 'U kunt nu nog geen bezwaar maken: de termijn is nog niet begonnen.', 'not-yet-objection'),
    ], [
        _sentence('authority-meaning', 'Gezag betekent dat iemand belangrijke beslissingen voor een kind mag nemen.', 'authority-definition'),
        _sentence('permission-needed', 'Voor het paspoort van een kind onder de 18 is toestemming nodig van iedereen met gezag.', 'passport-law'),
        _sentence('minor-fact', minor, 'minor'),
        _sentence('registration-fact', registration, 'resident-register'),
        _sentence('why-unknown', 'Als beide gegevens gelden, kan het programma niet bepalen wie gezag heeft.', 'rule', 'minor', 'resident-register'),
        _sentence('not-nobody', 'Iemand kan wel gezag hebben, ook als het programma dat niet kan zien.', 'outcome', 'rule'),
        _sentence('manual-check', 'De gemeente moet nog nagaan wie toestemming moet geven voor het paspoort.', 'manual-check', 'passport-law'),
        _sentence('extract-meaning', 'Een uittreksel is een overzicht van wat in het gezagsregister staat.', 'extract'),
        _sentence('wrong-fact', 'Klopt een gegeven niet?', 'correction'),
        _sentence('fix-fact', 'Bekijk hoe u gegevens in het register kunt laten aanpassen.', 'correction'),
    ], sources


def _after_joint_authority(case):
    subject = case['subject']
    decision, routes = case['decision'], case['routes']
    require((decision['stage'], decision['result'], decision['impact'], routes['follow_up']['code']) ==
            ('after_decision', 'refused_missing_consent', 'consent_missing_without_court_substitute',
             'request_court_replacement_consent'), 'unsupported decision or follow-up for this rule')
    ref = checked_local_ref(decision.get('source_ref'))
    facts = checked_facts(case, 'parents_married_during_childhood', MUNICIPAL_FACTS)
    require(all(facts[id]['source']['url'] == ref for id in MUNICIPAL_FACTS),
            'municipal decision and consent facts must have the same source')
    parents, holder = facts['legal_parents']['value'], facts['missing_consent_holder']['value']
    names = parents.split(' en ')
    require(len(names) == 2 and all(name.strip() for name in names) and len(set(names)) == 2 and holder in names and
            facts['court_replacement_received']['value'] is False, 'consent facts do not support the approved template')
    follow_up, correction, objection = (routes[k] for k in ('follow_up', 'correction', 'objection'))
    require((follow_up['contact'], correction['contact'], objection['contact']) ==
            ('rechtbank', 'gemeente waar het kind staat ingeschreven', 'gemeente die het besluit neemt') and
            objection['after_decision_only'] is True and type(objection['time_limit_weeks']) is int and
            objection['time_limit_weeks'] == 6, 'unexpected contact or objection timing')
    minor = f'{subject} is jonger dan 18 jaar.'
    parent_fact = f'{parents} zijn de ouders van {subject}.'
    marriage = f'Na de geboorte van {subject} was er een periode waarin de ouders met elkaar getrouwd waren.'
    outcome = f'Volgens het computerprogramma hebben {parents} samen gezag over {subject}.'
    refusal = 'De gemeente heeft de aanvraag voor het paspoort afgewezen.'
    missing = f'Toen de gemeente het besluit nam, had zij geen toestemming van {holder} ontvangen.'
    substitute = f'De gemeente had ook geen toestemming van de rechter in plaats van {holder} ontvangen.'
    sources = _common_sources(case)
    sources.update({
        'decision': _source('Fictief besluit van de gemeente',
                            f'{ref}: result = refused_missing_consent; reason_code = consent_missing_without_court_substitute.'),
        'missing-consent': _source('Ontvangen toestemming',
                                   f'{ref}: consent_received.{holder} = false. Dit zegt niet dat {holder} toestemming weigerde.'),
        'court-consent': _source('Ontvangen toestemming van de rechter',
                                 f'{ref}: replacement_consent_received = false.'),
        'objection': _source('Bezwaar tegen het besluit',
                             f'{ref}: objection.time_limit_weeks = 6; objection.contact = gemeente die het besluit neemt. '
                             'Het voorbeeld bevat geen echte einddatum. In artikel 3:45 en artikel 6:7 van de Algemene wet bestuursrecht '
                             'staan de regels over waar en binnen welke termijn u bezwaar maakt.',
                             objection['legal_basis_url']),
        'minor': _fact_source(facts['minor'], 'Leeftijd', minor),
        'parents': _fact_source(facts['legal_parents'], 'Ouders', parent_fact),
        'marriage': _fact_source(facts['parents_married_during_childhood'], 'Huwelijk', marriage),
        'outcome': _source('Uitkomst van de test', outcome, case['algorithm']['rule']['url'].split('#')[0] + '#L23'),
        'correction': _source('Gegevens aanpassen bij de gemeente',
                              f'{PROCEDURE} → correctie: de gemeente van inschrijving. Zie ook de Wet basisregistratie personen.',
                              correction['url']),
        'court-route': _source('Toestemming vragen aan de rechter',
                               'De rechtbank legt uit hoe u toestemming kunt vragen in plaats van een ouder.',
                               follow_up['url']),
    })
    return [
        _sentence('refusal', refusal, 'decision'),
        _sentence('consent-missing', missing, 'missing-consent'),
        _sentence('no-court-consent', substitute, 'court-consent'),
        _sentence('objection-period', 'U kunt binnen zes weken bezwaar maken bij de gemeente die dit besluit nam.', 'objection'),
        _sentence('objection-notice', 'Kijk in een echte brief met het besluit waar u bezwaar maakt en welke termijn geldt.', 'objection'),
    ], [
        _sentence('joint-authority', outcome, 'outcome'),
        _sentence('authority-meaning', 'Gezag betekent dat iemand belangrijke beslissingen voor een kind mag nemen.', 'authority-definition'),
        _sentence('decision-maker', 'Het programma koos niet of het paspoort er kwam: de gemeente nam dat besluit.', 'decision', 'outcome'),
        _sentence('minor-fact', minor, 'minor'),
        _sentence('parent-fact', parent_fact, 'parents'),
        _sentence('marriage-fact', marriage, 'marriage'),
        _sentence('joint-rule', 'Als ouders na de geboorte van hun kind een tijd met elkaar getrouwd zijn, hebben zij volgens deze regel samen gezag.',
                  'rule', 'parents', 'marriage', 'minor'),
        _sentence('permission-needed', f'Voor dit paspoort was toestemming nodig van {parents}, omdat zij allebei gezag hebben.',
                  'passport-law', 'outcome', 'minor'),
        _sentence('decision-reason', f'Dit besluit gaat over de ontbrekende toestemming van {holder}.', 'missing-consent', 'decision'),
        _sentence('wrong-fact', 'Klopt er iets niet in het persoonsregister?', 'correction'),
        _sentence('fix-fact', f'Vraag de gemeente waar {subject} staat ingeschreven om het gegeven aan te passen.', 'correction'),
        _sentence('separate-objection', 'Gegevens laten aanpassen is niet hetzelfde als bezwaar maken tegen het besluit.', 'correction', 'objection'),
        _sentence('court-option', 'U kunt de rechter vragen om toestemming te geven in plaats van een ouder.', 'passport-law', 'court-route'),
    ], sources


TEMPLATES = {
    ('rni_minor', 'niet_te_bepalen', 'B1'): _before_registration,
    ('parents_married_during_childhood', 'gezamenlijk_ouderlijk_gezag', 'B1'): _after_joint_authority,
}


def explain(case, level='B1'):
    """Turn an agreed fictional case-file v1 into claims and cited sources."""
    decision, algorithm = case['decision'], case['algorithm']
    require(type(case['schema_version']) is int and case['schema_version'] == 1 and case['fictional'] is True,
            'only fictional case files with schema v1 are supported')
    require((decision['id'], decision['product'], decision['authority']) ==
            ('reisdocument-minderjarige', 'paspoort', 'de gemeente'), 'unsupported decision')
    name = case['subject']
    require(isinstance(name, str) and bool(name.strip()), 'missing subject')
    key = (algorithm['rule']['id'], algorithm['outcome']['code'], level)
    require(key in TEMPLATES, 'no approved B1 template for this rule and outcome')
    answer, reasons, sources = TEMPLATES[key](case)
    for sentence in (*answer, *reasons):
        require(sentence['source_ids'] and all(ref in sources for ref in sentence['source_ids']),
                'a sentence is missing a source')
    return {'heading': f'Paspoort voor {name}', 'stage': decision['stage'],
            'answer': answer, 'reasons': reasons, 'sources': sources}


CSS = """
:root { color-scheme: light; --ink:#142638; --soft:#43596c; --accent:#064c75; --line:#c5d6e1; --wash:#eef6fa; }
* { box-sizing: border-box; }
body { margin:0; font:1.0625rem/1.58 system-ui,sans-serif; color:var(--ink); background:#f5f9fb; }
main { width:min(100% - 2rem, 53rem); margin:clamp(1rem, 4vw, 3rem) auto; }
header, section, details { background:white; padding:clamp(1rem,4vw,2rem); border:1px solid var(--line); border-radius:.85rem; margin-block:1rem; }
header { border-top:.3rem solid var(--accent); }
h1,h2,h3 { line-height:1.2; margin:.15rem 0 .6rem; }
h1 { font-size:clamp(1.65rem,5vw,2.6rem); }
h2,summary { font-size:1.22rem; font-weight:700; }
.badge,.source-link { font-size:.86rem; }
.badge { display:inline-block; padding:.28rem .55rem; margin:0 0 .8rem; background:var(--wash); border-radius:.35rem; }
.answer { background:var(--wash); border-color:#82a8bf; }
.claim { margin:.65rem 0; }
.claim:first-of-type .claim-text { font-weight:650; }
.source-link { min-height:2.6rem; display:inline-flex; align-items:center; margin-inline-start:.5rem; white-space:nowrap; }
a { color:var(--accent); text-decoration:underline; text-underline-offset:.18em; overflow-wrap:anywhere; }
:focus-visible { outline:2px solid var(--accent); outline-offset:4px; }
summary { cursor:pointer; }
.source-list { list-style:none; margin:0; padding:0; }
.source-list li { padding:.65rem 0; border-top:1px solid var(--line); scroll-margin-block:1rem; }
.source-list li:target { background:var(--wash); padding-inline:.5rem; }
.source-list p { margin:0; overflow-wrap:anywhere; }
.source-title { font-weight:650; }
button { font:inherit; background:white; color:var(--accent); border:1px solid currentColor; border-radius:.5rem; padding:.48rem .85rem; cursor:pointer; }
.voice-help { margin:.4rem 0 0; color:var(--soft); font-size:.9rem; }
.qr { margin:0; min-width:0; }
.qr img { display:block; max-width:100%; width:10rem; height:auto; background:white; }
.qr figcaption { font-size:.93rem; }
.qr > a { display:block; }
@media (min-width:40rem) { .letter-intro { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,11rem); align-items:start; gap:1rem; } .letter-intro .answer { margin-top:0; } .qr { padding:.5rem; } }
@media print {
  @page { margin:14mm; }
  body { background:white; font-size:10pt; color:black; }
  main { width:100%; margin:0; }
  header,section,details { border:none; padding:0; margin:0 0 5mm; }
  .answer,.badge { background:white; }
  h1 { font-size:20pt; } h2,summary { font-size:13pt; }
  .letter-intro { display:grid; grid-template-columns:minmax(0,1fr) 34mm; align-items:start; gap:8mm; }
  .qr img { width:34mm; }
  .source-link { min-height:0; }
  .claim,.qr,.source-list li { break-inside:avoid; }
  .claim { margin:.4rem 0; }
  .speech { display:none; }
}
"""


def _claim(sentence, indices):
    refs = ' '.join(
        f'<a class="source-link" href="#source-{escape(ref)}">Bron {indices[ref]}</a>'
        for ref in sentence['source_ids']
    )
    return (f'<p class="claim" id="sentence-{escape(sentence["id"])}">'
            f'<span class="claim-text" data-sentence-text>{escape(sentence["text"])}</span> {refs}</p>')


def _claims(explanation, key, indices):
    return '\n'.join(_claim(row, indices) for row in explanation[key])


def _index(explanation):
    return {id: n for n, id in enumerate(explanation['sources'], start=1)}


def _sources(explanation, indices):
    rows = []
    for id, source in explanation['sources'].items():
        extra = ''
        if 'url' in source:
            extra = f' <a href="{escape(source["url"], quote=True)}">Open deze bron: {escape(source["label"])}</a>'
        rows.append(f'<li id="source-{escape(id)}"><p class="source-title">Bron {indices[id]}: {escape(source["label"])}</p>'
                    f'<p>{escape(source["detail"])}{extra}</p></li>')
    return ('<section aria-labelledby="source-heading"><h2 id="source-heading">Bronnen en controle</h2>'
            f'<ol class="source-list">{"".join(rows)}</ol></section>')


def _heading(explanation):
    return ('<header><p class="badge">Fictief voorbeeld — geen echt besluit van een gemeente</p>'
            f'<h1>{escape(explanation["heading"])}</h1></header>')


def _document(explanation, body, script=''):
    return ('<!doctype html>\n<html lang="nl"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{escape(explanation["heading"])}</title><style>{CSS}</style>{script}</head>'
            f'<body><main>{_heading(explanation)}{body}</main></body></html>')


def render_page(explanation):
    """Complete mobile-first HTML with progressive detail and speech hooks."""
    indices = _index(explanation)
    answer = (f'<section class="answer" aria-labelledby="answer-heading"><h2 id="answer-heading">Dit moet u weten</h2>'
              f'{_claims(explanation, "answer", indices)}<div class="speech"><button type="button" data-read-aloud>'
              'Lees de uitleg voor</button><p class="voice-help" data-read-aloud-status role="status" aria-live="polite" '
              'data-unavailable="Voorlezen lukt hier niet. Deze pagina gebruikt alleen een Nederlandse stem op uw eigen apparaat. U kunt de uitleg hier lezen." '
              'data-speaking="De uitleg wordt voorgelezen." '
              'data-error="Het voorlezen is gestopt. Probeer het opnieuw, of lees de uitleg op deze pagina."></p>'
              '<noscript><p>Voorlezen lukt niet zonder JavaScript. U kunt de uitleg hieronder lezen.</p></noscript></div></section>')
    reasons = (f'<details id="reasons"><summary>Waarom? Bekijk de gegevens en de regel</summary>'
               f'{_claims(explanation, "reasons", indices)}</details>')
    return _document(explanation, answer + reasons + _sources(explanation, indices),
                     '<script src="/read-aloud.js" defer></script>')


def render_letter(explanation, *, case_url, qr_url):
    """Complete print-ready HTML; the full reasons do not depend on the QR."""
    parts = urlsplit(case_url)
    require(parts.scheme in ('http', 'https') and bool(parts.hostname), 'expected the reachable case URL')
    src = urlsplit(qr_url)
    require((qr_url.startswith('/') and not qr_url.startswith('//') and not src.netloc) or
            (src.scheme in ('http', 'https') and src.netloc == parts.netloc and src.scheme == parts.scheme) or
            qr_url.startswith('data:image/png;base64,'), 'expected a local QR image URL')
    indices = _index(explanation)
    url = escape(case_url, quote=True)
    qr = (f'<figure class="qr"><img src="{escape(qr_url, quote=True)}" alt="QR-code voor de uitleg op uw telefoon">'
          f'<figcaption>Scan de code met uw telefoon, of open dit adres:</figcaption><a href="{url}">{url}</a></figure>')
    answer = (f'<section class="answer" aria-labelledby="answer-heading">'
              f'<h2 id="answer-heading">Dit moet u weten</h2>{_claims(explanation, "answer", indices)}</section>')
    reasons = (f'<section aria-labelledby="reason-heading"><h2 id="reason-heading">Waarom? De gegevens en de regel</h2>'
               f'{_claims(explanation, "reasons", indices)}</section>')
    letter = f'<div class="letter-intro"><div>{answer}{reasons}</div>{qr}</div>'
    return _document(explanation, letter + _sources(explanation, indices))
