"""S-10 (P-09): .agents/rules/operator-mode.md must name the job_scraper/ files that are
really gitignored, not the whole directory: only seen_jobs.json, notion_sync.json and *.md
are ignored there, so a tool following the old wording could write third-party data
(a recruiter list, say) into a committable job_scraper/ file. New per-user state lives
under .agents/state/.
"""
import re
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RULE = REPO / ".agents" / "rules" / "operator-mode.md"


class OperatorModeWording(unittest.TestCase):
    def setUp(self):
        self.line = next((l for l in RULE.read_text(encoding="utf-8").splitlines()
                          if l.startswith("- **In the main checkout, write only to gitignored paths.**")), "")
        self.assertTrue(self.line, "the gitignored-paths bullet is missing")

    def test_names_the_ignored_files_not_the_directory(self):
        self.assertNotRegex(self.line, r"`job_scraper/`", "job_scraper/ is not gitignored as a whole")
        for path in ("job_scraper/seen_jobs.json", "job_scraper/notion_sync.json", "job_scraper/*.md",
                     ".agents/state/"):
            self.assertIn(f"`{path}`", self.line, path)

    def test_the_named_paths_are_really_ignored(self):
        for path in ("job_scraper/seen_jobs.json", "job_scraper/notion_sync.json",
                     "job_scraper/example.md", ".agents/state/followed_recruiters.json"):
            rc = subprocess.run(["git", "check-ignore", "-q", path], cwd=REPO).returncode
            self.assertEqual(rc, 0, f"{path} should be gitignored")
        rc = subprocess.run(["git", "check-ignore", "-q", "job_scraper/recruiters.json"], cwd=REPO).returncode
        self.assertEqual(rc, 1, "other job_scraper/ files are trackable; the rule must not imply otherwise")


if __name__ == "__main__":
    unittest.main()
