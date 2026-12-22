"""S-02 (P-07): the read-only LinkedIn mode is enforced through the hook commands each
runtime actually registers - .claude/settings.json for Claude Code and .agents/hooks.json
for Google Antigravity - and both commands are reviewed in tools/security_guards.py.

The registered command strings are read from the config files and executed as the
runtime would run them (Claude Code: $CLAUDE_PROJECT_DIR expanded by the shell;
Antigravity: run from .agents/), with an active marker in a fixture root
(SUBMIT_GUARD_ROOT). A config that names the guard but would not enforce the mode fails.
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
CLAUDE_CMD = 'python3 "$CLAUDE_PROJECT_DIR"/tools/submit_guard.py'
AG_CMD = "python3 ../tools/submit_guard.py --antigravity"


def claude_guard_entries():
    data = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))
    return [(e.get("matcher", ""), h["command"]) for e in data.get("hooks", {}).get("PreToolUse", [])
            for h in e.get("hooks", []) if h.get("command") == CLAUDE_CMD]


def antigravity_guard_entries():
    data = json.loads((REPO / ".agents" / "hooks.json").read_text(encoding="utf-8"))
    out = []
    for group in data.values():
        if not isinstance(group, dict) or group.get("enabled") is False:
            continue
        for entry in group.get("PreToolUse", []):
            for h in entry.get("hooks", []):
                if h.get("command") == AG_CMD:
                    out.append((entry.get("matcher", ""), h["command"]))
    return out


class Parity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        state = self.root / ".agents" / "state"
        state.mkdir(parents=True)
        t = datetime.datetime.now(datetime.timezone.utc)
        (state / "linkedin_read.json").write_text(json.dumps({
            "version": 1, "started_at": t.isoformat(),
            "expires_at": (t + datetime.timedelta(minutes=30)).isoformat(),
            "max_pages": 5, "pages_granted": 0, "pages_loaded": 0, "pages_reported": 0,
            "granted_url": None,
            "allowed": ["https://www.linkedin.com/in/jane-doe-example/recent-activity/"],
            "last_grant_at": None}), encoding="utf-8")
        self.env = dict(os.environ, SUBMIT_GUARD_ROOT=str(self.root), CLAUDE_PROJECT_DIR=str(REPO))

    def run_cmd(self, command, payload, cwd):
        proc = subprocess.run(command, shell=True, cwd=cwd, input=json.dumps(payload),
                              capture_output=True, text=True, env=self.env, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout.strip() or "{}")

    def test_claude_registration_enforces_read_only_mode(self):
        entries = claude_guard_entries()
        self.assertTrue(entries, f"no PreToolUse hook {CLAUDE_CMD!r} in .claude/settings.json")
        matcher, command = entries[0]
        for name in ("mcp__playwright__browser_navigate", "mcp__agent-browser__agent_browser_open",
                     "mcp__camofox-browser__camofox_navigate"):
            self.assertTrue(re.fullmatch(matcher, name), f"matcher {matcher!r} misses {name}")
        out = self.run_cmd(command, {"session_id": "s1", "hook_event_name": "PreToolUse",
                                     "tool_name": "mcp__playwright__browser_click",
                                     "tool_input": {"element": "Follow", "ref": "e5"}}, REPO)
        spec = out.get("hookSpecificOutput", {})
        self.assertEqual(spec.get("permissionDecision"), "deny",
                         "the registered Claude Code command must enforce the read-only mode")
        self.assertIn("linkedin-read", spec.get("permissionDecisionReason", ""))

    def test_antigravity_registration_enforces_read_only_mode(self):
        entries = antigravity_guard_entries()
        self.assertTrue(entries, f"no enabled PreToolUse hook {AG_CMD!r} in .agents/hooks.json")
        matcher, command = entries[0]
        for name in ("call_mcp_tool", "mcp_playwright_browser_navigate"):
            self.assertTrue(re.fullmatch(matcher, name), f"matcher {matcher!r} misses {name}")
        out = self.run_cmd(command, {"toolCall": {"id": "t1", "name": "call_mcp_tool", "args": {
            "ServerName": "playwright", "ToolName": "browser_click",
            "Arguments": {"element": "Like", "ref": "e9"}}}, "conversationId": "conv-1"},
            REPO / ".agents")
        self.assertEqual(out.get("decision"), "deny",
                         "the registered Antigravity command must enforce the read-only mode")
        self.assertIn("linkedin-read", out.get("reason", ""))

    def test_both_registrations_allow_a_bounded_vertical_wheel_scroll_only(self):
        """Issue #45: the registered commands of both runtimes count a vertical
        browser_mouse_wheel on a loaded page and deny a horizontal one."""
        marker = self.root / ".agents" / "state" / "linkedin_read.json"
        data = json.loads(marker.read_text(encoding="utf-8"))
        data.update(pages_granted=1, pages_loaded=1)
        marker.write_text(json.dumps(data), encoding="utf-8")
        (_, claude_cmd), (_, ag_cmd) = claude_guard_entries()[0], antigravity_guard_entries()[0]

        def claude(args):
            out = self.run_cmd(claude_cmd, {"session_id": "s1", "hook_event_name": "PreToolUse",
                                            "tool_name": "mcp__playwright__browser_mouse_wheel",
                                            "tool_input": args}, REPO)
            return out.get("hookSpecificOutput", {}).get("permissionDecision", "allow")

        def antigravity(args):
            return self.run_cmd(ag_cmd, {"toolCall": {"id": "t1", "name": "call_mcp_tool", "args": {
                "ServerName": "playwright", "ToolName": "browser_mouse_wheel",
                "Arguments": args}}, "conversationId": "conv-1"}, REPO / ".agents").get("decision")

        self.assertEqual(claude({"deltaX": 0, "deltaY": 1000}), "allow")
        self.assertEqual(antigravity({"deltaY": 1000}), "allow")
        self.assertEqual(claude({"deltaX": 500, "deltaY": 0}), "deny")
        self.assertEqual(antigravity({"deltaX": 500, "deltaY": 0}), "deny")
        self.assertEqual(json.loads(marker.read_text(encoding="utf-8"))["scrolls_on_page"], 2)

    def test_both_commands_are_reviewed_in_security_guards(self):
        src = (REPO / "tools" / "security_guards.py").read_text(encoding="utf-8")
        self.assertTrue(f"'PreToolUse:{CLAUDE_CMD}'" in src, "ALLOWED_HOOKS must list the guard")
        self.assertTrue(f'"PreToolUse:{AG_CMD}"' in src, "ALLOWED_ANTIGRAVITY_HOOKS must list the guard")
        self.assertTrue("linkedin_read.json" in src,
                        "the allowlist comments must state that the guard reads and updates the "
                        "LinkedIn-read marker (.agents/state/linkedin_read.json)")
        proc = subprocess.run([sys.executable, "tools/security_guards.py"], cwd=REPO,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
