"""tools/submit_guard.py --antigravity (issue #33): the submit guard protects Google
Antigravity sessions the way it protects Claude Code.

Payload shapes follow the Antigravity hooks reference (https://antigravity.google/docs/hooks):
PreToolUse stdin is {"toolCall": {"id", "name", "args"}, "stepIdx", "conversationId",
"workspacePaths", ...}; default lazy-loaded MCP tools arrive as `call_mcp_tool` with args
{"ServerName", "ToolName", "Arguments"}, eager MCP tools as `mcp_<server>_<tool>`. Output is
{"decision": "allow" | "deny" | "force_ask", "reason"}, always exit 0. Argument values may be
JSON-encoded strings (as guard_framework.py already handles for file tools).

Synthetic data only.
"""
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOOK = REPO / "tools" / "submit_guard.py"
HOOKS_JSON = REPO / ".agents" / "hooks.json"
COMMAND = "python3 ../tools/submit_guard.py --antigravity"
SLUG = "examplecorp_data-engineer"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".agents" / "state").mkdir(parents=True)

    def arm(self, session_id=None, started_at=None):
        data = {"slug": SLUG,
                "started_at": started_at or datetime.datetime.now(datetime.timezone.utc).isoformat()}
        if session_id:
            data["session_id"] = session_id
        (self.root / ".agents" / "state" / "fill.json").write_text(json.dumps(data), encoding="utf-8")

    def run_raw(self, raw):
        env = dict(os.environ, SUBMIT_GUARD_ROOT=str(self.root))
        proc = subprocess.run([sys.executable, str(HOOK), "--antigravity"], input=raw,
                              capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout.strip())
        self.assertIn(data.get("decision"), ("allow", "deny", "force_ask"))
        self.assertNotIn("hookSpecificOutput", data, "Antigravity output must not use the Claude shape")
        if data["decision"] != "allow":
            self.assertTrue(data.get("reason", "").startswith("submit_guard: "))
        self.last = data
        return data["decision"]

    def call(self, name, args, conversation="conv-1"):
        payload = {"toolCall": {"id": "toolu_01", "name": name, "args": args}, "stepIdx": 4,
                   "conversationId": conversation, "workspacePaths": [str(self.root)],
                   "hookEventName": "PreToolUse", "cwd": str(self.root)}
        return self.run_raw(json.dumps(payload))

    def mcp(self, server, tool, arguments, **kw):
        """Default lazy-loaded MCP call."""
        return self.call("call_mcp_tool",
                         {"ServerName": server, "ToolName": tool, "Arguments": arguments}, **kw)


class LazyMcpDuringFill(Base):
    def setUp(self):
        super().setUp()
        self.arm()

    def test_final_submit_click_is_denied(self):
        self.assertEqual(self.mcp("playwright", "browser_click",
                                  {"element": "Submit application", "target": "e57"}), "deny")
        self.assertEqual(self.mcp("camofox-browser", "camofox_click",
                                  {"tabId": "t1", "ref": "e9",
                                   "expected_accessible_name": "Enviar solicitud"}), "deny")
        self.assertEqual(self.mcp("agent-browser", "agent_browser_click",
                                  {"selector": "#btn-submit"}), "deny")

    def test_strict_mode_rules_apply(self):
        self.assertEqual(self.mcp("playwright", "browser_click",
                                  {"element": "Apply for this job", "target": "e4"}), "deny")
        self.assertEqual(self.mcp("camofox-browser", "camofox_click", {"tabId": "t1", "ref": "e12"}), "deny")
        self.assertEqual(self.mcp("playwright", "browser_evaluate", {"function": "() => 1"}), "deny")
        self.assertEqual(self.mcp("agent-browser", "agent_browser_flow_run", {"name": "apply"}), "deny")
        self.assertEqual(self.mcp("playwright", "browser_press_key", {"key": "Enter"}), "deny")
        self.assertEqual(self.mcp("playwright", "browser_type",
                                  {"target": "e3", "text": "Jane", "submit": True}), "deny")

    def test_non_submit_actions_are_allowed(self):
        self.assertEqual(self.mcp("playwright", "browser_click",
                                  {"element": "First Name text field", "target": "e3"}), "allow")
        self.assertEqual(self.mcp("playwright", "browser_type", {"target": "e3", "text": "Jane"}), "allow")
        self.assertEqual(self.mcp("playwright", "browser_fill_form", {"fields": [
            {"target": "e3", "name": "First Name", "type": "textbox", "value": "Jane Doe"}]}), "allow")
        self.assertEqual(self.mcp("playwright", "browser_snapshot", {}), "allow")
        self.assertEqual(self.mcp("playwright", "browser_press_key", {"key": "Tab"}), "allow")


