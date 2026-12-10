"""Eval for S-03 (P-11): /rank carries knockout_risk as a non-veto marker.

Two halves:
- `tools/rank_state.py apply` (the real CLI /rank Step 4 runs) persists the
  scoring agent's optional `knockout_risk` string into seen_jobs.json additively,
  returns it in every ranked/vetoed row, drops it on a re-score without one, and
  never changes the score, the verdict band or the ranked/vetoed placement;
- the rank.md and job-scraper SKILL.md text documents the field (Step 2 JSON,
  Step 3 non-veto rule, Step 4 persistence, Step 5 presentation, schema note).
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
RANK_MD = REPO / ".claude" / "commands" / "rank.md"
SCRAPER_MD = REPO / ".claude" / "skills" / "job-scraper" / "SKILL.md"
TODAY = "2026-12-10"
RISK = "5+ years Python required; dated roles show 3.0 years"


def norm(text: str) -> str:
    return " ".join(text.split())


def step(text: str, n: int) -> str:
    start = text.index(f"## Step {n}:")
    m = re.compile(r"^## (Step \d|Important Rules)", re.M).search(text, start + 5)
    return norm(text[start: m.start() if m else len(text)])


def entry(**over):
    base = {
        "title": "Backend Engineer",
        "company": "Example Corp",
        "url": "https://example.com/jobs/1",
        "first_seen": "2026-12-08",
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
        "gaps": ["Python years below the stated bar"],
        "language": "English",
    }
    base.update(over)
    return base


class RankStateKnockoutRisk(unittest.TestCase):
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

    def test_knockout_risk_persisted_and_returned(self):
        out = self.run_apply(
            [result("a", knockout_risk=RISK),
             result("b", knockout_risk="3+ years Go required; no dated role names it", location_verdict="FAIL")],
            {"a": entry(), "b": entry(url="https://example.com/jobs/2")},
        )
        stored = self.stored()
        self.assertEqual(stored["a"].get("knockout_risk"), RISK)
        self.assertEqual(stored["b"].get("knockout_risk"), "3+ years Go required; no dated role names it")
        self.assertEqual(out["ranked"][0].get("knockout_risk"), RISK)
        self.assertEqual(out["vetoed"][0].get("knockout_risk"), "3+ years Go required; no dated role names it")

    def test_knockout_risk_never_changes_score_band_or_placement(self):
        out = self.run_apply(
            [result("a", knockout_risk=RISK), result("b")],
            {"a": entry(), "b": entry(url="https://example.com/jobs/2")},
        )
        self.assertEqual(out["vetoed"], [], "knockout_risk is never a veto")
        rows = {r["key"]: r for r in out["ranked"]}
        self.assertEqual(set(rows), {"a", "b"})
        self.assertEqual(rows["a"]["score"], rows["b"]["score"])
        self.assertEqual(rows["a"]["verdict"], rows["b"]["verdict"])
        self.assertEqual(rows["a"].get("knockout_risk"), RISK)
        stored = self.stored()
        self.assertEqual(stored["a"]["rank_score"], stored["b"]["rank_score"])
        self.assertEqual(stored["a"]["status"], "ranked")

    def test_rescore_without_knockout_risk_clears_it(self):
        self.run_apply([result("a", knockout_risk=RISK)], {"a": entry()})
        self.assertIn("knockout_risk", self.stored()["a"])
        out = self.run_apply([result("a", knockout_risk="   ")], None)
        self.assertNotIn("knockout_risk", self.stored()["a"])
        self.assertIn("knockout_risk", out["ranked"][0], "rows always carry the knockout_risk key (null when absent)")
        self.assertIsNone(out["ranked"][0]["knockout_risk"])


class RankSpecText(unittest.TestCase):
    def setUp(self):
        self.text = RANK_MD.read_text(encoding="utf-8").replace("\r\n", "\n")

    def test_step2_json_and_rubric_carry_knockout_risk(self):
        s2 = step(self.text, 2)
        self.assertTrue('"knockout_risk"' in s2, "missing " + repr('"knockout_risk"'))
        self.assertTrue("dated roles" in s2, "the inline rubric must carry the candidate's dated roles")
        self.assertTrue("never a veto" in s2, "missing " + repr("never a veto"))
        self.assertTrue("never 0 years" in s2, "missing " + repr("never 0 years"))

    def test_step3_rule_is_non_veto(self):
        s3 = step(self.text, 3)
        self.assertTrue("knockout_risk" in s3, "missing " + repr("knockout_risk"))
        self.assertTrue("never a veto" in s3, "missing " + repr("never a veto"))
        self.assertTrue("never changes the score" in s3, "missing " + repr("never changes the score"))

    def test_step4_persists_and_step5_shows_with_referral(self):
        self.assertTrue("knockout_risk" in step(self.text, 4), "missing " + repr("knockout_risk"))
        s5 = step(self.text, 5)
        self.assertTrue("knockout_risk" in s5, "missing " + repr("knockout_risk"))
        self.assertTrue("referral or direct contact" in s5, "missing " + repr("referral or direct contact"))

    def test_scraper_schema_documents_knockout_risk(self):
        text = norm(SCRAPER_MD.read_text(encoding="utf-8"))
        i = text.index("`/rank` extends this schema additively")
        self.assertTrue("knockout_risk" in text[i:i + 2000], "missing " + repr("knockout_risk"))


if __name__ == "__main__":
    unittest.main()
