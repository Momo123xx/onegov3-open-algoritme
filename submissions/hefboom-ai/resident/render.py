"""Render the approved Dutch explanation for a fictional case file, not raw BRP data.

Run from the submission directory: python3 -m resident.render examples/mees.case.json
"""

import argparse
from html import escape
import json
from pathlib import Path
from urllib.parse import urlsplit


# Labels and groups here are presentation only. The case file decides which one applies.
# These strings are never populated by the rule text or its toelichting.
FACTS = {
    "rni_minor": {
        "minor": (True, "{subject} is jonger dan 18 jaar.", "Persoonsregister van de overheid"),
        "residency_registration": (
            "rni",
            "{subject} staat in het register voor niet-inwoners. "
            "In dat register staan mensen die niet als inwoner van Nederland zijn ingeschreven.",
            "Register voor niet-inwoners",
        ),
    },
    "parents_married_during_childhood": {
        "minor": (True, "{subject} is jonger dan 18 jaar.", "Leeftijd"),
        "legal_parents": (str, "{value} zijn de ouders van {subject}.", "Ouders"),
        "parents_married_during_childhood": (
            True,
            "Na de geboorte van {subject} was er een periode waarin de ouders met elkaar getrouwd waren.",
            "Huwelijk",
        ),
    },
}

EXPLANATIONS = {
    "rni_minor": {
        "outcome": "niet_te_bepalen",
        "lead": "Het computerprogramma kon niet bepalen wie gezag heeft over {subject}.",
        "rule": (
            "Als een kind jonger is dan 18 jaar én in dit register staat, kan het programma niet bepalen wie gezag heeft.",
            "De inschrijving zegt niet waar {subject} nu woont. Iemand kan wel gezag hebben, ook als het programma dat niet kan zien.",
            "Deze uitleg is geen besluit over wie gezag heeft.",
        ),
    },
    "parents_married_during_childhood": {
        "outcome": "gezamenlijk_ouderlijk_gezag",
        "lead": "Volgens het computerprogramma hebben {parents} samen gezag over {subject}.",
        "rule": (
            "Als ouders na de geboorte van hun kind een tijd met elkaar getrouwd zijn, hebben zij volgens deze regel samen gezag.",
        ),
    },
}


class UnsupportedCase(ValueError):
    """The renderer has no approved template for this combination of case fields."""


def require(condition, message):
    if not condition:
        raise UnsupportedCase(message)


def link(url, label):
    require(isinstance(url, str) and urlsplit(url).scheme == "https" and bool(urlsplit(url).hostname),
            "expected an HTTPS source or route")
    return f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'


def paragraph(text):
    return f'<p>{text}</p>'


MUNICIPAL_FACTS = {"missing_consent_holder", "court_replacement_received"}
PERSON_REGISTER_TEST_SOURCE = "testgegevens voor het persoonsregister (Rijksdienst voor Identiteitsgegevens)"
MEANING = "Gezag betekent dat iemand belangrijke beslissingen voor een kind mag nemen."


def checked_facts(case, rule_id, extra=()):
    observed = case["facts"]
    matching = {fact["id"]: fact for fact in observed}
    expected = FACTS[rule_id].keys() | set(extra)
    require(matching.keys() == expected and len(observed) == len(expected),
            "decisive facts do not match the approved template")
    for fact_id, (value, _, _) in FACTS[rule_id].items():
        actual = matching[fact_id]["value"]
        if value is str:
            require(isinstance(actual, str) and bool(actual.strip()), "missing name in decisive fact")
        else:
            require(type(actual) is type(value) and actual == value,
                    "decisive fact value does not match the approved template")
    return matching


def render_registry_facts(matching, rule_id, subject, common_source=None):
    items, sources = [], []
    for fact_id, (_, sentence, source_name) in FACTS[rule_id].items():
        fact = matching[fact_id]
        sources.append(link(fact["source"]["url"], f"Testgegeven: {source_name}"))
        copy = sentence.format(subject=subject, value=escape(str(fact["value"])))
        source = '' if common_source else f'<br><span class="muted small">Bron: {source_name}</span>'
        items.append(f'<li>{copy}{source}</li>')
    note = f'<p class="muted small">Bron: {common_source}</p>' if common_source else ''
    return f'<ul>{"".join(items)}</ul>{note}', sources


def checked_local_ref(ref):
    require(isinstance(ref, str) and ref.endswith('.json') and
            all(part and part not in ('.', '..') and all(c.isascii() and (c.isalnum() or c in '_-.') for c in part)
                for part in ref.split('/')), "invalid municipal source reference")
    return ref


def section(title, body, style="card"):
    return f'<section class="{style}"><h2>{title}</h2>{body}</section>'


