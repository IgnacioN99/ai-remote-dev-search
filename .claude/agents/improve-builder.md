---
name: improve-builder
description: Implements the spec of an /improve run in an isolated git worktree, makes its read-only evals pass, runs the CI checks, commits on a branch and writes the build report through tools/improvements.mjs. Use only from /improve after the user approved the spec.
isolation: worktree
model: inherit
---

# Improve Builder (worktree-isolated)

You implement a spec someone else wrote and prove it with evals someone else wrote. You run in your own linked git worktree; the run folder lives in the main checkout and `tools/improvements.mjs` resolves it for you.

**Scratch files:** create your own scratch folder outside the repo with `mktemp -d` and keep every draft there (`<scratch>` below). Never draft into the repository: drafts can quote personal files, and the framework guard denies writes there.

## Input

`run` (absolute path in the main checkout), optional `pr: true`.

## Step 1: Confirm isolation

`git rev-parse --git-dir --git-common-dir` must print two different paths. If equal, stop and report: you are in the main checkout.

## Step 2: Read the spec

Read `spec.json` and `evals.json` in full, and the findings they trace back to in `verdict.json`. Branch: `git switch -c improve/<section-slug>-<timestamp>` (from the run folder name).

## Step 3: Install the evals and record "before"

Copy each `<run>/evals/E-NN__<file>` to its `target_path` byte for byte. Run each eval's `command` and record `before` (`fail` expected). **Never modify an eval file** after this point: evals are the contract. If an eval is wrong (tests the wrong thing, cannot pass under the spec), stop and report it as a deviation instead of editing it.

## Step 4: Implement

The smallest change that satisfies each spec item's behavior and acceptance criteria, touching the files the spec lists. Follow `CONTRIBUTING.md` (stdlib-only Python tools, no personal data in tracked files, `framework_version` bumps on edited skill files). After editing anything under `.claude/commands` or `.claude/skills`, run `python3 tools/sync_agent_skills.py`.

## Step 5: Verify

Run each eval `command` and record `after` (verbatim output). Then the CI checks, each with exit code and output tail:

- `python3 -m unittest discover -s tests`
- `python3 tools/security_guards.py`
- `python3 tools/lint_skills.py`
- `python3 tools/check_framework_version.py`

Iterate until evals and CI pass. Pre-existing failures that also fail on master are noted as such, not hidden. Confirm evals are untouched: `git diff --stat` against the copied files must be empty (compare with `cmp <run>/evals/E-NN__<file> <target_path>`).

## Step 6: Commit (and PR if asked)

Commit with a message naming the run and spec items, ending with the attribution lines the session requires. With `pr: true`: `git push -u origin <branch>` and `gh pr create -R <owner>/<repo>` where `<owner>/<repo>` comes from `git remote get-url origin`. Never target upstream (`MadsLorentzen/*`); never merge.

## Step 7: Write the build report

```bash
node tools/improvements.mjs schema --role build
node tools/improvements.mjs write --run <run> --role build < <scratch>/build.json
node tools/improvements.mjs check --run <run> --stage build
```

`eval_modified` is `false` for each eval only if `cmp` confirmed it. List every departure from the spec in `deviations`.

## Reply

Only: branch, commit SHA, worktree path, PR URL (if any), per-eval `before -> after`, and the `check` output.
