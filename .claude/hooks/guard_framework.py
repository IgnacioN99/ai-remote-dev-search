#!/usr/bin/env python3
"""PreToolUse guard: in the MAIN checkout, agents write only to gitignored paths.

Claude Code (.claude/settings.json, matcher Edit|Write|MultiEdit|NotebookEdit|Bash):
  stdin  {"tool_name", "tool_input": {"file_path"|"notebook_path", ...}, "cwd", ...}
  Bash   {"tool_name": "Bash", "tool_input": {"command", "description"}, "cwd", ...}: the
         command goes through the same shell write-target parser as Antigravity's
         run_command (below); each obvious target is decided like a file-tool path.
  deny   stdout {"hookSpecificOutput": {"hookEventName": "PreToolUse",
               "permissionDecision": "deny", "permissionDecisionReason": "..."}}, exit 0
  ask    same shape with "ask" (confirm-only commands, below)
  other  no output, exit 0 (the normal permission flow decides)

Google Antigravity (.agents/hooks.json, `--antigravity`, matcher
write_file|edit_file|write_to_file|replace_file_content|multi_replace_file_content):
  stdin  {"toolCall": {"name", "args": {"Path"|"TargetFile", ...}}, "workspacePaths": [...], ...}
         current tools: write_file {Path, Content, Overwrite, Append} and edit_file {Path,
         Target, Replacement} (https://antigravity.google/docs/hooks); older versions used
         write_to_file / replace_file_content / multi_replace_file_content {TargetFile, ...}.
         (arg values may arrive JSON-encoded, e.g. '"/path"')
  stdout {"decision": "deny"|"ask"|"force_ask", "reason": "..."}; ALWAYS exit 0. "ask" is the
         neutral answer: it keeps Antigravity's own permission flow (and its Always-Allow
         cache); "force_ask" only for the confirm-only commands below.

Antigravity shell commands (matcher run_command, same `--antigravity` command):
  stdin  {"toolCall": {"name": "run_command", "args": {"CommandLine", "Cwd", ...}}, ...}
  The command line is tokenized (quote-aware: quoted '>' is text, not a redirect; a `( )`
  subshell scopes its `cd`) and only OBVIOUS write targets are checked with the
  same decision rules: output redirections (> >> &> >|), tee, sed -i / perl -i, cp/mv/install/ln
  destinations, touch/truncate, dd of=. Anything it cannot see (python -c, scripts, heredocs
  fed to an interpreter, variables, installers) stays "ask"; check_framework_immutable.py is
  the backstop. Deliberately conservative: a parse error never denies.

Debug log (to confirm the IDE really runs the hook): set GUARD_FRAMEWORK_LOG=<file> (or =1),
or create .agents/state/guard_framework.debug in the repo. One JSON line per call (time,
runtime, tool, target paths, decision, workspace) goes to that file or to
.agents/state/guard_framework.log (gitignored); never file contents. Capped at 1 MB.

`--only-this-repo` (for a machine-wide ~/.gemini/config/hooks.json, see SETUP.md): targets
outside the repository that holds this script get the neutral answer, so other projects
are never affected.

Decision (tools/framework_paths.py holds the shared rules):
  target inside a git dir (.git/config, .git/hooks/*, ...)  -> denied (any checkout)
  .claude/settings.local.json (user's own permissions)     -> denied (any checkout)
  target outside any git repo, or inside a LINKED worktree  -> allowed (dev work happens there)
  .agents/state/mode itself                                 -> denied (use tools/set_mode.py)
  main checkout, untracked AND gitignored path              -> allowed (user data / outputs)
  personalization path allowed in the current mode          -> allowed (config: local-* only)
  any other path: tracked, or untracked and not ignored,
  anywhere in the checkout                                  -> denied ("only gitignored paths are
                                                               writable"), pointing to
                                                               report_issue.py / a worktree

Fails open (logs to stderr) on internal errors and unparseable shell commands, never on a
clear deny.

Commands that ALWAYS need the human (any checkout, any mode, Bash and run_command):
  `linkedin_read.py clear-cooldown --confirm` removes the 24-hour LinkedIn security-check
  cooldown; only the user may decide that a cooldown was wrong. The job-scraper skill's
  allowed-tools pre-approves `python3 tools/linkedin_read.py:*`, so this hook forces a prompt:
  Claude Code gets permissionDecision "ask"; Antigravity gets "force_ask" (not the neutral
  "ask", which honours a cached Always-Allow grant; same choice as tools/submit_guard.py).
  Matched per simple command after quote-aware tokenizing, so chains (&&, ;, |), env
  prefixes, python/python3/./tools/ forms, extra spaces, `--confirm` anywhere after the
  subcommand and argparse abbreviations (--conf, --c) are caught; `bash -c '...'` / eval
  strings are scanned too. `clear-cooldown` without --confirm (read-only) and every other
  subcommand pass unprompted, as do mentions in echo/grep/git/gh text. An unparseable command
  that mentions all three words asks. A deny from the write rules above still wins.
"""