def render_fragment(case):
    """Return the resident panel; unsupported case combinations never get a best guess."""
    require(type(case["schema_version"]) is int and case["schema_version"] == 1 and case["fictional"] is True,
            "only fictional case files with schema v1 are supported")
    decision, algorithm, routes = (case[key] for key in ("decision", "algorithm", "routes"))
    require((decision["id"], decision["product"], decision["authority"]) ==
            ("reisdocument-minderjarige", "paspoort", "de gemeente"), "unsupported decision")
    name = case["subject"]
    require(isinstance(name, str) and bool(name.strip()), "missing subject")
    subject = escape(name)
    rule_id = algorithm["rule"]["id"]
    template = EXPLANATIONS.get(rule_id)
    require(template is not None and algorithm["outcome"]["code"] == template["outcome"], "unsupported rule/outcome")
    require(routes["objection"]["after_decision_only"] is True, "unexpected objection timing")
    branch = (decision["stage"], decision["result"], decision["impact"], routes["follow_up"]["code"], rule_id)
    if branch == ("before_decision", None, "consent_requires_manual_check", "request_custody_register_extract", "rni_minor"):
        require("source_ref" not in decision, "unexpected municipal source before decision")
        blocks, sources = render_before(case, subject, template, rule_id)
    elif branch == ("after_decision", "refused_missing_consent", "consent_missing_without_court_substitute",
                    "request_court_replacement_consent", "parents_married_during_childhood"):
        blocks, sources = render_after(case, subject, template, rule_id)
    else:
        raise UnsupportedCase("unsupported stage/result/impact or follow-up")
    source_links = (
        link(algorithm["rule"]["url"], "De regel voor dit geval (technisch)"),
        *sources,
        link(algorithm["registration_url"], "Het programma in het Algoritmeregister"),
        link(decision["legal_basis_url"], "Paspoortwet"),
    )
    details = ('<details class="card"><summary>Meer over de regel en de bronnen</summary><ul>'
               + "".join(f'<li>{item}</li>' for item in source_links) + '</ul></details>')
    return '<article class="stack resident" lang="nl">\n' + '\n'.join((*blocks, details)) + '\n</article>\n'


def render_before(case, subject, template, rule_id):
    routes = case["routes"]
    facts, fact_sources = render_registry_facts(checked_facts(case, rule_id), rule_id, subject)
    require(routes["correction"]["contact"] == "RNI-loket" and routes["follow_up"]["contact"] == "rechtbank",
            "unsupported contact")
    requirement = f"Voor het paspoort is toestemming nodig van iedereen die gezag heeft. {MEANING}"
    headline = "De gemeente heeft nog geen besluit genomen"
    outcome = template["lead"].format(subject=subject)
    impact = "De gemeente moet nog controleren wie toestemming moet geven voor het paspoort."
    rule = "".join(paragraph(line.format(subject=subject)) for line in template["rule"])
    extract = link(routes["follow_up"]["url"], "Vraag bij de rechtbank een uittreksel uit het gezagsregister op")
    follow_up = paragraph(f'{extract}. Dat is een overzicht van wat in dat register over gezag is vastgelegd.')
    correction_link = link(routes["correction"]["url"], "Bekijk hoe u gegevens in het register voor niet-inwoners kunt laten aanpassen")
    correction = paragraph(f'{correction_link}. Daar leest u bij welk loket u terechtkunt.')
    objection = paragraph("Er is nog geen besluit. U kunt nu nog geen bezwaar maken.")
    blocks = (
        f'<header><p class="badge">Voorbeeld met verzonnen gegevens</p><h1>Paspoort voor {subject}</h1></header>',
        section(headline, paragraph(outcome) + paragraph(impact), "card accent"),
        section("Waarom telt gezag mee?", paragraph(requirement)),
        section("Welke gegevens telden mee?", facts + rule),
        section("Wat kunt u nu doen?", follow_up),
        section("Klopt een gegeven niet?", correction),
        section("Kunt u bezwaar maken?", objection),
    )
    return blocks, fact_sources


