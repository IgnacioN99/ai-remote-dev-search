"""The submit guard must be registered as a mechanical PreToolUse hook and reviewed in
tools/security_guards.py (spec S-04, proposal P-04, user note 4), and every output the
new steps write must land in a gitignored path (user note 5).
"""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SETTINGS = REPO / ".claude" / "settings.json"
COMMAND = 'python3 "$CLAUDE_PROJECT_DIR"/tools/submit_guard.py'
GUARD_FRAMEWORK = 'python3 "$CLAUDE_PROJECT_DIR"/.claude/hooks/guard_framework.py'

BROWSER_TOOLS = [
    "mcp__playwright__browser_click", "mcp__playwright__browser_evaluate",
    "mcp__playwright__browser_run_code_unsafe", "mcp__playwright__browser_press_key",
    "mcp__playwright__browser_type", "mcp__agent-browser__agent_browser_click",
    "mcp__agent-browser__agent_browser_eval", "mcp__agent-browser__agent_browser_flow_run",
    "mcp__camofox-browser__camofox_click", "mcp__camofox-browser__camofox_evaluate",
    "mcp__camofox-browser__camofox_type",
]
OTHER_TOOLS = ["Bash", "Edit", "Write", "Read", "mcp__fetch__fetch", "WebFetch"]


def pretooluse_entries():
    data = json.loads(SETTINGS.read_text(encoding="utf-8"))
    return data.get("hooks", {}).get("PreToolUse", [])


class Registration(unittest.TestCase):
    def guard_entry(self):
        for entry in pretooluse_entries():
            for hook in entry.get("hooks", []):
                if hook.get("command") == COMMAND:
                    return entry, hook
        self.fail(f"no PreToolUse hook with command {COMMAND!r} in .claude/settings.json")

    def test_hook_registered_with_browser_matcher(self):
        entry, hook = self.guard_entry()
        self.assertEqual(hook.get("type"), "command")
        self.assertIsInstance(hook.get("timeout"), int)
        matcher = entry.get("matcher", "")
        for name in BROWSER_TOOLS:
            self.assertTrue(re.fullmatch(matcher, name), f"matcher {matcher!r} misses {name}")
        for name in OTHER_TOOLS:
            self.assertFalse(re.fullmatch(matcher, name), f"matcher {matcher!r} must not match {name}")

    def test_script_exists_under_tools(self):
        self.assertTrue((REPO / "tools" / "submit_guard.py").is_file())

    def test_existing_hooks_unchanged(self):
        entries = pretooluse_entries()
        framework = [e for e in entries
                     if any(h.get("command") == GUARD_FRAMEWORK for h in e.get("hooks", []))]
        self.assertEqual(len(framework), 1)
        # The operator-mode guard also covers Bash (shell writes) since the
        # operator-flows change; security_guards.REQUIRED_GUARD_TOOLS pins the set.
        self.assertEqual(framework[0]["matcher"], "Edit|Write|MultiEdit|NotebookEdit|Bash")
        stop = json.loads(SETTINGS.read_text(encoding="utf-8"))["hooks"]["Stop"]
        self.assertIn('python3 "$CLAUDE_PROJECT_DIR"/.claude/hooks/apply_gate_stop.py',
                      [h["command"] for e in stop for h in e["hooks"]])

    def test_security_guards_allowlists_the_hook_and_passes(self):
        src = (REPO / "tools" / "security_guards.py").read_text(encoding="utf-8")
        self.assertIn(f"'PreToolUse:{COMMAND}'", src,
                      "ALLOWED_HOOKS in tools/security_guards.py must list the submit guard")
        proc = subprocess.run([sys.executable, "tools/security_guards.py"], cwd=REPO,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_new_outputs_are_gitignored(self):
        for path in ("documents/applications/examplecorp_data-engineer/form_answers.md",
                     "company_research/example-corp.json",
                     ".agents/state/fill.json"):
            proc = subprocess.run(["git", "check-ignore", "-q", path], cwd=REPO)
            self.assertEqual(proc.returncode, 0, f"{path} must be gitignored")


if __name__ == "__main__":
    unittest.main()