from __future__ import annotations

import datetime
import glob
import json
import os
import re
import sys
from pathlib import Path

HOOK_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(HOOK_ROOT / "tools"))

LOCAL_SETTINGS = ".claude/settings.local.json"
PORTAL_SKILL = re.compile(r"^\.agents/skills/[^/]+/SKILL\.md$")
# "Path" is the current write_file/edit_file key; "TargetFile" the legacy one (#35).
ANTIGRAVITY_FILE_KEYS = ("Path", "TargetFile", "targetFile", "AbsolutePath", "FilePath", "file_path", "path")


def _decode(value, depth: int = 3):
    """Antigravity may JSON-encode argument values ('"/x"', 'true', '[...]'). Unwrap them."""
    for _ in range(depth):
        if not isinstance(value, str):
            return value
        s = value.strip()
        if not s or s[0] not in "\"[{":
            return value
        try:
            value = json.loads(s)
        except ValueError:
            return value
    return value


def _apply(old: str, target: str, replacement: str, replace_all: bool = False) -> str | None:
    if not target or target not in old:
        return None
    return old.replace(target, replacement) if replace_all else old.replace(target, replacement, 1)


def parse_claude(payload: dict) -> tuple[str | None, str, object]:
    ti = payload.get("tool_input") or {}
    if not isinstance(ti, dict):
        ti = {}
    path = ti.get("file_path") or ti.get("notebook_path")
    return path, payload.get("cwd") or os.getcwd(), (payload.get("tool_name"), ti)


def parse_antigravity(payload: dict) -> tuple[str | None, str, object]:
    call = payload.get("toolCall")
    if not isinstance(call, dict):
        call = {}
    args = _decode(call.get("args")) or {}
    if not isinstance(args, dict):
        args = {}
    args = {k: _decode(v) for k, v in args.items()}
    path = next((args[k] for k in ANTIGRAVITY_FILE_KEYS if isinstance(args.get(k), str) and args[k]), None)
    if path is None:
        path = next(
            (v for k, v in args.items() if isinstance(v, str) and v and (k.endswith("File") or k.endswith("Path"))),
            None,
        )
    ws = payload.get("workspacePaths") or []
    base = ws[0] if ws and isinstance(ws[0], str) else os.getcwd()
    return path, base, (call.get("name"), args)


# --- run_command: obvious shell write targets ------------------------------------------

SHELL_TOOLS = ("run_command",)
_PUNCT = ";&|<>()\n"
_OPS = re.compile(r"&>>?|>\||>>?&?|<<<|<<-?|<>|<&?|&&|\|\||\|&?|;;?|&|[()\n]")
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][\w.-]*)\1")
_WRAPPERS = {"sudo", "env", "command", "nohup", "time", "exec", "builtin", "nice", "stdbuf"}
_GLOB_CHARS = set("*?[")


def _strip_heredocs(text: str) -> str:
    """Drop heredoc bodies (their lines are data, not commands); keep the opening line."""
    lines, out, i = text.split("\n"), [], 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        for m in _HEREDOC.finditer(line):
            while i < len(lines) and lines[i].strip() != m.group(2):
                i += 1
            i += 1
    return "\n".join(out)


class _Op(str):
    """An unquoted shell operator. Quoted text ('>' or "<|>") is a plain word, never an _Op."""


