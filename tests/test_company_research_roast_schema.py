"""Guards for the dated, sourced red-flag schema in the company research cache
(spec S-02, proposal P-02).

The roast at /apply Step 1 and its re-display before form filling (Step 7) are rendered
from company_research/<name>.json. With reviews/media stored as single prose notes,
nothing can render individual red flags with their dates and sources. These tests parse
the schema block that 04-job-evaluation.md documents (the real file the agent follows)
and pin the additive keys plus backward compatibility.
"""
import json
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
EVALUATION = REPO / ".claude" / "skills" / "job-application-assistant" / "04-job-evaluation.md"
APPLY = REPO / ".claude" / "commands" / "apply.md"

CATEGORIES = ("layoffs", "finances", "reviews", "interview-process", "legal", "other")


def cache_section() -> str:
    text = EVALUATION.read_text(encoding="utf-8")
    start = text.find("\n## Company Research Cache")
    if start < 0:
        return ""
    end = text.find("\n## ", start + 5)
    return text[start:] if end < 0 else text[start:end]


def schema() -> dict:
    match = re.search(r"```json\n(.*?)```", cache_section(), re.S)
    if not match:
        return {}
    return json.loads(match.group(1))


class CacheSchema(unittest.TestCase):
    def test_schema_block_still_parses_and_keeps_old_keys(self):
        data = schema()
        for key in ("company", "fetched_date", "sources", "network_contacts_note"):
            self.assertIn(key, data, f"existing schema key {key!r} must stay (additive change)")

    def test_red_flags_are_dated_and_sourced(self):
        flags = schema().get("red_flags")
        self.assertIsInstance(flags, list, "schema must define a red_flags list")
        self.assertTrue(flags, "schema example must show one red_flags entry")
        entry = flags[0]
        for key in ("claim", "category", "date", "source_url", "fetched_date"):
            self.assertIn(key, entry, f"red_flags entries need {key!r}")

    def test_red_flag_categories_documented(self):
        section = cache_section()
        for cat in CATEGORIES:
            self.assertIn(cat, section, f"red flag category {cat!r} must be documented")

    def test_sentiment_block(self):
        sentiment = schema().get("sentiment")
        self.assertIsInstance(sentiment, dict, "schema must define a sentiment object")
        for key in ("summary", "trend", "sample_size_note", "source_urls", "retrieval"):
            self.assertIn(key, sentiment, f"sentiment needs {key!r}")
        self.assertIn("blocked", self.retrieval_doc(),
                      "sentiment.retrieval must document a 'blocked' value so a cache hit "
                      "can still render 'no reviews retrievable'")

    def retrieval_doc(self) -> str:
        return json.dumps(schema().get("sentiment", {})) + cache_section()

    def test_interview_experiences_block(self):
        block = schema().get("interview_experiences")
        self.assertIsInstance(block, dict, "schema must define interview_experiences")
        for key in ("summary", "source_urls"):
            self.assertIn(key, block)

    def test_old_files_without_new_keys_stay_valid(self):
        section = cache_section()
        self.assertIn("not researched", section,
                      "a cache file without red_flags/sentiment must be read as 'not "
                      "researched' (triggers fresh research), never as a clean record")

    def test_apply_names_the_keys_it_writes(self):
        """04 is a profile overlay template: a user's stale 04-job-evaluation.md.personal
        shadows it, so /apply must name the keys itself."""
        text = APPLY.read_text(encoding="utf-8")
        step1 = text[text.find("## Step 1:"):text.find("## Step 2:")]
        for key in ("red_flags", "sentiment", "interview_experiences", "source_url", "retrieval"):
            self.assertIn(f"`{key}`", step1, f"apply.md Step 1 must name `{key}`")


if __name__ == "__main__":
    unittest.main()
