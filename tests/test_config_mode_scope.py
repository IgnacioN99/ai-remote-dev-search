"""S-06 (P-04): config mode is no longer a 4-hour licence to edit shared portal and template code.

/setup, /reset and /expand write only gitignored .personal copies and state files, so they
no longer switch modes; /add-portal and /add-template keep the switch, and their only
grants are the gitignored local-* globs. In config mode the real hook still denies every
tracked file under .agents/skills/ and templates/.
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


class ConfigModeHookTests(MainCheckoutFixture):
    def test_config_mode_does_not_unlock_shared_code(self):
        self.set_mode("config")
        cases = [
            ("Edit", self.main / ".agents/skills/demo-search/cli/src/cli.ts",
             {"old_string": "// demo cli", "new_string": "// patched"}),
            ("Write", self.main / "templates/README.md", {"content": "# changed\n"}),
            ("Write", self.main / ".agents/skills/apply/SKILL.md", {"content": "generated copy\n"}),
        ]
        for tool, path, extra in cases:
            with self.subTest(path=str(path)):
                self.assertEqual(self.file_tool(tool, path, **extra)[0], "deny")


class ConfigModeSpecTests(unittest.TestCase):
    def test_profile_commands_no_longer_switch_mode(self):
        for name in ("setup", "reset", "expand"):
            for rel in (f".claude/commands/{name}.md", f".agents/skills/{name}/SKILL.md"):
                with self.subTest(rel=rel):
                    self.assertFalse("set_mode.py" in read(rel), "unexpected %r" % ("set_mode.py",))

    def test_generators_keep_the_switch(self):
        for name in ("add-portal", "add-template"):
            with self.subTest(command=name):
                text = read(f".claude/commands/{name}.md")
                self.assertTrue(f"python3 tools/set_mode.py config --by /{name}" in text, "missing %r" % (f"python3 tools/set_mode.py config --by /{name}",))
                self.assertTrue("python3 tools/set_mode.py operator" in text, "missing %r" % ("python3 tools/set_mode.py operator",))

    def test_config_grants_are_only_the_local_namespace(self):
        data = json.loads(read("tools/personalization_paths.json"))
        globs = {e["glob"] for e in data["paths"]}
        self.assertEqual(globs, {".agents/skills/local-*/**", "templates/*/local-*/**"})
        for entry in data["paths"]:
            self.assertEqual(entry.get("mode"), "config", entry)
        doc = " ".join(data["_doc"])
        self.assertFalse("/setup" in doc, "unexpected %r" % ("/setup",))
        self.assertFalse("/expand" in doc, "unexpected %r" % ("/expand",))

    def test_operator_rule_names_only_the_generators(self):
        lines = [l for l in read(".agents/rules/operator-mode.md").splitlines() if "**Config mode**" in l]
        self.assertEqual(len(lines), 1, lines)
        for name in ("/setup", "/reset", "/expand"):
            self.assertNotIn(name, lines[0])
        self.assertIn("/add-portal", lines[0])
        self.assertIn("/add-template", lines[0])


if __name__ == "__main__":
    unittest.main()
