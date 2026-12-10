# Register (S2) and trail tools — harness-side note

This note documents two reviewed Phase 2 units in Hefboom-Bode: the register/S2
tools (`check_registration` and `draft_owner_signal`) and the case trail
(`read_trail`). It is a separate harness-side note. It is not part of the
reviewed 14-file submission package, and it changes none of that package's
files. Other harness units (letters, approvals, checks, pieces) are out of
scope here.

## What the tools do

The `register` extension (`register.ts`) exposes two read-only tools with no
parameters:

- `check_registration` — reports the R08 finding for one fixed, pinned local
  snapshot of the Gezag registration in the Algoritmeregister.
- `draft_owner_signal` — returns the same check plus a reviewed owner draft
  about the missing R08 field. The draft is explicitly unsent:
  `status` is `CONCEPT — NIET VERSTUURD` and `sent` is `false`.

There is no snapshot selector, no address or recipient parameter, and no send
command. The tools run the fixed pipeline commands of the same names and
return their JSON. Outcomes come from the pinned snapshot and the reviewed
registration check, never from a model prompt.

## Offline replay and the pinned snapshot

Nothing is fetched at run time. The pipeline adapter
(`register_pipeline.py`) reads one pre-fetched snapshot file:

- Snapshot file: `data/algoritmeregister/gezag-61781447.json` (in the starter
  tree, two levels above this submission folder)
- File SHA-256 (checked before anything else, fails closed if changed):
  `03806d2f9ba5d349e5bbcd6b2c7c5c2d83588b5ae1b041946638b9144e145b46`
- Record SHA-256 (re-validated by the reviewed `registration_signal.draft()`):
  `b376a4f3a7977cce0cd8a209f2a3f24ad5841eacdd6f44a5c8ccb2e40bb289d1`
- LARS `61781447`, owner Rijksdienst voor Identiteitsgegevens, snapshot
  retrieved `2026-11-24`. The result carries the register page URL, the API
  source URL, and both hashes as provenance.

The finding is scoped to that snapshot only, in the result's own words:
`Vastgelegde momentopname, geen live controle.` For this snapshot the check
returns R08 `ontbreekt` because `record.objection_procedure` is `null`. That
says nothing about the live register today, and nothing about whether a
resident route exists outside the register.

`draft_owner_signal` wraps the reviewed `registration_signal.py` operation
from the submission root. That operation itself re-validates the record hash,
the source and page URLs, and the exact R08 condition, and refuses other
snapshots. Its draft text is byte-identical to the checked-in golden text in
`tests/fixtures/registration-signal.txt` (asserted by the Python test below).
The draft asks the registration owner to add two resident steps — where to
have data corrected, and how to object — each with an official link. It is
returned as JSON to the civil servant; it is not sent or published to anyone.

## How to run it

From the submission root (`submissions/hefboom-ai/`):

```bash
# Check the pinned snapshot (JSON on stdout)
python3 -B harness/pipeline.py check_registration

# Same check plus the unsent owner draft
python3 -B harness/pipeline.py draft_owner_signal
```

The tests run from two different folders:

```bash
# From the submission root: Python pipeline tests (3 tests, offline)
python3 -B -m unittest harness.test_register_pipeline

# From the harness/ folder: TypeScript extension test (1 test; needs
# Node >= 24 and the harness dependencies installed, see package.json there)
node --test test_register.ts
```

Commands take no arguments: extra arguments are rejected, and a
`send_owner_signal` command does not exist.

## Test limits

- The Python tests (3) run the real pipeline subprocesses offline. They prove
  the fixed commands, the R08 finding, the provenance hashes, and that the
  draft equals the golden fixture text exactly. One test replaces the
  snapshot bytes in memory and proves the adapter fails closed before the
  reviewed draft operation is called. One test proves arguments are rejected
  and there is no send command (non-zero exit, empty stdout).
- The TypeScript test (1) uses a fake model provider (`fauxProvider` from
  pi-ai) with scripted tool calls, and a temporary local SQLite file that is
  deleted afterwards. It proves the extension exposes exactly the two tools,
  calls the two fixed pipeline commands, and records both results durably
  across a reopen. It does not exercise a real model (no GreenPT call), so
  model behaviour beyond the scripted responses is untested. Its draft
  assertion is a prefix match; exact draft text is covered by the Python
  fixture comparison above.
- Nothing here tests the live Algoritmeregister, a register update after the
  snapshot's retrieval date, or any sending path — there is none.
- The workbench state in the TypeScript test is a throwaway SQLite file in a
  temp directory. Running the real workbench (`server.ts`) additionally needs
  a GreenPT API key for the model; the register tools themselves need no key
  and no network.

## Files in this unit

