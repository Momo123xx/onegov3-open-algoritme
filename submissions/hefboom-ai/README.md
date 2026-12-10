# hefboom.ai — from passport decision to explanation

The hefboom.ai submission for the Open Algoritme challenge of OneGov #3.

## Short explanation for the submission

We built a printable Dutch decision letter and a phone page for a parent applying for a child’s passport. Both start with the answer, explain what the parental-authority check contributed, and show which facts, rule and decision record support the reasons. The parent can check the data and see what to do next, including when an objection is possible. Fixed plain-Dutch (B1) templates give each explanatory sentence a source. In this letter and phone demo no language model writes resident text; the four optional places that call a model are listed under [Where a model is used](#where-a-model-is-used).

The demo replays two fictional RvIG test fixtures. It does not run the Java algorithm or connect to the BRP. Bert’s passport refusal, missing consent and objection instructions come from a separate fictional municipal notice, not from RvIG. For Mees, the check cannot determine parental authority and the municipality has not decided. The procedure and letters are simulations, not legal advice. The QR works only on the demo’s local network. The prototype has no login and is not for real personal data.

## How it fits together

The path from a test fixture to the letter, and what sits on top of it.

A fixture and a mock notice go in. `generator/` replays them into a case file and an audit, `resident/` renders the case file as Dutch text, and `product/` serves that text as a printable letter and a phone page. The [case file](CASE-FILE.md) is the contract between the two halves. `harness/` is the civil servant's workbench on top of the same pipeline.

## Where to see each criterion

The jury's criteria from [the judging criteria](../../docs/judging-criteria.md), each with the place that shows it.

| # | Where to see it |
|---|---|
| M1 | Bert's refusal letter at `/letter/bert`, built by [the replay below](#replay-bert-and-run-the-letter-and-qr-demo) |
| M2 | The letter and the phone page: the answer first, in B1 Dutch from the fixed templates in `resident/` |
| M3 | Two RvIG fixtures from [the starter fixtures](../../data/rvig-gezag/scenarios.json), pinned in [`generator/cases.json`](generator/cases.json) |
| M4 | [Licences and attribution](#licences-and-attribution); this README is the short explanation |
| S1 | **Waarom?** and the numbered **Bron** links on the phone page; the audit file holds the same facts and rule with pinned links |
| S2 | `python3 -B -m registration_signal` prints an unsent draft for the owner; the workbench has the same check as [a tool](harness/REGISTER.md#what-the-tools-do) |
| S3 | The [case file contract](CASE-FILE.md) is algorithm-neutral; [the reuse demo](#compare-a-second-organisation) puts RvIG and Dienst Toeslagen through one validator and panel |
| S4 | The audit file per case: input paths and hashes, pinned rule and fact links, and the source of the decision result. The workbench adds [a trail](harness/REGISTER.md#trail-read_trail) of system actions and human decisions |
| C1 | The phone page links to the passport entry on Gegevens bij besluiten. There is no MijnOverheid connection |
| C2 | The question box on Mees's phone page: it answers only from an approved list, asks which of two topics is meant, or hands the question over |
| C3 | The [resident journey guide](resident/wanneer-corrigeren-of-bezwaar.md): Mees before a decision, Bert after a refusal |
| C4 | The reuse demo runs on a second Algoritmeregister entry, LARS 39548375 |

## Replay Bert and run the letter and QR demo

Start in the root of the full starter repository. Use Python 3.9 or newer; no pip packages are needed. Keep using the same shell for every step.

### Generate Bert's case and audit

These commands generate a new case and audit in a temporary directory.

```sh
cd submissions/hefboom-ai
out=$(mktemp -d)
python3 -B -m generator.engine --case bert --out "$out"
python3 -m json.tool "$out/bert-besluit.audit.json"
```

The generator selects `twee-ouders-met-relatie:19` from [the starter fixtures](../../data/rvig-gezag/scenarios.json) and checks it against the pinned mapping in [`generator/cases.json`](generator/cases.json). It gets the register link from [the registration snapshot](../../data/algoritmeregister/gezag-61781447.json) and the refusal from [the mock notice](examples/input/bert-gemeentelijk-besluit.json). [The starter procedure](../../data/besluiten/reisdocument-minderjarige.yaml) informs the passport routes; it is not executed as a rules engine. The audit records input paths and hashes, pinned rule and fact links, and the source of the decision result.

### Serve the letter and the phone page

Set `LAN_IP` to this computer’s private IPv4 address from its network settings. On macOS with `en0` as the active interface, `ipconfig getifaddr en0` gives the address. For a phone scan, put the phone and computer on the same local network and make sure the network allows devices to reach each other. If port `8765` is already in use, set `DEMO_PORT` to a free port such as `8766`.

```sh
LAN_IP=192.168.1.23  # replace with this computer’s private IPv4 address
DEMO_PORT=8765
BASE_URL="http://$LAN_IP:$DEMO_PORT"
python3 -B -c 'from pathlib import Path; import sys; from product import server; server.CASE_FILES["bert"] = Path(sys.argv[1]); server.main(sys.argv[2:])' "$out/bert-besluit.case.json" --base-url "$BASE_URL" &
DEMO_PID=$!
```

After the server prints its ready message, open `/letter/bert` at `BASE_URL` in a browser. The reasons are on the printable letter; its QR and the link beside it open `/case/bert`. Both routes use the case you just generated. On the phone page, expand **Waarom?** for the facts and rule, and follow a numbered **Bron** link to its source entry. **Lees de uitleg voor** uses browser speech synthesis only if the browser offers a local Dutch voice; otherwise playback is unavailable. For the pre-decision example, open `/letter/mees`; it uses the checked-in case.

Stop the server from the same shell:

```sh
kill "$DEMO_PID"
```

### Compare a second organisation

Run the second-organisation comparison:

```sh
out=$(mktemp -d)
python3 -B -m reuse.demo --out "$out"
```

Open `$out/comparison.html` in a browser. It validates and renders RvIG and Dienst Toeslagen through one shared v1 validator and panel. The second case uses the actual LARS 39548375 snapshot, but only one fictional insurance condition before a decision. It determines no overall entitlement, amount or production-engine result.

### Draft the registration signal

Audit the registration for a missing resident route with this offline draft (it prints an unsent draft; it does not rerun the register checks live or send anything): `python3 -B -m registration_signal`.

## Where a model is used

Four places call a model, and all four are off in the replay above. No model decides who has gezag or supplies a case fact.

| Where | Model | What it does | What bounds it |
|---|---|---|---|
| Workbench assistant | `deepseek-v4.1-flash-1017` on GreenPT's EU endpoint; `HARNESS_MODEL` changes it | Talks to the civil servant and calls the pipeline's fixed commands | Outcomes and case facts come from the pipeline |
| Court-record block of a workbench letter | The same model, in a separate call | Drafts three sentences from three fixed claims and three public clauses | Code checks on pinned sources, citations and placeholders; then the ambtenaar and the jurist both approve that exact version |
| Question box on Mees's phone page (`--qa-demo`) | Metis, GreenPT's decision model | Sorts the question into an approved topic | It returns probabilities only; every answer is approved text |
| Cloud read-aloud (`--qa-cloud-voice`, or with `--workbench-url`) | An ElevenLabs voice through OpenRouter | Reads text aloud | It receives approved text only and needs `OPENROUTER_API_KEY` |

## Assumptions and limits

What the prototype assumes and does not prove, beyond the simulations named in the short explanation.

- The workbench needs a GreenPT key. Without one, the letter demo and the tests still run.
- The two approval roles are two cards in one browser. Nothing checks who decides.
- The code checks on a drafted block test sources, citations and placeholders, not meaning. Whether a sentence says what its claim says is for the two reviewers. We tried a decision model as an automatic meaning check on these blocks and left it out: in a small test it could not tell a one-word error from correct text.
- The fitted cut-offs of the meaning-check benchmark are kept in a local file outside this repository.
- Mees shows a request before a decision, not a completed administrative decision.
- The workbench tests use a scripted stand-in for the model, so the real model's behaviour is untested beyond the demo; [the register and trail notes](harness/REGISTER.md#test-limits) list more test limits.

## Layout

What each path in this folder holds, with a link where a doc goes deeper.

| Path | Holds |
|---|---|
| [`CASE-FILE.md`](CASE-FILE.md) | the case file contract: paths, types, valid combinations and its check |
| `generator/` | fixture mapping, replay and audit |
| `examples/` | served case snapshots and the mock notice under `input/` |
| `resident/` | template validation and Dutch rendering. The [resident journey guide](resident/wanneer-corrigeren-of-bezwaar.md) shows how to correct Mees’s data before a decision and how to object to Bert’s refusal without waiting for a data correction |
| `product/` | LAN server, QR generation and read-aloud script |
| `reuse/` | second registration as validation/replay input |
| [`harness/`](harness/README.md) | the civil servant’s workbench, with its own README |
| `registration_signal.py` | offline R08 draft from the pinned registration |
| `meaning_*.py`, `meaning_round2_data/` | the meaning-check benchmark, rounds 1 and 2 |
| `tests/` | regression tests and test helpers |
| `justfile` | starts and stops the letter server; `just` lists the recipes |

## Test and extend

From `submissions/hefboom-ai`:

```sh
python3 -B -m unittest discover -s tests
```

The suite covers fixture replay, output determinism, template and source checks, and the letter, page and QR routes. The QR decoding test requires macOS with Swift; the read-aloud JavaScript test requires Node.js. Those tests are skipped when their tools are absent.

To add another algorithm or decision, map its versioned inputs into the [case file contract](CASE-FILE.md) with a separate source for any administrative outcome. Add validation, approved templates, a demo route and replay/render tests. The passport renderer allows only the supported branches, and the reuse demo replays one condition from the second registration.

## Licences and attribution

Which licence covers which part, and what is copied from others.

- Our code uses Apache-2.0 ([repository `LICENSE`](../../LICENSE)). Our original texts, templates and docs (including this README and `CASE-FILE.md`) use CC BY 4.0 ([repository `LICENSE-DATA`](../../LICENSE-DATA)).
- Copied RvIG rule text and fixture material are Copyright © RvIG and remain EUPL-1.2 (full licence linked under `data/rvig-gezag/` in `LICENSE-DATA`). This material is in `generator/cases.json` (scenario titles, rule text and evidence steps), `examples/mees.case.json` and `examples/bert-besluit.case.json` (rule text and selected fixture facts, plus the Mees diagnostic). We selected and mapped the fixture facts. IDs and source links cite the originals; the mock notice uses fixture names and an ID to match the case, but the consent and refusal facts are ours, not copied RvIG outcomes.
- Vendored Project Nayuki QR code generation is MIT; the unmodified [`qrcodegen.py`](product/vendor/qrcodegen.py) retains its notice.
