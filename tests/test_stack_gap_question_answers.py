"""Eval for S-09: answer pattern for "experience with <language>?" questions.

Pins the 08 application-forms field type and the 07 interview-prep "You don't
have [specific skill/experience]" answer structure. Tracked templates are read
literally (never the .personal overlay).
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / ".claude" / "skills" / "job-application-assistant"
FORMS = SKILL / "08-application-forms.md"
INTERVIEW = SKILL / "07-interview-prep.md"


def norm(text: str) -> str:
    return " ".join(text.replace("\r\n", "\n").split())


def between(text: str, start: str, end_pattern: str) -> str:
    text = text.replace("\r\n", "\n")
    i = text.index(start)
    m = re.compile(end_pattern, re.M).search(text, i + len(start))
    return text[i: m.start() if m else len(text)]


class StackQuestionAnswers(unittest.TestCase):
    def test_control_forms_rule_section_exists(self):
        self.assertIn("## The rule that governs everything here", FORMS.read_text(encoding="utf-8"))

    def test_forms_have_stack_experience_field_type(self):
        text = FORMS.read_text(encoding="utf-8")
        self.assertTrue("## Field type: stack-experience question" in text, "08 lacks the stack-experience field type")
        sec = norm(between(text, "## Field type: stack-experience question", r"^## "))
        for phrase in ("Answer the literal question truthfully", "0 years", "Claude Code", "within the field's limit"):
            with self.subTest(phrase=phrase):
                self.assertTrue(phrase in sec, "missing " + repr(phrase))

    def test_interview_gap_answer_has_structure(self):
        sec = norm(between(INTERVIEW.read_text(encoding="utf-8"), '### "You don\'t have', r"^### "))
        for phrase in ("state the gap plainly", "closest grounded experience", "Claude Code"):
            with self.subTest(phrase=phrase):
                self.assertTrue(phrase in sec, "missing " + repr(phrase))


if __name__ == "__main__":
    unittest.main()
