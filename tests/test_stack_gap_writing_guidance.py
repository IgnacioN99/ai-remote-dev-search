"""Eval for S-05: honest stack-gap framing and agentic, spec-driven positioning.

Pins the writing guidance the drafter reads: 03-writing-style.md's new
"Stack-gap framing" section, the 06 pointer, and /apply's Step 2 requirement
coverage and Step 6 checklist lines. Tracked files are read literally.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / ".claude" / "skills" / "job-application-assistant"
STYLE = SKILL / "03-writing-style.md"
COVER = SKILL / "06-cover-letter-templates.md"
APPLY = REPO / ".claude" / "commands" / "apply.md"


def norm(text: str) -> str:
    return " ".join(text.replace("\r\n", "\n").split())


def between(text: str, start: str, end_pattern: str) -> str:
    text = text.replace("\r\n", "\n")
    i = text.index(start)
    m = re.compile(end_pattern, re.M).search(text, i + len(start))
    return text[i: m.start() if m else len(text)]


class StackGapWritingGuidance(unittest.TestCase):
    def test_control_style_guide_has_critical_rules(self):
        self.assertIn("## Critical Rules", STYLE.read_text(encoding="utf-8"))

    def test_style_guide_has_stack_gap_framing_section(self):
        text = STYLE.read_text(encoding="utf-8")
        self.assertTrue("\n## Stack-gap framing\n" in text.replace("\r\n", "\n"), "missing '## Stack-gap framing' heading")
        sec = norm(between(text, "## Stack-gap framing", r"^## "))
        for phrase in (
            "Name the gap plainly",
            "closest grounded language",
            "Claude Code",
            "spec",
            "any language",
        ):
            with self.subTest(phrase=phrase):
                self.assertTrue(phrase in sec, "missing " + repr(phrase))

    def test_technical_roles_no_longer_lead_with_languages(self):
        text = norm(STYLE.read_text(encoding="utf-8"))
        self.assertFalse("Lead with programming languages" in text, "still says 'Lead with programming languages'")
        self.assertTrue("Lead with engineering outcomes" in text, "missing 'Lead with engineering outcomes'")

    def test_cover_letter_guide_points_to_the_pattern(self):
        self.assertTrue("Stack-gap framing" in COVER.read_text(encoding="utf-8"), "06 does not reference Stack-gap framing")

    def test_apply_requirement_coverage_points_to_the_pattern(self):
        cov = norm(between(APPLY.read_text(encoding="utf-8"), "### Requirement coverage", r"^### CV"))
        self.assertTrue("Stack-gap framing" in cov, "Step 2 Requirement coverage does not reference Stack-gap framing")

    def test_apply_step6_checklist_has_stack_gap_line(self):
        checklist = norm(between(APPLY.read_text(encoding="utf-8"), "### Verification Checklist", r"^### Key Tailoring"))
        self.assertTrue("never implied as experience" in checklist, "Step 6 checklist lacks the stack-gap line")


if __name__ == "__main__":
    unittest.main()
