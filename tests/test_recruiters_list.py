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
        self.assertEqual(rec[0]["profile_url"], JANE)
        self.assertEqual(rec[0]["handle"], "jane-doe-example")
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


if __name__ == "__main__":
    unittest.main()
