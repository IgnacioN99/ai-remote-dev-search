"""S-04 (P-02, with P-07 as its main tier): /scrape gains Step 1d, followed-recruiter posts,
run only by `/scrape recruiters`. The opt-in read-only browser tier is the main path; the
manual tier (user opens printed links, pastes post URLs or text) is the fallback. Rule 7
describes the opt-in read-only tier instead of forbidding all automated reading. The
generated Antigravity copy (.agents/skills/scrape/SKILL.md) must carry the same step and
stay in sync.

The spec is the implementation, so the invariants are pinned on its text.
"""
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / ".claude" / "skills" / "job-scraper" / "SKILL.md"
GENERATED = REPO / ".agents" / "skills" / "scrape" / "SKILL.md"
HEADING = "Step 1d: Followed-Recruiter Posts"


def steps(text):
    out = {}
    for part in text.split("\n### ")[1:]:
        heading, _, body = part.partition("\n")
        out[heading.strip()] = body
    return out


def step1d(text):
    for heading, body in steps(text).items():
        if heading.startswith(HEADING):
            return body
    return None


class ScrapeStep1d(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = SKILL.read_text(encoding="utf-8")
        cls.body = step1d(cls.text)

    def test_step_exists_and_is_argument_gated(self):
        self.assertIsNotNone(self.body, f"### {HEADING} is missing from the scrape skill")
        self.assertTrue("/scrape recruiters" in self.text.split("## Execution Steps")[0],
                        "the Invocation section must document the `recruiters` argument")

    def test_step_uses_the_stdlib_tools(self):
        self.assertIsNotNone(self.body)
        for needle in ("python3 tools/recruiters.py employer",
                       "python3 tools/recruiters.py targets",
                       "python3 tools/recruiters.py check-lead",
                       "python3 tools/linkedin_read.py start --accept-account-risk",
                       "python3 tools/linkedin_read.py grant",
                       "python3 tools/linkedin_read.py check-url",
                       "python3 tools/linkedin_read.py clear",
                       "--post-id"):
            self.assertTrue(needle in self.body, f"Step 1d lacks {needle!r}")

    def test_opt_in_stop_names_the_risk(self):
        self.assertIsNotNone(self.body)
        self.assertRegex(self.body, re.compile(r"STOP[^\n]*account restriction", re.IGNORECASE),
                         "the per-run opt-in STOP must name the account-restriction risk")

    def test_safeguards_and_fallback_are_stated(self):
        self.assertIsNotNone(self.body)
        for needle in ("manual tier", "linkedin-read-probe", "linkedin-read: unresolved",
                       "camofox", "untrusted",
                       "Never pass a post URL to `linkedin-search detail`"):
            self.assertTrue(needle in self.body, f"Step 1d lacks {needle!r}")

    def test_rule_7_describes_the_opt_in_read_only_tier(self):
        rule = next((l for l in self.text.splitlines() if l.startswith("7. **")), "")
        self.assertIn("read-only", rule)
        self.assertIn("opt-in", rule)
        self.assertIn("people-search", rule, "people-search result pages stay user-opened only")

    def test_schema_records_post_leads(self):
        step4 = steps(self.text).get("Step 4: Deduplicate & Store", "")
        for needle in ('"status": "new/skipped/ranked/expired/lead"', '"source_url"',
                       '"recruiter"', '"source": "post"', '"source": "cli/websearch"'):
            self.assertTrue(needle in step4, f"Step 4 schema lacks {needle}")

    def test_frontmatter_allows_the_new_tools(self):
        front = self.text.split("\n---", 1)[0]
        for needle in ("Bash(python3 tools/recruiters.py:*)", "Bash(python3 tools/linkedin_read.py:*)",
                       "Bash(python3 tools/candidate_profile.py:*)"):
            self.assertTrue(needle in front, f"allowed-tools lacks {needle}")

    def test_final_checklist_confirms_the_marker_is_cleared(self):
        checklist = self.text.split("## Final checklist", 1)[-1]
        self.assertTrue("python3 tools/linkedin_read.py status" in checklist,
                        "the final checklist must confirm the marker is cleared "
                        "(python3 tools/linkedin_read.py status)")


class GeneratedCopy(unittest.TestCase):
    def test_antigravity_copy_carries_the_step_and_is_in_sync(self):
        text = GENERATED.read_text(encoding="utf-8")
        body = step1d(text)
        self.assertIsNotNone(body, "regenerate .agents/skills/scrape/SKILL.md "
                                   "(python3 tools/sync_agent_skills.py)")
        for needle in ("python3 tools/linkedin_read.py start --accept-account-risk",
                       "linkedin-read: unresolved", "manual tier"):
            self.assertTrue(needle in body, f"generated Step 1d lacks {needle!r}")
        self.assertTrue("mcp__" not in text, "a Claude-only mcp__ name reached the generated copy")
        proc = subprocess.run([sys.executable, "tools/sync_agent_skills.py", "--check"], cwd=REPO,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
