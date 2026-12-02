"""S-10 (P-05): a Claude Code Stop hook runs the drift backstop every turn, mechanically.

S-08's end-of-flow check is a prose step and the pre-commit hook is opt-in, so writes the
PreToolUse guard cannot see (interpreters, scripts) need a hook that always runs. Antigravity
already has `check_framework_immutable.py --hook` as a Stop hook; Claude Code gets
`--claude-stop`, which never blocks or loops (exit 0, no "decision"), fails open, never calls
report_issue.py, and shows paths and counts to the user in a JSON `systemMessage`.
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

COMMAND = 'python3 "$CLAUDE_PROJECT_DIR"/tools/check_framework_immutable.py --claude-stop'
STOP_PAYLOAD = {"session_id": "s1", "transcript_path": "/tmp/transcript.jsonl", "permission_mode": "default",
                "hook_event_name": "Stop", "stop_hook_active": False}


class ClaudeStopHookTests(MainCheckoutFixture):
    def stop(self, raw=None):
        payload = dict(STOP_PAYLOAD, cwd=str(self.main))
        r = subprocess.run([sys.executable, str(self.main / "tools" / "check_framework_immutable.py"), "--claude-stop"],
                           input=raw if raw is not None else json.dumps(payload), cwd=str(self.main),
                           capture_output=True, text=True, env=self.env, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = json.loads(r.stdout) if r.stdout.strip() else {}
        self.assertNotIn("decision", out, "the Stop hook must never block or loop")
        self.assertNotIn("continue", out)
        return out

    def stub_report_issue(self):
        log = self.tmp / "report_called"
        self.write(self.main / "tools/report_issue.py",
                   "if __name__ == '__main__':  # tools/pii_scan.py imports this module\n"
                   f"    open({str(log)!r}, 'w').write('called')\n")
        self.git("add", "tools/report_issue.py")
        self.git("commit", "-q", "-m", "stub")
        return log

    def test_clean_checkout_is_silent(self):
        self.assertNotIn("systemMessage", self.stop())

    def test_untracked_user_area_file_is_surfaced(self):
        log = self.stub_report_issue()
        self.write(self.main / "notes/x.md", "x\n")
        msg = self.stop().get("systemMessage", "")
        self.assertIn("notes/x.md", msg)
        self.assertFalse(log.exists(), "the Stop hook never files issues")

    def test_modified_tracked_tool_is_surfaced(self):
        log = self.stub_report_issue()
        self.write(self.main / "tools/x.py", "changed\n")
        msg = self.stop().get("systemMessage", "")
        self.assertIn("tools/x.py", msg)
        self.assertFalse(log.exists(), "the Stop hook never files issues")

    def test_garbage_stdin_fails_open(self):
        self.write(self.main / "tools/x.py", "changed\n")
        self.stop(raw="not json")

    def test_antigravity_hook_mode_unchanged(self):
        self.write(self.main / "tools/x.py", "changed\n")
        r = self.tool("check_framework_immutable.py", "--hook")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(json.loads(r.stdout), {})
        self.assertIn("tools/x.py", r.stderr)


class StopHookRegistrationTests(unittest.TestCase):
    def test_settings_register_the_stop_hook(self):
        settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        commands = [h.get("command") for g in settings["hooks"].get("Stop", []) for h in g.get("hooks", [])]
        self.assertIn(COMMAND, commands)

    def test_hook_is_allowlisted_and_guards_pass(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import security_guards

        self.assertIn(f"Stop:{COMMAND}", security_guards.ALLOWED_HOOKS)
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "security_guards.py")],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
