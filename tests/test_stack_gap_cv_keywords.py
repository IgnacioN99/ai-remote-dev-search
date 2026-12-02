"""Eval for S-06: the candidate's real languages survive relevance-weighted cutting.

Pins the 05 template's cutting exemption, /apply Step 2's CV rule and Step 5d's
stack-gap keyword label. Tracked files are read literally (never the overlay).
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CV_TPL = REPO / ".claude" / "skills" / "job-application-assistant" / "05-cv-templates.md"
APPLY = REPO / ".claude" / "commands" / "apply.md"


def norm(text: str) -> str:
    return " ".join(text.replace("\r\n", "\n").split())


def between(text: str, start: str, end_pattern: str) -> str:
    text = text.replace("\r\n", "\n")
    i = text.index(start)
    m = re.compile(end_pattern, re.M).search(text, i + len(start))
    return text[i: m.start() if m else len(text)]


class CvLanguageKeywords(unittest.TestCase):
    def test_control_cutting_section_exists(self):
        sec = between(CV_TPL.read_text(encoding="utf-8"), "## Relevance-weighted cutting", r"^## ")
        self.assertIn("Cut by signal", sec)

    def test_cutting_exempts_grounded_languages(self):
        sec = norm(between(CV_TPL.read_text(encoding="utf-8"), "## Relevance-weighted cutting", r"^## "))
        for phrase in ("every programming language the profile grounds", "literal name", "exempt from cutting", "Claude Code"):
            with self.subTest(phrase=phrase):
                self.assertTrue(phrase in sec, "missing " + repr(phrase))

    def test_apply_cv_rule_keeps_literal_language_names(self):
        cv = norm(between(APPLY.read_text(encoding="utf-8"), "### CV (", r"^### Cover Letter"))
        self.assertTrue("every programming language the profile grounds" in cv, "Step 2 CV section lacks the rule")
        self.assertTrue("literal name" in cv, "Step 2 CV section lacks 'literal name'")

    def test_apply_5d_has_stack_gap_label(self):
        d = norm(between(APPLY.read_text(encoding="utf-8"), "### 5d.", r"^### 5e\."))
        self.assertTrue("missing (gap) - stack" in d, "5d lacks the 'missing (gap) - stack' label")
        self.assertTrue("Stack-gap framing" in d, "5d does not route a stack gap to the letter's Stack-gap framing")


if __name__ == "__main__":
    unittest.main()
