"""S-07 (P-05, binding user scope): the Claude Code PreToolUse guard also sees the Bash tool.

Before: .claude/settings.json matched only Edit|Write|MultiEdit|NotebookEdit, so
`echo x > .agents/skills/<portal>/SKILL.md` or `sed -i` in the main checkout bypassed the
guard (finding A-06). The Antigravity run_command path already parsed shell write targets;
the same parser and decide() now serve the Claude Code Bash tool, and in the main checkout
the only writable paths are gitignored ones. Every case feeds the real hook entry point the
real PreToolUse JSON payload on stdin.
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

GUARD_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit", "Bash"}


class ClaudeBashGuardTests(MainCheckoutFixture):
    def test_bash_redirect_into_tracked_portal_skill_is_denied(self):
        decision, reason = self.bash(f"echo x > {PORTAL}")
        self.assertEqual(decision, "deny", reason)
        self.assertIn("SKILL.md", reason)

    def test_bash_toggle_via_sed_is_denied(self):
        self.assertEqual(self.bash(f"sed -i 's/enabled: false/enabled: true/' {PORTAL}")[0], "deny")

    def test_bash_writes_into_untracked_portal_dir_are_denied(self):
        # The state of a checkout that ran /add-portal before this change.
        self.write(self.main / ".agents/skills/wttj-search/SKILL.md", "---\nname: wttj-search\n---\n")
        for cmd in ["echo x > .agents/skills/wttj-search/SKILL.md",
                    "sed -i 's/a/b/' .agents/skills/wttj-search/SKILL.md",
                    "cd .agents/skills/wttj-search && echo x >> SKILL.md",
                    "printf 'x' | tee .agents/skills/wttj-search/notes.md",
                    "touch templates/cv/fancy/template.tex"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.bash(cmd)[0], "deny")

    def test_bash_writes_to_gitignored_outputs_are_allowed(self):
        for cmd in ["echo 'company,role' > job_search_tracker.csv",
                    "python3 tools/x.py > job_scraper/seen_jobs.json",
                    "mkdir -p .agents/state && echo '{}' > .agents/state/portals.json",
                    "echo x > cv/main_acme_engineer.tex",
                    "echo x > CLAUDE.md.personal",
                    "echo x > scratch/notes.md",
                    "echo x > /dev/null",
                    "cat README.md", "git status -s", "ls -la .agents/skills"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.bash(cmd), ("allow", ""))

    def test_bash_in_linked_worktree_is_allowed(self):
        wt = self.add_worktree()
        self.assertEqual(self.bash("echo x > tools/x.py", cwd=wt)[0], "allow")
        self.assertEqual(self.bash(f"echo x > {PORTAL}", cwd=wt)[0], "allow")

    def test_new_non_ignored_file_outside_framework_dirs_is_denied(self):
        decision, reason = self.bash("echo x > notes/today.md")
        self.assertEqual(decision, "deny")
        self.assertIn("gitignored", reason)
        self.assertEqual(self.file_tool("Write", self.main / "notes/today.md", content="x")[0], "deny")
        self.assertEqual(self.run_command("echo x > notes/today.md")[0], "deny")

    def test_unparseable_or_opaque_commands_never_deny(self):
        # Documented limit: interpreters and broken quoting are left to the drift check.
        for cmd in ["echo 'unbalanced > tools/x.py", "python3 -c \"open('tools/x.py','w')\"",
                    "echo x > $OUT"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.bash(cmd), ("allow", ""))

    def test_malformed_payload_fails_open(self):
        for payload in [{"tool_name": "Bash"}, {"tool_name": "Bash", "tool_input": {"command": 3}}]:
            with self.subTest(payload=payload):
                self.assertEqual(self.hook(payload)[0], "allow")


class RegistrationTests(unittest.TestCase):
    def test_settings_route_bash_through_the_guard(self):
        settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        groups = [g for g in settings["hooks"]["PreToolUse"]
                  if any("guard_framework.py" in h.get("command", "") for h in g.get("hooks", []))]
        self.assertEqual(len(groups), 1, groups)
        self.assertTrue(GUARD_TOOLS <= set(groups[0]["matcher"].split("|")), groups[0]["matcher"])

    def test_operator_rule_states_the_mechanical_boundary(self):
        text = (ROOT / ".agents" / "rules" / "operator-mode.md").read_text(encoding="utf-8")
        self.assertTrue("In the main checkout, write only to gitignored paths." in text, "missing %r" % ("In the main checkout, write only to gitignored paths.",))
        self.assertTrue("Bash" in text, "missing %r" % ("Bash",))


class SecurityGuardMatcherTests(unittest.TestCase):
    """tools/security_guards.py must fail when the guard stops covering a write tool."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "tools").mkdir()
        shutil.copy(ROOT / "tools" / "security_guards.py", self.root / "tools" / "security_guards.py")
        shutil.copy(ROOT / ".gitignore", self.root / ".gitignore")
        (self.root / ".claude").mkdir()
        self.settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        (self.root / ".agents" / "skills" / "x" / "cli").mkdir(parents=True)
        (self.root / ".agents" / "skills" / "x" / "cli" / "package.json").write_text('{"name": "x"}')
        shutil.copy(ROOT / ".agents" / "hooks.json", self.root / ".agents" / "hooks.json")

    def run_guards(self):
        (self.root / ".claude" / "settings.json").write_text(json.dumps(self.settings), encoding="utf-8")
        return subprocess.run([sys.executable, str(self.root / "tools" / "security_guards.py")],
                              capture_output=True, text=True, timeout=60)

    def test_shipped_settings_pass(self):
        r = self.run_guards()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_guard_without_bash_fails(self):
        for group in self.settings["hooks"]["PreToolUse"]:
            if "guard_framework.py" in group["hooks"][0]["command"]:
                group["matcher"] = "Edit|Write|MultiEdit|NotebookEdit"
        r = self.run_guards()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("Bash", r.stdout)


if __name__ == "__main__":
    unittest.main()
