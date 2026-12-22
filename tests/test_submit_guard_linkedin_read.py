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


WHEEL = "mcp__playwright__browser_mouse_wheel"
COORD = (("browser_mouse_click_xy", {"x": 640, "y": 400, "element": "Next"}),
         ("browser_mouse_drag_xy", {"startX": 1, "startY": 2, "endX": 3, "endY": 4}),
         ("browser_mouse_down", {}), ("browser_mouse_up", {"button": "left"}),
         ("browser_mouse_move_xy", {"x": 10, "y": 10}))


class ClaudeScroll(Base):
    """Issue #45: playwright's only scroll tool (browser_mouse_wheel, --caps=vision) is
    allowed in read-only mode as a bounded vertical scroll, capped per loaded page."""

    def loaded(self, **over):
        self.arm(**dict(dict(granted_url=None, pages_loaded=1, pages_reported=0), **over))

    def test_vertical_scroll_passes_and_is_counted_across_calls(self):
        self.loaded()
        self.assertEqual(self.claude(WHEEL, {"deltaX": 0, "deltaY": 1200})[0], "allow")
        self.assertEqual(self.claude(WHEEL, {"deltaY": -800})[0], "allow")
        self.assertEqual(self.claude(WHEEL, {"deltaY": 3000})[0], "allow")
        self.assertEqual(self.marker()["scrolls_on_page"], 3)

    def test_horizontal_oversized_and_malformed_scrolls_are_denied_and_not_counted(self):
        self.loaded()
        for args in ({"deltaX": 300, "deltaY": 500}, {"deltaX": -1, "deltaY": 0},
                     {"deltaY": 3001}, {"deltaY": -5000}, {"deltaY": 0}, {},
                     {"deltaY": True}, {"deltaY": "lots"}, {"deltaY": float("1e309")},
                     {"deltaY": 500, "DELTAY": 99999}, {"deltaY": 500, "x": 10}):
            self.assert_ro_deny(self.claude(WHEEL, args), f"wheel {args}")
        self.assertEqual(self.marker().get("scrolls_on_page", 0), 0,
                         "a denied scroll must not be counted")

    def test_scroll_before_any_page_is_loaded_is_denied(self):
        self.arm(granted_url=None)
        self.assert_ro_deny(self.claude(WHEEL, {"deltaY": 600}), "scroll with no loaded page")

    def test_cap_per_page_then_reset_by_the_next_granted_page(self):
        self.loaded(scrolls_on_page=29)
        self.assertEqual(self.claude(WHEEL, {"deltaY": 900})[0], "allow")
        self.assertEqual(self.marker()["scrolls_on_page"], 30)
        decision, reason = self.claude(WHEEL, {"deltaY": 900})
        self.assertEqual(decision, "deny")
        self.assertIn("linkedin-read", reason)
        self.assertIn("scroll cap", reason)
        self.assertNotIn("unresolved", reason)
        self.assertEqual(self.marker()["scrolls_on_page"], 30)
        # the next page is granted and loaded: the count starts again
        m = self.marker()
        m["granted_url"] = JANE_ACTIVITY
        self.marker_path.write_text(json.dumps(m), encoding="utf-8")
        self.assertEqual(self.claude("mcp__playwright__browser_navigate", {"url": JANE_ACTIVITY})[0],
                         "allow")
        self.assertEqual(self.marker()["scrolls_on_page"], 0)
        self.assertEqual(self.claude(WHEEL, {"deltaY": 900})[0], "allow")
        self.assertEqual(self.marker()["scrolls_on_page"], 1)

    def test_coordinate_mouse_tools_are_denied_in_read_mode(self):
        self.loaded()
        for tool, args in COORD:
            self.assert_ro_deny(self.claude("mcp__playwright__" + tool, args), tool)

    def test_scroll_cap_constants_match_linkedin_read(self):
        sys.path.insert(0, str(REPO / "tools"))
        try:
            import linkedin_read
        finally:
            sys.path.pop(0)
        self.assertEqual(linkedin_read.SCROLL_TOOL, "browser_mouse_wheel")
        self.assertEqual((linkedin_read.MAX_SCROLL_DELTA, linkedin_read.MAX_SCROLLS_PER_PAGE),
                         (3000, 30))


