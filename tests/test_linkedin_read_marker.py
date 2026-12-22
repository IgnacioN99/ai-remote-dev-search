"""S-01 (P-07): tools/linkedin_read.py owns the per-run opt-in marker of the read-only
LinkedIn tier (.agents/state/linkedin_read.json): explicit risk acceptance, a confirmed
current employer, an expiring marker, a hard page cap, one granted page at a time, a
report (check-url) after every page, pacing of at least 12 seconds between grants, and a
stop on any challenge/login/authwall page (a cooldown only after a /checkpoint/ page).

Every case runs the fixture's own copies of tools/ (recruiters.py, linkedin_read.py,
submit_guard.py) in a throwaway git repo, so the tools resolve their root to the fixture
and never touch this checkout's .agents/state/. Synthetic people only.
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
JANE = "https://www.linkedin.com/in/jane-doe-example/"
JANE_ACTIVITY = "https://www.linkedin.com/in/jane-doe-example/recent-activity/all/"
JOHN = "https://www.linkedin.com/in/john-roe-example/"
JOHN_ACTIVITY = "https://www.linkedin.com/in/john-roe-example/recent-activity/all/"
MARKER_KEYS = {"version", "started_at", "expires_at", "max_pages", "pages_granted",
               "pages_loaded", "pages_reported", "granted_url", "allowed", "scrolls_on_page"}


def git_env() -> dict:
    env = dict(os.environ)
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="Jane Doe", GIT_AUTHOR_EMAIL="jane@example.com",
               GIT_COMMITTER_NAME="Jane Doe", GIT_COMMITTER_EMAIL="jane@example.com")
    for var in ("ALLOW_FRAMEWORK_COMMIT", "SUBMIT_GUARD_ROOT", "GUARD_FRAMEWORK_LOG"):
        env.pop(var, None)
    return env


class Fixture(unittest.TestCase):
    def setUp(self):
        for name in ("linkedin_read.py", "recruiters.py"):
            self.assertTrue((REPO / "tools" / name).is_file(),
                            f"tools/{name} is missing (spec S-01 / S-03)")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name)) / "repo"
        shutil.copytree(REPO / "tools", self.root / "tools",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "new_jobs_summary.*"))
        shutil.copy(REPO / ".gitignore", self.root / ".gitignore")
        shutil.copy(REPO / "CLAUDE.md", self.root / "CLAUDE.md")
        self.env = git_env()
        for args in (("init", "-q", "-b", "master"), ("add", "-A"), ("commit", "-q", "-m", "init")):
            subprocess.run(["git", *args], cwd=self.root, env=self.env, check=True,
                           capture_output=True)
        self.state = self.root / ".agents" / "state"
        self.marker_path = self.state / "linkedin_read.json"

    def tool(self, name, *args, stdin=None):
        return subprocess.run([sys.executable, str(self.root / "tools" / name), *args],
                              cwd=self.root, input=stdin, capture_output=True, text=True,
                              env=self.env, timeout=120)

    def ok(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return proc

    def seed(self, confirm_employer=True):
        if confirm_employer:
            self.ok(self.tool("recruiters.py", "employer", "--confirm", "Acme Corp"))
        self.ok(self.tool("recruiters.py", "add", "--name", "Jane Doe", "--profile-url", JANE,
                          "--employer", "Globex Staffing"))
        self.ok(self.tool("recruiters.py", "add", "--name", "John Roe", "--profile-url", JOHN,
                          "--employer", "Acme Corp"))

    def marker(self):
        return json.loads(self.marker_path.read_text(encoding="utf-8"))

    def start(self, *extra):
        return self.tool("linkedin_read.py", "start", *extra)

    def guard(self, url):
        payload = {"session_id": "s1", "hook_event_name": "PreToolUse",
                   "tool_name": "mcp__playwright__browser_navigate", "tool_input": {"url": url}}
        proc = subprocess.run([sys.executable, str(self.root / "tools" / "submit_guard.py")],
                              input=json.dumps(payload), capture_output=True, text=True,
                              env=self.env, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout.strip() or "{}")


class StartGates(Fixture):
    def test_start_requires_explicit_risk_acceptance(self):
        self.seed()
        proc = self.start("--max-pages", "3")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("account restriction", (proc.stdout + proc.stderr).lower(),
                      "the refusal must name the account-restriction risk in plain words")
        self.assertFalse(self.marker_path.exists())

    def test_start_refuses_until_current_employer_confirmed(self):
        self.seed(confirm_employer=False)
        proc = self.start("--accept-account-risk", "--max-pages", "3")
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        self.assertFalse(self.marker_path.exists())

    def test_max_pages_has_a_hard_ceiling(self):
        self.seed()
        proc = self.start("--accept-account-risk", "--max-pages", "26")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertFalse(self.marker_path.exists())

    def test_start_writes_expiring_capped_marker_for_targets_only(self):
        self.seed()
        self.ok(self.start("--accept-account-risk", "--max-pages", "2"))
        m = self.marker()
        self.assertGreaterEqual(set(m), MARKER_KEYS)
        self.assertEqual(m["max_pages"], 2)
        self.assertIsNone(m["granted_url"])
        self.assertEqual((m["pages_granted"], m["pages_loaded"], m["pages_reported"]), (0, 0, 0))
        started = datetime.datetime.fromisoformat(m["started_at"])
        expires = datetime.datetime.fromisoformat(m["expires_at"])
        self.assertTrue(datetime.timedelta(0) < expires - started <= datetime.timedelta(minutes=60))
        allowed = " ".join(m["allowed"])
        self.assertIn("jane-doe-example", allowed)
        self.assertNotIn("john-roe-example", allowed,
                         "a recruiter at the confirmed current employer must never be read")


class Grants(Fixture):
    def setUp(self):
        super().setUp()
        self.seed()

    def test_grant_only_allowed_pages(self):
        self.ok(self.start("--accept-account-risk", "--max-pages", "5"))
        for url in (JOHN_ACTIVITY, "https://www.linkedin.com/feed/",
                    "https://www.linkedin.com/voyager/api/identity/profiles/jane-doe-example",
                    "https://example.com/in/jane-doe-example/recent-activity/all/"):
            proc = self.tool("linkedin_read.py", "grant", url)
            self.assertEqual(proc.returncode, 2, f"{url}: {proc.stdout}{proc.stderr}")
            self.assertIsNone(self.marker()["granted_url"])
        self.ok(self.tool("linkedin_read.py", "grant",
                          "https://de.linkedin.com/in/Jane-Doe-Example/recent-activity/all?trk=x"))
        m = self.marker()
        self.assertEqual(m["granted_url"], JANE_ACTIVITY)
        self.assertEqual(m["pages_granted"], 1)

    def test_page_cap_is_mechanical(self):
        self.ok(self.start("--accept-account-risk", "--max-pages", "1"))
        self.ok(self.tool("linkedin_read.py", "grant", JANE_ACTIVITY))
        proc = self.tool("linkedin_read.py", "grant", JANE_ACTIVITY)
        self.assertEqual(proc.returncode, 4, proc.stdout + proc.stderr)
        self.assertEqual(self.marker()["pages_granted"], 1)

    def test_guard_consumes_the_grant_and_the_next_grant_needs_a_report(self):
        self.ok(self.start("--accept-account-risk", "--max-pages", "3"))
        t0 = time.monotonic()
        self.ok(self.tool("linkedin_read.py", "grant", JANE_ACTIVITY))
        self.assertEqual(self.guard(JANE_ACTIVITY), {}, "the granted page must load")
        m = self.marker()
        self.assertIsNone(m["granted_url"], "a grant is good for exactly one navigation")
        self.assertEqual(m["pages_loaded"], 1)
        again = self.guard(JANE_ACTIVITY)
        self.assertEqual(again.get("hookSpecificOutput", {}).get("permissionDecision"), "deny")
        proc = self.tool("linkedin_read.py", "grant", JANE_ACTIVITY)
        self.assertEqual(proc.returncode, 5, "no new page before the landed URL is reported: "
                         + proc.stdout + proc.stderr)
        report = self.ok(self.tool("linkedin_read.py", "check-url", JANE_ACTIVITY))
        self.assertEqual(json.loads(report.stdout)["status"], "ok")
        self.assertEqual(self.marker()["pages_reported"], 1)
        self.ok(self.tool("linkedin_read.py", "grant", JANE_ACTIVITY))
        self.assertGreaterEqual(time.monotonic() - t0, 12,
                                "grant must pace pages at least 12 seconds apart")
        self.assertEqual(self.marker()["pages_granted"], 2)


class Challenges(Fixture):
    def test_checkpoint_clears_the_marker_and_blocks_a_restart(self):
        self.seed()
        self.ok(self.start("--accept-account-risk", "--max-pages", "3"))
        proc = self.tool("linkedin_read.py", "check-url",
                         "https://www.linkedin.com/checkpoint/challenge/AgEx123?ut=abc")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["status"], "challenge")
        self.assertFalse(self.marker_path.exists(), "a challenge must clear the marker at once")
        again = self.start("--accept-account-risk", "--max-pages", "3")
        self.assertEqual(again.returncode, 3, "no new automated session right after a challenge")

    def test_login_signup_and_authwall_are_challenges(self):
        for url in ("https://www.linkedin.com/uas/login?session_redirect=%2Fin%2Fjane-doe-example%2F",
                    "https://www.linkedin.com/authwall?trk=bf",
                    "https://www.linkedin.com/signup/cold-join?session_redirect=x",
                    "https://www.linkedin.com/login"):
            proc = self.tool("linkedin_read.py", "check-url", url)
            self.assertEqual(proc.returncode, 1, f"{url}: {proc.stdout}{proc.stderr}")
            self.assertEqual(json.loads(proc.stdout)["status"], "challenge", url)


class Lifecycle(Fixture):
    def test_status_clear_and_no_tracked_writes(self):
        self.seed()
        self.ok(self.start("--accept-account-risk", "--max-pages", "2"))
        self.assertTrue(json.loads(self.ok(self.tool("linkedin_read.py", "status")).stdout)["active"])
        self.ok(self.tool("linkedin_read.py", "clear"))
        self.assertFalse(self.marker_path.exists())
        self.assertFalse(json.loads(self.ok(self.tool("linkedin_read.py", "status")).stdout)["active"])
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=self.root, env=self.env,
                               capture_output=True, text=True).stdout
        self.assertEqual(dirty.strip(), "", "only gitignored state may be written")


if __name__ == "__main__":
    unittest.main()
