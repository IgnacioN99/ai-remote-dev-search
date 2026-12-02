"""S-08 (P-05): the drift backstop sees every non-ignored write and runs at the end of every flow.

The edit-time hook cannot see writes made inside interpreters or scripts, so
tools/check_framework_immutable.py is the backstop. It now also lists untracked,
non-ignored paths OUTSIDE the framework dirs (cv/*.cls, a root-level notes file, ...),
exits 1 for them, but never sends those user-area paths to report_issue.py (their names
can be personal). Every user-facing command and skill ends by running it.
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

FLOW_SPECS = [f".claude/commands/{p.name}" for p in sorted((ROOT / ".claude" / "commands").glob("*.md"))] + [
    ".claude/skills/job-scraper/SKILL.md",
    ".claude/skills/upskill/SKILL.md",
]


class UntrackedAnywhereTests(MainCheckoutFixture):
    def check(self, *extra):
        return self.tool("check_framework_immutable.py", "--repo", str(self.main), *extra)

    def stub_report_issue(self):
        log = self.tmp / "report_args.json"
        self.write(self.main / "tools/report_issue.py",
                   "import json, sys\n"
                   "if __name__ == '__main__':  # tools/pii_scan.py imports this module\n"
                   f"    open({str(log)!r}, 'w').write(json.dumps(sys.argv[1:]))\n")
        self.git("add", "tools/report_issue.py")
        self.git("commit", "-q", "-m", "stub")
        return log

    def test_untracked_user_area_file_is_listed_and_fails(self):
        self.write(self.main / "cv/awesome-cv.cls", "% class\n")
        self.write(self.main / "notes/today.md", "x\n")
        r = self.check()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("cv/awesome-cv.cls", r.stdout)
        self.assertIn("notes/today.md", r.stdout)
        self.assertIn("not ignored", r.stdout)

    def test_gitignored_outputs_still_pass(self):
        self.write(self.main / "job_search_tracker.csv", "company,role\n")
        self.write(self.main / "cv/main_acme_engineer.tex", "% cv\n")
        self.write(self.main / "CLAUDE.md.personal", "# Profile for Jane Doe\n")
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_report_never_files_user_area_paths(self):
        log = self.stub_report_issue()
        self.write(self.main / "notes/jane-doe-salary.md", "x\n")
        r = self.check("--report")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertFalse(log.exists(), "no framework drift -> no issue filed")
        self.write(self.main / "tools/x.py", "changed\n")
        r = self.check("--report")
        self.assertEqual(r.returncode, 1)
        args = json.loads(log.read_text(encoding="utf-8"))
        body = args[args.index("--body") + 1]
        self.assertIn("tools/x.py", body)
        self.assertNotIn("jane-doe-salary", body)


class EveryFlowEndsWithDriftCheckTests(unittest.TestCase):
    def test_every_user_facing_flow_runs_the_backstop(self):
        self.assertGreaterEqual(len(FLOW_SPECS), 15, FLOW_SPECS)
        for rel in FLOW_SPECS:
            with self.subTest(spec=rel):
                text = (ROOT / rel).read_text(encoding="utf-8")
                self.assertTrue("python3 tools/check_framework_immutable.py --report" in text, "missing %r" % ("python3 tools/check_framework_immutable.py --report",))

    def test_generators_check_after_returning_to_operator_mode(self):
        for name in ("add-portal", "add-template"):
            with self.subTest(command=name):
                text = (ROOT / ".claude" / "commands" / f"{name}.md").read_text(encoding="utf-8")
                last_operator = text.rfind("python3 tools/set_mode.py operator")
                last_check = text.rfind("python3 tools/check_framework_immutable.py --report")
                self.assertGreaterEqual(last_operator, 0, "no return to operator mode")
                self.assertGreater(last_check, last_operator,
                                   "the drift check must run after the last `set_mode.py operator`")


if __name__ == "__main__":
    unittest.main()
