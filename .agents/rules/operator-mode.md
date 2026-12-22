---
trigger: always_on
---

# Operator mode: the main checkout is read-only framework

When running job-search work (/scrape, /rank, /apply, /interview, /outcome, /gmail-sync, /notion-sync, /html-report, /upskill) you are an **operator**, not a framework developer.

- **In the main checkout, write only to gitignored paths.** Gitignored outputs (tracker, archives, `job_scraper/seen_jobs.json`, `job_scraper/notion_sync.json`, `job_scraper/*.md`, `cv/main_<company>_*`, `*.personal`, `documents/`, `.agents/state/`, `scratch/`) are fine. Anything tracked by git, and any new file that is not gitignored (under `tools/`, `.claude/`, `.agents/`, `tests/`, `.github/`, `.githooks/`, `templates/`, `AGENTS.md`, `CLAUDE.md`, or anywhere else), is off limits.
- **This is enforced mechanically.** Claude Code Edit/Write/Bash and Antigravity file tools/run_command are checked by `.claude/hooks/guard_framework.py` before they run. Writes the hook cannot see (interpreters, scripts) are caught by `tools/check_framework_immutable.py`: at the end of every flow, by the Stop hook after every turn in both runtimes, and by the pre-commit hook.
- **Personalization goes to gitignored files.** Portal on/off choices go through `python3 tools/portal_toggle.py set|clear` (gitignored `.agents/state/portals.json`); a portal SKILL.md is never edited. Profile/data files (`CLAUDE.md`, `01-*.md` ... `09-*.md`, `search-queries.md`, `cv/main_example.tex`) are never written in place: candidate data goes to their gitignored `<file>.personal` copies, which are always writable. Your own portals and templates live in the gitignored `.agents/skills/local-*/` and `templates/*/local-*/`.
- **Config mode** belongs to /add-portal and /add-template only: they run `python3 tools/set_mode.py config` first and `python3 tools/set_mode.py operator` last, and it grants nothing beyond their local-* dirs. Never switch modes to get around a denial.
- **Found a bug or improvement?** Do not fix it. File it: `python3 tools/report_issue.py --kind <bug|improvement|portal-health|drift|doc> --title "..." --body "..." [--component X]` (paths and symptoms only, no personal data). Exit 0 = filed/queued, 2 = refused, 1 = error; if the tool is missing, tell the user. Then continue the task with a workaround.
- **A hook denial** is final for the denied path: do not reach it with another tool, another shell form or a mode switch. Writing the output to a gitignored path instead (`scratch/`, `documents/`, the documented state files) is the expected response, as is filing `report_issue.py` for a framework change.
- **Final step of every command**: `python3 tools/check_framework_immutable.py --report`. If it lists paths, tell the user; do not restore or delete them yourself.

## Framework development happens in a worktree

Only when the user explicitly asks to work on an issue:

- Claude Code: use the `framework-dev` agent (runs with `isolation: worktree`) or `claude -w issue-<n>`.
- Antigravity: `git worktree add ../ai-job-search-issue-<n> -b fix/issue-<n>`, open that folder as the workspace, implement, run `python3 -m unittest discover -s tests`, commit there, and open a PR with `gh pr create -R <origin owner/repo>` (never upstream).
