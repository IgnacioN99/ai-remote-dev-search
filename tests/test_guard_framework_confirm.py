"""`linkedin_read.py clear-cooldown --confirm` always asks the human, in both runtimes.

The job-scraper skill pre-approves `python3 tools/linkedin_read.py:*`, so the operator-mode
guard (.claude/hooks/guard_framework.py, already registered for Claude Code's Bash and
Antigravity's run_command) forces a prompt for this one command: Claude Code gets
permissionDecision "ask", Antigravity gets "force_ask" (ignores a cached Always-Allow grant).
Every other linkedin_read.py command, and clear-cooldown without --confirm, stays unprompted.

The registered command strings are read from .claude/settings.json and .agents/hooks.json and
run as each runtime runs them. Synthetic commands only.
"""
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CLAUDE_CMD = 'python3 "$CLAUDE_PROJECT_DIR"/.claude/hooks/guard_framework.py'
AG_CMD = "python3 ../.claude/hooks/guard_framework.py --antigravity"

CONFIRM = [
    "python3 tools/linkedin_read.py clear-cooldown --confirm",
    "python tools/linkedin_read.py clear-cooldown --confirm",
    "python3 ./tools/linkedin_read.py clear-cooldown --confirm",
    "python3   tools/linkedin_read.py    clear-cooldown     --confirm",
    "./tools/linkedin_read.py clear-cooldown --confirm",
    "python3 /home/jane/repo/tools/linkedin_read.py clear-cooldown --confirm",
    "cd tools && python3 linkedin_read.py clear-cooldown --confirm",
    "PYTHONUTF8=1 python3 tools/linkedin_read.py clear-cooldown --confirm",
    "env PYTHONUTF8=1 python3 tools/linkedin_read.py clear-cooldown --confirm",
    "python3 tools/linkedin_read.py status && python3 tools/linkedin_read.py clear-cooldown --confirm",
    "python3 tools/linkedin_read.py status; python3 tools/linkedin_read.py clear-cooldown --confirm",
    "python3 tools/linkedin_read.py clear-cooldown --confirm | cat",
    "python3 tools/linkedin_read.py clear-cooldown --conf",
    "python3 tools/linkedin_read.py clear-cooldown --c",
    "python3 tools/linkedin_read.py clear-cooldown $FLAG",
    "python3 -m linkedin_read clear-cooldown --confirm",
    "bash -c 'python3 tools/linkedin_read.py clear-cooldown --confirm'",
    "eval \"python3 tools/linkedin_read.py clear-cooldown --confirm\"",
    "python3 -c \"import subprocess; subprocess.run(['python3', 'tools/linkedin_read.py', "
    "'clear-cooldown', '--confirm'])\"",
    "python3 tools/linkedin_read.py clear-cooldown --confirm 'unbalanced",
]

NO_PROMPT = [
    "python3 tools/linkedin_read.py clear-cooldown",
    "python tools/linkedin_read.py clear-cooldown",
    "python3 tools/linkedin_read.py status",
    "python3 tools/linkedin_read.py clear --reason done",
    "python3 tools/linkedin_read.py start --accept-account-risk --max-pages 5",
    "python3 tools/linkedin_read.py status && python3 tools/linkedin_read.py clear-cooldown",
    "python3 tools/linkedin_read.py grant https://www.linkedin.com/in/jane-doe-example/",
    "echo python3 tools/linkedin_read.py clear-cooldown --confirm",
    "grep -n 'clear-cooldown --confirm' tools/linkedin_read.py",
    "git commit -m 'docs: python3 tools/linkedin_read.py clear-cooldown --confirm asks'",
    "python3 tools/other.py clear-cooldown --confirm",
    "ls -la",
]


def registered(path: Path, command: str, claude: bool) -> list:
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    groups = [{"PreToolUse": data.get("hooks", {}).get("PreToolUse", [])}] if claude else [
        g for g in data.values() if isinstance(g, dict) and g.get("enabled") is not False]
    for group in groups:
        for entry in group.get("PreToolUse", []):
            for h in entry.get("hooks", []):
                if h.get("command") == command:
                    out.append(entry.get("matcher", ""))
    return out


