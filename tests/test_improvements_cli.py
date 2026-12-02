"""tools/improvements.mjs - the /improve loop's single file writer.

Runs the real CLI with node against a temp improvements root and a temp fake repo, so
nothing touches the checkout. Skipped when node is not installed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "tools" / "improvements.mjs"
NODE = shutil.which("node")

CODE = "def gate(x):\n    if x:\n        return True\n    return True  # always passes\n"

ANALYSIS = {
    "section": "gate",
    "scope": ["tools/gate.py"],
    "flows": [{
        "name": "gate run",
        "trigger": "python3 tools/gate.py",
        "steps": [{"description": "gate returns its verdict",
                   "evidence": [{"file": "tools/gate.py", "line": 1, "quote": "def gate(x):"}]}],
    }],
    "findings": [{
        "id": "A-01", "title": "gate always passes", "severity": "high", "category": "correctness",
        "description": "Both branches of gate() return True, so a failing input is never rejected.",
        "impact": "Broken drafts pass the gate.", "suggestion": "Return False on the else branch.",
        "evidence": [{"file": "tools/gate.py", "line": 4, "quote": "return True  # always passes"}],
    }],
    "coverage": {"files_read": ["tools/gate.py"], "not_covered": []},
}

ROAST = {
    "section": "gate",
    "queries": [{"query": "pre-submit gate false negatives", "why": "find gate pitfalls"}],
    "findings": [{
        "id": "R-01", "title": "gates that never fail", "severity": "medium",
        "pain_point": "Users trust a green gate that checks nothing.",
        "description": "Checks that cannot fail give false confidence and hide regressions for months.",
        "suggestion": "Add a negative test per gate.",
        "sources": [{"url": "https://example.com/post", "title": "Example", "quote": "a check that never fails is not a check"}],
        "applies_here": {"assessment": "Yes: tools/gate.py returns True on both branches.", "repo_refs": ["tools/gate.py"]},
    }],
}


def verdict(checks=None, based_on=("A-01",)):
    return {
        "section": "gate",
        "checks": checks if checks is not None else [
            {"id": "A-01", "verdict": "confirmed", "evidence": "Read tools/gate.py:4, both branches return True."},
            {"id": "R-01", "verdict": "partial", "evidence": "Fetched https://example.com/post, quote present."},
        ],
        "scores": {"analyzer": {"precision": 1.0, "notes": "all evidence exact"},
                   "roaster": {"precision": 0.5, "notes": "generic but relevant"}},
        "proposals": [{"id": "P-01", "title": "make gate fail", "priority": "P0", "effort": "S",
                       "based_on": list(based_on), "problem": "gate never rejects anything at all",
                       "change": "return False on the else branch of gate()", "risks": "none known"}],
    }


@unittest.skipUnless(NODE, "node not installed")
class ImprovementsCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = self.tmp / "repo"
        (self.repo / "tools").mkdir(parents=True)
        (self.repo / "tools" / "gate.py").write_text(CODE, encoding="utf-8")
        self.env = {**os.environ, "IMPROVEMENTS_ROOT": str(self.tmp / "improvements"),
                    "IMPROVEMENTS_REPO": str(self.repo)}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args, body=None):
        p = subprocess.run([NODE, str(CLI), *args], input=None if body is None else json.dumps(body),
                           capture_output=True, text=True, env=self.env, timeout=30)
        return p.returncode, (json.loads(p.stdout) if p.stdout.strip() else None), p.stderr

    def init(self):
        code, out, err = self.run_cli("init", "--section", "Gate Check")
        self.assertEqual(code, 0, err)
        self.assertTrue(out["run"].endswith(os.sep.join(["gate-check", Path(out["run"]).name])))
        return out["run"]

    def test_full_chain_writes_json_and_markdown(self):
        run = self.init()
        for role, body in (("analyzer", ANALYSIS), ("roaster", ROAST)):
            code, out, err = self.run_cli("write", "--run", run, "--role", role, body=body)
            self.assertEqual(code, 0, err)
        code, out, err = self.run_cli("verify-evidence", "--run", run)
        self.assertEqual((code, out["checked"], out["ok"]), (0, 2, 2), err)
        code, out, err = self.run_cli("write", "--run", run, "--role", "verdict", body=verdict())
        self.assertEqual(code, 0, err)
        code, out, err = self.run_cli("check", "--run", run, "--stage", "verdict")
        self.assertEqual(code, 0, out)
        md = (Path(run) / "analysis.md").read_text(encoding="utf-8")
        self.assertIn("return True  # always passes", md)
        self.assertIn("### A-01 [high] gate always passes", md)

    def test_invalid_body_is_rejected_with_every_error(self):
        run = self.init()
        bad = json.loads(json.dumps(ANALYSIS))
        bad["findings"][0]["id"] = "X1"
        bad["findings"][0]["evidence"] = []
        code, _, err = self.run_cli("write", "--run", run, "--role", "analyzer", body=bad)
        self.assertEqual(code, 1)
        details = json.loads(err)["details"]
        self.assertTrue(any("id" in d for d in details))
        self.assertTrue(any("evidence" in d for d in details))
        self.assertFalse((Path(run) / "analysis.json").exists())

    def test_verdict_must_judge_every_finding_and_base_proposals_on_confirmed(self):
        run = self.init()
        self.run_cli("write", "--run", run, "--role", "analyzer", body=ANALYSIS)
        self.run_cli("write", "--run", run, "--role", "roaster", body=ROAST)
        only_one = [{"id": "A-01", "verdict": "refuted", "evidence": "Read tools/gate.py:4 and it is fine."}]
        code, _, err = self.run_cli("write", "--run", run, "--role", "verdict", body=verdict(checks=only_one))
        self.assertEqual(code, 1)
        details = "\n".join(json.loads(err)["details"])
        self.assertIn("missing check for R-01", details)
        self.assertIn("A-01 must be a confirmed or partial finding", details)

    def test_evidence_check_flags_invented_quotes(self):
        run = self.init()
        bad = json.loads(json.dumps(ANALYSIS))
        bad["findings"][0]["evidence"] = [{"file": "tools/gate.py", "line": 2, "quote": "raise ValueError"},
                                         {"file": "tools/nope.py", "line": 1, "quote": "anything"}]
        self.run_cli("write", "--run", run, "--role", "analyzer", body=bad)
        code, out, _ = self.run_cli("verify-evidence", "--run", run)
        self.assertEqual(code, 0)
        statuses = sorted(p["status"] for p in out["problems"])
        self.assertEqual(statuses, ["missing_file", "quote_not_found"])

    def test_no_silent_overwrite_and_no_path_escape(self):
        run = self.init()
        self.assertEqual(self.run_cli("write", "--run", run, "--role", "analyzer", body=ANALYSIS)[0], 0)
        self.assertEqual(self.run_cli("write", "--run", run, "--role", "analyzer", body=ANALYSIS)[0], 1)
        self.assertEqual(self.run_cli("write", "--run", run, "--role", "analyzer", "--replace", body=ANALYSIS)[0], 0)
        code, _, err = self.run_cli("write", "--run", str(self.tmp), "--role", "analyzer", body=ANALYSIS)
        self.assertEqual(code, 1, err)
        escaping = json.loads(json.dumps(ANALYSIS))
        escaping["findings"][0]["evidence"][0]["file"] = "../../etc/passwd"
        code, _, err = self.run_cli("write", "--run", run, "--role", "analyzer", "--replace", body=escaping)
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
