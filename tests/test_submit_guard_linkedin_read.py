"""S-02 (P-07): tools/submit_guard.py read-only LinkedIn mode, in both runtimes.

While .agents/state/linkedin_read.json is active (exists, readable, not expired) the guard
turns the browser MCP servers read-only: only named read tools pass, a navigation passes
only to the one granted URL (and consumes the grant), camofox and every interacting tool
are denied, and an Antigravity browser call the guard cannot resolve is denied (fail
closed). Non-browser MCP calls in Antigravity are left alone. An unreadable marker denies
every browser call. An expired marker is inactive.

The marker is written here directly in the schema S-01 specifies (tests/test_linkedin_read_marker.py
checks that tools/linkedin_read.py writes exactly this shape). SUBMIT_GUARD_ROOT points
the guard at the fixture. Synthetic data only.
"""
import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOOK = REPO / "tools" / "submit_guard.py"
JANE_ACTIVITY = "https://www.linkedin.com/in/jane-doe-example/recent-activity/all/"


def now():
    return datetime.datetime.now(datetime.timezone.utc)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".agents" / "state").mkdir(parents=True)
        self.marker_path = self.root / ".agents" / "state" / "linkedin_read.json"

    def arm(self, **over):
        data = {"version": 1,
                "started_at": (now() - datetime.timedelta(minutes=1)).isoformat(),
                "expires_at": (now() + datetime.timedelta(minutes=30)).isoformat(),
                "max_pages": 5, "pages_granted": 1, "pages_loaded": 0, "pages_reported": 0,
                "granted_url": JANE_ACTIVITY,
                "allowed": ["https://www.linkedin.com/in/jane-doe-example/recent-activity/"],
                "last_grant_at": now().isoformat()}
        data.update(over)
        self.marker_path.write_text(json.dumps(data), encoding="utf-8")

    def marker(self):
        return json.loads(self.marker_path.read_text(encoding="utf-8"))

    def run_hook(self, payload, antigravity=False):
        env = dict(os.environ, SUBMIT_GUARD_ROOT=str(self.root))
        argv = [sys.executable, str(HOOK)] + (["--antigravity"] if antigravity else [])
        proc = subprocess.run(argv, input=json.dumps(payload), capture_output=True, text=True,
                              env=env, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout.strip())

    # Claude Code ---------------------------------------------------------------
    def claude(self, tool, tool_input):
        out = self.run_hook({"session_id": "s1", "hook_event_name": "PreToolUse",
                             "tool_name": tool, "tool_input": tool_input})
        if not out:
            return "allow", ""
        spec = out["hookSpecificOutput"]
        return spec["permissionDecision"], spec.get("permissionDecisionReason", "")

    def assert_ro_deny(self, result, label):
        decision, reason = result
        self.assertEqual(decision, "deny", f"{label} must be denied in read-only mode")
        self.assertIn("linkedin-read", reason, f"{label}: deny reason must name the read-only mode")

    # Antigravity ---------------------------------------------------------------
    def ag(self, name, args):
        out = self.run_hook({"toolCall": {"id": "t1", "name": name, "args": args},
                             "conversationId": "conv-1", "hookEventName": "PreToolUse",
                             "workspacePaths": [str(self.root)]}, antigravity=True)
        self.assertIn("decision", out, f"Antigravity output shape expected, got {out}")
        return out["decision"], out.get("reason", "")

    def lazy(self, server, tool, arguments):
        return self.ag("call_mcp_tool", {"ServerName": server, "ToolName": tool,
                                         "Arguments": json.dumps(arguments)})