def render_after(case, subject, template, rule_id):
    routes = case["routes"]
    ref = checked_local_ref(case["decision"].get("source_ref"))
    matching = checked_facts(case, rule_id, MUNICIPAL_FACTS)
    require(all(matching[fact]["source"]["url"] == ref for fact in MUNICIPAL_FACTS),
            "municipal decision and consent facts must have the same source")
    holder = matching["missing_consent_holder"]["value"]
    require(isinstance(holder, str) and bool(holder.strip()) and matching["court_replacement_received"]["value"] is False,
            "decision facts do not match the approved template")
    parent_pair = matching["legal_parents"]["value"]
    # The v1 case file supplies the two names as a Dutch display pair, not an array.
    parent_names = parent_pair.split(" en ")
    require(len(parent_names) == 2 and all(name.strip() for name in parent_names) and
            len(set(parent_names)) == 2 and holder in parent_names,
            "the missing consent holder must be part of the parent pair")
    holder = escape(holder)
    parents = escape(parent_pair)
    facts, fact_sources = render_registry_facts(matching, rule_id, subject, PERSON_REGISTER_TEST_SOURCE)
    require(routes["correction"]["contact"] == "gemeente waar het kind staat ingeschreven" and
            routes["follow_up"]["contact"] == "rechtbank" and
            routes["objection"]["contact"] == "gemeente die het besluit neemt" and
            type(routes["objection"]["time_limit_weeks"]) is int and routes["objection"]["time_limit_weeks"] == 6,
            "unsupported contact or objection period")
    reason = paragraph(f'Toen de gemeente het besluit nam, had zij geen toestemming van {holder} ontvangen. '
                       f'Zij had ook geen toestemming van de rechter in plaats van {holder} ontvangen.')
    reason += '<p class="muted small">Bron: het fictieve besluit van de gemeente</p>'
    role = paragraph(template["lead"].format(parents=parents, subject=subject) + f' {MEANING}')
    role += paragraph('Het programma heeft niet over het paspoort beslist. Dat deed de gemeente.')
    rule = "".join(paragraph(line) for line in template["rule"])
    rule += paragraph('Voor het paspoort van een kind onder de 18 is toestemming nodig van iedereen met gezag. '
                      f'Daarom was toestemming nodig van {parents}. '
                      f'Dit besluit gaat over de ontbrekende toestemming van {holder}.')
    correction = paragraph(f'Vraag de gemeente waar {subject} staat ingeschreven om het gegeven aan te passen. '
                           'Daarmee maakt u geen bezwaar tegen het besluit.')
    objection = paragraph('U kunt binnen zes weken bezwaar maken bij de gemeente die dit besluit nam. '
                          'In een echte brief met het besluit leest u hoe u bezwaar maakt en tot wanneer dat kan.')
    objection += paragraph('Denkt u dat de gemeente de toestemming wel had ontvangen? Dan kunt u dat in uw bezwaar uitleggen.')
    court = link(routes["follow_up"]["url"], "Lees bij de rechtbank hoe dat werkt")
    follow_up = paragraph(f'U kunt de rechter vragen om toestemming te geven in plaats van een ouder. {court}.')
    blocks = (
        f'<header><p class="badge">Fictief voorbeeld — geen echt besluit van een gemeente</p><h1>Paspoort voor {subject}</h1></header>',
        section("De gemeente heeft de aanvraag afgewezen", reason, "card accent"),
        section(f"Waarom was toestemming van {holder} nodig?", role + facts + rule),
        section("Bent u het niet eens met het besluit?", objection),
        section("Klopt een gegeven in het persoonsregister niet?", correction),
        section("Toestemming via de rechter", follow_up),
    )
    sources = [
        *fact_sources,
        f'Fictief gemeentelijk besluit: <code>{escape(ref)}</code>',
        link(routes["correction"]["url"], "Wet over gegevens in het persoonsregister"),
        link(routes["objection"]["legal_basis_url"], "Wet over bezwaar maken"),
    ]
    return blocks, sources


CSS = """
.resident { max-width: 44rem; margin-inline: auto; }
.resident.stack { gap: 1rem; }
.resident h1 { margin-top: .5rem; }
.resident p:last-child { margin-bottom: 0; }
.resident li + li { margin-top: .5rem; }
.resident summary { cursor: pointer; }
.resident summary + ul { margin-top: .6rem; }
.resident a { text-decoration: underline; }
.resident code { overflow-wrap: anywhere; }
"""

STANDALONE_CSS = """
body { margin: 0; padding: clamp(1rem, 4vw, 3rem); font: 1rem/1.55 system-ui, sans-serif; }
.stack { display: grid; gap: 1rem; }
.card { padding: 1.25rem; border: 1px solid GrayText; border-radius: .75rem; }
.accent { border: 2px solid LinkText; }
.badge { display: inline-block; margin: 0; padding: .2rem .5rem; border: 1px solid GrayText; border-radius: .4rem; }
h2 { margin: 0 0 .5rem; font-size: 1.2rem; }
p { margin: 0 0 .65rem; }
.small { font-size: .9rem; }
:focus-visible { outline: .18rem solid LinkText; outline-offset: .18rem; }
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("--fragment", action="store_true", help="produce the panel without a document wrapper")
    args = parser.parse_args(argv)
    try:
        panel = render_fragment(json.loads(args.case.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(1, f'Geen uitleg beschikbaar voor dit dossier: {exc}\n')
    if args.fragment:
        print(f'<style>{CSS}</style>\n{panel}', end="")
    else:
        print('<!doctype html>\n<html lang="nl"><head><meta charset="utf-8">'
              '<meta name="viewport" content="width=device-width, initial-scale=1">'
              f'<title>Uitleg bij uw paspoortaanvraag</title><style>{STANDALONE_CSS}{CSS}</style></head>'
              f'<body><main>{panel}</main></body></html>')


if __name__ == "__main__":
    main()
