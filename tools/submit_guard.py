#!/usr/bin/env python3
"""PreToolUse hook: keep the agent from pressing a final Submit in a browser MCP tool.

Registered in .claude/settings.json for the playwright, agent-browser and camofox-browser
MCP servers, and in .agents/hooks.json (`--antigravity`) for Google Antigravity. /apply
Step 7 fills an employer ATS form and the user clicks Submit; this hook turns that "never
submit" rule into a mechanical check the agent cannot argue past.

Claude Code:
  Input: the PreToolUse JSON payload on stdin (tool_name, tool_input, session_id).
  Output: `{}` (no opinion) or
    {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                            "permissionDecision": "ask" | "deny",
                            "permissionDecisionReason": "submit_guard: <why>"}}

Google Antigravity (`--antigravity`, .agents/hooks.json matcher `call_mcp_tool|mcp_.*`):
  Input: {"toolCall": {"id", "name", "args"}, "conversationId", "workspacePaths", ...}.
  Antigravity names MCP calls two ways (https://antigravity.google/docs/hooks):
    - default lazy-loaded MCP tools: name `call_mcp_tool`, args
      {"ServerName", "ToolName", "Arguments"} (Arguments: the MCP tool's own input);
    - MCP servers configured with "eager": true: name `mcp_<server>_<tool>`, args = the
      tool's input. How a hyphenated server name (agent-browser) is spelled there is not
      documented, so the server part is never parsed: the name is matched by the longest
      guarded tool name it ends with (`mcp_<anything>_browser_click` -> browser_click).
  A Claude-style `mcp__<server>__<tool>` name is accepted as well. Argument values may
  arrive JSON-encoded ('"e12"', '{"key": "Enter"}', 'true'); whether they do is not
  documented, so decide() (shared unchanged with Claude Code) judges both the unwrapped and
  the as-sent values and the stricter answer wins. Session id: `conversationId`.
  Output: {"decision": "allow"} (no opinion), {"decision": "deny", "reason": ...}, or
  {"decision": "force_ask", "reason": ...} for decide()'s "ask". The neutral answer is
  "allow" (documented as "delegating to the next hook or default policy"), not the "ask"
  guard_framework.py uses: this matcher sees every MCP call, and "ask" would prompt on all
  of them. "force_ask" is the closest match to Claude Code's "ask" (it ignores cached
  Always-Allow grants).

Always exits 0. Never talks to the network or the browser. It writes exactly one file,
.agents/state/linkedin_read.json, and only to consume a granted page or count a scroll
(below).

Fill state: `python3 tools/apply_state.py fill-start <slug>` writes
<root>/.agents/state/fill.json; while it exists and is under 12 hours old the hook is
strict (see decide()). An unreadable marker counts as active (fail closed). A marker whose
session_id differs from the payload's session id is inactive for that call. Antigravity
exports no session id to commands, so a marker written there carries none and is active
for every conversation in the workspace (the fallback); a marker written by a Claude Code
session is inactive for Antigravity conversations, as for any other session. Repo root is
$SUBMIT_GUARD_ROOT when set (tests), else this script's parent's parent.

Always on, fill or not: a click whose label or selector names a submit, and a script that
submits a form, are denied. The user clicks Submit. Playwright's coordinate tools
(--caps=vision: browser_mouse_click_xy, _drag_xy, _down, _up; COORD_TOOLS) are denied
always: a click at x/y carries no label the guard could check, and any label sent with it
is ignored by the server. browser_mouse_move_xy is denied while a fill is armed (it has no
label either); browser_mouse_wheel cannot press anything and is left alone outside the
read-only mode.

Read-only LinkedIn mode (/scrape Step 1d): while <root>/.agents/state/linkedin_read.json
(written by tools/linkedin_read.py start) is active - present, readable and not expired -
the browser MCP servers are read-only, in both runtimes. For a browser call (Claude Code:
every call this hook receives; Antigravity: see is_browser_call()), in this order: camofox
is denied; a tool the guard cannot resolve is denied (`linkedin-read: unresolved`, fail
closed); browser-state and launch arguments (STATE_ARGS) are denied; a navigation passes
only to the marker's granted_url, and the guard then consumes the grant (granted_url ->
null, pages_loaded + 1, last_loaded_url) - if that write fails the call is denied; the
READ_TOOLS pass; playwright's browser_mouse_wheel passes only as a bounded vertical
scroll on a loaded page (linkedin_read.scroll_refusal(): deltaX 0 or absent, 0 < |deltaY| <=
3000, at most 30 per loaded page), and the guard then counts it in the marker
(scrolls_on_page + 1, reset to 0 when a grant is consumed) - if that write fails the call
is denied; every other tool (click, type, key, script, select, upload, tabs, ...) is
denied on every host, because an element ref carries no host the hook could scope to. A
marker that is present but unreadable denies every browser call. The marker is
workspace-wide (no session scoping). A read-only deny wins; otherwise the decision above
is returned unchanged. With no active marker the guard behaves exactly as without the mode.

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
LINKEDIN_READ_REL = Path(".agents") / "state" / "linkedin_read.json"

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
# playwright --caps=vision: press the mouse at coordinates. No label the guard can check.
COORD_TOOLS = {"browser_mouse_click_xy", "browser_mouse_drag_xy", "browser_mouse_down",
               "browser_mouse_up"}
SCROLL_TOOL = "browser_mouse_wheel"  # also linkedin_read.SCROLL_TOOL
SCRIPT_TOOLS = {  # tool -> keys that carry the script text
    "browser_evaluate": ("function",),
    "browser_run_code_unsafe": ("code",),
    "agent_browser_eval": ("script",),
    "camofox_evaluate": ("expression",),
}
TYPE_TOOLS = {"browser_type", "camofox_type", "agent_browser_type"}
KEY_TOOLS = {"browser_press_key", "agent_browser_press", "camofox_press"}
SUBMIT_KEYS = {"enter", "numpadenter", "space", " "}

# Read-only LinkedIn mode (see the module docstring).
READ_TOOLS = {
    "browser_snapshot", "browser_take_screenshot", "browser_wait_for", "browser_close",
    "agent_browser_snapshot", "agent_browser_get_text", "agent_browser_get_title",
    "agent_browser_get_url", "agent_browser_read", "agent_browser_screenshot",
    "agent_browser_scroll", "agent_browser_wait_for_load", "agent_browser_wait_for_selector",
    "agent_browser_wait_for_text", "agent_browser_wait_ms", "agent_browser_close",
    "agent_browser_tab_list",
}
NAV_TOOLS = {"browser_navigate", "agent_browser_open"}  # argument: url
# The other tools these servers expose: they resolve (rule f, "read-only") rather than
# falling to "unresolved".
DENY_KNOWN = {
    "browser_navigate_back", "browser_tabs", "browser_select_option", "browser_file_upload",
    "browser_fill_form", "browser_drag", "browser_drop", "browser_hover", "browser_handle_dialog",
    "browser_network_requests", "browser_network_request", "browser_console_messages",
    "browser_resize", "browser_emulate_media", "browser_find", "browser_mouse_move_xy",
    "agent_browser_fill", "agent_browser_select", "agent_browser_check", "agent_browser_uncheck",
    "agent_browser_back", "agent_browser_forward", "agent_browser_reload", "agent_browser_tab_new",
    "agent_browser_tab_switch", "agent_browser_tab_close", "agent_browser_flow_list",
    "agent_browser_flow_save", "agent_browser_flow_steps", "agent_browser_tools_profiles",
}
# Browser-state export/restore and launch changes (agent-browser's common options).
STATE_ARGS = {"restore", "restoreSave", "restoreCheckUrl", "restoreCheckText", "restoreCheckFn",
              "capture", "extraArgs", "namespace", "caCert", "useSystemCa", "clearCaCert", "relaunch"}
BROWSER_SERVERS = {"playwright", "agent-browser", "camofox-browser"}
BROWSER_HINT = re.compile(r"playwright|browser|camofox", re.I)
RO = "linkedin-read: "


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

    if short in COORD_TOOLS:
        return ("deny", "coordinate mouse clicks, drags and button presses carry no label, so "
                        "they cannot be shown not to press Submit. Click by element ref with "
                        "its accessible name instead.")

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

    if short == "browser_mouse_move_xy":
        return ("deny", "a form fill is in progress; coordinate mouse moves carry no label and "
                        "are blocked until `apply_state.py fill-done`.")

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


# --- Google Antigravity ------------------------------------------------------------------

MCP_DISPATCH = "call_mcp_tool"
# Every short tool name decide() or the read-only mode acts on, longest first so that
# `..._agent_browser_click` resolves to agent_browser_click, never to playwright's
# browser_click.
GUARDED_TOOLS = sorted(CLICK_TOOLS | COORD_TOOLS | set(SCRIPT_TOOLS) | TYPE_TOOLS | KEY_TOOLS
                       | {"agent_browser_flow_run", SCROLL_TOOL} | READ_TOOLS | NAV_TOOLS
                       | DENY_KNOWN,
                       key=len, reverse=True)
BOOL_KEYS = ("submit", "pressEnter")  # flags decide() tests with `is True`


def _decode(value, depth: int = 3):
    """Antigravity may JSON-encode argument values ('"e12"', 'true', '{...}'). Unwrap them."""
    for _ in range(depth):
        if not isinstance(value, str):
            return value
        s = value.strip()
        if not s or (s[0] not in "\"[{" and s not in ("true", "false")):
            return value
        try:
            value = json.loads(s)
        except ValueError:
            return value
    return value


def _decoded_args(value, leaves: bool = True) -> dict:
    """The argument object, unwrapped when it arrives as a JSON string. With `leaves`, each
    value is unwrapped too; without, values stay as sent (see main(): both are decided)."""
    value = _decode(value)
    if not isinstance(value, dict):
        return {}
    out = {k: _decode(v) if leaves else v for k, v in value.items()}
    for key in BOOL_KEYS:
        if isinstance(out.get(key), str) and out[key].strip().lower() == "true":
            out[key] = True
    return out


def _arg(args: dict, *names: str):
    lowered = {k.lower(): v for k, v in args.items() if isinstance(k, str)}
    for name in names:
        if name.lower() in lowered:
            return lowered[name.lower()]
    return None


def _short_tool(name: str) -> Optional[str]:
    """The guarded tool a (possibly server-prefixed) MCP tool name ends with, or None."""
    for tool in GUARDED_TOOLS:
        if name == tool or name.endswith("_" + tool):
            return tool
    return None


def parse_antigravity(payload: dict, leaves: bool = True) -> tuple:
    """(Claude-style tool name, tool input, session id) for decide() and fill_active().

    `leaves=False` keeps argument values as sent (only the argument objects themselves are
    unwrapped). Raises ValueError when the call cannot be read (the caller denies, as in
    Claude mode)."""
    call = payload.get("toolCall")
    if not isinstance(call, dict):
        raise ValueError("payload has no toolCall")
    name = call.get("name")
    if not isinstance(name, str) or not name:
        raise ValueError("toolCall has no name")
    args = _decoded_args(call.get("args"), leaves)
    session_id = payload.get("conversationId")
    session_id = session_id if isinstance(session_id, str) and session_id else None

    if name == MCP_DISPATCH:
        tool = _decode(_arg(args, "ToolName", "tool_name", "tool"))
        if not isinstance(tool, str) or not tool:
            raise ValueError(f"{MCP_DISPATCH} without ToolName (arg keys: {sorted(map(str, args))})")
        server = _decode(_arg(args, "ServerName", "server_name", "server"))
        server = server if isinstance(server, str) and server else "unknown"
        tool = tool.split("__")[-1]
        short = tool if tool in GUARDED_TOOLS else (_short_tool(tool) or tool)
        inner = _decoded_args(_arg(args, "Arguments", "arguments", "args", "input"), leaves)
        return f"mcp__{server}__{short}", inner, session_id
    if name.startswith("mcp__"):
        return name, args, session_id
    if name.startswith("mcp_"):
        short = _short_tool(name[len("mcp_"):])
        if short is None:
            return name, args, session_id  # not a guarded browser tool: decide() has no opinion
        server = name[len("mcp_"):-len(short)].rstrip("_") or "unknown"
        return f"mcp__{server}__{short}", args, session_id
    return name, args, session_id  # not an MCP tool: decide() has no opinion


def output_antigravity(decision: Optional[tuple]) -> str:
    if decision is None:
        return json.dumps({"decision": "allow"})
    kind, why = decision
    return json.dumps({"decision": "deny" if kind == "deny" else "force_ask",
                       "reason": f"submit_guard: {why}"})


_RANK = {None: 0, "ask": 1, "deny": 2}


def _stricter(a: Optional[tuple], b: Optional[tuple]) -> Optional[tuple]:
    """deny over ask over no opinion."""
    return a if _RANK[a[0] if a else None] >= _RANK[b[0] if b else None] else b


# --- Read-only LinkedIn mode ----------------------------------------------------------------

def linkedin_read_state(root: Path) -> tuple:
    """('inactive' | 'broken' | 'active', marker dict or None). Expired -> inactive."""
    path = root / LINKEDIN_READ_REL
    if not path.exists():
        return "inactive", None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return "broken", None
        expires = datetime.datetime.fromisoformat(str(data["expires_at"]))
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=datetime.timezone.utc)
    except (OSError, ValueError, KeyError, TypeError):
        return "broken", None
    return ("active", data) if expires > datetime.datetime.now(datetime.timezone.utc) else ("inactive", None)


def _resolve(tool: str) -> Optional[str]:
    tool = tool.split("__")[-1]
    return tool if tool in GUARDED_TOOLS else _short_tool(tool)


def is_browser_call(payload: dict) -> Optional[tuple]:
    """Antigravity: (server or None, raw tool name) for a browser MCP call, else None.

    call_mcp_tool whose ServerName or ToolName matches BROWSER_HINT, or that has no
    ServerName; an eager mcp_<...> name matching BROWSER_HINT or ending with a known browser
    tool; a Claude-style mcp__<server>__<tool> with one of the three servers. Anything else
    (fetch, notion, gmail, ...) is not a browser call: the read-only mode has no opinion."""
    call = payload.get("toolCall")
    name = call.get("name") if isinstance(call, dict) else None
    if not isinstance(name, str):
        return None
    if name == MCP_DISPATCH:
        args = _decoded_args(call.get("args"))
        server = _decode(_arg(args, "ServerName", "server_name", "server"))
        server = server if isinstance(server, str) and server else None
        tool = _decode(_arg(args, "ToolName", "tool_name", "tool"))
        tool = tool if isinstance(tool, str) else ""
        if server is None or BROWSER_HINT.search(server) or BROWSER_HINT.search(tool):
            return server, tool
        return None
    if name.startswith("mcp__"):
        parts = name.split("__")
        server = parts[1] if len(parts) > 2 else ""
        return (server, parts[-1]) if server in BROWSER_SERVERS else None
    if name.startswith("mcp_"):
        rest = name[len("mcp_"):]
        if BROWSER_HINT.search(rest) or _short_tool(rest):
            return None, rest
    return None


def linkedin_read_check(server: Optional[str], tool: str, args: dict, root: Path) -> tuple:
    """(decision or None, effect or None) for one browser call. The effect is what to record
    in the marker once the call is allowed: ("grant", url) or ("scroll", None)."""
    state, marker = linkedin_read_state(root)
    if state == "inactive":
        return None, None
    if state == "broken":
        return ("deny", RO + "the LinkedIn-read marker is unreadable; run python3 "
                             "tools/linkedin_read.py clear"), None
    try:
        try:  # run as a script (tools/ on sys.path) or imported as tools.submit_guard
            from linkedin_read import canonical_url, scroll_refusal
        except ImportError:  # pragma: no cover - import-path variant
            from tools.linkedin_read import canonical_url, scroll_refusal
    except Exception as exc:  # fail closed: the grant cannot be checked
        return ("deny", RO + f"cannot load tools/linkedin_read.py ({type(exc).__name__}); "
                             "every browser call is denied while the marker exists"), None

    if "camofox" in (server or "").lower() or "camofox" in (tool or "").lower():
        return ("deny", RO + "camofox is not used in the read-only LinkedIn tier."), None
    short = _resolve(tool or "")
    if short is None:
        return ("deny", RO + f"unresolved tool call {tool}; the read-only tier cannot show it "
                             "is safe"), None
    lowered = {str(k).lower() for k in args}
    sent = sorted(k for k in STATE_ARGS if k.lower() in lowered)
    if sent:
        return ("deny", RO + f"browser-state or launch options ({', '.join(sent)}) are not "
                             "allowed in the read-only tier."), None
    url = _arg(args, "url")
    if short in NAV_TOOLS or (short in READ_TOOLS and url is not None):
        canon = canonical_url(url) if isinstance(url, str) else None
        granted = marker.get("granted_url")
        if canon is not None and granted and canon == granted:
            return None, ("grant", canon)
        return ("deny", RO + "navigation is allowed only to the page granted by python3 "
                             "tools/linkedin_read.py grant <url>, once."), None
    if short in READ_TOOLS:
        return None, None
    if short == SCROLL_TOOL:
        try:
            why = scroll_refusal(args, marker)
        except Exception as exc:  # a malformed counter: fail closed
            why = f"the scroll count cannot be read ({type(exc).__name__})"
        if why:
            return ("deny", RO + f"scroll refused: {why}."), None
        return None, ("scroll", None)
    return ("deny", RO + "read-only mode allows only snapshot, text, screenshot, scroll and wait "
                         "tools; no clicks, typing, keys, scripts, uploads or tabs."), None


def record_effect(root: Path, effect: tuple) -> bool:
    """Atomically record an allowed call in the marker: ("grant", url) marks the granted page
    as loaded and resets the page's scroll count; ("scroll", None) counts one scroll. False
    when the write failed or the marker no longer matches."""
    import tempfile

    kind, url = effect
    path = root / LINKEDIN_READ_REL
    try:
        state, marker = linkedin_read_state(root)
        if state != "active":
            return False
        if kind == "grant":
            if marker.get("granted_url") != url:
                return False
            marker.update(granted_url=None, pages_loaded=int(marker.get("pages_loaded") or 0) + 1,
                          last_loaded_url=url, scrolls_on_page=0)
        elif kind == "scroll":
            try:
                from linkedin_read import MAX_SCROLLS_PER_PAGE
            except ImportError:  # pragma: no cover - import-path variant
                from tools.linkedin_read import MAX_SCROLLS_PER_PAGE
            count = int(marker.get("scrolls_on_page") or 0)
            if count >= MAX_SCROLLS_PER_PAGE:  # re-checked on the fresh read
                return False
            marker["scrolls_on_page"] = count + 1
        else:
            return False
        fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(marker, fh, indent=2)
                fh.write("\n")
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except Exception:
        return False
    return True


def with_linkedin_read(master, ro: tuple, root: Path) -> Optional[tuple]:
    """A read-only deny wins; otherwise the master decision, after recording the allowed call
    (a used grant or a scroll) in the marker."""
    ro_decision, effect = ro
    if ro_decision is not None and ro_decision[0] == "deny":
        return ro_decision
    decision = master()
    if effect and (decision is None or decision[0] != "deny"):
        if not record_effect(root, effect):
            what = "the granted page" if effect[0] == "grant" else "the scroll"
            return ("deny", RO + f"could not record {what} in the LinkedIn-read marker; "
                                 "refusing the call.")
    return decision


def decide_antigravity(payload: dict) -> Optional[tuple]:
    """Whether Antigravity JSON-encodes leaf values is not documented, and decoding can hide
    what was sent (typed text 'true\\n' decodes to True and loses the Enter). Decide both
    readings, decoded and as sent, and keep the stricter answer."""
    tool_name, decoded, session_id = parse_antigravity(payload)
    raw_name, raw, _ = parse_antigravity(payload, leaves=False)
    root = repo_root()
    filling = fill_active(root, session_id)

    def master():
        return _stricter(decide(tool_name, decoded, filling), decide(raw_name, raw, filling))

    # The read-only check runs once per call, on the decoded reading, so a grant is
    # consumed (or a scroll counted) at most once.
    browser = is_browser_call(payload)
    if browser is None:
        return master()
    server, tool = browser
    return with_linkedin_read(master, linkedin_read_check(server, tool, decoded, root), root)


def main(argv: Optional[list] = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    antigravity = "--antigravity" in argv
    try:
        payload = json.loads(sys.stdin.read())
        if not isinstance(payload, dict):
            raise ValueError("payload is not an object")
        if antigravity:
            decision = decide_antigravity(payload)
        else:
            tool_name = payload.get("tool_name")
            if not isinstance(tool_name, str) or not tool_name:
                raise ValueError("payload has no tool_name")
            tool_input = payload.get("tool_input")
            if not isinstance(tool_input, dict):
                tool_input = {}
            session_id = payload.get("session_id")
            session_id = session_id if isinstance(session_id, str) and session_id else None
            root = repo_root()
            parts = tool_name.split("__")
            server = parts[1] if tool_name.startswith("mcp__") and len(parts) > 2 else None
            decision = with_linkedin_read(
                lambda: decide(tool_name, tool_input, fill_active(root, session_id)),
                linkedin_read_check(server, parts[-1], tool_input, root), root)
    except Exception as exc:  # unreadable call: cannot be shown safe, and 'ask' is not a guarantee
        decision = ("deny", f"could not read the tool call ({type(exc).__name__}: {exc}); refusing it.")
    print(output_antigravity(decision) if antigravity else output(decision))
    return 0


if __name__ == "__main__":
    sys.exit(main())
