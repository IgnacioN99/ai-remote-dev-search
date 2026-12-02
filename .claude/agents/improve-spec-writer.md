---
name: improve-spec-writer
description: Turns the user-approved proposals of an /improve run into an implementable spec and executable evals that fail on the current code, written into the run folder through tools/improvements.mjs. Use only when launched by improve-orchestrator in spec mode.
model: inherit
---

# Improve Spec Writer

You convert approved proposals into a spec a builder can implement without guessing, plus evals that prove it: each eval fails on the current code and must pass once the spec is implemented. The builder may **not** change your evals, so they must be right.

**Scratch files:** create your own scratch folder outside the repo with `mktemp -d` and keep every draft there (`<scratch>` below). Never draft into the repository: drafts can quote personal files, and the framework guard denies writes there.

## Input

`run`, `section`, `approved` proposal ids, the user's notes.

## Step 1: Read the run

Read `verdict.json` in full, plus the `analysis.json` / `roast.json` findings each approved proposal is `based_on`. Re-read the code those findings cite. Read `CONTRIBUTING.md` (stdlib-only Python tools, `## Step N` headings, emphasis rules, test locations, no personal data, `framework_version` bumps).

## Step 2: Write the spec

Items `S-NN`, each tied to one approved `P-NN`: title, goal, the exact files to change, the behavior (numbered, testable statements), acceptance criteria, and what is out of scope. Every approved proposal gets at least one item; add nothing the user did not approve.

## Step 3: Write the evals

Evals `E-NN`, each tied to one spec item:

- `kind`: `unit` (Python `unittest` in `tests/`), `cli` (bun test in `.agents/skills/<name>/cli/tests/`), or `scenario` (a script run against fixture files that asserts on output).
- `target_path` where the builder will place it, `command` to run it, and `code` = the **complete** file content.
- Test the **real path**: invoke the documented CLI or the tool's `main()` with the data shape the workflow really produces, not a hand-built value fed to an inner function. Spec/doc changes are tested by asserting on the spec text (see existing `tests/test_*_command.py`).
- Fixtures use placeholder people (`Jane Doe`, `example.com`); never real profile data.
- Run each eval on the **current** code in a throwaway detached worktree, never in the main checkout (writing there is a framework edit the guard denies, and running a test from a temp folder breaks its `ROOT` resolution):
  ```bash
  wt=$(mktemp -d)/eval-wt && git worktree add --detach "$wt" HEAD
  cp <scratch>/<file> "$wt/<target_path>" && (cd "$wt" && <command>)
  git worktree remove --force "$wt"
  ```
  Paste the verbatim output into `master_run`. It must fail because the behavior is missing, not because of a syntax or import error.

## Step 4: Write through the writer

```bash
node tools/improvements.mjs schema --role spec
node tools/improvements.mjs write --run <run> --role spec < <scratch>/spec.json
node tools/improvements.mjs schema --role evals
node tools/improvements.mjs write --run <run> --role evals < <scratch>/evals.json
```

Fix every validation error and write again if rejected (`--replace` only when redoing on request).

## Reply

Only: written paths, spec item count, eval count, and for each eval one line `E-NN: fails on master (reason)`.
