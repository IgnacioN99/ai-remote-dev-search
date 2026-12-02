"""Eval for S-03: the Language Gate covers human languages only.

Every place that states or compresses the Language Gate (04 template, rank.md's
veto rule, the scraper's language override, the CLAUDE.md template's Languages
comment) carries the pinned sentence, and 04 has a negative worked example.
Tracked templates are read literally, never through the .personal overlay.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
EVAL_MD = REPO / ".claude" / "skills" / "job-application-assistant" / "04-job-evaluation.md"
RANK_MD = REPO / ".claude" / "commands" / "rank.md"
SCRAPER = REPO / ".claude" / "skills" / "job-scraper" / "SKILL.md"
CLAUDE_MD = REPO / "CLAUDE.md"

PINNED = (
    "Human (spoken/written) languages only; programming languages and frameworks "
    "are scored in Technical Skills and never veto."
)


def norm(text: str) -> str:
    return " ".join(text.replace("\r\n", "\n").split())


def between(text: str, start: str, end_pattern: str) -> str:
    text = text.replace("\r\n", "\n")
    i = text.index(start)
    m = re.compile(end_pattern, re.M).search(text, i + len(start))
    return text[i: m.start() if m else len(text)]


class LanguageGateScope(unittest.TestCase):
    def test_control_language_gate_section_exists(self):
        gate = between(EVAL_MD.read_text(encoding="utf-8"), "## Language Gate", r"^## ")
        self.assertTrue("FAIL" in gate, "missing " + repr("FAIL"))

    def test_04_language_gate_states_scope_and_negative_example(self):
        gate = norm(between(EVAL_MD.read_text(encoding="utf-8"), "## Language Gate", r"^## Scoring"))
        self.assertTrue(PINNED in gate, "missing " + repr(PINNED))
        self.assertTrue('"fluent in Go"' in gate, "missing " + repr('"fluent in Go"'))
        self.assertTrue("not a Language Gate item" in gate, "missing " + repr("not a Language Gate item"))

    def test_rank_veto_rule_states_scope(self):
        step3 = norm(between(RANK_MD.read_text(encoding="utf-8"), "## Step 3:", r"^## Step 4:"))
        self.assertTrue(PINNED in step3, "missing " + repr(PINNED))

    def test_rank_step2_inline_rubric_states_scope(self):
        step2 = norm(between(RANK_MD.read_text(encoding="utf-8"), "## Step 2:", r"^## Step 3:"))
        self.assertTrue(PINNED in step2, "missing " + repr(PINNED))

    def test_scraper_language_override_states_scope(self):
        step3 = norm(between(SCRAPER.read_text(encoding="utf-8"), "### Step 3:", r"^### Step 4"))
        override = step3[step3.index("**Language override:**"):]
        self.assertTrue(PINNED in override, "missing " + repr(PINNED))

    def test_claude_md_languages_comment_states_scope(self):
        block = norm(between(CLAUDE_MD.read_text(encoding="utf-8"), "- **Languages:**", r"^- \*\*CV language:\*\*"))
        self.assertTrue(PINNED in block, "missing " + repr(PINNED))


if __name__ == "__main__":
    unittest.main()
