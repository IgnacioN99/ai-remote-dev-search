---
description: >-
  Runs the framework improvement loop on one section of this repo (a command, skill, tool or
  flow): an isolated orchestrator agent has an analyzer map the real flows with file:line
  evidence and a roaster research outside pain points, verifies both and proposes changes;
  after approval a spec writer produces a spec plus failing evals, and a worktree builder
  implements them. Every stage writes complete files under improvements/ via
  tools/improvements.mjs. Use when the user asks to review, audit, roast or improve part of
  the framework itself, not a job application. Also triggered by /improve.
argument-hint: "<section: command, skill, tool or path> [--resume <run>] [--pr]"
disable-model-invocation: true
---

# /improve - Analyze, Roast, Verify, Spec and Build a Framework Improvement

You drive the improvement loop for one section of the framework. The heavy work happens in agents with fresh context; you pass paths between them, present results to the user, and hold the approval gates. Every stage writes its **complete** output through `node tools/improvements.mjs` into one run folder, and every reader reads those files rather than an agent's reply, because a reply is always a summary.

```
improvements/<section>/<timestamp>/
  analysis.{json,md}   improve-analyzer      flows + findings A-NN with file:line quotes
  roast.{json,md}      improve-roaster       web-sourced findings R-NN with URL quotes
  evidence-check.json  writer                mechanical check of every analyzer quote
  verdict.{json,md}    improve-orchestrator  every A/R id judged; proposals P-NN
  spec.{json,md}       improve-spec-writer   items S-NN traced to approved P-NN
  evals.{json,md}      improve-spec-writer   E-NN test files that fail on current code
  build.{json,md}      improve-builder       branch, commit, eval before/after, CI
```

`improvements/` is gitignored: analyzer output can quote personal files. This command never edits framework files in the main checkout; only the builder changes code, inside its own worktree.

Follow these steps in order. At each STOP, wait for the user's reply.

---

## Step 0: Parse input

`$ARGUMENTS` holds the section (e.g. `rank`, `apply Step 5`, `tools/gate_application.py`, `scrape dedup`), optionally `--resume <run>` to continue an existing run folder, and `--pr` to let the builder open a PR on the fork.

Resolve the section to concrete paths (the command file, skills and tools it uses). If the section is ambiguous, ask which one: STOP and wait for the reply.

## Step 1: Create the run

```bash
node tools/improvements.mjs init --section "<section>"
```

Keep the printed `run` path. With `--resume`, skip this and run `node tools/improvements.mjs latest --section "<section>"` (or use the given path), then jump to the first stage whose files are missing (`check --stage research|verdict|spec|build`).

## Step 2: Research and verdict (isolated orchestrator)

Launch one agent of type `improve-orchestrator` (if that type is not loaded yet, use `general-purpose` told to read and follow `.claude/agents/improve-orchestrator.md`) with: `mode: research`, the `run` path, the section and its paths. It launches the analyzer and the roaster, verifies every finding and writes `verdict.json`.

When it returns, confirm the stage yourself:

```bash
node tools/improvements.mjs check --run <run> --stage verdict
```

## Step 3: Present the verdict

Read `<run>/verdict.md` in full and present to the user:

- the precision scores of the analyzer and the roaster, with the orchestrator's notes;
- a table of checks: id, title, verdict (confirmed / partial / refuted / unverifiable);
- every proposal: id, priority, effort, title, problem, change, based-on ids.

STOP — ask which proposals to take into a spec (ids, `all`, or `none`), plus any notes. With `none`, finish here and give the run path.

## Step 4: Spec and evals

Launch `improve-orchestrator` again with `mode: spec`, the `run`, the section, the approved ids and the user's notes. It launches the spec writer, then audits the spec and evals.

Confirm: `node tools/improvements.mjs check --run <run> --stage spec`.

## Step 5: Present the spec

Read `<run>/spec.md` and `<run>/evals.md` in full and present each spec item (goal, files, behavior, acceptance) and each eval (what it asserts, target path, and the `master_run` failure).

STOP — ask whether to build it as is, change something (then repeat Step 4 with the notes), or stop here.

## Step 6: Build (worktree)

Launch one agent of type `improve-builder` (it runs with `isolation: worktree`; if the type is not loaded, use `general-purpose` told to read and follow `.claude/agents/improve-builder.md` and to create a linked worktree with `git worktree add ../<repo>-improve-<slug> -b improve/<slug>` first) with the `run` path and `pr: true` only if the user passed `--pr`.

Confirm: `node tools/improvements.mjs check --run <run> --stage build`, then read `<run>/build.md`.

## Step 7: Report

Present: branch, commit, worktree path, PR URL (if any), each eval `before -> after`, CI results, and every deviation from the spec. If any eval did not pass or CI failed, say so plainly with the output.

**Final step:** run `python3 tools/check_framework_immutable.py --report`; if it lists paths changed or left untracked in the main checkout, tell the user; do not restore or delete them yourself (see `.agents/rules/operator-mode.md`).

Final checklist (quote the output of each):

- [ ] `node tools/improvements.mjs check --run <run> --stage build`
- [ ] the builder's `git rev-parse --git-dir --git-common-dir` showed two different paths
- [ ] no eval file was modified (`eval_modified: false` for all, confirmed by `cmp`)
- [ ] nothing was merged into master and no PR targets upstream
- [ ] `python3 tools/check_framework_immutable.py --report` run last; quote the output
