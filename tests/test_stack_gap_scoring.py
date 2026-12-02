"""Eval for S-02: a programming-language difference is a bounded, visible gap.

Two halves:
- the rubric text (04-job-evaluation.md template, rank.md, reset.md) carries the
  pinned core/listed rule, the one-count rule and the placeholder rename;
- `tools/rank_state.py apply` (the real CLI /rank Step 4 runs) persists the
  scoring agent's optional `stack_gap` string into seen_jobs.json additively and
  returns it in the ranked/vetoed rows, clearing it on a re-score without one.

Tracked template paths are read literally (never through the .personal overlay)
so the eval is hermetic in a personalised workspace.
"""

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parent.parent
TOOL = REPO / "tools" / "rank_state.py"
EVAL_MD = REPO / ".claude" / "skills" / "job-application-assistant" / "04-job-evaluation.md"
RANK_MD = REPO / ".claude" / "commands" / "rank.md"
RESET_MD = REPO / ".claude" / "commands" / "reset.md"
TODAY = "2026-12-02"


def norm(text: str) -> str:
    return " ".join(text.split())


def between(text: str, start: str, end_pattern: str) -> str:
    i = text.index(start)
    m = re.compile(end_pattern, re.M).search(text, i + len(start))
    return text[i: m.start() if m else len(text)]


def entry(**over):
    base = {
        "title": "Backend Engineer",
        "company": "Example Corp",
        "url": "https://example.com/jobs/1",
        "first_seen": "2026-11-30",
        "deadline": None,
        "status": "new",
        "portal": "linkedin-search",
    }
    base.update(over)
    return base


def result(key, **over):
    base = {
        "key": key,
        "status": "scored",
        "scores": {"technical": 65, "experience": 75, "behavioral": 70, "career": 70},
        "location_verdict": "PASS",
        "language_gate": "PASS",
        "deadline": None,
        "strengths": ["API design in the same function"],
        "gaps": ["Go is the core daily language; not in profile"],
        "language": "English",
    }
    base.update(over)
    return base


class RubricText(unittest.TestCase):
    def setUp(self):
        self.text = EVAL_MD.read_text(encoding="utf-8").replace("\r\n", "\n")

    def test_technical_skills_has_bounded_language_rule(self):
        tech = norm(between(self.text, "### 1. Technical Skills Match", r"^### 2\."))
        for phrase in (
            "**Programming languages and frameworks:**",
            "engineering capabilities",
            "core",
            "listed",
            "at most one band",
            "honest gap",
            "never scored as Fundamental mismatch",
        ):
            with self.subTest(phrase=phrase):
                self.assertTrue(phrase in tech, "missing " + repr(phrase))

    def test_experience_match_counts_language_once(self):
        exp = norm(between(self.text, "### 2. Experience Match", r"^### 3\."))
        self.assertTrue("same function in another stack" in exp, "missing " + repr("same function in another stack"))
        self.assertTrue("scored once, in Technical Skills" in exp, "missing " + repr("scored once, in Technical Skills"))

    def test_entry_level_placeholder_renamed_in_template_and_reset(self):
        reset = RESET_MD.read_text(encoding="utf-8")
        for name, text in (("04-job-evaluation.md", self.text), ("reset.md", reset)):
            with self.subTest(file=name):
                self.assertTrue("[FUNCTIONS_WITH_LIMITED_EXPERIENCE]" in text, "missing " + repr("[FUNCTIONS_WITH_LIMITED_EXPERIENCE]"))
                self.assertFalse("[ROLES_WITH_LIMITED_EXPERIENCE]" in text, "still present " + repr("[ROLES_WITH_LIMITED_EXPERIENCE]"))


class RankSpecText(unittest.TestCase):
    def setUp(self):
        self.text = RANK_MD.read_text(encoding="utf-8").replace("\r\n", "\n")

    def test_step2_inline_rubric_and_json_carry_stack_gap(self):
        step2 = norm(between(self.text, "## Step 2:", r"^## Step 3:"))
        self.assertTrue("at most one band" in step2, "missing " + repr("at most one band"))
        self.assertTrue('"stack_gap"' in step2, "missing " + repr('"stack_gap"'))

    def test_step4_and_step5_persist_and_show_stack_gap(self):
        step4 = between(self.text, "## Step 4:", r"^## Step 5:")
        step5 = between(self.text, "## Step 5:", r"^## Important Rules")
        self.assertTrue("stack_gap" in step4, "missing " + repr("stack_gap"))
        self.assertTrue("stack_gap" in step5, "missing " + repr("stack_gap"))


class RankStateStackGap(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.state = self.tmp / "seen_jobs.json"
        self.results = self.tmp / "results.json"

    def run_apply(self, results, seen):
        if seen is not None:
            self.state.write_text(json.dumps({"seen": seen}), encoding="utf-8")
        self.results.write_text(json.dumps(results), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(TOOL), "apply", "--results", str(self.results),
             "--state", str(self.state), "--today", TODAY],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def stored(self):
        return json.loads(self.state.read_text(encoding="utf-8"))["seen"]

    def test_control_score_is_persisted(self):
        out = self.run_apply([result("a")], {"a": entry()})
        self.assertEqual(self.stored()["a"]["status"], "ranked")
        self.assertEqual(out["ranked"][0]["key"], "a")

    def test_stack_gap_persisted_and_returned(self):
        out = self.run_apply(
            [result("a", stack_gap="core: Go, not in profile"),
             result("b", stack_gap="core: Java, not in profile", location_verdict="FAIL")],
            {"a": entry(), "b": entry(url="https://example.com/jobs/2")},
        )
        stored = self.stored()
        self.assertEqual(stored["a"].get("stack_gap"), "core: Go, not in profile")
        self.assertEqual(stored["b"].get("stack_gap"), "core: Java, not in profile")
        self.assertEqual(out["ranked"][0].get("stack_gap"), "core: Go, not in profile")
        self.assertEqual(out["vetoed"][0].get("stack_gap"), "core: Java, not in profile")

    def test_rescore_without_stack_gap_clears_it(self):
        self.run_apply([result("a", stack_gap="core: Go, not in profile")], {"a": entry()})
        self.assertIn("stack_gap", self.stored()["a"])
        out = self.run_apply([result("a")], None)
        self.assertNotIn("stack_gap", self.stored()["a"])
        self.assertIsNone(out["ranked"][0].get("stack_gap"))
        self.assertIn("stack_gap", out["ranked"][0], "rows always carry the stack_gap key (null when absent)")


if __name__ == "__main__":
    unittest.main()
