"""S-03 (P-02): tools/recruiters.py owns the followed-recruiter list in the gitignored
.agents/state/followed_recruiters.json - manual add, import of a Following-page capture,
per-recruiter employer confirmation, staleness flags, remove - and never writes a
tracked file.

Runs the fixture's own copy of tools/ in a throwaway git repo. Synthetic people only.
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
JANE = "https://www.linkedin.com/in/jane-doe-example/"
JOHN = "https://www.linkedin.com/in/john-roe-example/"
MEMBER_ID = "ACoAAExample123"  # synthetic opaque member id (case-sensitive on LinkedIn)
MEMBER_URL = f"https://www.linkedin.com/in/{MEMBER_ID}/"
MEMBER_ACTIVITY = f"https://www.linkedin.com/in/{MEMBER_ID}/recent-activity/all/"


def git_env() -> dict:
    env = dict(os.environ)
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="Jane Doe", GIT_AUTHOR_EMAIL="jane@example.com",
               GIT_COMMITTER_NAME="Jane Doe", GIT_COMMITTER_EMAIL="jane@example.com")
    env.pop("ALLOW_FRAMEWORK_COMMIT", None)
    return env


class Recruiters(unittest.TestCase):
    def setUp(self):
        self.assertTrue((REPO / "tools" / "recruiters.py").is_file(),
                        "tools/recruiters.py is missing (spec S-03)")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name)) / "repo"
        shutil.copytree(REPO / "tools", self.root / "tools",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "new_jobs_summary.*"))
        shutil.copy(REPO / ".gitignore", self.root / ".gitignore")
        shutil.copy(REPO / "CLAUDE.md", self.root / "CLAUDE.md")
        self.env = git_env()
        for args in (("init", "-q", "-b", "master"), ("add", "-A"), ("commit", "-q", "-m", "init")):
            subprocess.run(["git", *args], cwd=self.root, env=self.env, check=True, capture_output=True)
        self.path = self.root / ".agents" / "state" / "followed_recruiters.json"

    def tool(self, *args, stdin=None):
        return subprocess.run([sys.executable, str(self.root / "tools" / "recruiters.py"), *args],
                              cwd=self.root, input=stdin, capture_output=True, text=True,
                              env=self.env, timeout=60)

    def ok(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return proc

    def state(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def listed(self):
        return {r["handle"]: r for r in json.loads(self.ok(self.tool("list", "--json")).stdout)["recruiters"]}

    def test_add_canonicalizes_and_stores_in_gitignored_state(self):
        self.ok(self.tool("add", "--name", "Jane Doe", "--profile-url",
                          "https://de.linkedin.com/in/Jane-Doe-Example?trk=people", "--employer",
                          "Globex Staffing"))
        rec = self.state()["recruiters"]
        self.assertEqual(len(rec), 1)
        # The handle keeps the captured case (member ids are case-sensitive, #46).
        self.assertEqual(rec[0]["profile_url"], "https://www.linkedin.com/in/Jane-Doe-Example/")
        self.assertEqual(rec[0]["handle"], "Jane-Doe-Example")
        self.assertEqual(rec[0]["employer"], "Globex Staffing")
        self.assertEqual(rec[0]["confirmed_on"], datetime.date.today().isoformat())
        self.assertEqual(rec[0]["added_via"], "manual")
        ignored = subprocess.run(["git", "check-ignore", "-q", str(self.path)], cwd=self.root)
        self.assertEqual(ignored.returncode, 0, "the recruiter list must be gitignored")
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=self.root, env=self.env,
                               capture_output=True, text=True).stdout
        self.assertEqual(dirty.strip(), "", "recruiters.py must not write a tracked file")

    def test_duplicate_handles_are_not_added_twice(self):
        self.ok(self.tool("add", "--name", "Jane Doe", "--profile-url", JANE))
        self.ok(self.tool("add", "--name", "Jane Doe", "--profile-url",
                          "https://www.linkedin.com/in/JANE-DOE-EXAMPLE/"))
        self.assertEqual(len(self.state()["recruiters"]), 1)

    def test_only_member_profile_urls_are_accepted(self):
        for url in ("https://www.linkedin.com/company/example-co/",
                    "https://www.linkedin.com/posts/jane-doe-example_hiring-activity-7234567890123456789-AbCd",
                    "https://example.com/in/jane-doe-example/"):
            proc = self.tool("add", "--name", "Jane Doe", "--profile-url", url)
            self.assertEqual(proc.returncode, 2, f"{url}: {proc.stdout}{proc.stderr}")
        self.assertFalse(self.path.exists() and self.state()["recruiters"])

    def test_following_capture_imports_unconfirmed_people_only(self):
        capture = [{"name": "John Roe", "profile_url": JOHN},
                   {"name": "Example Co", "profile_url": "https://www.linkedin.com/company/example-co/"}]
        out = json.loads(self.ok(self.tool("import-following", "-", stdin=json.dumps(capture))).stdout)
        self.assertEqual((out["imported"], out["skipped"]), (1, 1))
        john = self.listed()["john-roe-example"]
        self.assertIsNone(john["employer"])
        self.assertIsNone(john["confirmed_on"])
        self.assertEqual(john["added_via"], "following-page")
        self.assertTrue(john["unconfirmed"])
        self.ok(self.tool("confirm", "john-roe-example", "--employer", "Initech"))
        john = self.listed()["john-roe-example"]
        self.assertEqual(john["employer"], "Initech")
        self.assertFalse(john["unconfirmed"])

    def test_old_confirmations_are_flagged_stale_and_remove_works(self):
        self.ok(self.tool("add", "--name", "Jane Doe", "--profile-url", JANE, "--employer", "Globex Staffing"))
        data = self.state()
        data["recruiters"][0]["confirmed_on"] = (datetime.date.today() - datetime.timedelta(days=200)).isoformat()
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.assertTrue(self.listed()["jane-doe-example"]["stale"])
        self.ok(self.tool("remove", "jane-doe-example"))
        self.assertEqual(self.state()["recruiters"], [])


    # --- #46: LinkedIn member ids are case-sensitive ---------------------------------------

    def confirm_employer(self):
        self.ok(self.tool("employer", "--confirm", "Acme Corp"))

    def targets(self):
        return json.loads(self.ok(self.tool("targets")).stdout)

    def test_member_id_case_is_preserved_in_handle_and_resolve_url(self):
        self.confirm_employer()
        out = json.loads(self.ok(self.tool("add", "--name", "Jane Doe", "--profile-url",
                                           MEMBER_URL + "?miniProfileUrn=x", "--employer",
                                           "Globex Staffing")).stdout)
        self.assertEqual(out["recruiter"]["handle"], MEMBER_ID)
        self.assertEqual(out["recruiter"]["profile_url"], MEMBER_URL)
        targets = self.targets()
        # #49: a member id's activity page renders empty, so it is resolved first.
        self.assertEqual([t["activity_url"] for t in targets["targets"]], [None])
        self.assertEqual([t["resolve_url"] for t in targets["targets"]], [MEMBER_URL])
        self.assertEqual(targets["needs_resolve"], 1)
        self.assertEqual(targets["needs_reimport"], 0)
        self.assertFalse(self.listed()[MEMBER_ID]["needs_reimport"])
        capture = [{"name": "John Roe", "profile_url": "https://www.linkedin.com/in/ACoAAOther456/"}]
        self.ok(self.tool("import-following", "-", stdin=json.dumps(capture)))
        self.assertIn("ACoAAOther456", self.listed())

    def test_vanity_handle_dedup_is_case_insensitive(self):
        self.ok(self.tool("add", "--name", "Jane Doe", "--profile-url",
                          "https://www.linkedin.com/in/Jane-Doe-Example/"))
        out = json.loads(self.ok(self.tool("add", "--name", "Jane Doe", "--profile-url", JANE)).stdout)
        self.assertEqual(out["status"], "already listed")
        capture = [{"name": "Jane Doe", "profile_url": "https://www.linkedin.com/in/JANE-DOE-EXAMPLE/"}]
        out = json.loads(self.ok(self.tool("import-following", "-", stdin=json.dumps(capture))).stdout)
        self.assertEqual((out["imported"], out["repaired"], out["skipped"]), (0, 0, 1))
        self.assertEqual(len(self.state()["recruiters"]), 1)
        # Lookup by handle is case-insensitive too.
        self.ok(self.tool("confirm", "jane-doe-example", "--employer", "Initech"))
        self.assertEqual(self.state()["recruiters"][0]["employer"], "Initech")

    def seed_legacy(self):
        """An entry as an older recruiters.py stored it: member id lowercased, confirmed."""
        self.confirm_employer()
        self.ok(self.tool("add", "--name", "Jane Doe", "--profile-url", MEMBER_URL,
                          "--employer", "Globex Staffing"))
        self.ok(self.tool("add", "--name", "John Roe", "--profile-url", JOHN, "--employer", "Initech"))
        data = self.state()
        legacy = data["recruiters"][0]
        legacy["handle"] = MEMBER_ID.lower()
        legacy["profile_url"] = f"https://www.linkedin.com/in/{MEMBER_ID.lower()}/"
        legacy["confirmed_on"] = "2026-11-01"
        self.path.write_text(json.dumps(data), encoding="utf-8")
        return dict(legacy)

    def test_legacy_lowercased_member_id_is_flagged_and_skipped(self):
        self.seed_legacy()
        listed = self.listed()
        self.assertTrue(listed[MEMBER_ID.lower()]["needs_reimport"])
        self.assertFalse(listed["john-roe-example"]["needs_reimport"])
        text = self.ok(self.tool("list")).stdout
        self.assertIn("needs_reimport", text)
        self.assertIn("import-following", text)
        targets = self.targets()
        self.assertEqual([t["handle"] for t in targets["targets"]], ["john-roe-example"])
        self.assertEqual(targets["needs_reimport"], 1)
        self.assertIn("import-following", targets["message"])
        self.assertIn("add", targets["message"])

    def test_reimport_repairs_legacy_entry_in_place(self):
        legacy = self.seed_legacy()
        capture = [{"name": "Jane Doe", "profile_url": MEMBER_URL}]
        out = json.loads(self.ok(self.tool("import-following", "-", stdin=json.dumps(capture))).stdout)
        self.assertEqual((out["imported"], out["repaired"], out["skipped"]), (0, 1, 0))
        rec = self.state()["recruiters"]
        self.assertEqual(len(rec), 2, "the repair must not create a duplicate")
        fixed = rec[0]
        self.assertEqual(fixed["id"], legacy["id"])
        self.assertEqual(fixed["handle"], MEMBER_ID)
        self.assertEqual(fixed["profile_url"], MEMBER_URL)
        self.assertEqual((fixed["employer"], fixed["confirmed_on"]), ("Globex Staffing", "2026-11-01"))
        targets = self.targets()
        self.assertEqual(targets["needs_reimport"], 0)
        self.assertIn(MEMBER_URL, [t["resolve_url"] for t in targets["targets"]])
        # A second identical import changes nothing.
        out = json.loads(self.ok(self.tool("import-following", "-", stdin=json.dumps(capture))).stdout)
        self.assertEqual((out["imported"], out["repaired"], out["skipped"]), (0, 0, 1))

    def test_readd_repairs_legacy_entry_in_place(self):
        legacy = self.seed_legacy()
        out = json.loads(self.ok(self.tool("add", "--name", "Jane Doe", "--profile-url", MEMBER_URL,
                                           "--employer", "Other Co")).stdout)
        self.assertEqual(out["status"], "repaired")
        rec = self.state()["recruiters"]
        self.assertEqual(len(rec), 2)
        self.assertEqual(rec[0]["id"], legacy["id"])
        self.assertEqual(rec[0]["handle"], MEMBER_ID)
        self.assertEqual((rec[0]["employer"], rec[0]["confirmed_on"]), ("Globex Staffing", "2026-11-01"),
                         "a repair keeps the confirmed employer")

    def test_linkedin_read_grants_the_original_case_resolve_page(self):
        self.confirm_employer()
        self.ok(self.tool("add", "--name", "Jane Doe", "--profile-url", MEMBER_URL,
                          "--employer", "Globex Staffing"))
        read = str(self.root / "tools" / "linkedin_read.py")
        run = lambda *a: subprocess.run([sys.executable, read, *a], cwd=self.root, capture_output=True,
                                        text=True, env=self.env, timeout=60)
        started = json.loads(self.ok(run("start", "--accept-account-risk", "--max-pages", "2")).stdout)
        self.assertIn(MEMBER_URL, started["pages"])
        self.assertNotIn(MEMBER_ACTIVITY, started["pages"], "the empty member-id activity page (#49)")
        granted = json.loads(self.ok(run("grant", MEMBER_URL)).stdout)
        self.assertEqual(granted["granted_url"], MEMBER_URL, "grant prints the original case")
        payload = {"session_id": "s1", "hook_event_name": "PreToolUse",
                   "tool_name": "mcp__playwright__browser_navigate", "tool_input": {"url": MEMBER_URL}}
        guard = subprocess.run([sys.executable, str(self.root / "tools" / "submit_guard.py")],
                               input=json.dumps(payload), capture_output=True, text=True,
                               env=self.env, timeout=60)
        self.assertEqual(guard.returncode, 0, guard.stderr)
        self.assertEqual(json.loads(guard.stdout.strip() or "{}"), {}, "the granted page must load")
        self.ok(run("clear"))


if __name__ == "__main__":
    unittest.main()
