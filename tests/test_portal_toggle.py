"""S-01 (P-01): portal on/off state lives in the gitignored .agents/state/portals.json.

tools/portal_toggle.py is the only writer of that file. It never edits a tracked
SKILL.md; /scrape reads `override ?? frontmatter default ?? true` through `list`.
Every case runs the fixture's own copy of the tool against a throwaway main checkout.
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

STATE = ".agents/state/portals.json"
LOCAL = ".agents/skills/local-board-search/SKILL.md"


class PortalToggleTests(MainCheckoutFixture):
    EXTRA_FILES = {
        ".agents/skills/plain-search/SKILL.md": "---\nname: plain-search\ndescription: No flag.\n---\n",
        ".agents/skills/plain-search/cli/src/cli.ts": "// cli\n",
        # A generated workflow copy: no cli/, so it is not a portal.
        ".agents/skills/apply/SKILL.md": "---\nname: apply\ndescription: Workflow copy.\n---\n",
    }

    def toggle(self, *args):
        return self.tool("portal_toggle.py", *args)

    def listing(self):
        r = self.toggle("list", "--json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return {p["name"]: p for p in json.loads(r.stdout)["portals"]}

    def test_set_writes_only_the_gitignored_override(self):
        before = (self.main / PORTAL).read_bytes()
        r = self.toggle("set", "demo-search", "true")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads((self.main / STATE).read_text(encoding="utf-8")), {"demo-search": True})
        self.assertEqual((self.main / PORTAL).read_bytes(), before, "tracked SKILL.md must not change")
        self.assertEqual(self.porcelain(), "", "a toggle must leave git status clean")

    def test_list_merges_override_with_frontmatter_default(self):
        ports = self.listing()
        self.assertNotIn("apply", ports, "dirs without cli/src/cli.ts are not portals")
        self.assertEqual(ports["demo-search"]["default"], False)
        self.assertIsNone(ports["demo-search"]["override"])
        self.assertFalse(ports["demo-search"]["enabled"])
        self.assertTrue(ports["plain-search"]["enabled"], "a missing enabled: key means enabled")
        self.toggle("set", "demo-search", "true")
        self.toggle("set", "plain-search", "false")
        ports = self.listing()
        self.assertEqual(ports["demo-search"]["override"], True)
        self.assertTrue(ports["demo-search"]["enabled"])
        self.assertFalse(ports["plain-search"]["enabled"])
        r = self.toggle("get", "demo-search")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "true"))

    def test_list_includes_gitignored_local_portals(self):
        # Discovery must not depend on a gitignore-aware glob: local-* portals are ignored.
        self.write(self.main / LOCAL, "---\nname: local-board-search\ndescription: Local.\n---\n")
        self.write(self.main / ".agents/skills/local-board-search/cli/src/cli.ts", "// cli\n")
        self.assertIn("local-board-search", self.listing())

    def test_clear_restores_the_default(self):
        self.toggle("set", "demo-search", "true")
        self.toggle("set", "plain-search", "false")
        r = self.toggle("clear", "demo-search")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.listing()["demo-search"]["enabled"])
        self.assertFalse(self.listing()["plain-search"]["enabled"])
        r = self.toggle("clear")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.main / STATE).exists(), "clear without a name removes the file")
        self.assertTrue(self.listing()["plain-search"]["enabled"])

    def test_unknown_portal_is_refused_without_writing(self):
        r = self.toggle("set", "nope-search", "true")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertFalse((self.main / STATE).exists())
        r = self.toggle("set", "demo-search", "maybe")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_migrate_moves_a_tracked_toggle_into_the_override(self):
        # A user who flipped the flag in the tracked file before this change.
        self.write(self.main / PORTAL, PORTAL_TEXT.replace("enabled: false", "enabled: true"))
        r = self.toggle("migrate")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads((self.main / STATE).read_text(encoding="utf-8")), {"demo-search": True})
        self.assertEqual((self.main / PORTAL).read_text(encoding="utf-8"), PORTAL_TEXT)
        self.assertEqual(self.porcelain(), "")

    def test_migrate_leaves_other_edits_alone(self):
        changed = PORTAL_TEXT.replace("enabled: false", "enabled: true") + "\nextra line\n"
        self.write(self.main / PORTAL, changed)
        r = self.toggle("migrate")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(PORTAL, r.stdout + r.stderr)
        self.assertEqual((self.main / PORTAL).read_text(encoding="utf-8"), changed)


if __name__ == "__main__":
    unittest.main()