class JsonEncodedArgs(Base):
    """Values Antigravity may send JSON-encoded must not slip past decide()."""

    def setUp(self):
        super().setUp()
        self.arm()

    def test_arguments_object_as_json_string(self):
        self.assertEqual(self.mcp("playwright", "browser_click",
                                  json.dumps({"element": "Submit application", "target": "e57"})), "deny")
        self.assertEqual(self.call("call_mcp_tool", json.dumps(
            {"ServerName": "playwright", "ToolName": "browser_press_key",
             "Arguments": json.dumps({"key": "Enter"})})), "deny")

    def test_encoded_bare_ref_is_still_unlabelled(self):
        self.assertEqual(self.mcp("camofox-browser", "camofox_click",
                                  {"tabId": '"t1"', "ref": '"e12"'}), "deny")
        self.assertEqual(self.mcp("agent-browser", "agent_browser_click", {"selector": '"@e12"'}), "deny")

    def test_encoded_boolean_submit_flags(self):
        self.assertEqual(self.mcp("playwright", "browser_type",
                                  {"target": "e3", "text": "Jane", "submit": "true"}), "deny")
        self.assertEqual(self.mcp("camofox-browser", "camofox_type",
                                  {"tabId": "t1", "ref": "e3", "text": "Jane", "pressEnter": '"true"'}), "deny")
        self.assertEqual(self.mcp("playwright", "browser_type",
                                  {"target": "e3", "text": "Jane", "submit": "false"}), "allow")

    def test_encoded_newline_in_typed_text(self):
        self.assertEqual(self.mcp("agent-browser", "agent_browser_type",
                                  {"selector": "@e3", "text": json.dumps("Jane\n")}), "deny")

    def test_decoding_cannot_hide_a_raw_enter(self):
        """If Antigravity sends leaf values raw, unwrapping must not make a call look safer:
        typed text 'true\\n' would decode to True and lose its Enter."""
        self.assertEqual(self.mcp("playwright", "browser_type", {"target": "e3", "text": "true\n"}), "deny")
        self.assertEqual(self.mcp("playwright", "browser_type",
                                  {"target": "e3", "text": '"Jane"\n'}), "deny")

    def test_json_looking_text_without_enter_is_allowed(self):
        self.assertEqual(self.mcp("playwright", "browser_type", {"target": "e3", "text": "true"}), "allow")
        self.assertEqual(self.mcp("playwright", "browser_type", {"target": "e3", "text": '"Jane"'}), "allow")

    def test_encoded_tool_and_server_names(self):
        self.assertEqual(self.mcp('"playwright"', '"browser_click"',
                                  {"element": "Submit application", "target": "e1"}), "deny")


class EagerMcpNames(Base):
    def test_eager_names_resolve_to_the_right_tool(self):
        for name in ("mcp_playwright_browser_click", "mcp_agent-browser_agent_browser_click",
                     "mcp_agent_browser_agent_browser_click", "mcp_camofox-browser_camofox_click"):
            with self.subTest(name=name):
                self.assertEqual(self.call(name, {"element": "Submit application", "target": "e1",
                                                  "selector": "#x", "ref": "e1"}), "deny")

    def test_agent_browser_type_is_not_mistaken_for_playwright(self):
        """`mcp_agent-browser_agent_browser_type` ends with `browser_type`; the longest
        match must win, so playwright's `submit` flag does not apply to agent-browser."""
        self.arm()
        self.assertEqual(self.call("mcp_agent-browser_agent_browser_type",
                                   {"selector": "#first_name", "text": "Jane", "submit": True}), "allow")
        self.assertEqual(self.call("mcp_playwright_browser_type",
                                   {"target": "e3", "text": "Jane", "submit": True}), "deny")

    def test_claude_style_name_is_accepted(self):
        self.assertEqual(self.call("mcp__playwright__browser_click",
                                   {"element": "Submit application", "target": "e1"}), "deny")

    def test_other_mcp_servers_are_untouched(self):
        self.arm()
        self.assertEqual(self.call("mcp_fetch_fetch", {"url": "https://example.com/submit"}), "allow")
        self.assertEqual(self.mcp("fetch", "fetch", {"url": "https://example.com/submit"}), "allow")
        self.assertEqual(self.mcp("notion", "notion-search", {"query": "submit"}), "allow")
        self.assertEqual(self.call("run_command", {"CommandLine": "echo submit"}), "allow")