class ClaudeReadOnly(Base):
    def test_no_marker_means_no_opinion(self):
        self.assertEqual(self.claude("mcp__playwright__browser_navigate",
                                     {"url": "https://www.linkedin.com/feed/"})[0], "allow")
        self.assertEqual(self.claude("mcp__playwright__browser_click",
                                     {"element": "Follow", "ref": "e5"})[0], "allow")

    def test_granted_page_loads_exactly_once(self):
        self.arm()
        self.assertEqual(self.claude("mcp__playwright__browser_navigate",
                                     {"url": "https://linkedin.com/in/jane-doe-example/recent-activity/all"})[0],
                         "allow")
        m = self.marker()
        self.assertIsNone(m["granted_url"], "the guard must consume the grant")
        self.assertEqual(m["pages_loaded"], 1)
        self.assert_ro_deny(self.claude("mcp__playwright__browser_navigate", {"url": JANE_ACTIVITY}),
                            "a second load of a consumed grant")

    def test_any_other_navigation_is_denied(self):
        self.arm()
        for tool, args in (
                ("mcp__playwright__browser_navigate", {"url": "https://www.linkedin.com/feed/"}),
                ("mcp__playwright__browser_navigate",
                 {"url": "https://www.linkedin.com/voyager/api/identity/profiles/jane-doe-example"}),
                ("mcp__playwright__browser_navigate", {"url": "https://example.com/?linkedin-read-probe"}),
                ("mcp__agent-browser__agent_browser_open", {"url": "https://www.linkedin.com/feed/"}),
                ("mcp__playwright__browser_navigate", {})):
            self.assert_ro_deny(self.claude(tool, args), f"{tool} {args}")
        self.assertEqual(self.marker()["granted_url"], JANE_ACTIVITY,
                         "a denied navigation must not consume the grant")

    def test_interacting_tools_are_denied(self):
        self.arm(granted_url=None)
        for tool, args in (
                ("mcp__playwright__browser_click", {"element": "Follow", "ref": "e5"}),
                ("mcp__playwright__browser_type", {"ref": "e3", "text": "hello"}),
                ("mcp__playwright__browser_press_key", {"key": "End"}),
                ("mcp__playwright__browser_evaluate", {"function": "() => document.title"}),
                ("mcp__playwright__browser_select_option", {"ref": "e7", "values": ["a"]}),
                ("mcp__playwright__browser_file_upload", {"paths": ["/tmp/cv.pdf"]}),
                ("mcp__playwright__browser_network_requests", {}),
                ("mcp__playwright__browser_navigate_back", {}),
                ("mcp__playwright__browser_tabs", {"action": "new"}),
                ("mcp__agent-browser__agent_browser_fill", {"selector": "#q", "value": "x"}),
                ("mcp__agent-browser__agent_browser_click", {"selector": "button.like"}),
                ("mcp__agent-browser__agent_browser_reload", {}),
                ("mcp__camofox-browser__camofox_snapshot", {"tabId": "t1"}),
                ("mcp__camofox-browser__camofox_export_storage_state", {}),
                ("mcp__camofox-browser__camofox_import_cookies", {"cookies": []}),
                ("mcp__camofox-browser__camofox_navigate", {"url": JANE_ACTIVITY})):
            self.assert_ro_deny(self.claude(tool, args), tool)

    def test_read_tools_pass(self):
        self.arm(granted_url=None)
        for tool, args in (("mcp__playwright__browser_snapshot", {}),
                           ("mcp__playwright__browser_take_screenshot", {}),
                           ("mcp__playwright__browser_wait_for", {"time": 2}),
                           ("mcp__agent-browser__agent_browser_snapshot", {}),
                           ("mcp__agent-browser__agent_browser_get_text", {"selector": "main"}),
                           ("mcp__agent-browser__agent_browser_get_url", {}),
                           ("mcp__agent-browser__agent_browser_scroll", {"direction": "down"})):
            self.assertEqual(self.claude(tool, args)[0], "allow", tool)

    def test_browser_state_persistence_arguments_are_denied(self):
        self.arm(granted_url=None)
        self.assert_ro_deny(self.claude("mcp__agent-browser__agent_browser_snapshot", {"restore": True}),
                            "restore")
        self.assert_ro_deny(self.claude("mcp__agent-browser__agent_browser_get_text",
                                        {"restoreSave": "always"}), "restoreSave")

    def test_unreadable_marker_fails_closed(self):
        self.marker_path.write_text("{not json", encoding="utf-8")
        self.assertEqual(self.claude("mcp__playwright__browser_snapshot", {})[0], "deny")
        self.assertEqual(self.claude("mcp__playwright__browser_navigate", {"url": JANE_ACTIVITY})[0], "deny")

    def test_expired_marker_is_inactive(self):
        self.arm(expires_at=(now() - datetime.timedelta(minutes=1)).isoformat())
        self.assertEqual(self.claude("mcp__playwright__browser_click",
                                     {"element": "Follow", "ref": "e5"})[0], "allow")


class AntigravityReadOnly(Base):
    def test_lazy_granted_navigation_passes_once(self):
        self.arm()
        self.assertEqual(self.lazy("playwright", "browser_navigate", {"url": JANE_ACTIVITY})[0], "allow")
        self.assertEqual(self.marker()["pages_loaded"], 1)
        decision, reason = self.lazy("playwright", "browser_navigate", {"url": JANE_ACTIVITY})
        self.assertEqual(decision, "deny")
        self.assertIn("linkedin-read", reason)

    def test_lazy_click_and_camofox_are_denied(self):
        self.arm(granted_url=None)
        for server, tool, args in (("playwright", "browser_click", {"element": "Like", "ref": "e9"}),
                                   ("agent-browser", "agent_browser_frobnicate", {}),
                                   ("camofox-browser", "camofox_snapshot", {"tabId": "t1"})):
            decision, reason = self.lazy(server, tool, args)
            self.assertEqual(decision, "deny", tool)
            self.assertTrue(reason.startswith("submit_guard: "), reason)
            self.assertIn("linkedin-read", reason, tool)

    def test_eager_read_tools_resolve_and_pass(self):
        self.arm(granted_url=None)
        self.assertEqual(self.ag("mcp_playwright_browser_snapshot", {})[0], "allow")
        self.assertEqual(self.ag("mcp_agent-browser_agent_browser_get_text", {"selector": "main"})[0], "allow")

    def test_unresolvable_browser_call_fails_closed(self):
        self.arm(granted_url=None)
        decision, reason = self.ag("mcp_agentbrowser_frobnicate", {})
        self.assertEqual(decision, "deny")
        self.assertIn("linkedin-read: unresolved", reason)

    def test_non_browser_mcp_calls_are_left_alone(self):
        self.arm(granted_url=None)
        self.assertEqual(self.ag("mcp_fetch_fetch", {"url": "https://example.com/"})[0], "allow")
        self.assertEqual(self.lazy("notion", "notion-search", {"query": "jobs"})[0], "allow")

    def test_without_marker_unknown_eager_names_stay_allowed(self):
        self.assertEqual(self.ag("mcp_agentbrowser_frobnicate", {})[0], "allow")


if __name__ == "__main__":
    unittest.main()
