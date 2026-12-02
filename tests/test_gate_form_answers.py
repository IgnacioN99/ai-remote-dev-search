"""Form answers are persisted to documents/applications/<slug>/form_answers.md and an
unresolved `ASK USER` row holds the application for human review (spec S-05, P-05).

Exercised through tools/gate_application.py's real CLI entry point (main) against an
application folder shaped like the one /apply Step 5f + Step 7 leave behind. Placeholder
candidate: Jane Doe, example.com.
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from tools.candidate_profile import CandidateProfile  # noqa: E402
from tools import gate_application  # noqa: E402

PROFILE = CandidateProfile(
    name="Jane Doe", location="Remote", phone="+1 555 0100", email="jane.doe@example.com",
    employers=["Example Analytics"], primary_skills=["Python", "SQL"],
)
CV_TEXT = ("Jane Doe\nRemote\n+1 555 0100 jane.doe@example.com LinkedIn GitHub\n"
           "Data Engineer at Example Analytics building pipelines.\n") + "word " * 150
CL_TEXT = "Dear Hiring Manager,\nJane Doe at Example Analytics.\nSincerely,\nJane Doe\n" + "word " * 80

UNRESOLVED = """# Form answers - Example Corp, Data Engineer

| Field | Answer | Source |
|---|---|---|
| First Name (`first_name`) | Jane | candidate_profile.json: name |
| Email (`email`) | jane.doe@example.com | candidate_profile.json: email |
| Are you authorized to work in the US? (`question_1001`) | ASK USER | - |
"""

RESOLVED = """# Form answers - Example Corp, Data Engineer

| Field | Answer | Source |
|---|---|---|
| First Name (`first_name`) | Jane | candidate_profile.json: name |
| Email (`email`) | jane.doe@example.com | candidate_profile.json: email |
| Are you authorized to work in the US? (`question_1001`) | Yes | user, this conversation |
"""


class FormAnswersGate(unittest.TestCase):
    def make_app(self, answers: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app = Path(tmp.name) / "examplecorp_data-engineer"
        app.mkdir()
        (app / "job_posting.md").write_text("Example Corp - Data Engineer", encoding="utf-8")
        (app / "JaneDoe_CV_ExampleCorp.pdf").write_text("pdf", encoding="utf-8")
        (app / "JaneDoe_CoverLetter_ExampleCorp.pdf").write_text("pdf", encoding="utf-8")
        (app / "form_answers.md").write_text(answers, encoding="utf-8")
        return app

    def run_main(self, app: Path):
        with patch("tools.gate_application.extract_text_layer",
                   side_effect=[(CV_TEXT, 2, "mock"), (CL_TEXT, 1, "mock")]), \
             patch("tools.gate_application.load_candidate_profile", return_value=PROFILE):
            return gate_application.main([str(app)])

    def test_unresolved_ask_user_row_is_pending_human_review(self):
        rc = self.run_main(self.make_app(UNRESOLVED))
        self.assertEqual(rc, 2, "an unanswered ASK USER row must hold the gate at "
                                "[PENDING HUMAN REVIEW] (exit 2)")

    def test_resolved_table_passes(self):
        rc = self.run_main(self.make_app(RESOLVED))
        self.assertEqual(rc, 0)

    def test_marker_listed(self):
        self.assertTrue(any("ASK USER" in flag for flag in gate_application.REVIEW_FLAGS))


class FormAnswersSpec(unittest.TestCase):
    def test_08_output_format_names_form_answers_md(self):
        text = (REPO / ".claude" / "skills" / "job-application-assistant"
                / "08-application-forms.md").read_text(encoding="utf-8")
        out = text[text.find("## Output format"):]
        self.assertIn("documents/applications/<company>_<role>/form_answers.md", out)

    def test_apply_step7_persists_and_regates_before_final_stop(self):
        text = (REPO / ".claude" / "commands" / "apply.md").read_text(encoding="utf-8")
        start = text.find("## Step 7: Fill the Application Form (optional)")
        self.assertGreaterEqual(start, 0)
        step7 = text[start:text.find("### Final checklist", start)]
        self.assertIn("documents/applications/<company>_<role>/form_answers.md", step7)
        gate = step7.find("python3 tools/gate_application.py <company>_<role>")
        self.assertGreaterEqual(gate, 0, "Step 7 must re-run the gate explicitly")
        self.assertLess(gate, step7.find("review and click Submit yourself"),
                        "the gate re-run must happen before the final Submit hand-off")


if __name__ == "__main__":
    unittest.main()