def _tokens(text: str) -> list[str]:
    """Shell words (str) and unquoted operators (_Op). Quote-aware: an operator character inside
    '...' or "..." or after a backslash belongs to the word. Raises ValueError on unbalanced
    quotes."""
    text = _strip_heredocs(text.replace("\\\n", " "))
    out: list[str] = []
    word: list[str] = []
    in_word = False
    i, n = 0, len(text)

    def end_word():
        nonlocal word, in_word
        if in_word:
            out.append("".join(word))
        word, in_word = [], False

    while i < n:
        ch = text[i]
        if ch in " \t\r":
            end_word()
            i += 1
        elif ch == "#" and not in_word:
            while i < n and text[i] != "\n":
                i += 1
        elif ch == "\\":
            in_word = True
            if i + 1 < n:
                word.append(text[i + 1])
            i += 2
        elif ch == "'":
            j = text.find("'", i + 1)
            if j < 0:
                raise ValueError("No closing quotation")
            word.append(text[i + 1:j])
            in_word = True
            i = j + 1
        elif ch == '"':
            in_word = True
            i += 1
            while True:
                if i >= n:
                    raise ValueError("No closing quotation")
                c = text[i]
                if c == '"':
                    i += 1
                    break
                if c == "\\" and i + 1 < n and text[i + 1] in '"\\$`\n':
                    word.append(text[i + 1])
                    i += 2
                    continue
                word.append(c)
                i += 1
        elif ch in _PUNCT:
            end_word()
            j = i
            while j < n and text[j] in _PUNCT:
                j += 1
            run = text[i:j]
            out.extend(_Op(o) for o in (_OPS.findall(run) or [run]))
            i = j
        else:
            word.append(ch)
            in_word = True
            i += 1
    end_word()
    return out


def _is_op(tok: str) -> bool:
    return isinstance(tok, _Op)


def _positional(args: list[str], takes_value: tuple[str, ...] = ()) -> list[str]:
    """Non-option arguments; options listed in `takes_value` consume the next word."""
    out, skip, ended = [], False, False
    for a in args:
        if skip:
            skip = False
            continue
        if ended or not a.startswith("-") or a == "-":
            out.append(a)
        elif a == "--":
            ended = True
        elif a in takes_value:
            skip = True
    return out


def _option_value(args: list[str], short: str, long: str) -> str | None:
    for i, a in enumerate(args):
        if a == short or a == long:
            return args[i + 1] if i + 1 < len(args) else None
        if a.startswith(long + "="):
            return a.split("=", 1)[1]
    return None


def _command_targets(argv: list[str]) -> list[str]:
    """Paths a simple command obviously writes. Unknown commands -> []."""
    while argv and (re.match(r"^[A-Za-z_]\w*=", argv[0]) or os.path.basename(argv[0]) in _WRAPPERS):
        argv = argv[1:]
        while argv and argv[0].startswith("-"):  # wrapper options (sudo -u x is rare enough)
            argv = argv[1:]
    if not argv:
        return []
    name, args = os.path.basename(argv[0]), argv[1:]
    if name == "tee":
        return _positional(args)
    if name in ("cp", "mv", "install", "ln"):
        tdir = _option_value(args, "-t", "--target-directory")
        pos = _positional(args, ("-t", "-S", "-m", "-o", "-g"))
        if tdir:
            return [os.path.join(tdir, os.path.basename(s.rstrip("/"))) for s in pos] or [tdir]
        if name == "ln" and len(pos) == 1:
            return [os.path.basename(pos[0].rstrip("/"))]
        if len(pos) < 2:
            return []
        return [pos[-1]] + [os.path.join(pos[-1], os.path.basename(s.rstrip("/"))) for s in pos[:-1]]
    if name == "sed":
        if not any(a.startswith("-i") or a.startswith("--in-place") or
                   (a.startswith("-") and not a.startswith("--") and "i" in a[1:])
                   for a in args):
            return []
        pos = _positional(args, ("-e", "-f", "--expression", "--file", "-l"))
        has_script = any(a in ("-e", "-f") or a.startswith(("--expression", "--file")) for a in args)
        return pos if has_script else pos[1:]
    if name == "perl":
        if not any(a.startswith("-") and not a.startswith("--") and "i" in a[1:] for a in args):
            return []
        pos = _positional(args, ("-e", "-E", "-M", "-I"))
        return pos if any(a in ("-e", "-E") or re.match(r"^-\w*[eE]$", a) for a in args) else pos[1:]
    if name == "touch":
        return _positional(args, ("-d", "-t", "-r"))
    if name == "truncate":
        return _positional(args, ("-s", "-r"))
    if name == "dd":
        return [a[3:] for a in args if a.startswith("of=")]
    return []