class CoordinateToolsOutsideReadMode(Base):
    """No read marker: the coordinate click tools are never a way around the submit guard."""

    def fill(self):
        (self.root / ".agents" / "state" / "fill.json").write_text(json.dumps(
            {"slug": "examplecorp_data-engineer", "started_at": now().isoformat()}), encoding="utf-8")

    def test_coordinate_clicks_are_denied_during_a_fill_even_with_a_harmless_label(self):
        self.fill()
        for tool, args in COORD[:4]:
            self.assertEqual(self.claude("mcp__playwright__" + tool, args)[0], "deny", tool)
            self.assertEqual(self.lazy("playwright", tool, args)[0], "deny", tool)
            self.assertEqual(self.ag("mcp_playwright_" + tool, args)[0], "deny", tool)

    def test_coordinate_clicks_are_denied_outside_a_fill(self):
        for tool, args in COORD[:4]:
            self.assertEqual(self.claude("mcp__playwright__" + tool, args)[0], "deny", tool)

    def test_wheel_cannot_press_anything_and_stays_allowed_during_a_fill(self):
        self.fill()
        self.assertEqual(self.claude(WHEEL, {"deltaX": 0, "deltaY": 400})[0], "allow")
        self.assertEqual(self.lazy("playwright", "browser_mouse_wheel", {"deltaY": 400})[0], "allow")
        self.assertEqual(self.ag("mcp_playwright_browser_mouse_wheel", {"deltaY": 400})[0], "allow")

    def test_coordinate_move_is_denied_during_a_fill_only(self):
        move = {"x": 1, "y": 2}
        self.assertEqual(self.claude("mcp__playwright__browser_mouse_move_xy", move)[0], "allow")
        self.fill()
        self.assertEqual(self.claude("mcp__playwright__browser_mouse_move_xy", move)[0], "deny")
        self.assertEqual(self.lazy("playwright", "browser_mouse_move_xy", move)[0], "deny")
        self.assertEqual(self.ag("mcp_playwright_browser_mouse_move_xy", move)[0], "deny")


class AntigravityScroll(Base):
    def loaded(self, **over):
        self.arm(**dict(dict(granted_url=None, pages_loaded=1), **over))

    def test_lazy_and_eager_vertical_scroll_pass_and_count(self):
        self.loaded()
        self.assertEqual(self.lazy("playwright", "browser_mouse_wheel", {"deltaX": 0, "deltaY": 1500})[0],
                         "allow")
        self.assertEqual(self.ag("call_mcp_tool", {"ServerName": "playwright",
                                                   "ToolName": "browser_mouse_wheel",
                                                   "Arguments": {"deltaY": "-700"}})[0], "allow")
        self.assertEqual(self.ag("mcp_playwright_browser_mouse_wheel", {"deltaY": 700})[0], "allow")
        self.assertEqual(self.marker()["scrolls_on_page"], 3)

    def test_lazy_and_eager_bad_scrolls_are_denied(self):
        self.loaded()
        for args in ({"deltaX": 200, "deltaY": 200}, {"deltaY": 4000}, {"deltaY": "1e9"}):
            decision, reason = self.lazy("playwright", "browser_mouse_wheel", args)
            self.assertEqual(decision, "deny", args)
            self.assertIn("linkedin-read", reason)
            self.assertNotIn("unresolved", reason)
            self.assertEqual(self.ag("mcp_playwright_browser_mouse_wheel", args)[0], "deny", args)
        self.assertEqual(self.marker().get("scrolls_on_page", 0), 0)

    def test_cap_reached_denies_in_antigravity(self):
        self.loaded(scrolls_on_page=30)
        decision, reason = self.lazy("playwright", "browser_mouse_wheel", {"deltaY": 500})
        self.assertEqual(decision, "deny")
        self.assertIn("scroll cap", reason)

    def test_coordinate_tools_are_denied_in_read_mode(self):
        self.loaded()
        for tool, args in COORD:
            decision, reason = self.lazy("playwright", tool, args)
            self.assertEqual(decision, "deny", tool)
            self.assertIn("linkedin-read", reason, tool)
            self.assertEqual(self.ag("mcp_playwright_" + tool, args)[0], "deny", tool)


if __name__ == "__main__":
    unittest.main()
