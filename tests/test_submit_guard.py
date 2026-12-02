"""Tests for tools/submit_guard.py, the PreToolUse hook that keeps the agent from pressing
a final Submit in a browser MCP tool (spec S-04, proposal P-04), and for the separate
fill-in-progress marker in tools/apply_state.py that arms its strict mode.

The hook is exercised the way Claude Code runs it: a PreToolUse JSON payload piped to
`python3 tools/submit_guard.py` on stdin, with the payload shapes the shipped browser
MCP servers really send (playwright: element + target/ref; agent-browser: selector;
camofox-browser: ref/selector/coordinates + expected_accessible_name). SUBMIT_GUARD_ROOT
points the hook at a throwaway repo root holding .agents/state/fill.json.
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
APPLY_STATE = REPO / "tools" / "apply_state.py"
SLUG = "examplecorp_data-engineer"

PW = "mcp__playwright__"
AB = "mcp__agent-browser__"
CF = "mcp__camofox-browser__"


class Base(unittest.TestCase):
    def setUp(self):
        self.assertTrue(HOOK.is_file(), "tools/submit_guard.py does not exist")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".agents" / "state").mkdir(parents=True)

    def arm(self, started_at=None):
        started_at = started_at or datetime.datetime.now(datetime.timezone.utc).isoformat()
        (self.root / ".agents" / "state" / "fill.json").write_text(
            json.dumps({"slug": SLUG, "started_at": started_at}), encoding="utf-8")

    def run_hook(self, tool_name, tool_input, raw=None):
        payload = raw if raw is not None else json.dumps({
            "session_id": "s1", "cwd": str(self.root), "hook_event_name": "PreToolUse",
            "tool_name": tool_name, "tool_input": tool_input})
        env = dict(os.environ, SUBMIT_GUARD_ROOT=str(self.root))
        proc = subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True,
                              text=True, env=env, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout.strip()
        if not out or out == "{}":
            return None
        data = json.loads(out)
        hso = data.get("hookSpecificOutput", {})
        self.assertEqual(hso.get("hookEventName"), "PreToolUse")
        self.assertTrue(hso.get("permissionDecisionReason"))
        self.last_reason = hso.get("permissionDecisionReason")
        return hso.get("permissionDecision")


class DuringFill(Base):
    def setUp(self):
        super().setUp()
        self.arm()

    def test_playwright_click_on_labelled_submit_is_denied(self):
        self.assertEqual(self.run_hook(PW + "browser_click",
                                       {"element": "Submit application button", "target": "e57"}), "deny")

    def test_playwright_click_with_legacy_ref_key_is_denied(self):
        self.assertEqual(self.run_hook(PW + "browser_click",
                                       {"element": "Submit application", "ref": "e57"}), "deny")

    def test_selector_naming_submit_is_denied(self):
        self.assertEqual(self.run_hook(PW + "browser_click", {"target": "#btn-submit"}), "deny")
        self.assertEqual(self.run_hook(AB + "agent_browser_click",
                                       {"selector": "button[type=submit]"}), "deny")
        self.assertEqual(self.run_hook(CF + "camofox_click",
                                       {"tabId": "t1", "ref": "e9",
                                        "expected_accessible_name": "Submit application"}), "deny")

    def test_send_application_is_denied(self):
        self.assertEqual(self.run_hook(PW + "browser_click",
                                       {"element": "Send application", "target": "e3"}), "deny")

    def test_non_english_submit_labels_are_denied(self):
        for label in ("Enviar solicitud", "Envoyer ma candidature", "Absenden", "Bewerbung senden",
                      "Indsend ansøgning", "Inviare candidatura"):
            with self.subTest(label=label):
                self.assertEqual(self.run_hook(PW + "browser_click",
                                               {"element": label, "target": "e9"}), "deny")

    def test_weak_apply_label_is_denied_during_fill(self):
        """During a fill every non-allow decision is deny: a hook 'ask' may not prompt
        under bypassPermissions, so it is not a mechanical guarantee."""
        self.assertEqual(self.run_hook(PW + "browser_click",
                                       {"element": "Apply for this job", "target": "e4"}), "deny")
        self.assertIn("user", self.last_reason.lower(),
                      "the deny reason must tell the agent to hand a possible final submit to the user")

    def test_application_word_is_not_a_submit_match(self):
        self.assertIsNone(self.run_hook(PW + "browser_click",
                                        {"element": "Continue application", "target": "e5"}))

    def test_unresolvable_targets_are_denied_during_fill(self):
        self.assertEqual(self.run_hook(CF + "camofox_click", {"tabId": "t1", "ref": "e12"}), "deny")
        self.assertIn("accessible name", self.last_reason,
                      "the deny reason must tell the agent to re-issue the click with the verbatim accessible name")
        self.assertEqual(self.run_hook(AB + "agent_browser_click", {"selector": "@e12"}), "deny")
        self.assertEqual(self.run_hook(PW + "browser_click", {"target": "f1e12"}), "deny")
        self.assertEqual(self.run_hook(CF + "camofox_click",
                                       {"tabId": "t1", "coordinates": {"x": 10, "y": 20}}), "deny")

    def test_css_selector_without_submit_words_is_allowed_during_fill(self):
        self.assertIsNone(self.run_hook(AB + "agent_browser_click", {"selector": "#first_name"}))

    def test_resolved_non_submit_click_is_allowed(self):
        self.assertIsNone(self.run_hook(PW + "browser_click",
                                        {"element": "First Name text field", "target": "e3"}))
        self.assertIsNone(self.run_hook(PW + "browser_click",
                                        {"element": "Next", "target": "e8"}))

    def test_script_tools_are_denied(self):
        self.assertEqual(self.run_hook(PW + "browser_evaluate", {"function": "() => document.title"}), "deny")
        self.assertEqual(self.run_hook(PW + "browser_run_code_unsafe", {"code": "async (page) => 1"}), "deny")
        self.assertEqual(self.run_hook(AB + "agent_browser_eval", {"script": "1+1"}), "deny")
        self.assertEqual(self.run_hook(CF + "camofox_evaluate", {"tabId": "t1", "expression": "1"}), "deny")

    def test_flow_replay_is_denied(self):
        self.assertEqual(self.run_hook(AB + "agent_browser_flow_run", {"name": "apply"}), "deny")

    def test_typing_with_enter_submit_is_denied(self):
        self.assertEqual(self.run_hook(PW + "browser_type",
                                       {"target": "e3", "text": "Jane", "submit": True}), "deny")
        self.assertEqual(self.run_hook(CF + "camofox_type",
                                       {"tabId": "t1", "ref": "e3", "text": "Jane", "pressEnter": True}), "deny")

    def test_plain_typing_and_fill_form_allowed(self):
        self.assertIsNone(self.run_hook(PW + "browser_type", {"target": "e3", "text": "Jane"}))
        self.assertIsNone(self.run_hook(PW + "browser_fill_form", {"fields": [
            {"target": "e3", "name": "First Name", "type": "textbox", "value": "Jane"}]}))
        self.assertIsNone(self.run_hook(PW + "browser_snapshot", {}))

    def test_enter_and_space_keys_are_denied_during_fill(self):
        self.assertEqual(self.run_hook(PW + "browser_press_key", {"key": "Enter"}), "deny")
        self.assertEqual(self.run_hook(AB + "agent_browser_press", {"key": "Enter"}), "deny")
        self.assertEqual(self.run_hook(CF + "camofox_press", {"tabId": "t1", "key": "Enter"}), "deny")
        self.assertEqual(self.run_hook(PW + "browser_press_key", {"key": "Control+Enter"}), "deny")
        self.assertEqual(self.run_hook(PW + "browser_press_key", {"key": "Space"}), "deny")
        self.assertEqual(self.run_hook(AB + "agent_browser_press", {"key": " "}), "deny")
        self.assertIsNone(self.run_hook(PW + "browser_press_key", {"key": "Tab"}))

    def test_typed_newline_is_denied(self):
        self.assertEqual(self.run_hook(AB + "agent_browser_type",
                                       {"selector": "@e3", "text": "Jane\n"}), "deny")
        self.assertIsNone(self.run_hook(AB + "agent_browser_type", {"selector": "@e3", "text": "Jane"}))

    def test_hook_writes_nothing(self):
        before = sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*"))
        self.run_hook(PW + "browser_click", {"element": "Submit application", "target": "e1"})
        after = sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*"))
        self.assertEqual(before, after)


class OutsideFill(Base):
    def test_labelled_submit_is_denied_even_without_fill(self):
        """Always-on: a forgotten fill-start (or /linkedin-apply, which never sets it) must
        not leave a Submit click unguarded. Deny, not ask: an 'ask' may be auto-approved
        under permissive permission modes, and the user always clicks Submit."""
        self.assertEqual(self.run_hook(PW + "browser_click",
                                       {"element": "Submit application", "target": "e57"}), "deny")
        self.assertEqual(self.run_hook(AB + "agent_browser_click", {"selector": "#submit_app"}), "deny")

    def test_weak_label_outside_fill_has_no_opinion(self):
        """LinkedIn Easy Apply and ordinary browsing must not newly prompt."""
        self.assertIsNone(self.run_hook(PW + "browser_click", {"element": "Apply now", "target": "e4"}))
        self.assertIsNone(self.run_hook(PW + "browser_click", {"element": "Easy Apply", "target": "e5"}))
        self.assertIsNone(self.run_hook(CF + "camofox_click",
                                        {"tabId": "t1", "ref": "e6", "expected_accessible_name": "Confirm"}))

    def test_ordinary_browsing_is_untouched(self):
        self.assertIsNone(self.run_hook(PW + "browser_click", {"target": "e12"}))
        self.assertIsNone(self.run_hook(PW + "browser_click", {"element": "Next page", "target": "e2"}))
        self.assertIsNone(self.run_hook(PW + "browser_press_key", {"key": "Enter"}))
        self.assertIsNone(self.run_hook(PW + "browser_evaluate", {"function": "() => document.title"}))
        self.assertIsNone(self.run_hook(PW + "browser_navigate", {"url": "https://example.com"}))

    def test_script_that_submits_is_denied(self):
        self.assertEqual(self.run_hook(PW + "browser_evaluate",
                                       {"function": "() => document.querySelector('form').requestSubmit()"}), "deny")
        self.assertEqual(self.run_hook(CF + "camofox_evaluate",
                                       {"tabId": "t1", "expression": "document.forms[0].submit()"}), "deny")

    def test_non_browser_tools_ignored(self):
        self.assertIsNone(self.run_hook("Bash", {"command": "echo submit"}))
        self.assertIsNone(self.run_hook("mcp__fetch__fetch", {"url": "https://example.com/submit"}))

    def test_stale_fill_marker_is_inactive(self):
        old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=13)).isoformat()
        self.arm(started_at=old)
        self.assertIsNone(self.run_hook(PW + "browser_evaluate", {"function": "() => 1"}))

    def test_unreadable_fill_marker_counts_as_active(self):
        (self.root / ".agents" / "state" / "fill.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(self.run_hook(PW + "browser_evaluate", {"function": "() => 1"}), "deny")

    def test_marker_of_another_session_is_inactive(self):
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        marker = self.root / ".agents" / "state" / "fill.json"
        marker.write_text(json.dumps({"slug": SLUG, "started_at": now, "session_id": "other"}), encoding="utf-8")
        self.assertIsNone(self.run_hook(PW + "browser_evaluate", {"function": "() => 1"}))
        marker.write_text(json.dumps({"slug": SLUG, "started_at": now, "session_id": "s1"}), encoding="utf-8")
        self.assertEqual(self.run_hook(PW + "browser_evaluate", {"function": "() => 1"}), "deny")

    def test_unparseable_payload_is_denied(self):
        """The matcher routes only browser tools here; a payload the guard cannot read
        cannot be shown safe, and 'ask' is not guaranteed to prompt."""
        self.assertEqual(self.run_hook(None, None, raw="not json at all"), "deny")


class FillMarker(unittest.TestCase):
    """apply_state.py fill-start/fill-done own .agents/state/fill.json and never touch
    the /apply marker (.agents/state/apply.json) that apply_gate_stop.py reads."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        sys.path.insert(0, str(REPO / "tools"))
        self.addCleanup(lambda: sys.path.remove(str(REPO / "tools")))
        import apply_state  # noqa: E402
        self.mod = apply_state
        self.state = self.root / ".agents" / "state"

    def call(self, *argv):
        return self.mod.main(list(argv), root=self.root)

    def test_fill_start_and_done_are_independent_of_apply_marker(self):
        self.assertEqual(self.call("start", SLUG), 0)
        apply_before = (self.state / "apply.json").read_text(encoding="utf-8")
        self.assertEqual(self.call("fill-start", SLUG), 0)
        fill = json.loads((self.state / "fill.json").read_text(encoding="utf-8"))
        self.assertEqual(fill["slug"], SLUG)
        self.assertIn("started_at", fill)
        self.assertEqual((self.state / "apply.json").read_text(encoding="utf-8"), apply_before)

        self.assertEqual(self.call("done", SLUG), 0)
        self.assertFalse((self.state / "apply.json").exists())
        self.assertTrue((self.state / "fill.json").exists(), "`done` must not clear the fill marker")

        self.assertEqual(self.call("start", SLUG), 0)
        self.assertEqual(self.call("fill-done", SLUG), 0)
        self.assertFalse((self.state / "fill.json").exists())
        self.assertTrue((self.state / "apply.json").exists(), "`fill-done` must not clear the /apply marker")

    def test_fill_start_rejects_path_slugs(self):
        self.assertEqual(self.call("fill-start", "../evil"), 1)
        self.assertFalse((self.state / "fill.json").exists())

    def test_cli_round_trip_and_gitignored(self):
        proc = subprocess.run(["git", "check-ignore", "-q", ".agents/state/fill.json"], cwd=REPO)
        self.assertEqual(proc.returncode, 0, ".agents/state/fill.json must be gitignored")
        out = subprocess.run([sys.executable, str(APPLY_STATE), "fill-start", "--help"],
                             capture_output=True, text=True, cwd=REPO)
        self.assertEqual(out.returncode, 0, out.stderr)


if __name__ == "__main__":
    unittest.main()
