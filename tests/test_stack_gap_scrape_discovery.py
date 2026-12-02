"""Eval for S-08: discovery by function, and no Low for a language-only difference.

Pins the scraper's quick-fit Low definition (job-scraper SKILL.md Step 3) and the
search-queries.md template's Priority 1 note, while keeping every placeholder
token /reset restores. Tracked files are read literally (never the overlay).
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRAPER = REPO / ".claude" / "skills" / "job-scraper" / "SKILL.md"
QUERIES = REPO / ".claude" / "skills" / "job-scraper" / "search-queries.md"


def norm(text: str) -> str:
    return " ".join(text.replace("\r\n", "\n").split())


def between(text: str, start: str, end_pattern: str) -> str:
    text = text.replace("\r\n", "\n")
    i = text.index(start)
    m = re.compile(end_pattern, re.M).search(text, i + len(start))
    return text[i: m.start() if m else len(text)]


class ScrapeDiscovery(unittest.TestCase):
    def test_control_reset_tokens_preserved(self):
        text = QUERIES.read_text(encoding="utf-8")
        for tok in ("[YOUR_PRIMARY_ROLE_TYPE]", "[YOUR_PRIMARY_JOB_TITLE_1]", "[YOUR_KEY_SKILL]", "[YOUR_CITY]"):
            with self.subTest(token=tok):
                self.assertIn(tok, text)

    def test_quick_fit_low_means_function_mismatch(self):
        step3 = norm(between(SCRAPER.read_text(encoding="utf-8"), "### Step 3:", r"^### Step 4"))
        low = step3[step3.index("**Low match**"):step3.index("**Language override:**")]
        self.assertTrue("function" in low, "Low match is not defined by function")
        self.assertTrue("Medium at worst" in low, "Low match lacks 'Medium at worst' for a language-only difference")
        self.assertFalse("significant skills you lack" in low, "Low match still keys on 'significant skills you lack'")

    def test_priority1_note_uses_function_titles(self):
        p1 = norm(between(QUERIES.read_text(encoding="utf-8"), "### Priority 1:", r"^### Priority 2"))
        self.assertTrue("without a programming-language keyword" in p1, "Priority 1 lacks the function-title note")
        self.assertTrue("AI-native" in p1, "Priority 1 lacks the optional AI-native / agentic query note")


if __name__ == "__main__":
    unittest.main()