def shell_write_targets(command: str, cwd: str) -> list[str]:
    """Absolute paths the command line obviously writes (best effort, conservative).

    `cd` moves the base for later relative paths. A `( ... )` subshell restores the cwd it
    started with at `)`, so `(cd sub && run) > out` writes `out` in the outer directory. A
    `{ ...; }` group keeps its `cd` for later commands (same shell), but a redirection on the
    group itself (`{ cd sub; run; } > out`) is opened before the group runs, in the outer cwd.
    """
    toks = _tokens(command)
    targets: list[str] = []
    argv: list[str] = []
    here = cwd
    scopes: list[tuple[str, str]] = []  # ("(" | "{", cwd when the group started)
    redir_base: str | None = None  # set right after a closing "}" for the group's redirections

    def resolve(word: str, base: str | None = None) -> list[str]:
        if not word or "$" in word or "`" in word:
            return []
        word = os.path.expanduser(word)
        p = word if os.path.isabs(word) else os.path.join(base or here, word)
        if _GLOB_CHARS & set(word):
            return glob.glob(p) or []
        return [p]

    def flush():
        nonlocal here, argv, redir_base
        if argv and argv[0] == "cd" and len(argv) >= 2:
            dest = resolve(argv[1])
            if dest:
                here = dest[0]
        else:
            for t in _command_targets(argv):
                targets.extend(resolve(t))
        argv = []
        redir_base = None

    i = 0
    while i < len(toks):
        tok = toks[i]
        if not _is_op(tok):
            if not argv and tok == "{":
                scopes.append(("{", here))
            elif not argv and tok == "}" and scopes and scopes[-1][0] == "{":
                redir_base = scopes.pop()[1]
            else:
                argv.append(tok)
            i += 1
            continue
        nxt = toks[i + 1] if i + 1 < len(toks) and not _is_op(toks[i + 1]) else None
        if ">" in tok:
            if argv and argv[-1].isdigit() and len(argv[-1]) <= 2:
                argv.pop()  # "2>/dev/null": the fd number is not an argument
            if nxt is not None and not (tok.endswith("&") and (nxt.isdigit() or nxt == "-")):
                targets.extend(resolve(nxt, redir_base))
            i += 2 if nxt is not None else 1
        elif tok.startswith("<"):
            i += 2 if nxt is not None else 1
        elif tok == "(":
            flush()
            scopes.append(("(", here))
            i += 1
        elif tok == ")":
            flush()
            # Unwind any unclosed "{" first; a stray ")" (case pattern) changes nothing.
            while scopes and scopes[-1][0] != "(":
                scopes.pop()
            if scopes:
                here = scopes.pop()[1]
            i += 1
        else:
            flush()
            i += 1
    flush()
    return targets


# --- commands that always need the human's confirmation ----------------------------------

CONFIRM_REASON = (
    "`linkedin_read.py clear-cooldown --confirm` removes the 24-hour LinkedIn security-check "
    "cooldown. It always needs your explicit confirmation: approve it only if YOU asked for it "
    "in this conversation after seeing the recorded reason "
    "(`python3 tools/linkedin_read.py clear-cooldown` shows it without changing anything)."
)
# Command words whose arguments are text, not a command to run (echo, search, commit messages).
_TEXT_COMMANDS = {"echo", "printf", "grep", "egrep", "fgrep", "rg", "git", "gh", "cat", "less",
                  "head", "tail", "man", "which", "type"}
_RAW_CONFIRM = re.compile(r"linkedin_read.*clear-cooldown.*--c(?:o(?:n(?:f(?:i(?:r(?:m)?)?)?)?)?)?(?![\w-])",
                          re.DOTALL)


def _is_confirm_flag(word: str) -> bool:
    """--confirm or an argparse abbreviation of it (--c, --co, ..., also --confirm=x)."""
    flag = word.split("=", 1)[0]
    return len(flag) >= 3 and "--confirm".startswith(flag)


