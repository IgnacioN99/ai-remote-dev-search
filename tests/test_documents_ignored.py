"""S-09 (P-08): everything under documents/ is ignored except README.md and the .gitkeep skeleton.

/setup reads documents/**/* as personal source material, but only named subfolders were
ignored, so a file at documents/ root or in a new subfolder showed up in git status and
could be committed by `git add -A`.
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


class DocumentsIgnoreTests(MainCheckoutFixture):
    def test_any_personal_file_under_documents_is_ignored(self):
        for rel in ["documents/notes.md", "documents/newdir/offer.txt", "documents/cv/cv.docx",
                    "documents/applications/acme/brief.md", "documents/deep/er/x.md"]:
            self.write(self.main / rel, "personal\n")
        self.write(self.main / "documents/newdir/.gitkeep", "")
        status = self.porcelain()
        self.assertNotIn("notes.md", status)
        self.assertNotIn("offer.txt", status)
        self.assertNotIn("x.md", status)
        # The skeleton stays trackable.
        self.assertIn("documents/newdir/.gitkeep", status)

    def test_skeleton_is_not_ignored(self):
        for rel in ["documents/README.md", "documents/cv/.gitkeep", "documents/memory/.gitkeep"]:
            with self.subTest(rel=rel):
                r = self.git("check-ignore", "-q", "--no-index", rel, check=False)
                self.assertNotEqual(r.returncode, 0)

    def test_hook_allows_writes_anywhere_under_documents(self):
        self.assertEqual(self.file_tool("Write", self.main / "documents/notes.md", content="x")[0], "allow")
        self.assertEqual(self.bash("echo x > documents/newdir/offer.txt")[0], "allow")


class DocumentsSpecTests(unittest.TestCase):
    def test_new_negations_are_reviewed(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import security_guards

        lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertTrue("documents/**" in lines, "missing %r" % ("documents/**",))
        for neg in ("!documents/**/", "!documents/README.md", "!documents/**/.gitkeep"):
            self.assertTrue(neg in lines, "missing %r" % (neg,))
            self.assertIn(neg, security_guards.ALLOWED_IGNORE_NEGATIONS)
        self.assertIn("documents/**", security_guards.REQUIRED_IGNORE_RULES)
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "security_guards.py")],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_reset_documents_scope_covers_the_root_and_new_folders(self):
        text = (ROOT / ".claude" / "commands" / "reset.md").read_text(encoding="utf-8")
        self.assertTrue("find documents -mindepth 1 -type f ! -name .gitkeep ! -path documents/README.md -delete" in text, "missing %r" % ("find documents -mindepth 1 -type f ! -name .gitkeep ! -path documents/README.md -delete",))
        # The per-folder lines the existing reset tests pin stay in place.
        self.assertTrue("rm -f documents/cv/*" in text, "missing %r" % ("rm -f documents/cv/*",))


if __name__ == "__main__":
    unittest.main()
