"""Guards for /apply's optional employer-ATS form-filling step (spec S-03, proposal P-03).

The agent does everything up to the final Submit; the user reviews and clicks Submit.
These tests pin, in the specs the agent follows: the apply route shown at Step 1's
go/no-go, a Step 7 that re-shows the research and roast and asks go/no-go again before
any filling, the fill-in-progress marker that arms the submit guard, the answer table
and ASK USER rule, ATS-named uploads, the never-submit / never-evade rules, the shared
ATS rules and field mapping in 08-application-forms.md, and the single /linkedin-apply
hand-off (LinkedIn Easy Apply behavior unchanged).
"""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APPLY = REPO / ".claude" / "commands" / "apply.md"
LINKEDIN = REPO / ".claude" / "commands" / "linkedin-apply.md"
FORMS = REPO / ".claude" / "skills" / "job-application-assistant" / "08-application-forms.md"

STEP7 = "## Step 7: Fill the Application Form (optional)"


def between(text: str, start: str, end: str) -> str:
    i = text.find(start)
    if i < 0:
        return ""
    j = text.find(end, i + len(start))
    return text[i:] if j < 0 else text[i:j]


class ApplyStep7(unittest.TestCase):
    def setUp(self):
        self.text = APPLY.read_text(encoding="utf-8")
        self.step7 = between(self.text, STEP7, "### Final checklist")

    def test_step7_heading_exists(self):
        self.assertIn(STEP7, self.text)

    def test_step7_runs_after_tracker_row_and_before_final_checklist(self):
        self.assertIn(STEP7, self.text)
        self.assertLess(self.text.index("### Step 6b: Record the Application"), self.text.index(STEP7))
        self.assertLess(self.text.index("### Application-Form Fields (Optional Third Artifact)"),
                        self.text.index(STEP7))
        self.assertLess(self.text.index(STEP7), self.text.index("### Final checklist"))
        self.assertLess(self.text.index(STEP7), self.text.index("### Next Steps"))

    def test_route_shown_at_step1(self):
        step1 = between(self.text, "## Step 1: DRAFTER - Evaluate Fit", "## Step 2:")
        self.assertIn("**Apply route**", step1,
                      "Step 1's presented evaluation must name the apply route (employer ATS, "
                      "LinkedIn, email, unknown) so it is known at the go/no-go")

    def test_route_reuses_ats_classification(self):
        self.assertIn("Known official ATS apex", self.step7)

    def test_research_and_roast_reshown_with_go_no_go_before_filling(self):
        self.assertIn("company_research/<normalized-company-name>.json", self.step7)
        self.assertIn("Roast", self.step7)
        self.assertIn("no reviews retrievable", self.step7)
        self.assertIn("date and source URL", self.step7)
        stops = [l for l in self.step7.splitlines() if l.startswith("STOP")]
        self.assertGreaterEqual(len(stops), 3,
                                "Step 7 needs STOPs for go/no-go, answer-table approval and "
                                "the final review-and-Submit hand-off")
        self.assertIn("go/no-go", stops[0], "the first Step 7 STOP must be the go/no-go")
        self.assertLess(self.step7.index("go/no-go"), self.step7.index("fill-start"),
                        "go/no-go must come before filling starts")

    def test_fill_marker_arms_the_submit_guard(self):
        self.assertIn("python3 tools/apply_state.py fill-start <company>_<role>", self.step7)
        self.assertIn("python3 tools/apply_state.py fill-done <company>_<role>", self.step7)
        self.assertLess(self.step7.index("fill-start"), self.step7.index("fill-done"))
        self.assertIn("tools/submit_guard.py", self.step7)

    def test_click_tools_carry_a_label_for_the_guard(self):
        self.assertIn("expected_accessible_name", self.step7)
        self.assertIn("`element`", self.step7)

    def test_answer_table_and_ask_user(self):
        self.assertIn("Field | Answer | Source", self.step7)
        self.assertIn("ASK USER", self.step7)
        self.assertIn("08-application-forms.md", self.step7)

    def test_uploads_are_ats_named_copies(self):
        self.assertIn("<CandidateName>_CV_<Company>.pdf", self.step7)
        self.assertIn("<CandidateName>_CoverLetter_<Company>.pdf", self.step7)

    def test_never_submit_and_user_role(self):
        self.assertIn("never click, press or trigger the final Submit", self.step7)
        self.assertIn("The user's only job is to review and click Submit", self.step7)
        self.assertIn("review and click Submit yourself", self.step7)

    def test_accounts_captchas_and_bot_detection_go_to_the_user(self):
        lowered = self.step7.lower()
        self.assertIn("captcha", lowered)
        self.assertIn("account", lowered)
        self.assertIn("bot detection", lowered)

    def test_hard_rules_restated_inline(self):
        """08 is an overlay template a stale .personal copy can shadow; the hard gates
        must hold from apply.md alone."""
        self.assertIn("never fabricate", self.step7.lower())

    def test_final_checklist_covers_step7(self):
        checklist = between(self.text, "### Final checklist", "### Next Steps")
        self.assertIn("Step 7", checklist)


class SharedAtsRules(unittest.TestCase):
    def setUp(self):
        self.text = FORMS.read_text(encoding="utf-8")
        self.section = between(self.text, "## Employer ATS forms", "\n## Output format")

    def test_section_exists(self):
        self.assertTrue(self.section, "08-application-forms.md needs an '## Employer ATS forms' section")

    def test_names_the_ats_families(self):
        for ats in ("Greenhouse", "Lever", "Ashby", "Workable", "Workday"):
            self.assertIn(ats, self.section)

    def test_answer_sources_and_rules(self):
        self.assertIn("candidate_profile.json", self.section)
        self.assertIn("01-candidate-profile.md", self.section)
        self.assertIn("ASK USER", self.section)
        self.assertIn("Field | Answer | Source", self.section)
        self.assertIn("never click, press or trigger the final Submit", self.section)

    def test_self_identification_never_inferred(self):
        lowered = self.section.lower()
        self.assertIn("self-identification", lowered)
        self.assertIn("never infer", lowered)


class LinkedInHandOff(unittest.TestCase):
    def setUp(self):
        self.text = LINKEDIN.read_text(encoding="utf-8")
        self.step4 = between(self.text, "## Step 4: Check the Apply Route", "## Step 5")

    def test_company_website_hands_off_to_apply_step7(self):
        line = next((l for l in self.step4.splitlines() if "Apply on company website" in l), "")
        self.assertIn("Step 7: Fill the Application Form", line)
        self.assertNotIn("form help ends", line)

    def test_easy_apply_behavior_unchanged(self):
        for fragment in (
            "**Easy Apply** → continue to Step 5.",
            "type the approved values into this screen's fields and attach the files, then stop at "
            "the screen's Next / Review button and let the user advance. Never press the final Submit.",
            "**NEVER submit an application.**",
            "**One application per run.**",
        ):
            self.assertIn(fragment, self.text, "LinkedIn Easy Apply behavior is out of scope")


if __name__ == "__main__":
    unittest.main()
