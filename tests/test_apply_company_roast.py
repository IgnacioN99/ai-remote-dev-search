"""Guards for /apply Step 1's company research and roast (spec S-01, proposal P-01).

/rank and /linkedin-apply promise that /apply researches the company before anything
is drafted. These tests pin that Step 1 runs a research pass (reviews and their trend,
interview experiences, layoffs, finances; every item dated and sourced) and presents
it as 'Company research' + 'Roast' blocks before an explicit go/no-go STOP, that a
blocked review site is reported as such, and that roast content stays out of the
documents. The markdown spec IS the implementation, so the tests read the spec text.
"""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APPLY = REPO / ".claude" / "commands" / "apply.md"

HEADING = "### Company Research and Roast"


def step(text: str, start: str, end: str) -> str:
    i = text.find(start)
    if i < 0:
        return ""
    j = text.find(end, i + len(start))
    return text[i:] if j < 0 else text[i:j]


class ApplyStep1Roast(unittest.TestCase):
    def setUp(self):
        self.text = APPLY.read_text(encoding="utf-8")
        self.step1 = step(self.text, "## Step 1: DRAFTER - Evaluate Fit", "## Step 2:")
        self.assertTrue(self.step1, "apply.md lost its '## Step 1: DRAFTER - Evaluate Fit' heading")
        self.roast = step(self.step1, HEADING, "\nSTOP")

    def test_research_subsection_exists_in_step1(self):
        self.assertIn(HEADING, self.step1,
                      "Step 1 must contain a '### Company Research and Roast' subsection "
                      "so research runs before drafting, as /rank and /linkedin-apply promise")

    def test_research_runs_before_the_step1_stop(self):
        self.assertIn(HEADING, self.step1)
        stops = [m.start() for m in re.finditer(r"^STOP", self.step1, re.M)]
        self.assertTrue(stops, "Step 1 lost its STOP line")
        self.assertLess(self.step1.index(HEADING), stops[-1],
                        "the research subsection must come before Step 1's STOP")

    def test_cache_first_and_written_back_as_json(self):
        self.assertIn("company_research/<normalized-company-name>.json", self.roast)
        self.assertIn("Company Research Cache", self.roast)
        self.assertIn("09-web-research.md", self.roast)
        self.assertNotRegex(self.roast, r"company_research/[^\s`]*\.md",
                            "only company_research/*.json is gitignored; the roast must not "
                            "be written to a .md file there")

    def test_checklist_items_executed(self):
        lowered = self.roast.lower()
        for needle in ("reviews", "trend", "interview experiences", "layoffs", "financ"):
            self.assertIn(needle, lowered, f"research pass must cover {needle!r}")

    def test_every_item_dated_and_sourced(self):
        self.assertIn("date and source URL", self.roast,
                      "each research/roast item must carry a date and source URL")

    def test_blocked_reviews_reported_explicitly(self):
        self.assertIn("no reviews retrievable", self.roast,
                      "when review sites block fetches the roast must say so instead of "
                      "implying a clean record")

    def test_reviews_are_sentiment_not_fact(self):
        self.assertIn("sentiment", self.roast)
        self.assertIn("never as fact", self.roast)

    def test_untrusted_content_rule(self):
        self.assertIn("untrusted", self.roast.lower())

    def test_two_presentation_blocks(self):
        self.assertIn("**Company research**", self.roast)
        self.assertIn("**Roast**", self.roast)

    def test_roast_never_enters_documents(self):
        self.assertIn("Roast content never enters the CV or cover letter", self.roast)

    def test_research_feeds_culture_fit(self):
        self.assertIn("Behavioral/Culture Fit", self.roast)

    def test_stop_is_an_explicit_go_no_go(self):
        stop_lines = [l for l in self.step1.splitlines() if l.startswith("STOP")]
        self.assertTrue(stop_lines)
        last = stop_lines[-1]
        self.assertIn("go/no-go", last)
        self.assertIn("Company research", last)
        self.assertIn("Roast", last)

    def test_reviewer_reuses_step1_research(self):
        reviewer = step(self.text, "### 1. Research the Company", "### 2.")
        self.assertIn("Step 1", reviewer,
                      "the Step 3 reviewer must reuse the Step 1 research/cache instead of "
                      "researching from scratch")


if __name__ == "__main__":
    unittest.main()