class ConfirmAlwaysAsks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.claude_matchers = registered(REPO / ".claude" / "settings.json", CLAUDE_CMD, True)
        cls.ag_matchers = registered(REPO / ".agents" / "hooks.json", AG_CMD, False)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.outside = os.path.realpath(tmp.name)  # cwd outside any git repository
        self.env = dict(os.environ, CLAUDE_PROJECT_DIR=str(REPO))
        self.env.pop("GUARD_FRAMEWORK_LOG", None)

    def run_cmd(self, command, payload, cwd):
        proc = subprocess.run(command, shell=True, cwd=cwd, input=json.dumps(payload),
                              capture_output=True, text=True, env=self.env, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout.strip() or "{}")

    def claude(self, line, cwd):
        out = self.run_cmd(CLAUDE_CMD, {"session_id": "s1", "hook_event_name": "PreToolUse",
                                        "tool_name": "Bash", "cwd": cwd,
                                        "tool_input": {"command": line}}, REPO)
        return out.get("hookSpecificOutput", {}).get("permissionDecision", "none"), out

    def antigravity(self, line, cwd, encode=False):
        args = {"CommandLine": json.dumps(line) if encode else line, "Cwd": cwd}
        out = self.run_cmd(AG_CMD, {"toolCall": {"id": "t1", "name": "run_command", "args": args},
                                    "workspacePaths": [str(REPO)], "conversationId": "c1"},
                           REPO / ".agents")
        return out.get("decision"), out

    def test_both_runtimes_register_the_guard_for_shell_commands(self):
        self.assertTrue(any(re.fullmatch(m, "Bash") for m in self.claude_matchers),
                        f"{CLAUDE_CMD!r} must be a PreToolUse hook matching Bash")
        self.assertTrue(any(re.fullmatch(m, "run_command") for m in self.ag_matchers),
                        f"{AG_CMD!r} must be an enabled PreToolUse hook matching run_command")

    def test_confirm_always_asks_in_claude_code(self):
        for cwd in (str(REPO), self.outside):
            for line in CONFIRM:
                with self.subTest(line=line, cwd=cwd):
                    decision, out = self.claude(line, cwd)
                    self.assertEqual(decision, "ask")
                    self.assertIn("clear-cooldown --confirm",
                                  out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_confirm_always_force_asks_in_antigravity(self):
        for cwd in (str(REPO), self.outside):
            for line in CONFIRM:
                for encode in (False, True):
                    with self.subTest(line=line, cwd=cwd, encoded=encode):
                        decision, out = self.antigravity(line, cwd, encode)
                        self.assertEqual(decision, "force_ask")
                        self.assertIn("clear-cooldown --confirm", out.get("reason", ""))

    def test_other_commands_are_not_prompted(self):
        for cwd in (str(REPO), self.outside):
            for line in NO_PROMPT:
                with self.subTest(line=line, cwd=cwd):
                    self.assertEqual(self.claude(line, cwd)[0], "none")
                    # Antigravity's neutral answer stays "ask" (its own permission flow).
                    self.assertEqual(self.antigravity(line, cwd)[0], "ask")

    def test_a_deny_still_wins_over_the_ask(self):
        line = "python3 tools/linkedin_read.py clear-cooldown --confirm > .git/hooks/pre-commit"
        self.assertEqual(self.claude(line, str(REPO))[0], "deny")
        self.assertEqual(self.antigravity(line, str(REPO))[0], "deny")

    def test_scraper_skill_says_the_command_always_prompts(self):
        for rel in (".claude/skills/job-scraper/SKILL.md", ".agents/skills/scrape/SKILL.md", "SETUP.md"):
            text = (REPO / rel).read_text(encoding="utf-8")
            self.assertRegex(text, r"clear-cooldown --confirm`[^.]*always (asks|prompts)",
                             f"{rel} must say clear-cooldown --confirm always asks for confirmation")


if __name__ == "__main__":
    unittest.main()
