"""Eval for S-02 (P-11): brief.md flags knockout risk for explicit 'N+ years <tech>' requirements.

Runs the documented CLI path /apply Step 0 uses (`prime_job.main([<application
folder>, "--stdout"])`) on Jane Doe fixtures. CANDIDATE_FACTS skills and dated
roles are pinned via patch.dict so the result never depends on the profile loaded
at import time. Fixture periods are closed except one 'present' role whose margin
(Jan 2015 onward vs a 5-year requirement) holds on any run date after 2020.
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

LABEL = "- **Knockout risk (explicit years requirements; informational, never a veto):**"

JANE = {
    "skills_primary": ["Python", "Django", "PostgreSQL"],
    "skills_secondary": ["Java", "React"],
    "experience": [
        {
            "role": "Backend Engineer",
            "company": "Example Corp",
            "period": "2021 - 2024",
            "location": "Remote",
            "bullets": ["Built Python services with Django and PostgreSQL."],
        },
        {
            "role": "Contract Python Developer",
            "company": "Example Freelance",
            "period": "Jan 2022 - Dec 2022",
            "location": "Remote",
            "bullets": ["Wrote data pipelines."],
        },
        {
            "role": "Software Engineer",
            "company": "Example Labs",
            "period": "Mar 2019 - Jul 2021",
            "location": "Remote",
            "bullets": ["Maintained Java billing jobs."],
        },
        {
            "role": "Go Developer",
            "company": "Example Startup",
            "period": "[START_DATE] - [END_DATE]",
            "location": "Remote",
            "bullets": ["Shipped Go APIs."],
        },
    ],
}

POSTING = (
    "Example Corp is hiring a backend engineer.\n"
    "Requirements:\n"
    "- 5+ years of professional experience with Python\n"
    "- 2+ years of Java\n"
    "- 3+ years in Go\n"
    "- 10+ years of software engineering experience\n"
)


def knockout_row(brief: str):
    for line in brief.splitlines():
        if line.startswith(LABEL):
            return line[len(LABEL):].strip()
    return None


def item(row: str, tech: str):
    for part in row.split(" | "):
        if part.strip().startswith(tech + ":"):
            return part
    return None


class KnockoutRiskBriefEval(unittest.TestCase):
    def _brief(self, posting: str, facts=JANE) -> str:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app = Path(tmp.name) / "example_backend-engineer"
        app.mkdir()
        (app / "job_posting.md").write_text(posting, encoding="utf-8")
        mem = Path(tmp.name) / "insights.jsonl"
        out = io.StringIO()
        with patch.dict(prime_job.CANDIDATE_FACTS, facts), contextlib.redirect_stdout(out):
            rc = prime_job.main([str(app), "--stdout", "--memory-file", str(mem)])
        self.assertEqual(rc, 0)
        return out.getvalue()

    def test_control_section4_still_present(self):
        brief = self._brief(POSTING)
        self.assertIn("## 4. Skills Match & Gaps Matrix", brief)
        self.assertIn("- **Direct Core Matches:**", brief)

    def test_row_present_in_section4(self):
        brief = self._brief(POSTING)
        row = knockout_row(brief)
        self.assertIsNotNone(row, f"brief has no row labelled {LABEL!r}")
        s4 = brief[brief.index("## 4."):brief.index("## 5.")]
        self.assertIn(LABEL, s4, "the knockout row belongs in Section 4")

    def test_shortfall_flagged_with_arithmetic_and_overlap_counted_once(self):
        row = knockout_row(self._brief(POSTING)) or ""
        py = item(row, "python")
        self.assertIsNotNone(py, f"python 5+ years vs 3.0 years from dated roles must be flagged: {row!r}")
        self.assertIn("posting asks 5+ years", py)
        self.assertIn("dated roles naming it show 3.0 years", py,
                      "2021 - 2024 is 36 months; the overlapping Jan 2022 - Dec 2022 role counts once")
        self.assertIn("Backend Engineer 2021 - 2024: 3.0", py)

    def test_met_requirement_not_flagged(self):
        row = knockout_row(self._brief(POSTING)) or ""
        self.assertIsNotNone(row)
        self.assertIsNone(item(row, "java"), f"Mar 2019 - Jul 2021 is 28 months (2.3 years) >= 2: {row!r}")

    def test_undated_role_is_not_counted(self):
        row = knockout_row(self._brief(POSTING)) or ""
        go = item(row, "go")
        self.assertIsNotNone(go, f"an undated role never counts toward years: {row!r}")
        self.assertIn("posting asks 3+ years", go)
        self.assertIn("dated roles naming it show 0.0 years", go)
        self.assertIn("not counted (undated): Go Developer", go)

    def test_generic_years_line_is_not_a_tech_requirement(self):
        row = knockout_row(self._brief(POSTING)) or ""
        self.assertNotIn("10+", row)

    def test_row_carries_non_veto_referral_guidance(self):
        row = knockout_row(self._brief(POSTING)) or ""
        self.assertIn("referral or direct contact", row)
        self.assertIn("never changes the fit score", row)

    def test_range_uses_lower_bound_and_unnamed_tech_is_zero(self):
        row = knockout_row(self._brief("Example Corp wants 3-5 years of Ruby experience.")) or ""
        ruby = item(row, "ruby")
        self.assertIsNotNone(ruby, row)
        self.assertIn("posting asks 3+ years", ruby)
        self.assertIn("no dated role names it", ruby)

    def test_profile_skill_no_dated_role_names_is_not_derivable(self):
        row = knockout_row(self._brief("Example Corp: 3+ years of React.")) or ""
        react = item(row, "react")
        self.assertIsNotNone(react, row)
        self.assertIn("in profile skills, but no dated role names it: not derivable, ask the user", react)
        self.assertNotIn("0.0", react, "a listed skill no dated role names is not derivable, never 0 years")

    def test_everyday_words_and_present_role(self):
        brief = self._brief("Example Corp: 3+ years of go-to-market work and 5 years of experience.")
        self.assertEqual(knockout_row(brief), "None detected",
                         "lowercase 'go-to-market' and a tech-less years line are not requirements")
        facts = dict(JANE)
        facts["experience"] = [{
            "role": "Python Engineer", "company": "Example Corp", "period": "Jan 2015 - present",
            "location": "Remote", "bullets": ["Python services."],
        }]
        brief = self._brief("Example Corp: 5+ years of Python.", facts=facts)
        self.assertEqual(knockout_row(brief), "None detected", "'present' ends at today; Jan 2015 onward exceeds 5 years")


if __name__ == "__main__":
    unittest.main()
