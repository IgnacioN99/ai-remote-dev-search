"""Eval for S-01 (P-08): brief.md Section 5 tailoring angles come from the posting's gaps.

Runs the documented CLI path (`prime_job.main([<application folder>, "--stdout"])`)
on a Jane Doe fixture application folder, with the candidate skills pinned via
patch.dict so the result never depends on the profile loaded at import time.
Every assertion is scoped to Section 5 (between '## 5.' and '## 6.'): Section 2
already names Claude Code and Section 4 already says 'state honestly', so a
whole-brief assertion would pass on the old hardcoded angles.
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

JANE_SKILLS = {
    "skills_primary": ["Python", "Django", "PostgreSQL"],
    "skills_secondary": ["React"],
}

GAP_POSTING = (
    "Example Corp hires a Java engineer to build Spring services on PostgreSQL. "
    "Go or Golang is a plus. We use AI tools and Claude Code daily."
)


def section5(brief: str) -> str:
    start = brief.index("## 5. Key Tailoring Angles")
    end = brief.index("## 6.", start)
    return brief[start:end]


def line_with(section: str, needle: str):
    for line in section.splitlines():
        if needle in line:
            return line
    return None


class BriefTailoringAnglesEval(unittest.TestCase):
    def _brief(self, posting: str) -> str:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app = Path(tmp.name) / "example_java-engineer"
        app.mkdir()
        (app / "job_posting.md").write_text(posting, encoding="utf-8")
        mem = Path(tmp.name) / "insights.jsonl"
        out = io.StringIO()
        with patch.dict(prime_job.CANDIDATE_FACTS, JANE_SKILLS), contextlib.redirect_stdout(out):
            rc = prime_job.main([str(app), "--stdout", "--memory-file", str(mem)])
        self.assertEqual(rc, 0)
        return out.getvalue()

    def test_control_section5_heading_kept(self):
        brief = self._brief(GAP_POSTING)
        self.assertIn("## 5. Key Tailoring Angles", brief)
        self.assertIn("## 6. Relevant Memory & Insights", brief)

    def test_hardcoded_backend_angles_removed(self):
        s5 = section5(self._brief(GAP_POSTING))
        for phrase in (
            "Backend Scalability",
            "connection pooling",
            "Full-stack & API Integration",
            "Engineering Rigor",
        ):
            with self.subTest(phrase=phrase):
                self.assertNotIn(phrase, s5, "Section 5 still carries the hardcoded backend angle " + repr(phrase))

    def test_one_gap_line_per_gap_with_closest_profile_skill(self):
        s5 = section5(self._brief(GAP_POSTING))
        expected = {"java": "Python", "spring": "Django", "go": "Python"}
        for tech, bridge in expected.items():
            with self.subTest(tech=tech):
                line = line_with(s5, f"**Gap: {tech}**")
                self.assertIsNotNone(line, f"Section 5 has no gap line for {tech!r}:\n{s5}")
                self.assertIn("state it plainly", line)
                self.assertIn(f"bridge via {bridge}", line)
                self.assertIn("Stack-gap framing", line)

    def test_aliases_deduped_and_generic_tokens_skipped(self):
        s5 = section5(self._brief(GAP_POSTING))
        self.assertIsNotNone(line_with(s5, "**Gap: go**"), s5)
        for tech in ("golang", "ai", "claude code", "llm"):
            with self.subTest(tech=tech):
                self.assertIsNone(line_with(s5, f"**Gap: {tech}**"), f"unexpected gap line for {tech!r}:\n{s5}")

    def test_ai_angle_names_claude_code_and_spec_eval_delivery(self):
        s5 = section5(self._brief(GAP_POSTING))
        line = line_with(s5, "**Agentic delivery with Claude Code:**")
        self.assertIsNotNone(line, f"Section 5 has no Claude Code angle:\n{s5}")
        for phrase in ("spec- and eval-driven delivery", "review of Claude Code changes"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, line)

    def test_fallback_bridge_when_no_profile_skill_in_the_same_family(self):
        s5 = section5(self._brief("Example Corp runs Kubernetes for everything."))
        line = line_with(s5, "**Gap: kubernetes**")
        self.assertIsNotNone(line, s5)
        self.assertIn("bridge via the closest grounded experience in the profile", line)

    def test_no_gaps_case(self):
        s5 = section5(self._brief("Example Corp hires a Python and Django developer."))
        self.assertIsNone(line_with(s5, "**Gap:"), s5)
        self.assertIsNotNone(line_with(s5, "**No stack gaps detected:**"), s5)
        self.assertIsNotNone(line_with(s5, "**Agentic delivery with Claude Code:**"), s5)


if __name__ == "__main__":
    unittest.main()