def _simple_commands(toks: list[str]) -> list[list[str]]:
    out, cur = [], []
    for t in toks:
        if _is_op(t):
            if cur:
                out.append(cur)
            cur = []
        elif t not in ("{", "}"):
            cur.append(t)
    if cur:
        out.append(cur)
    return out


def _argv_clears_cooldown(argv: list[str]) -> bool:
    while argv and (re.match(r"^[A-Za-z_]\w*=", argv[0]) or os.path.basename(argv[0]) in _WRAPPERS):
        argv = argv[1:]
        while argv and argv[0].startswith("-"):
            argv = argv[1:]
    if not argv or os.path.basename(argv[0]) in _TEXT_COMMANDS:
        return False
    for i, w in enumerate(argv):
        base = os.path.basename(w.replace("\\", "/"))
        if base in ("linkedin_read.py", "linkedin_read") and "clear-cooldown" in argv[i + 1:]:
            after = argv[argv.index("clear-cooldown", i + 1) + 1:]
            # A variable or command substitution could expand to --confirm: ask.
            if any(_is_confirm_flag(a) or "$" in a or "`" in a for a in after):
                return True
    # Nested command strings: bash -c '...', sh -c, eval '...', python -c "subprocess..."
    for w in argv[1:]:
        if "linkedin_read" in w and "clear-cooldown" in w and _needs_confirmation(w, depth=1):
            return True
    return False


def _needs_confirmation(command: str, depth: int = 0) -> bool:
    if "clear-cooldown" not in command or "linkedin_read" not in command:
        return False
    if depth > 3:
        return bool(_RAW_CONFIRM.search(command))
    try:
        toks = _tokens(command)
    except ValueError:
        return bool(_RAW_CONFIRM.search(command))
    if any(_argv_clears_cooldown(argv) for argv in _simple_commands(toks)):
        return True
    if depth and _RAW_CONFIRM.search(command):
        # A nested string we could not split into commands (python -c "subprocess.run([...])").
        return True
    return False


def confirmation_reason(command: str) -> str:
    """Non-empty reason when the shell command must always be confirmed by the human."""
    try:
        return CONFIRM_REASON if _needs_confirmation(command) else ""
    except Exception:  # never fail open on this check: fall back to a plain text test
        return CONFIRM_REASON if _RAW_CONFIRM.search(command or "") else ""


def parse_antigravity_shell(payload: dict) -> tuple[str, str, object]:
    call = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else {}
    args = _decode(call.get("args")) or {}
    if not isinstance(args, dict):
        args = {}
    args = {k: _decode(v) for k, v in args.items()}
    ws = payload.get("workspacePaths") or []
    cwd = args.get("Cwd") or args.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        cwd = ws[0] if ws and isinstance(ws[0], str) else os.getcwd()
    command = args.get("CommandLine") or args.get("commandLine") or args.get("command") or ""
    if not isinstance(command, str):
        command = ""
    return command, cwd, (call.get("name"), {})


def in_this_repo(path: str, base: str) -> bool:
    """True when `path` lies in the repository (any checkout) that holds this script."""
    import framework_paths as fp

    p = Path(path) if os.path.isabs(path) else Path(base) / path
    here, there = fp.repo_info(HOOK_ROOT), fp.repo_info(p.parent)
    return bool(here and there and os.path.realpath(here.common_dir) == os.path.realpath(there.common_dir))


# --- debug log --------------------------------------------------------------------------

LOG_CAP = 1_000_000


def _log_target(environ=None) -> Path | None:
    environ = os.environ if environ is None else environ
    val = (environ.get("GUARD_FRAMEWORK_LOG") or "").strip()
    state = HOOK_ROOT / ".agents" / "state"
    if val and val not in ("0", "false", "no"):
        return state / "guard_framework.log" if val in ("1", "true", "yes") else Path(val).expanduser()
    if (state / "guard_framework.debug").exists():
        return state / "guard_framework.log"
    return None


