"""Eval for S-01: prime_job reports unheld programming languages as gaps, not matches.

Runs the documented CLI path (`prime_job.main([<application folder>, "--stdout"])`)
on a Jane Doe fixture application folder, with the candidate skills pinned via
patch.dict so the result never depends on the profile loaded at import time
(a real workspace has a gitignored candidate_profile.json; CI has placeholders).
"""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools import prime_job  # noqa: E402

DIRECT_LABEL = "- **Direct Core Matches:**"
ADJACENT_LABEL = "- **Secondary / Adjacent Skills:**"
GAP_LABEL = "- **Not in profile (state honestly; bridge with transferable work):**"

JANE_SKILLS = {
    "skills_primary": ["JavaScript", "Django", "REST APIs", "Node.js"],
    "skills_secondary": ["PostgreSQL"],
}


def _row(brief: str, label: str):
    for line in brief.splitlines():
        if line.startswith(label):
            rest = line[len(label):].strip()
            return [t.strip() for t in rest.split(",") if t.strip()]
    return None


class PrimeJobStackMatchingEval(unittest.TestCase):
    def _brief(self, posting: str, skills=JANE_SKILLS) -> str:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app = Path(tmp.name) / "example_backend-engineer"
        app.mkdir()
        (app / "job_posting.md").write_text(posting, encoding="utf-8")
        mem = Path(tmp.name) / "insights.jsonl"
        out = io.StringIO()
        with patch.dict(prime_job.CANDIDATE_FACTS, skills), contextlib.redirect_stdout(out):
            rc = prime_job.main([str(app), "--stdout", "--memory-file", str(mem)])
        self.assertEqual(rc, 0)
        return out.getvalue()

    def test_control_exact_skill_is_a_direct_match(self):
        brief = self._brief("Example Corp hires a JavaScript developer.")
        direct = _row(brief, DIRECT_LABEL)
        self.assertIsNotNone(direct, brief)
        self.assertIn("javascript", direct)

    def test_java_and_go_are_not_matched_by_javascript_and_django(self):
        brief = self._brief(
            "Example Corp needs Java and Go engineers to build REST services on Node "
            "and Postgres. Golang preferred."
        )
        direct = _row(brief, DIRECT_LABEL) or []
        adjacent = _row(brief, ADJACENT_LABEL) or []
        for lang in ("java", "go", "golang"):
            with self.subTest(lang=lang):
                self.assertNotIn(lang, direct, "substring match reported an unheld language as a direct match")
                self.assertNotIn(lang, adjacent)

    def test_unheld_languages_land_in_the_renamed_gap_row(self):
        brief = self._brief(
            "Example Corp needs Java and Go engineers to build REST services on Node "
            "and Postgres. Golang preferred."
        )
        gaps = _row(brief, GAP_LABEL)
        self.assertIsNotNone(gaps, f"gap row must be labelled {GAP_LABEL!r}")
        for lang in ("java", "go", "golang"):
            with self.subTest(lang=lang):
                self.assertIn(lang, gaps)

    def test_whole_token_and_alias_matches_still_count(self):
        brief = self._brief(
            "Example Corp needs Java and Go engineers to build REST services on Node "
            "and Postgres. Golang preferred."
        )
        direct = _row(brief, DIRECT_LABEL) or []
        adjacent = _row(brief, ADJACENT_LABEL) or []
        self.assertIn("rest", direct, "'rest' is a whole token of the skill 'REST APIs'")
        self.assertIn("node", direct, "'node' is a whole token of the skill 'Node.js'")
        self.assertIn("postgres", adjacent, "postgres is an alias of the secondary skill PostgreSQL")

    def test_golang_profile_matches_go_posting(self):
        skills = {"skills_primary": ["Golang", "Ruby on Rails"], "skills_secondary": []}
        brief = self._brief("Example Corp: Go and Rails engineer.", skills=skills)
        direct = _row(brief, DIRECT_LABEL) or []
        self.assertIn("go", direct)
        self.assertIn("rails", direct, "'rails' is a whole token of 'Ruby on Rails'")


if __name__ == "__main__":
    unittest.main()
