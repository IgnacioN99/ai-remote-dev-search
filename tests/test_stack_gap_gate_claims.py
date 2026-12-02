"""Eval for S-04: the pre-submit gate checks programming-language claims against the profile.

Runs the documented CLI entry point `gate_application.main([<app folder>])` on a
self-contained Jane Doe workspace (candidate_profile.json, master CV, posting),
with ROOT_DIR pointed at it and only the PDF text extraction mocked (no LaTeX in
CI). Exit codes are the contract: 0 pass, 1 hard failure, 2 pending human review.
"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools import gate_application  # noqa: E402

SLUG = "example_backend-engineer"
PROFILE = {
    "name": "Jane Doe",
    "email": "jane.doe@example.com",
    "phone": "+1 555 010 0000",
    "linkedin": "https://www.linkedin.com/in/janedoe",
    "employers": ["Example Corp"],
    "primary_skills": ["Python", "Django", "PostgreSQL"],
    "secondary_skills": ["JavaScript"],
}
POSTING = (
    "Example Corp is hiring a Backend Engineer.\n"
    "Must have: Go, Java and Rust in production.\n"
    "Nice to have: Kubernetes, Python, Spring and Express.\n"
)
CV_BASE = (
    "Jane Doe\nRemote\n+1 555 010 0000 jane.doe@example.com LinkedIn GitHub\n"
    "Software Engineer at Example Corp building Python and Django services on PostgreSQL.\n"
    + "Delivered features with tests and code review. " * 15
)
CL_BASE = (
    "Dear Hiring Manager,\nI am applying for the Backend Engineer role at Example Corp. "
    "I build Python and Django services with PostgreSQL and ship them with tests.\n"
    + "I write specifications before code and review every change. " * 4
    + "\nSincerely,\nJane Doe\n"
)


class GateStackClaimsEval(unittest.TestCase):
    def _workspace(self, master_cv: str = "") -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "candidate_profile.json").write_text(json.dumps(PROFILE), encoding="utf-8")
        (root / "cv").mkdir()
        (root / "cover_letters").mkdir()
        if master_cv:
            (root / "cv" / "main_example.tex").write_text(master_cv, encoding="utf-8")
        app = root / "documents" / "applications" / SLUG
        app.mkdir(parents=True)
        (app / "job_posting.md").write_text(POSTING, encoding="utf-8")
        (app / "JaneDoe_CV.pdf").write_text("dummy", encoding="utf-8")
        (app / "JaneDoe_CoverLetter.pdf").write_text("dummy", encoding="utf-8")
        return root

    def _gate(self, cv_extra: str = "", cl_extra: str = "", master_cv: str = ""):
        root = self._workspace(master_cv)
        app = root / "documents" / "applications" / SLUG
        out = io.StringIO()
        with patch.object(gate_application, "ROOT_DIR", root), \
                patch.object(gate_application, "APPLICATIONS_DIR", root / "documents" / "applications"), \
                patch.object(gate_application, "extract_text_layer") as mock_extract, \
                contextlib.redirect_stdout(out):
            mock_extract.side_effect = [
                (CV_BASE + cv_extra, 2, "mock"),
                (CL_BASE + cl_extra, 1, "mock"),
            ]
            rc = gate_application.main([str(app)])
        return rc, out.getvalue()

    def test_control_clean_application_passes(self):
        rc, out = self._gate()
        self.assertEqual(rc, 0, out)

    def test_claude_code_and_ai_mentions_are_not_stack_claims(self):
        rc, out = self._gate(cl_extra="\nI deliver with Claude Code and AI tooling, validated by tests.\n")
        self.assertEqual(rc, 0, out)

    def test_ungrounded_language_claim_in_cv_needs_review(self):
        rc, out = self._gate(cv_extra="\n5 years of production Go and Java experience.\n")
        self.assertEqual(rc, 2, out)
        line = next((ln for ln in out.splitlines() if "Stack Claim Grounding" in ln), "")
        self.assertIn("[REVIEW]", line, out)
        self.assertIn("go", line.lower())
        self.assertIn("java", line.lower())

    def test_cover_letter_is_scanned_too(self):
        rc, out = self._gate(cl_extra="\nI have shipped Rust services for years.\n")
        self.assertEqual(rc, 2, out)
        line = next((ln for ln in out.splitlines() if "Stack Claim Grounding" in ln), "")
        self.assertIn("rust", line.lower(), out)

    def test_honest_gap_sentence_is_not_a_claim(self):
        rc, out = self._gate(cl_extra="\nI am new to Go; my closest experience is Python and Django.\n")
        self.assertEqual(rc, 0, out)

    def test_everyday_words_are_not_stack_claims(self):
        rc, out = self._gate(
            cl_extra="\nI go further than the brief, and the rest of the team relies on it. "
            "In spring 2024 I shipped an express checkout feature.\n"
        )
        self.assertEqual(rc, 0, out)

    def test_learning_inside_a_claim_is_not_a_gap_cue(self):
        rc, out = self._gate(cv_extra="\nBuilt machine learning services in Rust.\n")
        self.assertEqual(rc, 2, out)

    def test_grounded_senior_rust_claim_no_longer_hard_fails(self):
        rc, out = self._gate(
            cv_extra="\nSenior Rust engineer for the payments service.\n",
            master_cv="\\cvitem{Languages}{Python, Rust}\n",
        )
        self.assertEqual(rc, 0, out)

    def test_ungrounded_golang_architect_is_review_not_hard_failure(self):
        rc, out = self._gate(cv_extra="\nGolang architect for the billing platform.\n")
        self.assertEqual(rc, 2, out)


if __name__ == "__main__":
    unittest.main()
