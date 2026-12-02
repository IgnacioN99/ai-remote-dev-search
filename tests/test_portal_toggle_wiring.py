"""S-02 (P-01): flows toggle portals through tools/portal_toggle.py, never the tracked SKILL.md.

The 'always' grant for `.agents/skills/*/SKILL.md` is gone, so the real hook denies a
toggle edit to a tracked portal file in operator mode, and the specs point at the tool.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORTAL = ".agents/skills/demo-search/SKILL.md"
PORTAL_TEXT = (
    "---\nname: demo-search\ndescription: Demo portal used by tests.\n"
    "enabled: false  # demo portal, ships disabled\n---\n\n# Demo portal\n\n"
    "Run: bun run .agents/skills/demo-search/cli/src/cli.ts search -q x\n"
)


def git_env() -> dict:
    env = dict(os.environ)
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="Jane Doe",
        GIT_AUTHOR_EMAIL="jane@example.com",
        GIT_COMMITTER_NAME="Jane Doe",
        GIT_COMMITTER_EMAIL="jane@example.com",
    )
    for var in ("ALLOW_FRAMEWORK_COMMIT", "ALLOW_PII_COMMIT", "GUARD_FRAMEWORK_LOG"):
        env.pop(var, None)
    return env


class MainCheckoutFixture(unittest.TestCase):
    """A throwaway MAIN checkout carrying this repo's real tools/, hooks and .gitignore.

    Everything runs from the fixture's own copies (hook, tools, pre-commit), so the
    code under test resolves its repo root to the fixture, never to this checkout.
    """

    EXTRA_FILES: dict = {}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.env = git_env()
        self.main = self.tmp / "main"
        skip = shutil.ignore_patterns("__pycache__", "*.pyc", "new_jobs_summary.*")
        for d in ("tools", ".claude/hooks", ".githooks"):
            shutil.copytree(ROOT / d, self.main / d, ignore=skip)
        shutil.copy(ROOT / ".gitignore", self.main / ".gitignore")
        files = {
            "tools/x.py": "print('framework')\n",
            "README.md": "readme\n",
            PORTAL: PORTAL_TEXT,
            ".agents/skills/demo-search/cli/src/cli.ts": "// demo cli\n",
            "templates/README.md": "# Templates\n",
            "documents/README.md": "# Documents\n",
            "documents/cv/.gitkeep": "",
        }
        files.update(self.EXTRA_FILES)
        for rel, text in files.items():
            self.write(self.main / rel, text)
        self.git("init", "-q", "-b", "master")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")

    # helpers ---------------------------------------------------------------
    def git(self, *args, cwd=None, check=True, env=None):
        r = subprocess.run(["git", *args], cwd=str(cwd or self.main), env=env or self.env,
                           capture_output=True, text=True)
        if check and r.returncode != 0:
            raise AssertionError(f"git {args} failed: {r.stderr}")
        return r

    @staticmethod
    def write(path: Path, text: str):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def tool(self, name, *args, cwd=None):
        return subprocess.run([sys.executable, str(self.main / "tools" / name), *args],
                              cwd=str(cwd or self.main), capture_output=True, text=True,
                              env=self.env, timeout=120)

    def add_worktree(self):
        wt = self.tmp / "wt"
        self.git("worktree", "add", "-q", str(wt), "-b", "dev")
        return wt

    def set_mode(self, mode):
        r = self.tool("set_mode.py", mode)
        self.assertEqual(r.returncode, 0, r.stderr)

    def hook(self, payload, antigravity=False):
        args = [sys.executable, str(self.main / ".claude" / "hooks" / "guard_framework.py")]
        if antigravity:
            args.append("--antigravity")
        r = subprocess.run(args, input=json.dumps(payload), capture_output=True, text=True,
                           env=self.env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        if antigravity:
            out = json.loads(r.stdout)
            return out["decision"], out.get("reason", "")
        if not r.stdout.strip():
            return "allow", ""
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        return out["permissionDecision"], out["permissionDecisionReason"]

    def file_tool(self, tool, path, cwd=None, **tool_input):
        """A real Claude Code PreToolUse payload for Edit/Write/MultiEdit."""
        return self.hook({"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": tool,
                          "cwd": str(cwd or self.main),
                          "tool_input": {"file_path": str(path), **tool_input}})

    def bash(self, command, cwd=None):
        """A real Claude Code PreToolUse payload for the Bash tool."""
        return self.hook({"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                          "cwd": str(cwd or self.main),
                          "tool_input": {"command": command, "description": "eval command"}})

    def run_command(self, command, cwd=None):
        """A real Antigravity PreToolUse payload for run_command."""
        return self.hook({"toolCall": {"name": "run_command",
                                       "args": {"CommandLine": command, "Cwd": str(cwd or self.main)}},
                          "workspacePaths": [str(self.main)]}, antigravity=True)

    def porcelain(self):
        return self.git("status", "--porcelain=v1", "-uall").stdout


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class TrackedToggleDeniedTests(MainCheckoutFixture):
    def test_edit_tool_toggle_on_tracked_portal_is_denied(self):
        decision, reason = self.file_tool("Edit", self.main / PORTAL,
                                          old_string="enabled: false", new_string="enabled: true")
        self.assertEqual(decision, "deny", reason)
        self.assertIn("portal_toggle.py", reason)

    def test_antigravity_toggle_on_tracked_portal_is_denied(self):
        decision, _ = self.hook({"toolCall": {"name": "replace_file_content", "args": {
            "TargetFile": str(self.main / PORTAL), "TargetContent": "enabled: false",
            "ReplacementContent": "enabled: true", "AllowMultiple": "false"}},
            "workspacePaths": [str(self.main)]}, antigravity=True)
        self.assertEqual(decision, "deny")


class ToggleWiringTests(unittest.TestCase):
    def test_no_always_grant_for_portal_skill_files(self):
        data = json.loads(read("tools/personalization_paths.json"))
        for entry in data["paths"]:
            self.assertNotEqual(entry.get("mode"), "always", entry)
            self.assertNotEqual(entry["glob"], ".agents/skills/*/SKILL.md")
            self.assertNotIn("lines", entry)

    def test_setup_uses_the_tool(self):
        text = read(".claude/commands/setup.md")
        self.assertTrue("python3 tools/portal_toggle.py set" in text, "missing %r" % ("python3 tools/portal_toggle.py set",))
        self.assertFalse("edit each of the four Danish `SKILL.md` files" in text, "unexpected %r" % ("edit each of the four Danish `SKILL.md` files",))

    def test_scrape_discovers_and_toggles_through_the_tool(self):
        for rel in (".claude/skills/job-scraper/SKILL.md", ".agents/skills/scrape/SKILL.md"):
            with self.subTest(rel=rel):
                text = read(rel)
                self.assertTrue("python3 tools/portal_toggle.py list --json" in text, "missing %r" % ("python3 tools/portal_toggle.py list --json",))
                self.assertTrue("python3 tools/portal_toggle.py set <portal-name> false" in text, "missing %r" % ("python3 tools/portal_toggle.py set <portal-name> false",))
                self.assertFalse("offer to set that portal's `enabled: false`" in text, "unexpected %r" % ("offer to set that portal's `enabled: false`",))

    def test_reset_clears_the_overrides(self):
        self.assertTrue("python3 tools/portal_toggle.py clear" in read(".claude/commands/reset.md"), "missing %r" % ("python3 tools/portal_toggle.py clear",))

    def test_add_portal_list_uses_the_tool(self):
        self.assertTrue("python3 tools/portal_toggle.py list" in read(".claude/commands/add-portal.md"), "missing %r" % ("python3 tools/portal_toggle.py list",))

    def test_operator_rule_no_longer_grants_the_tracked_toggle(self):
        text = read(".agents/rules/operator-mode.md")
        self.assertTrue("portal_toggle.py" in text, "missing %r" % ("portal_toggle.py",))
        self.assertFalse("a portal's `enabled:` line always" in text, "unexpected %r" % ("a portal's `enabled:` line always",))

    def test_tool_is_preapproved_and_reviewed(self):
        settings = json.loads(read(".claude/settings.json"))
        sys.path.insert(0, str(ROOT / "tools"))
        import security_guards

        for entry in ("Bash(python3 tools/portal_toggle.py:*)", "Bash(python tools/portal_toggle.py:*)"):
            self.assertIn(entry, settings["permissions"]["allow"])
            self.assertIn(entry, security_guards.ALLOWED_PERMISSIONS)

    def test_generated_copies_in_sync(self):
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "sync_agent_skills.py"), "--check"],
                           cwd=str(ROOT), capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
