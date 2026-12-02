"""S-04 (P-02): migrate existing untracked portal/template dirs into the local-* namespace.

A user who ran /add-portal before this change has untracked, non-ignored dirs such as
.agents/skills/wttj-search/. tools/migrate_local_extensions.py renames them to local-*,
fixes the paths and `name:` inside, rewrites the `portal` field of seen_jobs.json (keys
untouched, so dedupe keeps working), renames portals.json overrides and the template
paths in the .personal managed blocks, and never edits .claude/settings.local.json.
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

OLD = ".agents/skills/wttj-search"
NEW = ".agents/skills/local-wttj-search"
PERSONAL = ".claude/skills/job-application-assistant/05-cv-templates.md.personal"
SEEN = {
    "seen": {
        "acme-corp_data-engineer": {"title": "Data Engineer", "company": "Acme Corp",
                                    "portal": "wttj-search", "source": "cli"},
        "beta-inc_analyst": {"title": "Analyst", "company": "Beta Inc",
                             "portal": "demo-search", "source": "cli"},
    }
}


class MigrateLocalExtensionsTests(MainCheckoutFixture):
    def setUp(self):
        super().setUp()
        # Untracked, pre-change user extensions (written after the initial commit).
        self.write(self.main / OLD / "SKILL.md",
                   "---\nname: wttj-search\ndescription: Example board.\n---\n\n"
                   "Run: bun run .agents/skills/wttj-search/cli/src/cli.ts search -q x\n")
        self.write(self.main / OLD / "cli/src/cli.ts", "// wttj cli\n")
        self.write(self.main / "templates/cv/fancy/TEMPLATE.md",
                   "# Template: fancy\n\nCompile in templates/cv/fancy/ with lualatex.\n")
        self.write(self.main / "templates/cv/fancy/template.tex", "% [YOUR_NAME]\n")
        for rel in ("job_scraper/seen_jobs.json", ".claude/skills/job-scraper/job_scraper/seen_jobs.json"):
            self.write(self.main / rel, json.dumps(SEEN, indent=2))
        self.write(self.main / ".agents/state/portals.json", json.dumps({"wttj-search": True}))
        self.write(self.main / PERSONAL, "<!-- custom-template:start -->\nUse templates/cv/fancy/template.tex\n"
                                         "<!-- custom-template:end -->\n")
        self.local_settings = json.dumps({"permissions": {"allow": [
            "Bash(bun run .agents/skills/wttj-search/cli/src/cli.ts:*)"]}})
        self.write(self.main / ".claude/settings.local.json", self.local_settings)

    def migrate(self, *args):
        return self.tool("migrate_local_extensions.py", "--repo", str(self.main), *args)

    def test_dry_run_changes_nothing(self):
        before = self.porcelain()
        r = self.migrate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(NEW, r.stdout)
        self.assertIn("templates/cv/local-fancy", r.stdout)
        self.assertTrue((self.main / OLD / "SKILL.md").exists())
        self.assertEqual(self.porcelain(), before)

    def test_apply_moves_and_rewrites_everything(self):
        r = self.migrate("--apply")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse((self.main / OLD).exists())
        skill = (self.main / NEW / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("name: local-wttj-search", skill)
        self.assertIn("bun run .agents/skills/local-wttj-search/cli/src/cli.ts", skill)
        self.assertNotIn(".agents/skills/wttj-search/", skill)
        self.assertTrue((self.main / NEW / "cli/src/cli.ts").exists())
        # Shipped (tracked) portals are never moved.
        self.assertTrue((self.main / PORTAL).exists())

        tpl = (self.main / "templates/cv/local-fancy/TEMPLATE.md").read_text(encoding="utf-8")
        self.assertIn("templates/cv/local-fancy/", tpl)
        self.assertIn("templates/cv/local-fancy/template.tex",
                      (self.main / PERSONAL).read_text(encoding="utf-8"))

        for rel in ("job_scraper/seen_jobs.json", ".claude/skills/job-scraper/job_scraper/seen_jobs.json"):
            with self.subTest(state=rel):
                data = json.loads((self.main / rel).read_text(encoding="utf-8"))
                self.assertEqual(set(data["seen"]), set(SEEN["seen"]), "dedupe keys must not change")
                self.assertEqual(data["seen"]["acme-corp_data-engineer"]["portal"], "local-wttj-search")
                self.assertEqual(data["seen"]["beta-inc_analyst"]["portal"], "demo-search")
        self.assertEqual(json.loads((self.main / ".agents/state/portals.json").read_text(encoding="utf-8")),
                         {"local-wttj-search": True})

        # The user's own permissions file is never edited; the tool says what to change.
        self.assertEqual((self.main / ".claude/settings.local.json").read_text(encoding="utf-8"),
                         self.local_settings)
        self.assertIn("settings.local.json", r.stdout)
        # Nothing untracked-and-unignored is left behind (backups included).
        self.assertEqual(self.porcelain(), "")

    def test_apply_is_idempotent(self):
        self.assertEqual(self.migrate("--apply").returncode, 0)
        r = self.migrate("--apply")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("nothing to migrate", r.stdout.lower())

    def test_name_collision_is_refused(self):
        self.write(self.main / NEW / "SKILL.md", "---\nname: local-wttj-search\n---\n")
        r = self.migrate("--apply")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertTrue((self.main / OLD / "SKILL.md").exists(), "a collision must not overwrite or move")


if __name__ == "__main__":
    unittest.main()
