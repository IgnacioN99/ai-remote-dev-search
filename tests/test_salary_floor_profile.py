"""Salary floors come only from the overlay-resolved profile (issue #43).

tools/candidate_profile.py and tools/prime_job.py used to carry a built-in contractor
floor that silently replaced the profile's value whenever the parser missed it (e.g.
an indented sub-bullet), so brief.md stated a wrong floor. These tests pin: the floor
is read from the profile (top-level or indented), `<file>.personal` beats the tracked
template, a `[PLACEHOLDER]` or missing field renders "not set in profile", and no
built-in amount reaches brief.md. Synthetic Jane Doe profiles only.

Written for `python3 -m unittest discover -s tests` (what CI runs) - stdlib only.
"""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools import prime_job  # noqa: E402
from tools.candidate_profile import (  # noqa: E402
    SALARY_NOT_SET,
    CandidateProfile,
    load_candidate_profile,
    parse_profile_from_markdown,
)

PROFILE_REL = Path(".claude") / "skills" / "job-application-assistant" / "01-candidate-profile.md"

HEADER = "# Job Application Assistant for Jane Doe\n\n### Identity\n- **Name:** Jane Doe\n"

TEMPLATE_CLAUDE = HEADER + (
    "\n### Compensation\n"
    "- **Salary floor (contractor):** [YOUR_CONTRACTOR_SALARY_FLOOR]\n"
    "- **Salary floor (local, net):** [YOUR_LOCAL_SALARY_FLOOR]\n"
)
NEW_LABELS = HEADER + (
    "\n### Compensation\n"
    "- **Salary floor (contractor):** EUR 6,100/month\n"
    "- **Salary floor (local, net):** EUR 3,300/month net\n"
)
# The legacy layout: floors as indented sub-bullets with bold values, local floor with
# no inline value and its own sub-bullets.
INDENTED_LEGACY = HEADER + (
    "\n### Deal-breakers\n"
    "- **Salary baseline:**\n"
    "  - **Remote-global / Contractor (USD):** Minimum **USD $6,100/month** (B2B)\n"
    "  - **Formal (\"en relacion de dependencia\") Somewhere:**\n"
    "    - **Floor:** USD 3,300/month net\n"
    "    - **Target:** USD 3,700/month net\n"
    "- **Remote-first.** Hybrid is a deal-breaker\n"
)
NO_SALARY = HEADER + "\n### Deal-breakers\n- On-site only roles\n"

SALARY_LINES = re.compile(r"^- \*\*(?:Contractor Salary Floor|Local Salary Floor \(Net\)):\*\* (.*)$", re.M)


def write_root(tmp: Path, files: dict) -> Path:
    for rel, text in files.items():
        path = tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp


def brief_salary_lines(facts: dict) -> list:
    metadata = {"company": "Acme", "title": "Backend Engineer", "salary": ""}
    with tempfile.TemporaryDirectory() as tmp, patch.dict(prime_job.CANDIDATE_FACTS, facts):
        brief = prime_job.build_deterministic_brief(
            "acme_backend-engineer", metadata, "Ruby and PostgreSQL.",
            memory_file=Path(tmp) / "insights.jsonl")
    return SALARY_LINES.findall(brief)


class ParseSalaryFloorTests(unittest.TestCase):
    def test_new_template_labels_are_read(self):
        p = parse_profile_from_markdown(NEW_LABELS)
        self.assertEqual(p.salary_contractor_usd, "EUR 6,100/month")
        self.assertEqual(p.salary_local_net, "EUR 3,300/month net")

    def test_indented_legacy_sub_bullets_are_read(self):
        p = parse_profile_from_markdown(INDENTED_LEGACY)
        self.assertEqual(p.salary_contractor_usd, "Minimum USD $6,100/month (B2B)")
        self.assertIn("USD 3,300/month net", p.salary_local_net)
        self.assertIn("USD 3,700/month net", p.salary_local_net)
        self.assertNotIn("Remote-first", p.salary_local_net)

    def test_placeholder_is_not_set(self):
        facts = parse_profile_from_markdown(TEMPLATE_CLAUDE).to_facts_dict()
        self.assertEqual(facts["salary_baseline_usd_contractor"], SALARY_NOT_SET)
        self.assertEqual(facts["salary_baseline_argentina_net"], SALARY_NOT_SET)

    def test_missing_field_is_not_set(self):
        facts = parse_profile_from_markdown(NO_SALARY).to_facts_dict()
        self.assertEqual(facts["salary_baseline_usd_contractor"], SALARY_NOT_SET)
        self.assertEqual(facts["salary_baseline_argentina_net"], SALARY_NOT_SET)

    def test_constructor_has_no_builtin_amount(self):
        facts = CandidateProfile(name="Jane Doe").to_facts_dict()
        self.assertEqual(facts["salary_baseline_usd_contractor"], SALARY_NOT_SET)
        self.assertEqual(facts["salary_baseline_argentina_net"], SALARY_NOT_SET)


class LoadSalaryFloorTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_overlay_wins_over_template(self):
        write_root(self.root, {"CLAUDE.md": TEMPLATE_CLAUDE, "CLAUDE.md.personal": NEW_LABELS})
        p = load_candidate_profile(self.root)
        self.assertEqual(p.salary_contractor_usd, "EUR 6,100/month")

    def test_template_only_is_not_set(self):
        write_root(self.root, {"CLAUDE.md": TEMPLATE_CLAUDE})
        facts = load_candidate_profile(self.root).to_facts_dict()
        self.assertEqual(facts["salary_baseline_usd_contractor"], SALARY_NOT_SET)

    def test_floor_falls_back_to_profile_overlay(self):
        write_root(self.root, {
            "CLAUDE.md": TEMPLATE_CLAUDE,
            str(PROFILE_REL): HEADER + "- **Salary floor (contractor):** [YOUR_CONTRACTOR_SALARY_FLOOR]\n",
            str(PROFILE_REL) + ".personal": HEADER + "### Compensation Baseline\n"
                                                    "- **Remote-global / Contractor (USD):** USD 6,100/mo\n",
        })
        p = load_candidate_profile(self.root)
        self.assertEqual(p.salary_contractor_usd, "USD 6,100/mo")
        self.assertEqual(p.to_facts_dict()["salary_baseline_argentina_net"], SALARY_NOT_SET)

    def test_json_without_salary_is_not_set(self):
        (self.root / "candidate_profile.json").write_text(json.dumps({"name": "Jane Doe"}), encoding="utf-8")
        facts = load_candidate_profile(self.root).to_facts_dict()
        self.assertEqual(facts["salary_baseline_usd_contractor"], SALARY_NOT_SET)

    def test_markdown_floor_wins_over_stale_json(self):
        write_root(self.root, {"CLAUDE.md.personal": NEW_LABELS, "candidate_profile.json": json.dumps(
            {"name": "Jane Doe", "salary_baseline_usd_contractor": "EUR 2,000/month"})})
        p = load_candidate_profile(self.root)
        self.assertEqual(p.salary_contractor_usd, "EUR 6,100/month")
        self.assertEqual(p.name, "Jane Doe")

    def test_json_floor_kept_when_markdown_declares_none(self):
        write_root(self.root, {"CLAUDE.md": TEMPLATE_CLAUDE, "candidate_profile.json": json.dumps(
            {"name": "Jane Doe", "salary_baseline_usd_contractor": "EUR 5,500/month"})})
        self.assertEqual(load_candidate_profile(self.root).salary_contractor_usd, "EUR 5,500/month")

    def test_empty_root_is_not_set(self):
        facts = load_candidate_profile(self.root).to_facts_dict()
        self.assertEqual(facts["salary_baseline_usd_contractor"], SALARY_NOT_SET)
        self.assertEqual(facts["salary_baseline_argentina_net"], SALARY_NOT_SET)


class BriefSalaryFloorTests(unittest.TestCase):
    def test_brief_states_profile_floor(self):
        facts = parse_profile_from_markdown(NEW_LABELS).to_facts_dict()
        self.assertEqual(brief_salary_lines(facts), ["EUR 6,100/month", "EUR 3,300/month net"])

    def test_brief_says_not_set_without_inventing_amount(self):
        for source in (TEMPLATE_CLAUDE, NO_SALARY):
            with self.subTest(source=source[-40:]):
                facts = parse_profile_from_markdown(source).to_facts_dict()
                lines = brief_salary_lines(facts)
                self.assertEqual(lines, [SALARY_NOT_SET, SALARY_NOT_SET])
                for line in lines:
                    self.assertNotRegex(line, r"\d")

    def test_raw_placeholder_in_facts_renders_not_set(self):
        lines = brief_salary_lines({"salary_baseline_usd_contractor": "[YOUR_CONTRACTOR_SALARY_FLOOR]",
                                    "salary_baseline_argentina_net": ""})
        self.assertEqual(lines, [SALARY_NOT_SET, SALARY_NOT_SET])

    def test_no_builtin_amount_in_tool_source(self):
        # No dollar/currency amount may sit in the salary code paths of either tool.
        for rel in ("tools/candidate_profile.py", "tools/prime_job.py"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            for line in text.splitlines():
                if "salary" in line.lower():
                    with self.subTest(file=rel, line=line.strip()):
                        self.assertNotRegex(line, r"\$\s?\d|\b\d{1,3},\d{3}\b")


if __name__ == "__main__":
    unittest.main()
