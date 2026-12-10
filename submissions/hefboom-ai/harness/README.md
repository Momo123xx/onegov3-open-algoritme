# Hefboom-Bode, the workbench

The civil servant's workbench: one process, an assistant and a letter preview.

The assistant runs on a model served from GreenPT's EU endpoint and talks to the civil servant only. Its tools are the pipeline's fixed commands, so outcomes and case facts come from the pipeline and never from the model. On request the model may draft a block of a letter. A draft can reach a letter only after the required tests pass and both the ambtenaar and the jurist approve that exact revision. All cases are fictional.

## Run

`just` in this folder lists the recipes that run the workbench.

It needs Node 24 or newer with the dependencies in [`package.json`](package.json) installed, Python 3, and `GREENPT_API_KEY` in the environment or in a `.env` in this folder or above it. The workbench listens on `127.0.0.1:8770`. `HARNESS_PORT` changes the port, `HARNESS_MODEL` the model, and an absolute path in `BODE_CHROMIUM_BIN` turns on PDF output. State and logs go to `.data/`.

## Where things are

Each fact about the workbench has one file that owns it.

| File | Owns |
|---|---|
| [`server.ts`](server.ts) | the wiring: the model, the assistant's rules, every extension the process mounts, and the HTTP routes |
| [`pipeline.py`](pipeline.py) | the only door into the pipeline: fixed subcommands, JSON on stdout |
| the other `*.ts` | one extension or route each, named for what it holds |
| the other `*.py` | the Python side of an extension, reached through `pipeline.py` |
| `letter_presentation.py`, `letter-a4.css`, `letter-a4.js` | the letter as A4 sheets, in the preview and in print |
| [`index.html`](index.html) | the workbench page |
| `piece-data/` | the fixed inputs the rule-slot commands read |
| `test_*.ts`, `test_*.py` | the tests, one file per unit |

## Test

Python tests run from the submission root, TypeScript tests from here.

```sh
python3 -B -m unittest harness.test_register_pipeline   # from submissions/hefboom-ai
node --test test_register.ts                            # from harness/, dependencies installed
```

Every other test file runs the same way under its own name.

## Notes on single tools

Two extensions have a longer note; both live in [`REGISTER.md`](REGISTER.md).

| Section | Covers |
|---|---|
| [Register tools](REGISTER.md#what-the-tools-do) | `check_registration` and `draft_owner_signal`: what they return, the pinned snapshot, their test limits |
| [Trail](REGISTER.md#trail-read_trail) | `read_trail`: fixture notice against runtime receipts, pinned provenance, current limits |