class OutsideFill(Base):
    def test_labelled_submit_denied_without_fill(self):
        self.assertEqual(self.mcp("playwright", "browser_click",
                                  {"element": "Submit application", "target": "e57"}), "deny")

    def test_weak_label_and_ordinary_browsing_allowed(self):
        self.assertEqual(self.mcp("playwright", "browser_click", {"element": "Easy Apply", "target": "e5"}), "allow")
        self.assertEqual(self.mcp("playwright", "browser_click", {"target": "e12"}), "allow")
        self.assertEqual(self.mcp("playwright", "browser_press_key", {"key": "Enter"}), "allow")
        self.assertEqual(self.mcp("playwright", "browser_evaluate", {"function": "() => document.title"}), "allow")

    def test_submitting_script_denied(self):
        self.assertEqual(self.mcp("camofox-browser", "camofox_evaluate",
                                  {"tabId": "t1", "expression": "document.forms[0].submit()"}), "deny")

    def test_unreadable_code_file_is_force_ask(self):
        self.assertEqual(self.mcp("playwright", "browser_run_code_unsafe",
                                  {"filename": "/tmp/fill.js"}), "force_ask")


class Session(Base):
    def test_marker_without_session_is_active_for_any_conversation(self):
        """Antigravity exports no session id, so fill-start writes none: the fallback is a
        workspace-wide fill."""
        self.arm()
        self.assertEqual(self.mcp("playwright", "browser_evaluate", {"function": "() => 1"},
                                  conversation="conv-x"), "deny")

    def test_marker_of_another_session_is_inactive(self):
        self.arm(session_id="claude-session-1")
        self.assertEqual(self.mcp("playwright", "browser_evaluate", {"function": "() => 1"},
                                  conversation="conv-1"), "allow")
        self.arm(session_id="conv-1")
        self.assertEqual(self.mcp("playwright", "browser_evaluate", {"function": "() => 1"},
                                  conversation="conv-1"), "deny")

    def test_stale_marker_is_inactive(self):
        old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=13)).isoformat()
        self.arm(started_at=old)
        self.assertEqual(self.mcp("playwright", "browser_evaluate", {"function": "() => 1"}), "allow")


class Malformed(Base):
    """Same as Claude mode: a call the guard cannot read is denied, never crashes."""

    def test_unparseable_payload_is_denied(self):
        self.assertEqual(self.run_raw("not json at all"), "deny")
        self.assertEqual(self.run_raw("[]"), "deny")

    def test_missing_tool_call_or_name_is_denied(self):
        self.assertEqual(self.run_raw(json.dumps({"conversationId": "c"})), "deny")
        self.assertEqual(self.run_raw(json.dumps({"toolCall": {"args": {}}})), "deny")

    def test_call_mcp_tool_without_tool_name_is_denied_and_names_keys(self):
        self.assertEqual(self.call("call_mcp_tool", {"ServerName": "playwright", "Arguments": {}}), "deny")
        self.assertIn("ServerName", self.last["reason"])

    def test_non_object_args_are_treated_as_empty(self):
        """Like Claude mode's non-dict tool_input: no inputs, decided on the name alone."""
        self.assertEqual(self.mcp("playwright", "browser_snapshot", "not an object"), "allow")
        self.arm()
        self.assertEqual(self.mcp("playwright", "browser_click", ["e1"]), "deny")


class Registration(unittest.TestCase):
    def entry(self):
        data = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
        for name, spec in data.items():
            for group in spec.get("PreToolUse", []):
                for hook in group.get("hooks", []):
                    if hook.get("command") == COMMAND:
                        return spec, group, hook
        self.fail(f"no PreToolUse hook with command {COMMAND!r} in .agents/hooks.json")

    def test_registered_enabled_with_mcp_matcher(self):
        spec, group, hook = self.entry()
        self.assertIs(spec.get("enabled"), True)
        self.assertEqual(hook.get("type"), "command")
        self.assertIsInstance(hook.get("timeout"), int)
        matcher = group["matcher"]
        for name in ("call_mcp_tool", "mcp_playwright_browser_click",
                     "mcp_agent-browser_agent_browser_click", "mcp_camofox-browser_camofox_click"):
            self.assertTrue(re.fullmatch(matcher, name), f"matcher {matcher!r} misses {name}")
        for name in ("run_command", "write_to_file", "read_url_content", "browser_subagent"):
            self.assertFalse(re.fullmatch(matcher, name), f"matcher {matcher!r} must not match {name}")

    def test_allowlisted_in_security_guards(self):
        src = (REPO / "tools" / "security_guards.py").read_text(encoding="utf-8")
        self.assertIn(f'"PreToolUse:{COMMAND}"', src)


if __name__ == "__main__":
    unittest.main()