- `harness/register.ts` — the two tools and their scope section
- `harness/register_pipeline.py` — read-only adapter over the pinned snapshot
- `harness/pipeline.py` — fixed-subcommand dispatch for the two commands
  (the rest of that file serves other units)
- `registration_signal.py` (submission root) — the reviewed S2 operation and
  draft text wrapped by the adapter
- `harness/test_register.ts`, `harness/test_register_pipeline.py` — tests
- `tests/fixtures/registration-signal.txt` — golden draft text

## Trail: `read_trail`

The `trail` extension (`trail.ts`) exposes exactly one tool, `read_trail`
with a single `case` parameter. It answers, for one fictional case: what
pinned input produced the artifacts, which rule applied at which commit,
which system actions are recorded, and which actual human decisions are
recorded. There is no append tool for the model. Host code appends events to
the durable `CaseTrail` document (`bode.case_trail`, session-scoped, in the
harness SQLite file) via `appendTrailEvent`, deduplicated by event id; the
approval/letter host paths are meant to append in the same commit as their
own action.

Two kinds of event exist:

- `system` events — `letter_prepared` or `letter_refused`, with the
  SHA-256 of the produced case and audit artifacts. The letter host path
  records one after producing a letter (`recordLetterAction`, event id
  `letter:<task id>`), and refuses to record when provenance evidence is
  unavailable.
- `human_decision` events — request id, version hash, role (`ambtenaar` or
  `jurist`), and `approve`/`reject`. Only events actually appended by host
  code appear here. An empty `human_decisions` list means none are recorded;
  it does not mean anyone rejected the case.

### Fixture notice vs actual runtime receipts

The decision inside the fictional fixture is historical input, not a runtime
receipt. `trail_pipeline.py` returns it separately as `fixture_decision`:
kind `fictional_municipal_notice` for an after-decision case (Bert) or
`before_decision` for a pending one (Mees). Producing letter artifacts by
replay (the pipeline `make` command) does not by itself create any trail
event: before the host records an action, `read_trail` shows the fixture
decision with both `system_actions` and `human_decisions` empty. The Python
pipeline layer returns no action lists at all; the TypeScript tool adds them
from the durable trail document.

### Visible pinned provenance

For a produced case, `read_trail` returns the audit's pinned input manifest
(each input file with its hash), the fixture reference (id, pinned commit,
source URL, expected outcome), the case and audit artifact file names with
the SHA-256 of their bytes, the registration URL, the decisive facts from
the audit, and the rule with its pinned commit. The adapter cross-checks the
case file against the audit before returning anything — fictional flag,
fixture-replay mode, fixture id and commit, rule id and source URL, every
source URL under the pinned commit prefix, expected outcome vs algorithm
outcome, and decision stage/result — and fails closed (non-zero exit, empty
stdout) on any mismatch, on an unknown case, or on partial artifacts. A
known case with no produced artifacts returns `status: not_produced` with
null input, rule, and fixture decision.

### How to run the trail

From the submission root:

```bash
out=$(mktemp -d)
python3 -B harness/pipeline.py make bert "$out"
python3 -B harness/pipeline.py read_trail bert "$out"
python3 -B -m unittest harness.test_trail_pipeline
```

From `harness/` (Node >= 24, dependencies installed):

```bash
node --test test_trail.ts
```

### Test limits and current limits

- The Python tests (2) prove the pinned provenance cross-checks, the
  artifact hashes, the `not_produced` shape, and fail-closed behaviour for
  unknown cases and tampered/partial artifacts. They do not see trail events;
  action lists are a TypeScript-layer concern.
- The TypeScript test (1) uses the same fake-provider setup as the register
  test, plus a temporary SQLite file. It appends one system event and one
  human decision through the host API (`root.commit`), repeats both appends
  to prove id deduplication, closes and reopens the harness on the same
  SQLite file, and proves the events persist and are split correctly into
  `system_actions` and `human_decisions`. A fictional mock notice alone
  yields empty lists.
- Human decisions are not yet tested through the workbench. The test
  appends its human decision directly via the host commit API, not via any
  approval UI or route, so the workbench approval path is unproven.
- File production and receipt append are not atomic. The letter host path
  first runs the pipeline subprocess that writes the case/audit files, then
  commits the trail event in a separate durable transaction. A stop between
  the two leaves produced artifacts with no system receipt (`read_trail`
  still shows the provenance, with empty `system_actions`), and a failed
  evidence read after production records nothing. Treat the trail as a
  receipt log, not as a transaction spanning the filesystem.

### Trail files in this unit

- `harness/trail.ts` — trail document, host append functions, `read_trail`
- `harness/trail_pipeline.py` — pinned-provenance reader over case/audit files
- `harness/pipeline.py` — `read_trail` dispatch (shared file, other units aside)
- `harness/test_trail.ts`, `harness/test_trail_pipeline.py` — tests
