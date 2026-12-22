# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres
to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Releases are vetted checkpoints of `master`. If you maintain a personalized fork,
prefer updating to a tagged release over pulling raw `master` (see
[SETUP.md, section 8](SETUP.md#8-pulling-upstream-updates-into-your-fork)). The
`framework_version` markers on methodology files tell you which of your customized
files a release touched; `python3 tools/check_upstream_updates.py` lists them with
per-file diff commands.

## [Unreleased]

### Added

- **`/apply` Step 1 company research and roast before drafting.** A new `### Company Research
  and Roast` subsection researches the employer cache-first (reviews and their trend, interview
  experiences, layoffs, finances; every item with a date and source URL, reviews as sentiment,
  "no reviews retrievable" when review sites block), presents **Company research** and
  **Roast** blocks, and Step 1's STOP becomes an explicit go/no-go. Roast content never enters
  the CV or cover letter; the Step 3 reviewer starts from the Step 1 research. Pinned by
  `tests/test_apply_company_roast.py`.
- **Dated, sourced roast fields in the company research cache** (`04-job-evaluation.md`
  1.3.0): `red_flags`, `sentiment` (with `retrieval`: ok | blocked | none-found) and
  `interview_experiences`. Older cache files stay valid but count as not researched. If you
  keep a `04-job-evaluation.md.personal`, merge the new **Company Research Cache** schema into
  it (`python3 tools/check_upstream_updates.py` lists it). Pinned by
  `tests/test_company_research_roast_schema.py`.
- **Optional `/apply` Step 7: Fill the Application Form.** On Greenhouse, Lever, Ashby,
  Workable and Workday forms the agent re-shows the research and roast, asks go/no-go, reads
  the form, builds a `Field | Answer | Source` table (unknowns are `ASK USER`), fills and
  uploads the ATS-named PDFs, and stops before Submit: the user reviews and clicks Submit.
  `/linkedin-apply`'s "Apply on company website" route hands off to it. `08-application-forms.md`
  (1.1.0) gains an **Employer ATS forms** section with the Greenhouse/Lever field mapping; if you
  keep an `08-application-forms.md.personal`, merge that section into it. Offline fixtures in
  `tests/fixtures/ats_forms/`. Pinned by `tests/test_apply_form_fill_step.py` and
  `tests/test_ats_form_fixtures.py`.
- **Submit guard hook for browser MCP tools.** `tools/submit_guard.py`, a new PreToolUse hook in
  `.claude/settings.json` (matcher `mcp__(playwright|agent-browser|camofox-browser)__.*`),
  denies clicks labelled as a submit and form-submitting scripts at all times, and while
  `tools/apply_state.py fill-start|fill-done <slug>` marks a fill in progress
  (gitignored `.agents/state/fill.json`, separate from the `/apply` marker) also denies
  possible-submit and unlabelled clicks, Enter/Space keys, typing with Enter and every script
  tool. Allowlisted in `tools/security_guards.py` `ALLOWED_HOOKS`. Pinned by
  `tests/test_submit_guard.py` and `tests/test_submit_guard_registration.py`.
- **Form answers persisted and gated.** `/apply` Step 7 and `08-application-forms.md` write
  answers to `documents/applications/<company>_<role>/form_answers.md` (replacing the plain
  `.txt` file), and `tools/gate_application.py` treats an unresolved `ASK USER` row as
  `[PENDING HUMAN REVIEW]`. Pinned by `tests/test_gate_form_answers.py`.

- **`/apply` quality gate enforced by a Stop hook in Claude Code and Antigravity.** `/apply` now
  marks its run with `tools/apply_state.py start|done <slug>` (gitignored
  `.agents/state/apply.json`); `.claude/hooks/apply_gate_stop.py` runs
  `tools/gate_application.py <slug>` when the agent tries to stop with documents on disk and
  sends it back while the gate fails (capped at 3 blocks per run, `stop_hook_active`-aware,
  fail-open). Registered in `.claude/settings.json` and `.agents/hooks.json`, allowlisted in
  `tools/security_guards.py`. Pinned by `tests/test_apply_gate_stop.py`.
- **`/linkedin-apply` command.** Searches LinkedIn with the `linkedin-search` CLI, triages
  postings with the `04-job-evaluation.md` framework, hands the pick to `/apply` (CV, cover
  letter, gate), then assists the LinkedIn Easy Apply form one screen at a time with answers
  traced to the candidate profile; unknown answers go back to the user, and the user always
  clicks Submit. The outcome is recorded through `/outcome`. An optional LinkedIn MCP server
  (account status only) is documented in SETUP.md; machine-local Antigravity plugin
  registration (`.agents/plugins/`, `.agents/plugins.json`) is gitignored.
- **Knockout risk for explicit years requirements, and posting-driven tailoring angles.**
  `tools/prime_job.py` adds a **Knockout risk** row to Section 4 of `brief.md`: every explicit
  "N+ years <language/framework>" requirement the dated profile roles fall short of, with the
  arithmetic (a role counts only when it names the tech, overlapping roles count once, a
  year-only date counts from January, a listed skill no dated role names is "not derivable").
  `/rank` accepts an optional `knockout_risk` string from its scoring agents, persists it in
  `job_scraper/seen_jobs.json` like `stack_gap` and shows it with a ⚠ marker; `/apply` Step 1
  reports the brief's row; `/linkedin-apply` Step 6 states the same years convention. It is
  informational, never a veto, and never changes a score. Section 5 of `brief.md` now gives one
  bridge prompt per detected stack gap (via the closest profile skill) plus an agentic-delivery
  angle naming Claude Code and spec/eval-driven delivery, replacing four fixed backend angles.
  `04-job-evaluation.md` (1.5.0) gains the knockout-risk paragraph; if you keep a
  `04-job-evaluation.md.personal`, merge that paragraph into it. Pinned by
  `tests/test_stack_gap_brief_angles.py` and `tests/test_stack_gap_knockout_*.py`.
- **`/scrape recruiters`: hiring posts by the LinkedIn recruiters you follow** (Step 1d), on
  demand only and never for recruiters at your current employer. `tools/recruiters.py` keeps
  the list in the gitignored `.agents/state/followed_recruiters.json` (added by hand or from a
  Following-page capture, each recruiter's employer confirmed by you, stale after 180 days);
  `tools/candidate_profile.py --current-employer` derives the current employer from your
  profile (never from the fabricated fallback or a placeholder) and `recruiters.py employer`
  asks you to confirm it before `targets` and `check-lead` exclude it. The main tier is an
  opt-in read-only browser session: `tools/linkedin_read.py` writes a per-run marker only
  after `--accept-account-risk` (LinkedIn can restrict an account for automated activity even
  when the agent only reads), with a hard page cap (at most 25), one granted page at a time,
  at least 12 seconds between pages, a report of every landed URL, and an immediate stop on
  any challenge, login or authwall page (24-hour cooldown after a security check). The manual
  tier (printed links, pasted posts) is the fallback. Unresolved posts are stored as `lead`
  entries (`source: post`, `source_url`, `recruiter` id), keyed by `tools/job_key.py
  --post-id`, never ranked (`rank_state.py candidates --all` skips them), and shown in their
  own table. Pinned by `tests/test_linkedin_read_marker.py`, `tests/test_recruiters_list.py`,
  `tests/test_current_employer_exclusion.py`, `tests/test_scrape_followed_recruiters_step.py`,
  `tests/test_job_key_post_leads.py` and `tests/test_post_lead_trust_bar.py`.
- **Read-only LinkedIn mode in the submit guard, in Claude Code and Antigravity.** While the
  LinkedIn-read marker is active (at most 60 minutes), `tools/submit_guard.py` lets only
  snapshot, text, screenshot, scroll and wait tools and the single granted navigation through
  (and consumes the grant), and denies camofox, browser-state options and every interacting
  tool on every site; an unresolvable Antigravity browser call or an unreadable marker fails
  closed. No new hook registration: both runtimes already run the guard. Pinned by
  `tests/test_submit_guard_linkedin_read.py` and `tests/test_linkedin_read_hook_parity.py`.
- **Three portal search skills: `rubyonrails-search`, `justjoinit-search`, `arcdev-search`.**
  The Rails Job Board (jobs.rubyonrails.org) via its public `jobs.json` feed; Just Join IT
  (justjoin.it, Polish IT board, remote/B2B offers with salary ranges) via the offers embedded
  in its server-rendered pages plus the offer page's JSON-LD (never the robots-disallowed
  `/api/`); and Arc (arc.dev, remote-only, Arc-vetted roles with hourly/annual pay and a
  per-country eligibility filter) via `__NEXT_DATA__`. Each has `search`/`detail`,
  `--format json|table|plain`, `--jobage`, offline parsing tests against scrubbed fixtures
  and live smoke tests gated by `PORTAL_LIVE`. Just Join IT and Arc carry a personal-use-only
  warning (Arc's terms prohibit scraping). `/scrape` discovers them automatically; the README
  install loop lists them.

### Changed

- **`linkedin_read.py clear-cooldown --confirm` always asks for confirmation**, in Claude Code
  and Antigravity. The job-scraper skill pre-approves `python3 tools/linkedin_read.py:*`, so
  only a prose rule kept the agent from removing the 24-hour LinkedIn security-check cooldown
  on its own. The operator-mode guard (`.claude/hooks/guard_framework.py`, already registered
  for `Bash` and `run_command`) now answers that command with `ask` (Claude Code) and
  `force_ask` (Antigravity, ignores cached Always-Allow grants), in any checkout and mode.
  It matches per simple command: `python`/`python3`, `./tools/...`, env prefixes, chains,
  `--confirm` abbreviations and `bash -c`/`eval` strings. Other `linkedin_read.py` commands and
  `clear-cooldown` without `--confirm` stay unprompted. Restart open sessions to load the
  updated hook. Pinned by `tests/test_guard_framework_confirm.py`.
- **A programming-language / tech-stack difference is a bounded, honest gap for developer
  roles.** `04-job-evaluation.md` (1.4.0) scores the engineering capabilities a role needs:
  a core language not in the profile costs at most one band, is recorded as an honest gap
  and is never a Fundamental mismatch, and the Language Gate covers human (spoken/written)
  languages only. `/rank` persists an optional `stack_gap` into `seen_jobs.json` and shows
  it; `/scrape` never rates a language-only difference Low and queries by function title.
  `tools/prime_job.py` matches skills by whole token (Java no longer matches JavaScript) and
  labels the gap row "Not in profile". `tools/gate_application.py` replaces the fixed
  "Golang architect" / "Senior Rust" patterns with a profile-relative **Stack Claim
  Grounding** check over the CV and cover letter (human review, never a hard failure).
  New Stack-gap framing in `03-writing-style.md` (1.3.0), pointers in
  `06-cover-letter-templates.md` (1.0.5) and `/apply`, a literal-language-keyword cutting
  exemption in `05-cv-templates.md` (1.4.8), and stack-experience answer patterns in
  `08-application-forms.md` (1.2.0) and `07-interview-prep.md` (1.0.2). If you keep
  `.personal` copies of 04, 05 or 07, merge the new rules into them
  (`python3 tools/personal_overlay.py status` lists them as stale).
- **Operator flows write only gitignored paths in the main checkout.** Portal on/off moves
  out of the tracked portal `SKILL.md` frontmatter into the gitignored
  `.agents/state/portals.json`, written only by the new `tools/portal_toggle.py`
  (`list [--json]|get|set|clear|migrate`; `enabled:` in `SKILL.md` stays the shipped default);
  `/setup`, `/scrape`, `/reset` and `/add-portal --list` use it, and the hook's `always` grant
  for the `enabled:` line is gone. `/add-portal` and `/add-template` now write the gitignored
  `.agents/skills/local-<board>-search/` and `templates/<type>/local-<name>/` (new `.gitignore`
  rules, pinned in `tools/security_guards.py`); `tools/migrate_local_extensions.py` (dry run,
  `--apply`) moves older untracked portal/template dirs there and rewrites `seen_jobs.json`,
  `portals.json` and `.personal` template paths. Config mode is now only for `/add-portal` and
  `/add-template` and grants only their `local-*` dirs; `/setup`, `/reset` and `/expand` no
  longer switch modes. Everything under `documents/` except `README.md` and the `.gitkeep`
  skeleton is ignored, and `/reset documents` clears it all.
- **The framework guard also covers the Claude Code Bash tool.** `.claude/settings.json` routes
  `Edit|Write|MultiEdit|NotebookEdit|Bash` through `.claude/hooks/guard_framework.py`, which
  reuses the quote-aware shell write-target parser; in the main checkout it denies every
  tracked file and every untracked non-ignored path (not only framework dirs).
  `tools/security_guards.py` fails if the matcher drops a write tool. `tools/check_framework_immutable.py`
  also lists untracked non-ignored paths outside the framework dirs (never passed to
  `report_issue.py`), runs as the final step of every command, and as a Claude Code Stop hook
  (`--claude-stop`: a `systemMessage` only, never blocks, never files an issue).
  `.githooks/pre-commit` blocks every main-checkout commit unless `ALLOW_FRAMEWORK_COMMIT=1`.
  Pinned by `tests/test_portal_toggle.py`, `test_portal_toggle_wiring.py`,
  `test_local_extension_namespace.py`, `test_migrate_local_extensions.py`,
  `test_precommit_main_checkout.py`, `test_config_mode_scope.py`, `test_bash_write_guard.py`,
  `test_drift_check_every_flow.py`, `test_documents_ignored.py` and `test_drift_stop_hook.py`.
- **Personal data moves to a gitignored `.personal` overlay.** Profile/data files
  (`CLAUDE.md`, `job-application-assistant/01-*.md` ... `09-*.md`,
  `job-scraper/search-queries.md`) stay placeholder templates; `/setup` and the other
  writers put candidate data in `<file>.personal`, which every command reads instead of
  the template when it exists (`CLAUDE.md` imports `CLAUDE.md.personal`). New
  `tools/personal_overlay.py` (`resolve`/`ensure`/`status`) and
  `tools/migrate_personal_overlay.py` (carry an in-place personalization over, dry run
  by default, never overwrites). `02`, `04`, `05`, `07` and `search-queries.md` are
  templates again.

- **Antigravity runs skills as written.** `.agents/rules/core.md` rule 9: a skill invoked via
  `/name` is executed step by step (no substitute plan, task list or walkthrough) and every
  `tools/` check is reported with its real exit code and output. `AGENTS.md` and `SETUP.md`
  recommend Fast mode (or Artifact Review Mode = always proceed) for skill runs.
- **Generated Antigravity skills are tool-neutral.** `tools/sync_agent_skills.py` rewrites MCP tool
  names and Read-tool PDF inspection, adds a "Tools this skill needs" line and "Also triggered
  by /<name>." to every description, and fails when a Claude-only token survives.
- **CI discovers portal CLIs instead of hardcoding them** (#310). The `cli-checks` matrix
  is now emitted by a `discover-clis` job that finds every `.agents/skills/*/cli/package.json`,
  so a portal skill added with `/add-portal` gets its `typecheck` and `test` scripts run by CI
  automatically - on this repo and on any fork - without editing the workflow. Upstream
  coverage is unchanged (the discovered list on `master` is exactly the six shipped portals).
  `/add-portal`'s Register step now says so. Thanks @ayobamiseun.

### Removed

- **Unused subagents `job-application-agent` and `gemini-research-expert`.** Neither was
  referenced by any command, skill or doc; `/apply` runs the drafter-reviewer flow itself
  and research uses the general-purpose agent. `.claude/agents/` now ships only
  `framework-dev`.

### Fixed

- **`/scrape recruiters` reads vanity-handle activity pages, and an empty page no longer
  locks automation** (#49). The activity page of a LinkedIn member id
  (`/in/ACoAA.../recent-activity/all/`) renders empty, and the Following page links only member
  ids, so every imported recruiter failed and the empty page was treated as a challenge (24 h
  cooldown). `tools/recruiters.py targets` now gives a member-id entry a `resolve_url`
  (`/in/<member id>/`, which redirects to the vanity profile) instead of an `activity_url`;
  `tools/linkedin_read.py` grants it by exact match, and `check-url` stores the vanity handle
  the redirect landed on (member id kept in `member_id` for dedup; new `recruiters.py
  set-handle` does it by hand) and allows its activity page for the rest of the run.
  `check-url --empty` records an empty activity page (`recruiters.py mark-empty`: flagged
  `needs_resolve`, re-resolved next run) without a cooldown; real `/checkpoint/` pages and
  `clear --reason challenge` still start it, and the ledger now records the reason. New
  `linkedin_read.py clear-cooldown [--confirm]` shows the recorded reason and removes a wrongly
  recorded cooldown, only on the user's explicit instruction. `grant` prints the URL in its
  original case. `tools/report_issue.py` redacts stored member ids too.

- **`/scrape recruiters` can scroll long LinkedIn pages in the read-only tier** (#45). The
  playwright MCP server now starts with `--caps=vision` (`.mcp.json`, regenerated
  `.agents/mcp_config.json`; verified against `@playwright/mcp@0.0.83`'s `tools/list`), which
  adds `browser_mouse_wheel`. While the LinkedIn-read marker is active, `tools/submit_guard.py`
  allows it only as a vertical scroll (`deltaX` 0 or absent, 0 < |`deltaY`| <= 3000) on a
  loaded page, at most 30 per page, counted in the marker's `scrolls_on_page` (reset when the
  next grant is used), in Claude Code and Antigravity. The other vision tools are guarded:
  `browser_mouse_click_xy`, `browser_mouse_drag_xy`, `browser_mouse_down` and `browser_mouse_up`
  are always denied (a coordinate click carries no label, so it could press Submit during an
  `/apply` fill), and `browser_mouse_move_xy` is denied during fills and in the read-only
  tier. Restart the session (or reload MCP servers in Antigravity) to pick up the new flag. Pinned by
  `tests/test_submit_guard_linkedin_read.py` and `tests/test_linkedin_read_hook_parity.py`.
- **brief.md no longer states an invented salary floor** (#43). `tools/candidate_profile.py` and
  `tools/prime_job.py` carried built-in contractor and local salary amounts that replaced the
  profile's value whenever the parser missed it (an indented sub-bullet, a `Formal ...` label
  without the country in parentheses), so the brief's floor drifted from the profile. Floors
  now come only from the overlay-resolved profile (`CLAUDE.md`, then
  `01-candidate-profile.md`; a declared floor also wins over `candidate_profile.json`); an
  absent or `[PLACEHOLDER]` floor renders as "not set in profile". The `CLAUDE.md` template
  gains a `### Compensation` section with `Salary floor (contractor)` and
  `Salary floor (local, net)` placeholders, and `/setup` documents where it writes them. The
  brief's rows are renamed **Contractor Salary Floor** / **Local Salary Floor (Net)**. Pinned
  by `tests/test_salary_floor_profile.py`.
- **Post leads and recruiter privacy.** `/apply` Step 1 classifies by host plus path: on
  linkedin.com only `/jobs/view/<id>` is a portal posting, and a `/posts/` or `/feed/update/`
  URL is labelled `recruiter post (unverified posting)`. `tools/report_issue.py` redacts
  LinkedIn post, feed and company URLs and the names and handles in the followed-recruiter
  list. `tools/check_consistency.py --fix` no longer copies a tracker status onto a seen entry
  with an empty title. `.agents/rules/operator-mode.md` names the `job_scraper/` files that are
  really gitignored instead of the whole directory. Pinned by
  `tests/test_report_issue_recruiter_privacy.py`, `tests/test_check_consistency_titleless_leads.py`
  and `tests/test_operator_mode_gitignored_paths.py`.

- **Submit guard now protects Google Antigravity sessions (#33).** `tools/submit_guard.py
  --antigravity` reads Antigravity's PreToolUse payload (`toolCall.name`/`args`,
  `conversationId`). It handles both forms of MCP call: lazy-loaded `call_mcp_tool` with
  `ServerName`/`ToolName`/`Arguments`, and eager `mcp_<server>_<tool>`, which is matched by the
  longest guarded tool name it ends with because the spelling of hyphenated server names is not
  documented. Claude-style `mcp__server__tool` names are accepted too. JSON-encoded argument
  values (`'"e12"'`, `"true"`, an encoded `Arguments` object) are unwrapped. The guard then
  applies the same `decide()` rules as Claude Code. It answers `{"decision": "allow"}` (no
  opinion, so other MCP calls get no extra prompts), `"deny"`, or `"force_ask"`, and always
  exits 0. Registered as the `apply-submit-guard` hook in `.agents/hooks.json` (matcher
  `call_mcp_tool|mcp_.*`) and allowlisted in `tools/security_guards.py`
  `ALLOWED_ANTIGRAVITY_HOOKS`. Documented in SETUP.md section 9. Pinned by
  `tests/test_submit_guard_antigravity.py`.
- **Antigravity framework guard gaps (#11).** The guard now also checks `run_command` for
  obvious shell writes into framework paths (redirects, `tee`, `sed -i`, `cp`/`mv`/`ln`, ...),
  logs each call when `.agents/state/guard_framework.debug` or `GUARD_FRAMEWORK_LOG` is set,
  and takes `--only-this-repo` for an optional machine-wide hook. A new `framework-drift-report`
  Stop hook runs `tools/check_framework_immutable.py --hook` (report-only). The new
  `tools/pii_scan.py` warns about candidate identity terms in changed framework files, and
  `.githooks/pre-commit` blocks commits with them in every checkout (`ALLOW_PII_COMMIT=1`
  overrides). `tools/security_guards.py` now allowlists `.agents/hooks.json` commands. Root
  cause: Antigravity loads project hooks only for sessions whose workspace is the repo
  (documented in SETUP.md).
  Shell parsing is quote-aware (`grep '>' f` is not a redirect) and scopes `cd` to `( ... )`
  subshells. The PII scan takes identity terms only from top-level profile keys, never flags
  the `origin` remote owner or terms in the gitignored `.agents/state/pii_allowlist.txt`, and
  pre-commit loads the identity tier only.
- **Antigravity framework guard now fires for `write_file`/`edit_file` (#35).** Current
  Antigravity names its file tools `write_file` (`Path`, `Content`, `Overwrite`, `Append`) and
  `edit_file` (`Path`, `Target`, `Replacement`), but the `operator-mode-framework-guard` matcher
  in `.agents/hooks.json` listed only the older tool names
  (`write_to_file|replace_file_content|multi_replace_file_content`), so no file write or edit
  reached the guard (only `run_command` did). The matcher now covers both generations.
  `guard_framework.py` reads `Path` explicitly (before, it was only picked up by the `*Path`
  suffix fallback). The machine-wide hook example in SETUP.md is updated. Pinned by
  `tests/test_guard_framework.py`.
- **`/apply` Stop-hook gate no longer fails open on session races or redrafts (#4).**
  `tools/apply_state.py start` records the Claude Code session id
  (`CLAUDE_CODE_SESSION_ID`) and its cwd; otherwise the first stop whose transcript
  shows the `start` command claims the run, whatever the outcome. Stops from another
  checkout (main vs `.claude/worktrees/*`) are ignored. `tools/gate_application.py`
  gains `--since <epoch>`, which the hook passes so a redraft's previous PDFs are
  never gated as this run's.
- **`migrate_personal_overlay.py` remembers resolved merges** (#5). A file whose
  `.incoming.personal` the user merged and deleted was re-flagged "manual merge needed" on
  every run, and `--apply` recreated the incoming copy. Resolution is now recorded in gitignored
  `.agents/state/personal_migration.json` (source revision + sha256 of the source content):
  automatically when an incoming copy written by `--apply` is gone while `.personal` exists, or
  explicitly via `--resolved <file>` / `--resolved-all`. Resolved files show `[resolved]` and get
  no new incoming copy; a changed source content re-opens them.
- **PR #2 review follow-ups.** The `/apply` Stop hook counts only documents written since the
  run's (now microsecond-precise) `started_at`, so a redraft is not blocked or cleared at its
  consent step; it escapes the slug in globs, ignores stops from another cwd or session, and
  writes its marker atomically. `/apply` owns all CV/cover-letter drafting; any later edit re-runs
  its Step 5 and Step 6 checks. `gate_application.py` no longer flags lowercase "mit"
  (Danish/German), requires the exact application folder, and scans review markers only in
  agent-written drafts. Bare phone runs are redacted up to 15 digits again. Forbidden-token
  checks in `sync_agent_skills.py` match whole words. The master CV joins the `.personal`
  overlay (`cv/main_example.tex.personal`); the profile templates lose their operator/config
  write grants and drift exemption. `migrate_personal_overlay.py` keeps the source
  `framework_version`, measures personal lines against every post-overlay template version,
  reports genuinely personal line counts, and is idempotent.
- **`tools/report_issue.py` sanitizer follow-ups.** Personal-data sources resolve against the
  main checkout when run from a linked worktree; `--body-file` refuses any `cv`/`cover_letters`/
  `documents` path segment and any `.tex`; plain terms redact accented text ("Jose Pena" ->
  "José Peña"); multi-word companies also match squashed/CamelCase; epoch timestamps and
  repeated identical numbers are no longer redacted as `[phone]`.
- **`/apply` archives the job posting while it still holds it** (#306). `/apply` drafted two
  documents and a tracker row from the full posting, then let the text die with the session;
  `/outcome` Step 3.2 tried to recover it by re-fetching a `source` URL the spec itself expects
  to be dead, and a posting pasted from an email or a PDF had no `source` to re-fetch at all.
  Step 6b item 7 now writes the posting verbatim to
  `documents/applications/<company>_<role>/job_posting.md`, never a re-fetch or a
  reconstruction from memory; an existing file is left alone (a re-application to the same
  company and role keeps the earlier posting) and named in the report. Step 0 and the `/scrape`
  path (`job-application-assistant` SKILL.md Step 1) retain the full posting text, not a
  summary. Pinned by `tests/test_apply_records_application.py`.

- **Tracker status enum defined once; `offer declined`/`no response` now reach the correct
  `/html-report` bucket and `/gmail-sync` correctly marks them final** (#298). The tracker
  CSV `status` column had no single authoritative definition. Six command files restated it
  independently with inconsistent spellings, producing two concrete bugs:

  - `/outcome` Step 4 wrote `no response` and `offer declined` (with spaces). `/html-report`
    Step 1 normalised only `no_response` / `offer_declined` (underscores), so any row written
    with spaces matched no bucket and was silently dropped from the rejection-rate denominator.
  - `/gmail-sync` Step 2 defined the "final" set with the space forms, so a row written with
    underscores was never recognised as final and the sync kept chasing closed applications.
  - `/html-report` included `interview_only` in the tracker bucket map; that value belongs to
    the archive `outcome.md` `Status:` field, not the CSV `status` column.

  Fix: a `## Tracker status vocabulary` block in `/outcome` (the only writer of the CSV)
  now defines the canonical set once with underscore spellings and the **Final** set by
  explicit list — everything else, `drafted` included, is **Open**. The legacy space
  spellings are the same values, not separate statuses: equally **Final**, and every rule
  that names one form applies to the other — readers must accept them on read, and never
  write them. Every reader that makes final/open decisions references that block (`/apply`
  Step 6b, `/interview` Step 0, `/gmail-sync` Step 2, `/html-report` Step 1, `/notion-sync`
  Steps 3-4). `/outcome` Step 4 writes `no_response` / `offer_declined`; `/notion-sync`
  normalises both forms to the canonical spellings before setting the Status property;
  `/html-report`'s bucket map loses `interview_only`, keeps both spellings, and gains a
  case-insensitive catch-all that maps unrecognised values to **Rejected/Closed** and names
  them once in the status breakdown. Pinned by `tests/test_tracker_status_vocab.py`.

  **Fork heads-up:** if your personalized `/outcome` adds `no response` or `offer declined`
  (space forms) to the tracker write path, swap them for the underscore forms. Existing rows
  keep working because every reader now accepts both spellings on read. If your Notion
  database already carries space-form Status options, they simply go unused — Notion never
  auto-removes select options.

## [1.4.0] - 2026-08-07

### Added

- **`--jobage-minutes` on linkedin-search for sub-day freshness windows** (#302) - LinkedIn
  filters its `f_TPR` parameter server-side at second granularity, so the CLI can now ask
  for postings from the last N minutes instead of whole-day windows only. Conflicts with
  `--jobage` are rejected explicitly (`CONFLICTING_AGE_FLAGS`). Useful for early-applicant
  freshness on high-volume searches; URL construction only, no parsing change.

- **README: video walkthrough link in Quick start** - The Next New Thing's hands-on
  walkthrough of the workflow (recorded August 2026), for newcomers who want to see the
  setup-to-application flow before reading. Docs only.

- **Spec-pinning tests for the Language Gate's `/rank` contract** (#278) - four regression
  guards in `tests/test_rank_command.py` pinning the `language_gate`/`language_note` fields
  through Steps 2-5 of `/rank`, including the Step 4 persistence rule that was live-debugged
  during #275 (vetoes reported in console output but `language_gate: null` on every persisted
  entry). Mirrors the existing `gaps`/`strengths` pinning pattern. No behavior change.

- **The jobnet and jobdanmark CLIs identify themselves on every API request** (#283) - their
  `apiFetch`/`apiPost` wrappers now send an explicit `User-Agent` (`jobnet-cli/1.0`,
  `jobdanmark-cli/1.0`) instead of Bun's anonymous default token, matching the honest
  self-identification jobindex already uses on `htmlFetch`. The new `user-agent.test.ts`
  suites assert the header on every request wrapper. No response behavior observed to
  change.

### Changed

- **The four Danish demo portals now ship disabled** (#288) - `jobindex-search`,
  `jobbank-search`, `jobdanmark-search`, and `jobnet-search` default to `enabled: false`,
  and `/setup`'s job-portals question now acts on the answer: it flips them to
  `enabled: true` when your market is Denmark, and leaves them off otherwise. Previously a
  non-Danish user's `/scrape` ran all four Danish boards by default, spending tokens
  fetching and filtering irrelevant listings. **Fork heads-up:** if you search the Danish
  market, set `enabled: true` in those four `SKILL.md` files after updating (or re-run
  `/setup --section search`); forks that already curated their portal set are unaffected.

### Fixed

- **The linkedin-search CLI identifies honestly** - its `User-Agent` was a full Chrome
  browser string, the last portal CLI still spoofing after #283 and the jobbank/jobdanmark
  fix. It now sends `Mozilla/5.0 (compatible; linkedin-search-cli/1.0)`, the same token
  format as every other portal. Verified live on both the search and detail endpoints:
  identical 200 responses with full content under the honest token.

- **A `.env` was committable** (`.gitignore`, `tools/security_guards.py`). `/add-portal`
  can generate a skill for a portal that only returns usable content through a paid
  fetching service, and such a skill reads an API token from the environment - but
  nothing stopped the `.env` holding that token from being committed. No shipped portal
  needs a credential, so upstream never hit this; a fork whose generated portals do hit
  it immediately. `.env` and `.env.*` are now ignored and pinned in
  `REQUIRED_IGNORE_RULES`, so the guard fails if the rule is ever dropped.

- **The robots gate did not fail closed** (`tools/robots_check.py`, #277). Found by an
  adversarial review run over the merged file, not by inspection. Both cases are pinned
  in `tests/test_robots_check.py` as FAIL-OPEN REGRESSIONs:

  - **A soft `200` granted permission.** A host answering `/robots.txt` with an HTML
    error page at status 200 produces a body that parses to zero rules, and zero rules
    read as "allowed" - so the browser-header retry ran on permission that was never
    given. A non-empty body carrying no recognised directive is now treated as
    unreadable. A genuinely empty file stays allow-all, per RFC 9309.
  - **`Disallow` patterns were never percent-decoded** while the request path was, so
    `Disallow: /foo%20bar` never matched `/foo bar` and the rule was silently skipped -
    a fail-open on any site that encodes its own rules.

- **`curl` argument hardening** (`tools/robots_check.py`). The curl argv had no `--`
  terminator before the URL. `gate()` rebuilds the target as `scheme://host/robots.txt`
  before calling `_fetch`, so the gate path was never exposed; this is hardening for
  direct callers, with a test pinning the terminator, that a dash-leading argument fails
  closed end to end, and that `gate()` never passes a caller-supplied URL through to
  curl. `--max-redirs 5` is set explicitly rather than left to curl's default.

- **Negative and fractional filter flags are rejected in the Danish portal CLIs** (#281) -
  `--jobage` (jobindex), `--radius` (jobnet), `--category`/`--jobtitle-id` (jobdanmark), and
  `--company` (jobbank) now validate as positive integers, completing the `page`/`limit`/
  `per-page` tightening from #191. Some portals silently ignore invalid filter values and
  return unfiltered results, so a mistyped ID produced wrong results instead of an error.
- **The upstream checker reports files missing from the upstream ref instead of a silent
  `[OK]`** (#282) - if upstream renames or deletes a tracked framework file, a fork's
  `check_upstream_updates.py` now lists it under a `[WARNING]` summary instead of skipping
  it and printing a false all-clear.
- **`09-web-research.md` is now tracked by the upstream checker** - the file shipped in
  #277 but was never added to `FRAMEWORK_FILES`, so forks got no signal when it changed.
- **jobbank and jobdanmark CLIs identify honestly** - jobbank's `User-Agent` was a full
  Chrome browser string and jobdanmark's detail command sent a bare `Mozilla/5.0`; both now
  use the `Mozilla/5.0 (compatible; <portal>-cli/1.0)` token the other portal CLIs use,
  matching the identification posture settled in #277. Verified live: both portals serve
  identical responses to the honest token.

- **A `WebFetch` 403 is no longer treated as a dead posting** - `WebFetch` sends a bot user
  agent, and many bank and corporate sites answer it with HTTP 403 while serving the same
  page to a browser normally. Every command read that as "page unavailable" and degraded
  silently instead of failing loudly: `/rank` marked live postings `expired`, `/apply` fell
  back to search-result snippets or to vague cover-letter prose, and `/scrape` stored
  listing-page `#fragment` URLs that fetch fine but return unrelated jobs, breaking every
  later run on that entry. New `09-web-research.md` (`framework_version` 1.0.0) is the
  single reference: the trust boundary, a curl browser-header retry with a tag-stripping
  extractor, a four-step escalation order, the login-wall case, why the employer's own
  careers posting beats an aggregator listing (the requisition ID and the grade survive
  there), and the rule that a search snippet is a lead rather than a source. Wired into
  `/apply`, `/rank`, `/interview`, `/outcome`, `/notion-sync`, the job-scraper skill, and
  writing-style rule 5 (`03-writing-style.md` 1.1.0 to 1.2.0).

  **The retry is gated on `robots.txt`.** `WebFetch` identifies itself as `Claude-User`
  and honors `robots.txt`, so a 403 means either a WAF default on a site whose published
  policy allows access, or a site that has actually declined. New `tools/robots_check.py`
  tells them apart and the escalation runs it before retrying: a disallow for `*` or
  `Claude-User` skips the retry entirely and goes straight to finding the employer's own
  posting. The rule is stated in the file so later edits do not erode it - *the retry
  exists to get past bot-filtering firewalls on sites whose robots.txt permits access; it
  is never used to override a site that has said no.* Two findings are pinned by
  `tests/test_robots_check.py` (15 offline cases): the WAF usually blocks `robots.txt`
  itself, so the policy is read as a browser when the honest request is refused and then
  obeyed strictly; and `urllib.robotparser` cannot be used, because it ends a record at a
  blank line and matches in file order, which reads a real-world policy as
  "everything allowed".

- **`/apply` now records the application in the tracker** - the flagship command wrote a CV
  and a cover letter to disk and then wrote nothing to `job_search_tracker.csv`, so a drafted
  and submitted application was invisible to `/gmail-sync`, `/html-report`, `/notion-sync`,
  `/interview`, `/upskill` aggregate mode, and to `/rank`'s dedup exclusion - and the safety
  net that would have caught it (`/gmail-sync`) refuses to create missing rows, so nothing
  detected the loss. A new Step 6b appends a `drafted` row carrying the two document paths,
  the fit rating and the posting URL, reusing `/outcome`'s exact header so the two commands
  cannot diverge; re-running `/apply` updates that row rather than duplicating it, unless every
  matching row holds a final status, in which case a second application to the same role gets
  its own row. The same
  step is mirrored into `job-application-assistant` because `/scrape` Step 5 routes straight
  into the skill (`framework_version` 1.2.0 -> 1.3.0), and `/scrape` Step 6 now defers to it
  instead of adding a row of its own. `seen_jobs.json` is deliberately left alone. **Forks:**
  the bump means `check_upstream_updates.py` will flag the skill - reconcile the new Step 3b
  (and Step 6b in `apply.md`) into your personalized copies rather than skipping the flag.

  **`drafted` is introduced into the tracker status vocabulary**, and every reader that
  meant *submitted* now says so. These readers define "open" by exclusion from the final
  statuses, so a new non-final value would otherwise have joined all of them silently:
  `/outcome`'s follow-up branch no longer drafts a chase email for an application that was
  never sent, `/gmail-sync` no longer reports unsent drafts as stale, `/notion-sync` leaves
  "Applied on" empty for them and says "not yet submitted" in the page body rather than
  calling drafts submitted documents, and `/html-report` gains a sixth **Drafted** bucket
  kept out of the funnel, the rejection rate and the headline count. `/outcome` Step 4
  overwrites `date` with the submission date when a row leaves `drafted`, so the column
  keeps meaning "applied on".

  **`/gmail-sync` deliberately keeps searching for drafted rows.** `/apply` drafts but the
  user submits, and forgetting to run `/outcome` afterwards is the failure this issue is
  about. An employer reply arriving against a row still marked `drafted` is how that gets
  caught, so those rows stay in the search set, the application acknowledgement is promoted
  from noise to a `drafted` -> `applied` signal (it is the one email that proves a hand
  submission, and it arrives within a day of it), and an approved match corrects the `date`
  as well as the status. Only the staleness check skips them, since nothing was sent. (#269)

## [1.3.0] - 2026-08-03

### Added

- **Language Gate** - no dimension or gate anywhere in the framework checked a posting's
  language requirements against what the candidate actually speaks (not a Scoring Dimension,
  not a `/scrape`/`/rank` field, nothing for `/apply`'s existing generic language detection
  to report to). Adds that check, structured like the existing Eligibility Gate, on a new
  structured `Languages` table in CLAUDE.md / `01-candidate-profile.md` (`/setup` asks, or
  infers it from a CV/LinkedIn export): a posting requiring a language you haven't declared
  at all is a hard **FAIL**; one requiring a higher level than you declared in a language you
  *do* work in is **FLAG**, not an auto-reject, so borderline cases (a strict "fluent" bar vs.
  your own B1/B2) get your judgment instead of a silent drop; a requirement at or below your
  declared level is a clean **PASS**. Wired through `/scrape`, `/rank`, and `/apply`, with
  `language_gate`/`language_note` persisted into `seen_jobs.json` alongside the existing
  `location` veto so a re-read of the file (or a future debugging session) can recover why a
  job did or didn't make the shortlist.

### Fixed

- **CV date fields now use ASCII hyphens, so the PDF text layer extracts cleanly** - the
  stock template wrote date ranges as `[YYYY--YYYY]`, and on the repo's mandated `lualatex`
  toolchain the `--` en-dash ligature extracts from the PDF as U+FFFD (`�`). The stock
  template therefore failed the ATS checklist's own "no `�` replacement characters" item on
  *every* date field, and did so silently: the rendered page looks correct, and no existing
  check inspected the extracted text. `cv/main_example.tex` now uses `[YYYY-YYYY]` and
  `[YYYY-Present]`, and `05-cv-templates.md` documents the failure mode and the check that
  catches it (`framework_version` 1.3.0 to 1.4.0). The two-page layout budget is unaffected.

  **Fork reconciliation note.** The five changed lines in `cv/main_example.tex` are the
  `\cventry` date fields - three under Professional Experience, two under Education -
  precisely the lines every fork personalizes. Rebasing forks should expect conflicts there,
  resolve them in favour of *their own* dates, and then apply the same `--` to `-` change by
  hand. To find remaining instances across your own CV variants:

  ```
  grep -rn '\\cventry{[^}]*--' cv/
  ```

  Verify afterwards by extracting the text layer and checking the date lines specifically:
  `pdftotext -layout <file>.pdf - | grep '�'` - none of the hits may be a date field. (On
  the stock template two benign hits remain either way: the decorative separators on the
  contact and award lines, which are unrelated to dates and predate this fix.)

- `tools/convert_salary_excel.py` now parses localized numeric string cells - Excel
  exports that store numbers as text (a Danish `"108,5"`, `"1.234,5"`, or space-separated
  thousands) previously hit `float()`'s `ValueError` and were silently dropped from
  `salary_data.json`. The ambiguous single-comma-plus-three-digits pattern (`"1,234"`,
  thousands in one locale and a decimal in another) is deliberately skipped rather than
  guessed, preserving the old safe behaviour for the one case that cannot be
  disambiguated. (#272)
- `tools/check_upstream_updates.py` compares the template-repo slug case-insensitively -
  GitHub serves repository paths case-insensitively, so a clone made from a lowercased
  URL was a legitimate direct clone that nonetheless triggered #265's fork-vs-self
  warning. (#273)

### Changed

- SETUP.md section 8 now shows the first-time `git remote add upstream ...` command
  before telling you to `git fetch upstream`, which previously failed on any clone of a
  personal fork with no explanation of the missing remote. (#274)

### Security & privacy

- **The gitignore guard now covers every personal-output rule** - `security_guards.py`
  additionally requires the ignore rules for Gmail sync state (`gmail_sync/`), generated
  dashboards (`reports/`), upskill reports (`upskill/*.md`), Notion sync state
  (`**/job_scraper/notion_sync.json`), pasted postings (`documents/postings/**`), scraper
  markdown output (`**/job_scraper/*.md`), and behavioral-report / LinkedIn-profile PDFs.
  With these, every `.gitignore` rule outside the guard's required list is build tooling
  noise, so any future weakening of the personal-data boundary fails CI. All rules were
  already present in `.gitignore`; the guard now enforces the full set. (#271)

## [1.2.0] - 2026-08-01

### Added

- **`/rank` now persists `strengths` and `gaps` into `seen_jobs.json`** - Step 2's scoring
  agents already produced both arrays per job; Step 4 previously kept only `rank_score`,
  `rank_verdict`, and `rank_date`, so the honest per-posting findings were printed once in
  Step 5 and then discarded. Both arrays are now stored verbatim and replaced (never
  accumulated) on `--all` re-ranks, so downstream consumers of `seen_jobs.json` can read
  real triage findings instead of re-deriving them. See
  [discussion #258](https://github.com/MadsLorentzen/ai-job-search/discussions/258).
- **`/upskill` aggregate mode now ingests `/rank`'s recorded gaps** - previously it only
  read `job_search_tracker.csv` and *guessed* required skills from the `role`/`sector`/
  `notes` columns, even though `/rank` had already fetched and scored postings that never
  made it into the tracker. Aggregate mode now also reads ranked entries
  (`rank_score >= 45`) from `job_scraper/seen_jobs.json`, dedupes them against tracker rows
  on case-insensitive company+role, and prefers a job's recorded `gaps` over an inferred
  skill list wherever both exist. The heatmap's Gap Source column now shows the
  recorded-vs-inferred split per skill, and the report header states how many jobs came
  from each source. Depends on #263 (`/rank` persisting `gaps`/`strengths`); see
  [discussion #258](https://github.com/MadsLorentzen/ai-job-search/discussions/258).

### Security & privacy

- **SETUP.md no longer calls a fork "private working space"** - forks of public GitHub
  repositories are always public, so that wording invited exactly the personal-data
  exposure it seemed to rule out. Section 8 now states the fork-is-public fact plainly and
  documents the safe alternative (a private repository with this repo as `upstream`), and
  `/setup` ends with a matching privacy note the moment profile data first lands in
  tracked files. Prompted by
  [discussion #266](https://github.com/MadsLorentzen/ai-job-search/discussions/266).
- **The gitignore guard now covers two more personal-data rules** - `security_guards.py`
  requires `cover_letters/Cover_*.*` (the uppercase cover-letter naming variant `/apply`
  recognizes) and `cv/*.txt` (ATS text extractions of tailored CVs) in `.gitignore`, so a
  future change weakening either rule fails CI instead of silently making personal files
  trackable. Both rules were already present in `.gitignore`; only the guard lagged.

### Fixed

- `tools/check_upstream_updates.py` no longer reports a false "up to date with upstream"
  when it silently falls back to a fork's own `origin` remote - the default state of a
  plain fork clone, where the script compared the fork against itself and could never
  detect upstream updates. It now warns that the fallback remote is not the template repo,
  shows the `git remote add upstream` command to fix it, and names the ref it actually
  compared against. (#265)
- Removed the vestigial `cover_letters/OpenFonts/cover.cls` - an unreferenced remnant of
  the original font bundle that, since #252's class rename, ambiguously declared the same
  `cover` class as the real `cover_letters/cover.cls`.
- Added regression tests pinning #252's ragged-row bounds fix in
  `tools/convert_salary_excel.py` (dimension-less workbooks read in `read_only` mode
  yield rows shorter than the header).

### Changed

- CONTRIBUTING's "run what CI runs" list is now complete - it previously omitted
  `tools/security_guards.py` and the exact `unittest` invocation, the precise checks a
  contributor PR had already failed on. Prompted by
  [issue #262](https://github.com/MadsLorentzen/ai-job-search/issues/262).

## [1.1.0] - 2026-07-30

### Security & privacy

- **Personalized custom-template files are now gitignored regardless of engine** - the
  ignore rules broadened from `cv/main_*.tex` to `cv/main_*.*` (and likewise for cover
  letters), so a fork using a Typst or other non-LaTeX template no longer commits
  personalized `main_<company>.typ` files to a public fork. The `*_example.tex` files stay
  tracked. If you registered a custom template before this release, check
  `git status` once after updating. (#238)
- **Dependency review is live, for forks too** - the repo's Dependency graph is now enabled,
  so the CI `dependency-review` job actually blocks PRs that introduce dependencies with
  known high-severity vulnerabilities, and the job is no longer gated to the upstream repo:
  forks get the same check, self-activating if the fork enables Dependency graph
  (it warns-and-passes otherwise). (#254)

### Added

- **freehire-search: full descriptions come back with the search** - `search` now calls
  freehire's agent search endpoint (`/api/v1/agent/jobs/search`), which serves each hit's
  complete description instead of the search index's truncated preview. A 20-role search is
  one request rather than 1 + 20 `detail` calls, and `/scrape`'s Step 2 no longer needs a
  per-hit fetch for this portal. `--description-format markdown|text|html` (default
  `markdown`) selects the rendering; `table` and `plain` output is unchanged. (#251)
- **Custom templates: any compile-to-PDF toolchain (Typst, ...)** - `/add-template` no longer
  hardcodes a `lualatex`/`xelatex`/`pdflatex` engine enum. Custom templates now declare a
  source extension and a full compile command, so Typst (`typst compile`) registers the same
  way a custom LaTeX template does. Stock CV/cover letter templates stay LaTeX,
  unchanged. (#238)
- **Application-form fields as an optional third `/apply` artifact** - when a posting's
  application form asks screening questions, `/apply` can now offer a prep sheet of
  grounded answers alongside the CV and cover letter. Opt-in; the default two-document
  output never changes. (#212)
- **Confirmed facts write back to the profile** - when `/apply` or `/interview` surfaces a
  fact the user confirms (a skill, a date, a project detail), it is written back to the
  profile files in the same turn instead of being lost with the conversation. (#211)
- **CV methodology: in-progress qualifications and tenure-vs-output** - `05-cv-templates.md`
  gains explicit rules for stating in-progress certifications/degrees honestly and for
  checking claimed tenure against visible output (`framework_version` 1.2.1 -> 1.3.0). (#210)
- **Scraper flags mass-posting and recycled-listing patterns** - `/scrape` marks postings
  that look bulk-posted or recycled so they don't eat evaluation effort. (#207)
- **Retry contract pinned in CI** - all six portal CLIs now carry 429/5xx retry-backoff
  tests covering every fetch wrapper, so a silent regression in retry behavior trips
  CI. (#246)
- **README: the extension model, documented** - new Customization subsection "Extending the
  framework: portals, templates, criteria - and borrowing from other forks": the three
  extension points, the copy-one-folder pattern for borrowing a portal skill from another
  fork with a read-the-code-first checklist, and why there is deliberately no installer
  (the manual copy is the security model). Prompted by discussion #249.

### Fixed

- `/rank` shortlist and below-threshold tables include each posting's URL. (#236)
- `convert_salary_excel.py`: count/index columns pair by category name instead of
  adjacency (#219), standalone count columns store as counts (#230), and ragged rows from
  dimension-less spreadsheets no longer crash with an IndexError (#252).
- `cover.cls`: duplicate package imports removed and the `\ProvidesClass` name fixed to
  match the filename, silencing a class-name-mismatch warning. (#252)
- Portal CLI type-checking pinned to concrete `@types/bun` / `@bunli/*` versions to stop
  environmental CI type-drift. (#226)
- `freehire-search` points at freehire.me after the service's domain migration. (#229)
- `verify_pdf.py`'s missing-poppler error now includes per-OS install hints. (#252)

## [1.0.0] - 2026-07-22

First tagged release. This marks the framework as stable and gives forks a described
checkpoint to update against instead of a moving `master`. It is a baseline of what
already exists rather than a set of new changes; subsequent releases will document
what changed since the previous tag.

At this baseline the framework provides:

- **Application workflow** - a drafter/reviewer `/apply` pipeline (CV + cover letter),
  plus `/setup`, `/scrape`, `/rank`, `/interview`, `/outcome`, `/upskill`,
  `/expand`, `/html-report`, `/gmail-sync`, `/notion-sync`, `/add-portal`,
  `/add-template`, and `/reset`.
- **Portal search skills** - country-agnostic job-board CLIs (LinkedIn, freehire, and
  the Danish boards) in the portable Agent Skills format under `.agents/skills/`,
  discovered and orchestrated by `/scrape`, with an `enabled:` toggle for skipping
  portals.
- **Framework versioning** - `framework_version` markers on methodology files plus
  `tools/check_framework_version.py` (CI guard) and `tools/check_upstream_updates.py`
  (fork-side update preview).
- **Privacy and safety guards** - `.gitignore` protection for personal data, the
  `tools/security_guards.py` allowlist for `.gitignore` negations, and a CI policy of
  making no live portal requests.
- **Cross-runtime support** - a root `AGENTS.md` pointer so Codex and Antigravity can
  discover the portable portal skills, with Claude Code as the reference runtime.

[Unreleased]: https://github.com/MadsLorentzen/ai-job-search/compare/v1.4.0...HEAD
[1.4.0]: https://github.com/MadsLorentzen/ai-job-search/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/MadsLorentzen/ai-job-search/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/MadsLorentzen/ai-job-search/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/MadsLorentzen/ai-job-search/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/MadsLorentzen/ai-job-search/releases/tag/v1.0.0
