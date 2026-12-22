"""S-07 (P-05): derive the current employer safely and apply the exclusion to recruiters
(a) and to leads (b).

- `python3 tools/candidate_profile.py --current-employer [--root DIR]` prints JSON
  {"employers", "source", "reason"}: companies whose period ends in present/current, read
  from the overlay-resolved profile, never from the fabricated fallback, never a
  `[PLACEHOLDER]`; an empty list carries a reason.
- `tools/recruiters.py employer` shows the derived value and its source and needs the
  user's confirmation; `targets` refuses until it is confirmed (and again when the derived
  value changes), and never lists a recruiter whose confirmed employer is the current
  employer, nor one whose employer is unconfirmed; `check-lead --company` exits 1 for the
  current employer (legal suffixes and aliases tolerated).

Every case runs a throwaway repo root holding copies of tools/. Synthetic people only.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FABRICATED = ("Tech Innovations Inc.", "CloudScale Solutions")


def personal_profile(current: str) -> str:
    return (
        "# Job Application Assistant for Jane Doe\n\n## Candidate Profile\n\n"
        "### Identity\n- **Name:** Jane Doe\n- **Status:** employed\n\n"
        "### Professional Experience\n"
        f"- **Backend Engineer** (2023 - present) - **{current}** (Remote)\n"
        "  - Built example services\n"
        "- **Junior Developer** (2020 - 2023) - **Globex Ltd** (Remote)\n"
        "  - Maintained example tools\n\n"
        "### Technical Skills\n- **Primary:** Python\n"
    )


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name)) / "repo"
        shutil.copytree(REPO / "tools", self.root / "tools",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "new_jobs_summary.*"))
        shutil.copy(REPO / ".gitignore", self.root / ".gitignore")
        shutil.copy(REPO / "CLAUDE.md", self.root / "CLAUDE.md")

    def run_tool(self, name, *args):
        return subprocess.run([sys.executable, str(self.root / "tools" / name), *args],
                              cwd=self.root, capture_output=True, text=True, timeout=60)

    def current(self, root):
        proc = self.run_tool("candidate_profile.py", "--current-employer", "--root", str(root))
        try:
            data = json.loads(proc.stdout)
        except ValueError:
            self.fail("candidate_profile.py --current-employer is not implemented (no JSON on "
                      f"stdout, rc={proc.returncode}): {proc.stdout[:120]!r}")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertGreaterEqual(set(data), {"employers", "source", "reason"})
        return data


class CurrentEmployer(Fixture):
    def test_personal_overlay_role_ending_in_present(self):
        (self.root / "CLAUDE.md.personal").write_text(personal_profile("Acme Corp"), encoding="utf-8")
        data = self.current(self.root)
        self.assertEqual(data["employers"], ["Acme Corp"])
        self.assertEqual(data["source"], "CLAUDE.md.personal")

    def test_template_yields_nothing_with_a_reason(self):
        data = self.current(self.root)
        self.assertEqual(data["employers"], [])
        self.assertTrue(data["reason"])
        for bad in FABRICATED + ("[COMPANY]",):
            self.assertNotIn(bad, json.dumps(data))

    def test_unparseable_profile_never_falls_back_to_fabricated_employers(self):
        empty = self.root / "empty"
        empty.mkdir()
        (empty / "CLAUDE.md").write_text("# nothing\n", encoding="utf-8")
        data = self.current(empty)
        self.assertEqual(data["employers"], [])
        self.assertTrue(data["reason"])
        for bad in FABRICATED:
            self.assertNotIn(bad, json.dumps(data))


class Exclusion(Fixture):
    def setUp(self):
        super().setUp()
        self.assertTrue((REPO / "tools" / "recruiters.py").is_file(), "tools/recruiters.py is missing")
        self.profile = self.root / "CLAUDE.md.personal"
        self.profile.write_text(personal_profile("Acme Corp"), encoding="utf-8")

    def rec(self, *args, rc=0):
        proc = self.run_tool("recruiters.py", *args)
        self.assertEqual(proc.returncode, rc, proc.stdout + proc.stderr)
        return proc

    def test_recruiter_and_lead_exclusion(self):
        self.rec("add", "--name", "Jane Doe", "--profile-url",
                 "https://www.linkedin.com/in/jane-doe-example/", "--employer", "Globex Staffing")
        self.rec("add", "--name", "John Roe", "--profile-url",
                 "https://www.linkedin.com/in/john-roe-example/", "--employer", "Acme Corp Inc.")
        self.rec("add", "--name", "Uma Example", "--profile-url",
                 "https://www.linkedin.com/in/uma-example/")

        shown = json.loads(self.rec("employer").stdout)
        self.assertEqual(shown["derived"], ["Acme Corp"])
        self.assertEqual(shown["source"], "CLAUDE.md.personal")
        self.assertTrue(shown["needs_confirmation"])
        self.rec("targets", rc=3)

        self.rec("employer", "--confirm", "Acme Corp", "--alias", "Acme")
        self.assertFalse(json.loads(self.rec("employer").stdout)["needs_confirmation"])
        out = json.loads(self.rec("targets", "--json").stdout)
        self.assertEqual([t["handle"] for t in out["targets"]], ["jane-doe-example"])
        self.assertEqual(out["excluded_current_employer"], 1)
        self.assertEqual(out["unconfirmed"], 1)
        self.assertTrue(out["targets"][0]["activity_url"].endswith("/in/jane-doe-example/recent-activity/all/"))

        hit = self.rec("check-lead", "--company", "ACME Corporation", rc=1)
        self.assertTrue(json.loads(hit.stdout)["excluded"])
        miss = self.rec("check-lead", "--company", "Globex Ltd")
        self.assertFalse(json.loads(miss.stdout)["excluded"])

        self.profile.write_text(personal_profile("Initech"), encoding="utf-8")
        self.assertTrue(json.loads(self.rec("employer").stdout)["needs_confirmation"],
                        "a changed derived employer must be confirmed again")
        self.rec("targets", rc=3)


if __name__ == "__main__":
    unittest.main()
