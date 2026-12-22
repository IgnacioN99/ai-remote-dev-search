"""S-08 (P-06): auto-filed issues never carry followed recruiters' names, handles or post URLs.

tools/report_issue.py redacts linkedin.com/posts/..., /feed/update/... and /company/...
paths (not only /in/<handle>), and loads the gitignored recruiter list
(.agents/state/followed_recruiters.json, the S-03 schema) as an extra sensitive-terms
source. Runs the real CLI with --dry-run --json in a throwaway git repo holding a copy of
tools/, so its data root is the fixture, never this checkout. Synthetic people only.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


class RecruiterRedaction(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name)) / "repo"
        shutil.copytree(REPO / "tools", self.root / "tools",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "new_jobs_summary.*"))
        shutil.copy(REPO / ".gitignore", self.root / ".gitignore")
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        JOBSEARCH_ISSUES_REPO="example-user/ai-job-search-fork")
        subprocess.run(["git", "init", "-q", "-b", "master"], cwd=self.root, env=self.env, check=True)
        state = self.root / ".agents" / "state"
        state.mkdir(parents=True)
        (state / "followed_recruiters.json").write_text(json.dumps({
            "version": 1,
            "current_employer": {"name": "Acme Corp", "aliases": [], "derived": ["Acme Corp"],
                                 "source": "CLAUDE.md.personal", "confirmed_on": "2026-12-01"},
            "recruiters": [{
                "id": "r-1a2b3c4d", "name": "Jane Doe", "handle": "jane-doe-example",
                "profile_url": "https://www.linkedin.com/in/jane-doe-example/",
                "employer": "Globex Staffing", "confirmed_on": "2026-12-01",
                "added_via": "manual", "added_on": "2026-12-01"}],
        }), encoding="utf-8")

    def test_recruiter_identity_and_post_urls_are_redacted(self):
        body = ("Step 1d failed while reading Jane Doe's posts: "
                "https://www.linkedin.com/posts/jane-doe-example_hiring-activity-7234567890123456789-AbCd "
                "and https://www.linkedin.com/feed/update/urn:li:activity:7234567890123456790/ "
                "and https://www.linkedin.com/company/globex-staffing-example/ "
                "and https://de.linkedin.com/in/jane-doe-example/recent-activity/all/")
        proc = subprocess.run([sys.executable, str(self.root / "tools" / "report_issue.py"),
                               "--kind", "bug", "--component", "scrape",
                               "--title", "Step 1d crashed for Jane Doe", "--body", body,
                               "--dry-run", "--json"],
                              cwd=self.root, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["action"], "dry-run")
        text = result["title"] + "\n" + result["body"]
        for leak in ("Jane Doe", "jane-doe-example", "7234567890123456789", "7234567890123456790",
                     "globex-staffing-example"):
            self.assertNotIn(leak, text, f"{leak!r} reached the issue text")
        self.assertIn("linkedin.com/posts/", text, "the URL shape may stay, the identity may not")


if __name__ == "__main__":
    unittest.main()
