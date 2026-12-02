#!/usr/bin/env python3
"""PreToolUse hook: keep the agent from pressing a final Submit in a browser MCP tool.

Registered in .claude/settings.json for the playwright, agent-browser and camofox-browser
MCP servers. /apply Step 7 fills an employer ATS form and the user clicks Submit; this
hook turns that "never submit" rule into a mechanical check the agent cannot argue past.

Input: the PreToolUse JSON payload on stdin (tool_name, tool_input, session_id).
Output: `{}` (no opinion) or
  {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                          "permissionDecision": "ask" | "deny",
                          "permissionDecisionReason": "submit_guard: <why>"}}
Always exits 0. Never writes a file, never talks to the network or the browser.

Fill state: `python3 tools/apply_state.py fill-start <slug>` writes
<root>/.agents/state/fill.json; while it exists and is under 12 hours old the hook is
strict (see decide()). An unreadable marker counts as active (fail closed). A marker whose
session_id differs from the payload's session_id is inactive for that call. Repo root is
$SUBMIT_GUARD_ROOT when set (tests), else this script's parent's parent.

Always on, fill or not: a click whose label or selector names a submit, and a script that
submits a form, are denied. The user clicks Submit.

Stdlib only.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import sys
from pathlib import Path
from typing import Optional

FILL_REL = Path(".agents") / "state" / "fill.json"
FILL_MAX_AGE = datetime.timedelta(hours=12)

# Letter boundaries (Unicode-aware): a word is not preceded/followed by a letter, so
# '_', '-', digits and punctuation count as boundaries ('#btn-submit', 'Enviar solicitud').
_L = r"(?<![^\W\d_])"
_R = r"(?![^\W\d_])"
STRONG = re.compile(
    r"submit|" + _L + r"(?:send|senden|absenden|enviar|envoyer|inviare|indsend|verzenden|skicka)" + _R,
    re.IGNORECASE,
)
WEAK = re.compile(_L + r"(?:apply|finish|complete|confirm)" + _R, re.IGNORECASE)
BARE_REF = re.compile(r"^@?[A-Za-z]{0,3}\d+(?:[A-Za-z]{1,3}\d+)*$")

CLICK_TOOLS = {"browser_click", "agent_browser_click", "camofox_click"}
SCRIPT_TOOLS = {  # tool -> keys that carry the script text
    "browser_evaluate": ("function",),
    "browser_run_code_unsafe": ("code",),
    "agent_browser_eval": ("script",),
    "camofox_evaluate": ("expression",),
}
TYPE_TOOLS = {"browser_type", "camofox_type", "agent_browser_type"}
KEY_TOOLS = {"browser_press_key", "agent_browser_press", "camofox_press"}
SUBMIT_KEYS = {"enter", "numpadenter", "space", " "}


def repo_root() -> Path:
    env = os.environ.get("SUBMIT_GUARD_ROOT")
    return Path(env) if env else Path(__file__).resolve().parent.parent


def fill_active(root: Path, session_id: Optional[str]) -> bool:
    path = root / FILL_REL
    if not path.exists():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return True
        marker_session = data.get("session_id")
        if marker_session and session_id and marker_session != session_id:
            return False
        started = datetime.datetime.fromisoformat(str(data["started_at"]))
        if started.tzinfo is None:
            started = started.replace(tzinfo=datetime.timezone.utc)
    except (OSError, ValueError, KeyError, TypeError):
        return True  # exists but unreadable: fail closed
    return datetime.datetime.now(datetime.timezone.utc) - started < FILL_MAX_AGE


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def decide(tool_name: str, tool_input: dict, filling: bool) -> Optional[tuple]:
    """(decision, reason) or None for no opinion."""
    short = tool_name.split("__")[-1] if tool_name.startswith("mcp__") else None
    if short is None:
        return None

    if short in CLICK_TOOLS:
        label = " ".join(_text(tool_input.get(k)) for k in ("element", "expected_accessible_name")).strip()
        target = " ".join(_text(tool_input.get(k)) for k in ("target", "ref", "selector")).strip()
        text = f"{label} {target}"
        if STRONG.search(text):
            return ("deny", "this click names a submit button. Never click, press or trigger the "
                            "final Submit: leave it for the user to review and click.")
        if not filling:
            return None
        if WEAK.search(text):
            return ("deny", "a form fill is in progress and this button may be the final submit. "
                            "Hand it to the user: tell them which button to click.")
        if not label and (not target or BARE_REF.match(target)):
            return ("deny", "a form fill is in progress and this click carries no accessible name, "
                            "so it cannot be shown not to be the final Submit. Re-issue the click "
                            "with the verbatim accessible name from the snapshot (playwright "
                            "`element`, camofox `expected_accessible_name`) or a CSS selector.")
        return None

    if short in SCRIPT_TOOLS:
        if filling:
            return ("deny", "a form fill is in progress; script evaluation can submit the form "
                            "and is blocked until `apply_state.py fill-done`.")
        script = " ".join(_text(tool_input.get(k)) for k in SCRIPT_TOOLS[short])
        if STRONG.search(script):
            return ("deny", "this script submits a form (submit/requestSubmit/send). The user "
                            "submits forms, never the agent.")
        if short == "browser_run_code_unsafe" and not script.strip() and tool_input.get("filename"):
            return ("ask", "the code to run is in a file the guard cannot read; confirm it does "
                           "not submit a form.")
        return None

    if not filling:
        return None

    if short == "agent_browser_flow_run":
        return ("deny", "a form fill is in progress; replaying a recorded flow could press Submit.")

    if short in TYPE_TOOLS:
        text = _text(tool_input.get("text"))
        if (short == "browser_type" and tool_input.get("submit") is True) or \
                (short == "camofox_type" and tool_input.get("pressEnter") is True) or \
                "\n" in text or "\r" in text:
            return ("deny", "a form fill is in progress and this typing presses Enter, which may "
                            "submit the form. Type the value without Enter.")
        return None

    if short in KEY_TOOLS:
        key = _text(tool_input.get("key"))
        last = key if key in (" ", "+") else key.split("+")[-1]
        if last.lower() in SUBMIT_KEYS or (last == "" and key.endswith("+")):
            return ("deny", "a form fill is in progress and this key may submit the form; the "
                            "user presses it.")
        return None

    return None


def output(decision: Optional[tuple]) -> str:
    if decision is None:
        return "{}"
    kind, why = decision
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": kind,
        "permissionDecisionReason": f"submit_guard: {why}",
    }})


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read())
        if not isinstance(payload, dict):
            raise ValueError("payload is not an object")
        tool_name = payload.get("tool_name")
        if not isinstance(tool_name, str) or not tool_name:
            raise ValueError("payload has no tool_name")
        tool_input = payload.get("tool_input")
        if not isinstance(tool_input, dict):
            tool_input = {}
        session_id = payload.get("session_id")
        session_id = session_id if isinstance(session_id, str) and session_id else None
        decision = decide(tool_name, tool_input, fill_active(repo_root(), session_id))
    except Exception as exc:  # unreadable call: cannot be shown safe, and 'ask' is not a guarantee
        decision = ("deny", f"could not read the tool call ({type(exc).__name__}); refusing it.")
    print(output(decision))
    return 0


if __name__ == "__main__":
    sys.exit(main())
