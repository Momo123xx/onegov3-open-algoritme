# Case file v1

Fictional, algorithm-neutral contract for concrete passport applications: the minor Mees, where the
gezag determination returns `niet_te_bepalen` (`examples/mees.case.json`), and the minor Bert, where it
returns `gezamenlijk_ouderlijk_gezag` and the municipality has refused for missing consent
(`examples/bert-besluit.case.json`). Builder and Resident voice agreed on these fields. This is a
contract, not an implementation, resident-facing text, or legal advice.

| Example | Fixture | Stage | Result | Facts |
|---|---|---|---|---|
| Mees | `gezag-meerderjarige/meerderjarige-rni:18` | `before_decision` | `null` | exactly two, both fixture-mapped |
| Bert | `twee-ouders-met-relatie:19` | `after_decision` | `refused_missing_consent` | exactly five, three fixture-mapped and two from the mock municipal record |

Decisive facts come from the starter scenario or the mock municipal record linked by
`decision.source_ref`. The case configuration supplies document type, routing and source labels.

## Paths and types

| Path | Type | Value / meaning |
|---|---|---|
| `schema_version` | integer | `1` |
| `fictional` | boolean | `true` |
| `fixture_id` | string | Starter scenario id `gezag-meerderjarige/meerderjarige-rni:18` (Mees), `twee-ouders-met-relatie:19` (Bert) |
| `subject` | string | First name only (`Mees`, `Bert`) |
| `decision.id` | string | `reisdocument-minderjarige` |
| `decision.product` | string | `paspoort` (passport scope only, not the ID card) |
| `decision.authority` | string | `de gemeente` |
| `decision.stage` | string | `before_decision` on Mees, `after_decision` on Bert |
| `decision.result` | string or null | `null` at `before_decision`; a configured, sourced result code at `after_decision` (`refused_missing_consent`) |
| `decision.impact` | string | `consent_requires_manual_check` (Mees), `consent_missing_without_court_substitute` (Bert); a configured consequence, not a decision result |
| `decision.source_ref` | string (path), required only at `after_decision` | Submission-relative, safe JSON path to the local fictional decision record, e.g. `examples/input/bert-gemeentelijk-besluit.json`. No absolute paths, no `..`, no URLs: it names a file inside this submission and nothing else. Absent at `before_decision`. |
| `decision.legal_basis_url` | string (URL) | Starter Paspoortwet URL |
| `algorithm.registration_url` | string (URL) | Algoritmeregister page from the starter snapshot |
| `algorithm.outcome.code` | string | Fixture outcome type `niet_te_bepalen` (Mees), `gezamenlijk_ouderlijk_gezag` (Bert) |
| `algorithm.outcome.toelichting` | string or null | Fixture explanation, verbatim |
| `algorithm.rule.id` | string | Stable local id: `rni_minor` (Mees), `parents_married_during_childhood` (Bert) |
| `algorithm.rule.text` | string | Fixture rule, verbatim |
| `algorithm.rule.url` | string (URL) | Pinned upstream rule line `#L14` (Mees), `#L17` (Bert) |
| `facts[].id` | string | Mees: `residency_registration`, `minor`. Bert: `minor`, `legal_parents`, `parents_married_during_childhood`, `missing_consent_holder`, `court_replacement_received` |
| `facts[].value` | string / boolean | `rni` / `true`; Bert also `Aart en Gerda`, `Aart` and `false` |
| `facts[].source.label` | string | Human-readable registry name, or `Fictief gemeentelijk besluit voor deze demo` for record-sourced facts |
| `facts[].source.url` | string (URL or path) | HTTPS pinned upstream fact line, or the exact local path already used in `decision.source_ref` |

Mees has exactly two facts, Bert exactly five. No exact age, no dates, no residence assertion, no raw
personal identifiers (no BSN), and no fixture context unrelated to the rule. Mees' facts point at pinned
lines `#L20` (RNI registration) and `#L21` (minor). Bert's fixture-mapped facts point at `#L20` (minor),
`#L15` (legal parents) and `#L19-L21` (still married, so married during childhood); his two record-sourced
facts carry the same path as `decision.source_ref`. Keep the verbatim `toelichting` in the audit only: it
is a diagnostic, not independent proof. `legal_parents` is one tested string pair, not an array, and names
never appear as object keys. A missing consent holder plus no court replacement is dispositive, so Bert
carries no fact for the consent that was received; nothing in the shape implies unwillingness.

