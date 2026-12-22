#!/usr/bin/env python3
"""Supply-chain guards for the template's riskiest surfaces.

Run from anywhere: python tools/security_guards.py

This repo ships pre-approved Claude Code permissions and CLI code that every
fork user executes. These guards make the dangerous changes LOUD, not
impossible: a PR that intentionally needs one of them must update the
allowlists in this file in the same diff, so the change is explicit and
reviewable rather than buried.

Checks:
1. .claude/settings.json — every permissions.allow entry must be in the exact
   allowlist below. Catches permission widening (e.g. Bash(*), Bash(curl:*)),
   which would auto-approve commands on every fork. The same file's `hooks`
   key is held to an allowlist too: a hook runs automatically when its event
   fires, with no prompt, so it is strictly more dangerous than a pre-approved
   permission. permissions.deny must keep every REQUIRED_DENY_PERMISSIONS entry
   (agents may not edit the user's .claude/settings.local.json).
2. .gitignore — the personal-data ignore rules must all still be present,
   and no un-allowlisted negation (!pattern) may re-include them. Catches
   weakening that would make future users silently commit their tracker,
   profile exports, or application archives.
3. .agents/**/package.json — no npm/bun lifecycle scripts (preinstall,
   install, postinstall, prepare, prepack) and no trustedDependencies.
   Catches code execution smuggled into `bun install`.

Stdlib only. Exit 0 on success, 1 with a failure list otherwise.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
errors: list[str] = []

# The exact permission entries the template ships. A PR that adds or changes
# an entry must add it here too - that is the point: the diff shows both.
ALLOWED_PERMISSIONS = {
    "Skill(job-application-assistant)",
    # Narrowed from the upstream template's blanket Bash(bun run:*), which
    # pre-approved `bun run <any file>`. One entry per shipped portal CLI,
    # matching what each SKILL.md already declares in its allowed-tools.
    # A portal added by /add-portal needs its own entry here and in
    # .claude/settings.json - that review step is the point.
    "Bash(bun run .agents/skills/jobbank-search/cli/src/cli.ts:*)",
    "Bash(bun run .agents/skills/jobdanmark-search/cli/src/cli.ts:*)",
    "Bash(bun run .agents/skills/jobindex-search/cli/src/cli.ts:*)",
    "Bash(bun run .agents/skills/jobnet-search/cli/src/cli.ts:*)",
    "Bash(bun run .agents/skills/linkedin-search/cli/src/cli.ts:*)",
    "Bash(bun run .agents/skills/freehire-search/cli/src/cli.ts:*)",
    "Bash(python salary_lookup.py:*)",
    "Bash(python3 salary_lookup.py:*)",
    "Bash(python tools/rank_state.py:*)",
    "Bash(python3 tools/rank_state.py:*)",
    "Bash(python tools/job_key.py:*)",
    "Bash(python3 tools/job_key.py:*)",
    "Bash(python tools/verify_pdf.py:*)",
    "Bash(python3 tools/verify_pdf.py:*)",
    "Bash(python tools/verify_layout.py:*)",
    "Bash(python3 tools/verify_layout.py:*)",
    # Files sanitized framework issues on the user's fork only (hard-refuses
    # upstream, pins -R). Raw `gh issue` stays behind approval.
    "Bash(python tools/report_issue.py:*)",
    "Bash(python3 tools/report_issue.py:*)",
    "Bash(python tools/sync_agent_skills.py:*)",
    "Bash(python3 tools/sync_agent_skills.py:*)",
    "Bash(python tools/set_mode.py:*)",
    "Bash(python3 tools/set_mode.py:*)",
    "Bash(python tools/check_framework_immutable.py:*)",
    "Bash(python3 tools/check_framework_immutable.py:*)",
    "Bash(python tools/sync_mcp_config.py:*)",
    "Bash(python3 tools/sync_mcp_config.py:*)",
    # Writes/clears the gitignored /apply marker (.agents/state/apply.json)
    # that the Stop hook below reads. No network, no other files.
    "Bash(python tools/apply_state.py:*)",
    "Bash(python3 tools/apply_state.py:*)",
    "Bash(node tools/improvements.mjs:*)",
    "Bash(pdftotext:*)",
    # Portal on/off (tools/portal_toggle.py): writes only the gitignored override
    # .agents/state/portals.json (fixed path, no --repo); `migrate` restores tracked
    # portal SKILL.md files to HEAD. Stdlib, no network.
    "Bash(python tools/portal_toggle.py:*)",
    "Bash(python3 tools/portal_toggle.py:*)",
}

# Deny rules that must stay in .claude/settings.json. `.claude/settings.local.json` holds the
# user's own allow rules; an agent that edits it can pre-approve anything. Claude Code's
# "don't ask again" persistence writes that file itself (not through the Edit tool), so this
# rule does not break it. Edit(...) also covers the Write tool: Claude Code consults only
# Edit/Read path rules for file writes, and ignores a path-scoped Write(...) rule with a
# startup warning (code.claude.com/docs/en/permissions). The guard hook denies the path too.
REQUIRED_DENY_PERMISSIONS = {
    "Edit(/.claude/settings.local.json)",
}

# Personal-data ignore rules that must never disappear from .gitignore.
REQUIRED_IGNORE_RULES = [
    "salary_data.json",
    # Depth-independent: the job-scraper skill resolves `job_scraper/` relative
    # to its own directory, so the state file lands under .claude/skills/... and
    # a repo-rooted rule silently fails to match it.
    "**/job_scraper/seen_jobs.json",
    "**/job_scraper/notion_sync.json",
    "**/job_scraper/*.md",
    "*_BehavioralReport.pdf",
    "linkedin_Profile.pdf",
    "cv/main_*.*",
    "!cv/main_example.tex",
    # ATS text extractions (/apply step 5d) carry the CV's full text.
    "cv/*.txt",
    "cover_letters/cover_*.*",
    # /apply also recognizes the uppercase Cover_* naming variant.
    "cover_letters/Cover_*.*",
    "documents/cv/**",
    "documents/linkedin/**",
    "documents/diplomas/**",
    "documents/references/**",
    "documents/projects/**",
    "documents/applications/**",
    "documents/postings/**",
    # Belt-and-braces, not the primary guard: nothing writes here.
    # /interview's prep packs land under documents/applications/**, above.
    "documents/interview/**",
    "job_search_tracker.csv",
    "gmail_sync/",
    "reports/",
    "upskill/*.md",
    # Depth-independent twin of the rule above. The upskill *skill* resolves
    # `upskill/` relative to its own directory - the same observed behavior
    # the **/job_scraper rules exist for - so reports can land at
    # .claude/skills/upskill/upskill/*.md where the rooted rule cannot see
    # them. `**/upskill/*.md` would also ignore the skill's own SKILL.md
    # (the directory shares the name), so the report-file prefix is pinned.
    "**/upskill/report-*.md",
    # Not personal data but the same failure mode: /add-portal can generate a
    # skill for a portal that only returns usable content through a paid
    # fetching service, and that skill reads an API token from the environment.
    ".env",
    ".env.*",
    # Company research cache (/apply Step 3, /interview Step 2). Referenced
    # from commands, not a skill, so a plain rooted rule is correct here -
    # unlike the **/-prefixed job_scraper/upskill rules above.
    "company_research/*.json",
    # Everything under documents/ is personal source material (/setup reads documents/**/*);
    # only README.md and the .gitkeep skeleton are re-included below.
    "documents/**",
    # User-created portals and templates: machine-local, never committed (/add-portal,
    # /add-template write only here).
    ".agents/skills/local-*/",
    "templates/*/local-*/",
]

# Negation (re-include) rules the template legitimately ships. .gitignore is
# order-sensitive: a later `!pattern` re-includes a path an earlier rule
# excluded, so a rule can be physically present in REQUIRED_IGNORE_RULES yet
# no longer ignored (e.g. adding `!salary_data.json`). Set membership on the
# required rules cannot see that. Any negation outside this allowlist is a
# failure - add an intentional one here in the same PR, exactly as with
# ALLOWED_PERMISSIONS, so the widening is explicit and reviewable.
ALLOWED_IGNORE_NEGATIONS = {
    "!cover_letters/OpenFonts/fonts/**",
    "!cv/main_example.tex",
    "!cover_letters/cover_example.tex",
    "!documents/**/.gitkeep",
    # Re-include directories (so git descends to the .gitkeep skeleton) and the README;
    # every file under documents/ stays ignored by `documents/**`.
    "!documents/**/",
    "!documents/README.md",
}

# Hook commands the template legitimately ships, as "<Event>:<command>" strings.
# Reviewed hooks: the operator-mode framework guard (stdlib Python shipped in this repo,
# only reads the edit target's git status, can only deny a write (file tools and Bash) or ask before
# `linkedin_read.py clear-cooldown --confirm`, never runs network or
# shell commands of its own - see .claude/hooks/guard_framework.py) and the /apply
# quality gate (see its entry's comment below).
#
# A hook is strictly more dangerous than a permissions.allow entry. A permission
# pre-approves something Claude may choose to do; a hook runs unconditionally when
# its event fires, with no prompt and no model decision in between. Cloning a repo
# and opening it is enough. This is the vector the Shai-Hulud worm used in its
# August 2026 wave, planting a SessionStart hook in .claude/settings.json that
# executed on session start:
# https://research.jfrog.com/post/shai-hulud-is-back-august/
ALLOWED_HOOKS: set[str] = {
    'PreToolUse:python3 "$CLAUDE_PROJECT_DIR"/.claude/hooks/guard_framework.py',
    # The /apply quality gate (.claude/hooks/apply_gate_stop.py): stdlib Python that
    # only acts while tools/apply_state.py has marked an /apply run in progress, then
    # runs this repo's tools/gate_application.py and can only keep the agent working
    # (block the stop, capped at 3 per run). No network, no other commands.
    'Stop:python3 "$CLAUDE_PROJECT_DIR"/.claude/hooks/apply_gate_stop.py',
    # Drift backstop after every turn (tools/check_framework_immutable.py --claude-stop):
    # read-only git status and file reads, never blocks the stop, never files an issue,
    # prints only a systemMessage.
    'Stop:python3 "$CLAUDE_PROJECT_DIR"/tools/check_framework_immutable.py --claude-stop',
    # The browser submit guard (tools/submit_guard.py, /apply Step 7, /scrape Step 1d): stdlib
    # Python that reads only its stdin payload, .agents/state/fill.json and
    # .agents/state/linkedin_read.json, updates linkedin_read.json only to consume a granted
    # page or count a scroll (the read-only LinkedIn mode), makes no network call, and can only ask or deny a
    # browser MCP tool call (never allow one).
    'PreToolUse:python3 "$CLAUDE_PROJECT_DIR"/tools/submit_guard.py',
}

# Tools the operator-mode guard (guard_framework.py) must see in .claude/settings.json.
# Without Bash, `echo x > <tracked file>` or `sed -i` in the main checkout bypasses it.
REQUIRED_GUARD_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit", "Bash"}

# Antigravity hooks (.agents/hooks.json), as "<Event>:<command>" strings. Same threat model
# as ALLOWED_HOOKS: Antigravity runs them on every matching event in a workspace that has
# this repo open. Commands run from .agents/ (the directory holding hooks.json).
ALLOWED_ANTIGRAVITY_HOOKS: set[str] = {
    # Operator-mode framework guard (file tools and run_command): can only deny, ask, or
    # force_ask (`linkedin_read.py clear-cooldown --confirm` always needs the human).
    "PreToolUse:python3 ../.claude/hooks/guard_framework.py --antigravity",
    # Submit guard for browser MCP tools (matcher call_mcp_tool|mcp_.*): reads stdin, the fill
    # marker and .agents/state/linkedin_read.json, updates linkedin_read.json only to consume
    # a granted page or count a scroll, answers allow / deny / force_ask, never talks to the network.
    "PreToolUse:python3 ../tools/submit_guard.py --antigravity",
    # /apply quality gate, see ALLOWED_HOOKS above.
    "Stop:python3 ../.claude/hooks/apply_gate_stop.py --antigravity",
    # End-of-session drift + PII report: read-only `git status` and file reads, prints {} and
    # always exits 0 (never files an issue, never keeps the agent running).
    "Stop:python3 ../tools/check_framework_immutable.py --hook",
}
_GROUPED_EVENTS = {"PreToolUse", "PostToolUse"}

FORBIDDEN_SCRIPTS = {"preinstall", "install", "postinstall", "prepare", "prepack"}


def _hook_commands(event: str, entries: object):
    """Yield "<Event>:<command>" for every command a hook event would run.

    Fails closed: any shape this does not recognise yields a marker that cannot
    be in the allowlist, so an unfamiliar hook layout is rejected rather than
    silently skipped.
    """
    unrecognised = f"{event}:<unrecognised hook shape>"
    if not isinstance(entries, list):
        yield unrecognised
        return
    for entry in entries:
        if not isinstance(entry, dict):
            yield unrecognised
            continue
        inner = entry.get("hooks")
        if not isinstance(inner, list):
            yield unrecognised
            continue
        for hook in inner:
            command = hook.get("command") if isinstance(hook, dict) else None
            yield f"{event}:{command}" if isinstance(command, str) else unrecognised


def _antigravity_commands(event: str, entries: object):
    """Like _hook_commands for .agents/hooks.json: tool events are grouped (matcher + hooks),
    the others are flat handler lists. Unknown shapes fail closed."""
    if event in _GROUPED_EVENTS:
        yield from _hook_commands(event, entries)
        return
    unrecognised = f"{event}:<unrecognised hook shape>"
    if not isinstance(entries, list):
        yield unrecognised
        return
    for hook in entries:
        command = hook.get("command") if isinstance(hook, dict) else None
        yield f"{event}:{command}" if isinstance(command, str) else unrecognised


def check_antigravity_hooks() -> None:
    path = ROOT / ".agents" / "hooks.json"
    if not path.exists():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f".agents/hooks.json: unreadable or invalid JSON: {exc}")
        return
    if not isinstance(data, dict):
        errors.append(".agents/hooks.json: top-level JSON value must be an object")
        return
    for name, spec in data.items():
        if not isinstance(spec, dict):
            errors.append(f".agents/hooks.json: hook {name!r} must be an object")
            continue
        for event, entries in spec.items():
            if event == "enabled":
                continue
            for command in _antigravity_commands(str(event), entries):
                if command not in ALLOWED_ANTIGRAVITY_HOOKS:
                    errors.append(
                        f".agents/hooks.json: hook not in the reviewed allowlist: {command!r} "
                        f"(in {name!r}). Antigravity runs it automatically on every matching event. "
                        "If it is intentional, add it to ALLOWED_ANTIGRAVITY_HOOKS in "
                        "tools/security_guards.py in the same PR."
                    )


def check_guard_matcher(groups: object) -> None:
    """Every PreToolUse group running guard_framework.py must match all REQUIRED_GUARD_TOOLS.

    Never raises: malformed shapes are reported by the hook allowlist check above.
    """
    if not isinstance(groups, list):
        return
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
            continue
        runs_guard = any(
            isinstance(h, dict) and isinstance(h.get("command"), str) and "guard_framework.py" in h["command"]
            for h in group["hooks"]
        )
        if not runs_guard:
            continue
        matcher = group.get("matcher")
        covered = set(matcher.split("|")) if isinstance(matcher, str) else set()
        missing = sorted(REQUIRED_GUARD_TOOLS - covered)
        if missing:
            errors.append(
                f".claude/settings.json: the guard_framework.py PreToolUse matcher {matcher!r} misses "
                f"{', '.join(missing)}. The guard must keep covering file tools and shell writes "
                f"(Bash); restore the matcher to include {'|'.join(sorted(REQUIRED_GUARD_TOOLS))}."
            )


def check_permissions() -> None:
    path = ROOT / ".claude" / "settings.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f".claude/settings.json: unreadable or invalid JSON: {exc}")
        return
    if not isinstance(data, dict):
        errors.append(".claude/settings.json: top-level JSON value must be an object")
        return

    # Checked before the permissions shape guards below, so a file that pairs a
    # malformed permissions block with a hook cannot return early and skip this.
    hooks = data.get("hooks", {})
    if hooks:
        if not isinstance(hooks, dict):
            errors.append(".claude/settings.json: hooks must be an object")
        else:
            for event, entries in hooks.items():
                for command in _hook_commands(str(event), entries):
                    if command not in ALLOWED_HOOKS:
                        errors.append(
                            f".claude/settings.json: hook not in the reviewed allowlist: "
                            f"{command!r}. A hook runs automatically when its event fires - it "
                            "is never gated by the permissions prompt, so it executes on every "
                            "fork without the user agreeing to anything. If this hook is "
                            "intentional, add it to ALLOWED_HOOKS in tools/security_guards.py "
                            "in the same PR so the addition is explicit and reviewable."
                        )
            check_guard_matcher(hooks.get("PreToolUse"))

    permissions = data.get("permissions", {})
    if not isinstance(permissions, dict):
        errors.append(".claude/settings.json: permissions must be an object")
        return
    allow = permissions.get("allow", [])
    if not isinstance(allow, list) or not all(isinstance(entry, str) for entry in allow):
        errors.append(".claude/settings.json: permissions.allow must be a list of strings")
        return
    for entry in allow:
        if entry not in ALLOWED_PERMISSIONS:
            errors.append(
                f".claude/settings.json: permission not in the reviewed allowlist: {entry!r}. "
                "Pre-approved permissions run without prompting on every fork. If this entry is "
                "intentional, add it to ALLOWED_PERMISSIONS in tools/security_guards.py in the "
                "same PR so the widening is explicit and reviewable."
            )
    deny = permissions.get("deny", [])
    if not isinstance(deny, list) or not all(isinstance(entry, str) for entry in deny):
        errors.append(".claude/settings.json: permissions.deny must be a list of strings")
    else:
        for entry in sorted(REQUIRED_DENY_PERMISSIONS - set(deny)):
            errors.append(
                f".claude/settings.json: required deny rule missing: {entry!r}. It keeps agents "
                "from widening the user's own permissions; restore it or update "
                "REQUIRED_DENY_PERMISSIONS in tools/security_guards.py in the same PR."
            )
    for entry in ALLOWED_PERMISSIONS - set(allow):
        # Not an error: settings may legitimately drop an entry. But an
        # allowlist entry that no longer exists should be pruned.
        print(f"note: allowlisted permission not present in settings.json: {entry!r}")


def check_gitignore() -> None:
    path = ROOT / ".gitignore"
    try:
        lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    except OSError as exc:
        errors.append(f".gitignore: unreadable: {exc}")
        return
    rules = set(lines)
    for rule in REQUIRED_IGNORE_RULES:
        if rule not in rules:
            errors.append(
                f".gitignore: required personal-data rule missing: {rule!r}. "
                "These rules keep fork users from committing personal data. If the rule moved "
                "or was renamed intentionally, update REQUIRED_IGNORE_RULES in "
                "tools/security_guards.py in the same PR."
            )
    for line in lines:
        if line.startswith("!") and line not in ALLOWED_IGNORE_NEGATIONS:
            errors.append(
                f".gitignore: negation rule not in the reviewed allowlist: {line!r}. "
                "A negation re-includes a path an earlier rule excluded and can silently "
                "re-expose personal data (a required ignore rule stays present but stops "
                "taking effect). If this negation is intentional, add it to "
                "ALLOWED_IGNORE_NEGATIONS in tools/security_guards.py in the same PR."
            )


def check_package_manifests() -> None:
    manifests = [
        p for p in ROOT.glob(".agents/**/package.json") if "node_modules" not in p.parts
    ]
    if not manifests:
        errors.append(".agents: no package.json files found - glob roots are wrong or the tree moved")
    for manifest in manifests:
        relpath = manifest.relative_to(ROOT)
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{relpath}: unreadable or invalid JSON: {exc}")
            continue
        if not isinstance(data, dict):
            errors.append(f"{relpath}: top-level JSON value must be an object")
            continue
        scripts = data.get("scripts", {})
        if not isinstance(scripts, dict):
            errors.append(f"{relpath}: scripts must be an object")
            continue
        bad = FORBIDDEN_SCRIPTS & set(scripts)
        if bad:
            errors.append(
                f"{relpath}: lifecycle script(s) {sorted(bad)} are forbidden - they execute "
                "arbitrary code during `bun install` on every fork user's machine."
            )
        if "trustedDependencies" in data:
            errors.append(
                f"{relpath}: trustedDependencies is forbidden - it re-enables dependency "
                "lifecycle scripts that bun blocks by default."
            )


def main() -> int:
    check_permissions()
    check_antigravity_hooks()
    check_gitignore()
    check_package_manifests()
    if errors:
        print(f"security_guards: {len(errors)} failure(s)")
        for err in errors:
            print(f"  - {err}")
        return 1
    print(
        "security_guards: OK (permissions allowlist, hooks allowlist, gitignore rules, "
        "package manifests)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