def debug_log(record: dict, environ=None) -> None:
    """Append one JSON line when debugging is on. Never raises."""
    try:
        target = _log_target(environ)
        if target is None:
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target.stat().st_size > LOG_CAP:
            target.write_text("", encoding="utf-8")
        record = {"ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), **record}
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:  # debugging must never break the guard
        pass


def proposed_content(old: str, tool: object) -> str | None:
    """New file content the tool call would produce, or None when it cannot be computed."""
    name, a = tool
    if name == "Write":
        return a.get("content") if isinstance(a.get("content"), str) else None
    if name == "Edit":
        return _apply(old, a.get("old_string", ""), a.get("new_string", ""), bool(a.get("replace_all")))
    if name == "MultiEdit":
        cur = old
        for e in a.get("edits") or []:
            if not isinstance(e, dict):
                return None
            cur = _apply(cur, e.get("old_string", ""), e.get("new_string", ""), bool(e.get("replace_all")))
            if cur is None:
                return None
        return cur
    if name == "write_to_file":
        return a.get("CodeContent") if isinstance(a.get("CodeContent"), str) else None
    if name == "replace_file_content":
        return _apply(old, a.get("TargetContent", ""), a.get("ReplacementContent", ""), a.get("AllowMultiple") in (True, "true", "True"))
    if name == "multi_replace_file_content":
        chunks = _decode(a.get("ReplacementChunks"))
        if not isinstance(chunks, list):
            return None
        cur = old
        for c in chunks:
            c = _decode(c)
            if not isinstance(c, dict):
                return None
            cur = _apply(cur, _decode(c.get("TargetContent", "")), _decode(c.get("ReplacementContent", "")),
                         c.get("AllowMultiple") in (True, "true", "True"))
            if cur is None:
                return None
        return cur
    return None


def _in_git_dir(real: Path, base: str, fp) -> bool:
    """True when `real` is inside a .git directory, or inside the git dir / common dir of the
    repository holding the session (covers worktrees whose common dir is <main>/.git)."""
    if ".git" in real.parts:
        return True
    info = fp.repo_info(base) if base else None
    if info is None:
        return False
    for d in (info.git_dir, info.common_dir):
        try:
            real.relative_to(d)
            return True
        except ValueError:
            continue
    return False


def decide(path: str | None, base: str, tool: object) -> tuple[str, str]:
    """('allow'|'deny', reason)."""
    import framework_paths as fp

    if not path:
        return "allow", "no file path in tool input"
    p = Path(path)
    if not p.is_absolute():
        p = Path(base) / p
    real = Path(os.path.realpath(p))
    if _in_git_dir(real, base, fp):
        return "deny", (
            "Writing inside a git directory (.git/config, .git/hooks/*, ...) is never allowed from "
            "an agent session: it can disable the operator-mode guard or run code on the next git "
            f"command. Change git configuration by hand; {fp.ISSUE_HINT}"
        )
    info = fp.repo_info(p.parent)
    if info is None:
        return "allow", "outside any git repository"
    if fp.relpath_in(info, p) == LOCAL_SETTINGS:
        return "deny", (
            f"{LOCAL_SETTINGS} holds your personal Claude Code permissions; agents must not edit it "
            "(widening it would pre-approve commands). Edit it yourself or use /permissions."
        )
    if info.is_linked_worktree:
        return "allow", "linked worktree (framework development is allowed here)"
    rel = fp.relpath_in(info, p)
    if rel is None:
        return "allow", "outside the repository toplevel"
    if rel == fp.MODE_FILE:
        return "deny", (
            f"{rel} is the operator/config mode switch; change it only with "
            "`python3 tools/set_mode.py config|operator` as the config commands instruct."
        )
    if fp.is_gitignored_output(info, rel):
        return "allow", "gitignored path (user data / outputs)"
    tracked = fp.is_tracked(info, rel)
    mode = fp.read_mode(info.toplevel)
    change = None
    try:
        old = p.read_text(encoding="utf-8") if p.exists() else ""
        new = proposed_content(old, tool)
        if new is not None:
            change = (old, new)
    except (OSError, UnicodeDecodeError):
        change = None
    ok, why = fp.personalization_allows(fp.load_personalization(info.toplevel), rel, mode, change)
    if ok:
        return "allow", why
    what = "a tracked file" if tracked else "untracked and not gitignored"
    reason = (
        f"Operator mode: only gitignored paths are writable in the main checkout; '{rel}' is {what} "
        f"(mode: {mode}). Do not reach it with another tool or shell form; "
    )
    if PORTAL_SKILL.match(rel):
        reason += "portal on/off: python3 tools/portal_toggle.py set <portal> true|false. "
    if not fp.in_framework_dir(rel):
        reason += ("Write the output to a gitignored location instead (scratch/, documents/, or a "
                   "temp dir outside the repo). ")
    return "deny", reason + fp.ISSUE_HINT


def decide_shell(command: str, cwd: str, tool: object, only_this_repo: bool) -> tuple[str, str, list[str]]:
    """Decide a shell command line (Claude Code Bash, Antigravity run_command).

    ('allow'|'deny', reason, targets). A parse error (unbalanced quotes) fails open."""
    try:
        targets = shell_write_targets(command, cwd)
    except ValueError as exc:
        print(f"guard_framework: could not parse shell command ({exc}); allowing", file=sys.stderr)
        return "allow", "", []
    for t in targets:
        if only_this_repo and not in_this_repo(t, cwd):
            continue
        if os.path.isdir(t):
            # `cp a.pdf dir/` also yields dir/a.pdf, which is decided on its own; the
            # existing directory itself is not written (and holds tracked files).
            continue
        decision, reason = decide(t, cwd, tool)
        if decision == "deny":
            return "deny", f"Shell command writes {os.path.basename(t)!r}: {reason}", targets
    return "allow", "", targets


def _decide_shell(payload: dict, only_this_repo: bool) -> tuple[str, str, list[str], str, object]:
    command, base, tool = parse_antigravity_shell(payload)
    decision, reason, targets = decide_shell(command, base, tool, only_this_repo)
    return decision, reason, targets, base, tool


def parse_claude_bash(payload: dict) -> tuple[str, str, object]:
    ti = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    command = ti.get("command")
    if not isinstance(command, str):
        command = ""
    cwd = payload.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        cwd = os.getcwd()
    return command, cwd, ("Bash", {})


def main(argv: list[str]) -> int:
    antigravity = "--antigravity" in argv
    only_this_repo = "--only-this-repo" in argv
    record: dict = {"runtime": "antigravity" if antigravity else "claude-code"}
    raw = ""
    ask = ""
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw or "{}")
        if not isinstance(payload, dict):
            raise ValueError("payload is not a JSON object")
        call = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else {}
        name = call.get("name") if antigravity else payload.get("tool_name")
        record.update(tool=name, workspacePaths=payload.get("workspacePaths"),
                      conversationId=payload.get("conversationId"), cwd=os.getcwd())
        if antigravity and name in SHELL_TOOLS:
            ask = confirmation_reason(parse_antigravity_shell(payload)[0])
            decision, reason, targets, base, _ = _decide_shell(payload, only_this_repo)
            record["targets"] = targets
        elif not antigravity and name == "Bash":
            command, base, tool = parse_claude_bash(payload)
            ask = confirmation_reason(command)
            decision, reason, targets = decide_shell(command, base, tool, only_this_repo)
            record["targets"] = targets
        else:
            path, base, tool = (parse_antigravity if antigravity else parse_claude)(payload)
            record["targets"] = [path] if path else []
            if only_this_repo and path and not in_this_repo(path, base):
                decision, reason = "allow", "outside this repository"
            else:
                decision, reason = decide(path, base, tool)
    except Exception as exc:  # fail open: a broken guard must not wedge every edit
        print(f"guard_framework: internal error, allowing: {exc!r}", file=sys.stderr)
        decision, reason = "allow", ""
        record["error"] = repr(exc)
        if not ask and _RAW_CONFIRM.search(raw):  # never fail open on the confirm-only commands
            ask = CONFIRM_REASON
    if decision != "deny" and ask:
        decision, reason = "ask", ask
    record["decision"] = decision
    debug_log(record)
    if antigravity:
        # "force_ask" ignores a cached Always-Allow grant; "ask" stays the neutral answer.
        kind = {"deny": "deny", "ask": "force_ask"}.get(decision, "ask")
        out = {"decision": kind}
        if reason:
            out["reason"] = reason
        print(json.dumps(out))
    elif decision in ("deny", "ask"):
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision,
                "permissionDecisionReason": reason,
            }
        }))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