| Route | Keys | Mees | Bert |
|---|---|---|---|
| `routes.follow_up` | `code`, `contact`, `url` (string or null) | `request_custody_register_extract`, `rechtbank`, Rechtspraak extract URL | `request_court_replacement_consent`, `rechtbank`, Rechtspraak procedure URL for a child's identity document. Use `null` if there is no resident-facing link, e.g. the municipality contacts the parent. |
| `routes.correction` | `contact`, `url` | `RNI-loket`, Nederland Wereldwijd RNI change URL | `gemeente waar het kind staat ingeschreven`, Wet BRP URL |
| `routes.objection` | `after_decision_only`, `contact`, `time_limit_weeks`, `legal_basis_url` | `true`, `gemeente die het besluit neemt`, `6`, Awb starter URL | same shape and values as Mees |

The starter correction route assumes a municipality of registration. For the RNI fixture, the
adapted route points to NederlandWereldwijd's official guidance for changing RNI particulars,
including birth date. It does not promise a correction for every registration issue. Mees has no
decision yet. Correcting data is separate from objecting to a decision. Bert does have a decision, but his objection comes
from the decision notice: the record states six weeks starting the day after notification, and that
printed period is not the exact deadline. Never compute a case-specific deadline from
`time_limit_weeks` alone, and never label a legal-basis or legal-guidance URL as a contact page.

## Algorithm vs. administrative decision

The gezag algorithm supplies an outcome and its diagnostic, not a decision. The passport decision
belongs to the municipality: `before_decision` for Mees. `decision.result` is `null` there; an
`after_decision` case must supply a result grounded in its declared decision source, never inferred
from the algorithm outcome alone.

## Future generation: allowlisted mapping only

Generation uses an explicit allowlist: fixture fields for the subject, algorithm outcome, rule text
and facts; the pinned upstream feature for rule and fact links; the registration snapshot for the
register link. The demo decision configuration narrows the starter travel-document decision to a
passport and configures the follow-up and correction routes. For Mees, `decision.impact` and follow-up
reflect the starter's `gevolg.niet_te_bepalen`; `before_decision` and `result: null` are demo inputs.
For Bert, the separate mock notice supplies the municipal result, reason, consent receipt facts and
objection information. Unmapped facts are omitted. Resident voice owns the templates; the case file
supplies their inputs.

## Valid combinations

`before_decision` pairs with `result: null` and no `source_ref`. `after_decision` pairs with a configured
result code and a `source_ref` to the local record that carries it. No other combination is valid, and
`decision.impact` never carries a result. Adding the after-decision example is additive: one new route
code and one required-only-after-decision path. No new types, no array-valued parent field, no schema
version bump.

## Source vs URL audit

Every fixture-mapped fact and every rule carries a pinned upstream HTTPS URL with a commit
(`1d736060ff14bb912c5e970ef6de4f07db2c1597`) and a line anchor, so a reviewer can re-read the exact line.
The label states the registry and the URL states the audit location; neither substitutes for the other.
The pinned upstream rule is at `#L14` for Mees and `#L17` for Bert; `#L18` and `#L19` are scenario headers,
and Bert's rule is `#L17`, not the `#L19` scenario. Facts sit at `#L20`/`#L21` (Mees) and
`#L20`/`#L15`/`#L19-L21` (Bert). Record-sourced facts use the exact same submission-relative path as
`decision.source_ref`, which is what ties a fact to the fictional record instead of to a URL. The
decision, correction and objection legal URLs come from the starter or configuration; none is fixture
evidence.

## Known risk (M1)

The Mees case identifies a concrete passport decision but shows no completed administrative decision, so
it must not be presented as one. The Bert specimen does carry a sourced after-decision result, but proof
of M1 remains the actual resident rendering of these cases, not this document and not the JSON alone.
M2 depends on that rendering too; no schema code or renderer ships with this proposal.

## Check

Run from the starter repository root (`onegov3-open-algoritme`).

```bash
python3 - <<'PY'
import json
mees = json.load(open('submissions/hefboom-ai/examples/mees.case.json'))
bert = json.load(open('submissions/hefboom-ai/examples/bert-besluit.case.json'))
scenarios = json.load(open('data/rvig-gezag/scenarios.json'))['scenarios']
by_id = {s['id']: s for s in scenarios}
for case in (mees, bert):
    fixture = by_id[case['fixture_id']]
    assert case['schema_version'] == 1 and case['fictional'] is True
    assert case['algorithm']['outcome']['code'] == fixture['outcomes'][0]['type']
    assert case['algorithm']['rule']['text'] == fixture['rule']
assert mees['decision'].get('source_ref') is None and mees['decision']['result'] is None
assert bert['decision']['stage'] == 'after_decision'
assert bert['decision']['source_ref'] == 'examples/input/bert-gemeentelijk-besluit.json'
assert sum(f['source']['url'] == bert['decision']['source_ref'] for f in bert['facts']) == 2
print('ok')
PY
```
