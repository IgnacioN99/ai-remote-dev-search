"""Eval for S-04 (P-11): /apply Step 1, 04-job-evaluation.md and /linkedin-apply carry the
knockout-risk rule as an informational, non-veto marker with one years convention.

Tracked template paths are read literally (never through the .personal overlay)
so the eval is hermetic in a personalised workspace.
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from tools import personal_overlay  # noqa: E402

APPLY_MD = REPO / ".claude" / "commands" / "apply.md"
LINKEDIN_MD = REPO / ".claude" / "commands" / "linkedin-apply.md"
EVAL_MD = REPO / ".claude" / "skills" / "job-application-assistant" / "04-job-evaluation.md"
CHANGELOG = REPO / "CHANGELOG.md"
BASE_04 = "1.4.0"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def norm(text: str) -> str:
    return " ".join(text.split())


def between(text: str, start: str, end: str) -> str:
    i = text.index(start)
    j = text.index(end, i + len(start))
    return norm(text[i:j])


def vt(v):
    return tuple(int(x) for x in v.split("."))


class ApplyStep1(unittest.TestCase):
    def setUp(self):
        self.step1 = between(read(APPLY_MD), "## Step 1:", "\n## Step 2:")

    def test_control_existing_rules_kept(self):
        for phrase in ("at most one band", "human (spoken/written) languages only"):
            with self.subTest(phrase=phrase):
                self.assertTrue(phrase in self.step1, "missing " + repr(phrase))

    def test_reads_brief_knockout_row_and_reports_it(self):
        for phrase in (
            "Knockout risk",
            "brief.md",
            "informational, never a veto",
            "never changes the score",
            "referral or direct contact",
        ):
            with self.subTest(phrase=phrase):
                self.assertTrue(phrase in self.step1, "apply.md Step 1 missing " + repr(phrase))

    def test_evaluation_list_has_knockout_item(self):
        self.assertTrue("8. **Knockout risk**" in self.step1, "missing " + repr("8. **Knockout risk**"))


class EvaluationFramework(unittest.TestCase):
    def setUp(self):
        self.text = read(EVAL_MD)

    def test_technical_skills_has_knockout_paragraph(self):
        tech = between(self.text, "### 1. Technical Skills Match", "\n### 2.")
        for phrase in (
            "**Explicit years requirements (knockout risk):**",
            "dated roles",
            "overlapping roles count once",
            "not derivable",
            "never 0 years",
            "knockout_risk",
            "informational, never a veto",
            "never changes the score",
            "referral or direct contact",
        ):
            with self.subTest(phrase=phrase):
                self.assertTrue(phrase in tech, "04 Technical Skills missing " + repr(phrase))

    def test_framework_version_bumped(self):
        ver = personal_overlay.framework_version(self.text)
        self.assertIsNotNone(ver)
        self.assertGreater(vt(ver), vt(BASE_04), f"04 framework_version {ver} not bumped above {BASE_04}")


class LinkedinApplyConvention(unittest.TestCase):
    def test_step6_names_the_shared_years_convention(self):
        step6 = between(read(LINKEDIN_MD), "## Step 6:", "\n## Step 7")
        for phrase in (
            "Years of experience per skill are derived only from dated roles in the profile; show the arithmetic.",
            "role counts toward a skill only when its title or bullets name it",
            "overlapping roles count once",
            "a year-only date counts from January",
            "not derivable",
            "never 0 years",
            "tools/prime_job.py",
        ):
            with self.subTest(phrase=phrase):
                self.assertTrue(phrase in step6, "linkedin-apply.md Step 6 missing " + repr(phrase))


class Changelog(unittest.TestCase):
    def test_unreleased_mentions_knockout_risk(self):
        text = read(CHANGELOG)
        start = text.index("## [Unreleased]")
        end = text.index("\n## [", start + 5)
        unreleased = text[start:end]
        self.assertTrue("knockout_risk" in unreleased, "missing " + repr("knockout_risk"))
        self.assertTrue("04-job-evaluation.md" in unreleased, "missing " + repr("04-job-evaluation.md"))


if __name__ == "__main__":
    unittest.main()
