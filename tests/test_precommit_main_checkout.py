"""S-05 (P-03): the main-checkout pre-commit blocks every staged path, not just non-globbed ones.

Before: `.agents/skills/**` and `templates/**` matched a personalization glob, so edits to
shipped portal code, generated skill copies and templates/README.md committed on master
without ALLOW_FRAMEWORK_COMMIT. After P-01/P-02 nothing personal is tracked, so the main
checkout commits nothing without the explicit override; linked worktrees are unaffected.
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


class PreCommitMainCheckoutTests(MainCheckoutFixture):
    def setUp(self):
        super().setUp()
        # Only the throwaway repo's config is touched; the hook is the fixture's own copy.
        self.git("config", "core.hooksPath", str(self.main / ".githooks"))

    def commit(self, rel, text, cwd=None, env=None):
        base = cwd or self.main
        self.write(base / rel, text)
        self.git("add", "--", rel, cwd=base)
        return self.git("commit", "-q", "-m", f"change {rel}", cwd=base, env=env, check=False)

    def test_toggle_edit_to_tracked_portal_is_blocked(self):
        r = self.commit(PORTAL, PORTAL_TEXT.replace("enabled: false", "enabled: true"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(PORTAL, r.stderr)

    def test_shipped_portal_code_is_blocked(self):
        rel = ".agents/skills/demo-search/cli/src/cli.ts"
        r = self.commit(rel, "// patched\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(rel, r.stderr)

    def test_templates_readme_is_blocked(self):
        r = self.commit("templates/README.md", "# changed\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("templates/README.md", r.stderr)

    def test_new_portal_dir_is_blocked(self):
        r = self.commit(".agents/skills/board-search/SKILL.md", "---\nname: board-search\n---\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("local-", r.stderr, "the message must point to the gitignored local-* namespace")

    def test_override_still_allows(self):
        env = dict(self.env, ALLOW_FRAMEWORK_COMMIT="1")
        r = self.commit(".agents/skills/demo-search/cli/src/cli.ts", "// reviewed merge\n", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_linked_worktree_commits_freely(self):
        wt = self.add_worktree()
        r = self.commit(".agents/skills/demo-search/cli/src/cli.ts", "// fix\n", cwd=wt)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_docstring_no_longer_promises_personalization_commits(self):
        text = (ROOT / ".githooks" / "pre-commit").read_text(encoding="utf-8")
        self.assertNotIn("portal enabled: toggles", text)
        self.assertIn("ALLOW_FRAMEWORK_COMMIT", text)


if __name__ == "__main__":
    unittest.main()
