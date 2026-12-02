"""S-03 (P-02): user-created portals and templates live in a gitignored local-* namespace.

`.agents/skills/local-*/` and `templates/*/local-*/` are ignored, so writing there never
dirties the main checkout; any other new dir under .agents/skills/ or templates/ is
framework (denied by the hook in every mode, reported as drift).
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


class NamespaceIgnoreTests(MainCheckoutFixture):
    def ignored(self, rel):
        return self.git("check-ignore", "-q", "--no-index", rel, check=False).returncode == 0

    def test_local_namespace_is_ignored_and_shipped_namespace_is_not(self):
        for rel in [".agents/skills/local-board-search/SKILL.md",
                    ".agents/skills/local-board-search/cli/src/cli.ts",
                    "templates/cv/local-fancy/template.tex",
                    "templates/cover_letters/local-plain/TEMPLATE.md"]:
            with self.subTest(rel=rel):
                self.assertTrue(self.ignored(rel))
        for rel in [".agents/skills/board-search/SKILL.md", "templates/cv/fancy/template.tex",
                    ".agents/skills/linkedin-search/SKILL.md", "templates/README.md"]:
            with self.subTest(rel=rel):
                self.assertFalse(self.ignored(rel))

    def test_local_portal_leaves_git_status_clean(self):
        self.write(self.main / ".agents/skills/local-board-search/SKILL.md", "---\nname: local-board-search\n---\n")
        self.write(self.main / "templates/cv/local-fancy/TEMPLATE.md", "# Template: local-fancy\n")
        self.assertEqual(self.porcelain(), "")

    def test_hook_allows_local_and_denies_shared_namespace_in_any_mode(self):
        local = self.main / ".agents/skills/local-board-search/SKILL.md"
        shared = self.main / ".agents/skills/board-search/SKILL.md"
        shared_tpl = self.main / "templates/cv/fancy/template.tex"
        self.assertEqual(self.file_tool("Write", local, content="x")[0], "allow")
        self.assertEqual(self.bash("mkdir -p .agents/skills/local-board-search && "
                                   "echo x > .agents/skills/local-board-search/SKILL.md")[0], "allow")
        for mode in ("operator", "config"):
            self.set_mode(mode)
            with self.subTest(mode=mode):
                self.assertEqual(self.file_tool("Write", shared, content="x")[0], "deny")
                self.assertEqual(self.file_tool("Write", shared_tpl, content="x")[0], "deny")

    def test_new_non_local_portal_dir_is_drift(self):
        self.write(self.main / ".agents/skills/board-search/SKILL.md", "---\nname: board-search\n---\n")
        r = self.tool("check_framework_immutable.py", "--repo", str(self.main))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(".agents/skills/board-search/SKILL.md", r.stdout)


class NamespaceSpecTests(unittest.TestCase):
    def test_gitignore_rules_are_pinned(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import security_guards

        for rule in (".agents/skills/local-*/", "templates/*/local-*/"):
            self.assertTrue(rule in read(".gitignore").splitlines(), "missing %r" % (rule,))
            self.assertIn(rule, security_guards.REQUIRED_IGNORE_RULES)

    def test_no_new_dir_exemption_left(self):
        data = json.loads(read("tools/personalization_paths.json"))
        for entry in data["paths"]:
            self.assertNotEqual(entry.get("drift_exempt"), "new_dir", entry)

    def test_add_portal_writes_the_local_namespace(self):
        text = read(".claude/commands/add-portal.md")
        self.assertTrue("Create `.agents/skills/local-<board>-search/`" in text, "missing %r" % ("Create `.agents/skills/local-<board>-search/`",))
        self.assertFalse("Create `.agents/skills/<name>/`" in text, "unexpected %r" % ("Create `.agents/skills/<name>/`",))
        self.assertFalse("live in the user's fork" in text, "unexpected %r" % ("live in the user's fork",))
        self.assertFalse("CI coverage is also automatic" in text, "unexpected %r" % ("CI coverage is also automatic",))
        self.assertTrue("python3 tools/report_issue.py" in text, "missing %r" % ("python3 tools/report_issue.py",))
        self.assertTrue("git worktree add" in text, "missing %r" % ("git worktree add",))

    def test_add_template_writes_the_local_namespace(self):
        text = read(".claude/commands/add-template.md")
        self.assertTrue("- CV: `templates/cv/local-<name>/`" in text, "missing %r" % ("- CV: `templates/cv/local-<name>/`",))
        self.assertTrue("- Cover letter: `templates/cover_letters/local-<name>/`" in text, "missing %r" % ("- Cover letter: `templates/cover_letters/local-<name>/`",))
        self.assertTrue("find templates -name TEMPLATE.md" in text, "missing %r" % ("find templates -name TEMPLATE.md",))
        self.assertTrue("git worktree add" in text, "missing %r" % ("git worktree add",))


if __name__ == "__main__":
    unittest.main()
