"""S-06 (P-04): a post-sourced lead stays an unranked `lead` until it resolves to a real
posting, and /apply labels a post URL honestly.

- `tools/rank_state.py candidates --all` (the real CLI, real seen_jobs shape) must never
  select a `lead`, which has no posting URL to fetch.
- /apply Step 1 Source Host Verification classifies by host plus path: on linkedin.com only
  `linkedin.com/jobs/view/<id>` is an installed portal board; a post or feed URL gets the
  'recruiter post (unverified posting)' label. The generated Antigravity copy follows.

Synthetic data only.
"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LABEL = "recruiter post (unverified posting)"


class RankSkipsLeads(unittest.TestCase):
    def test_all_never_selects_a_lead(self):
        seen = {
            "acme-corp_backend-engineer": {
                "title": "Backend Engineer", "company": "Acme Corp",
                "url": "https://www.linkedin.com/jobs/view/4123456789", "portal": "linkedin-search",
                "source": "cli", "status": "new", "first_seen": "2026-12-08", "posted_date": "2026-12-07",
                "deadline": None},
            "post-7234567890123456789_data-engineer": {
                "title": "Data Engineer", "company": "", "url": "", "source": "post",
                "source_url": "https://www.linkedin.com/feed/update/urn:li:activity:7234567890123456789/",
                "recruiter": "r-1a2b3c4d", "description": "We are hiring a Data Engineer (synthetic).",
                "status": "lead", "first_seen": "2026-12-08", "posted_date": "2026-12-08", "deadline": None},
            "globex_qa-engineer": {
                "title": "QA Engineer", "company": "Globex", "url": "https://jobs.example.com/1",
                "status": "skipped", "first_seen": "2026-12-01"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "seen_jobs.json"
            state.write_text(json.dumps({"seen": seen}), encoding="utf-8")
            tracker = Path(tmp) / "job_search_tracker.csv"
            tracker.write_text("date,company,role,status\n", encoding="utf-8")
            outs = {}
            for flag in ([], ["--all"]):
                proc = subprocess.run([sys.executable, str(REPO / "tools" / "rank_state.py"), "candidates",
                                       "--state", str(state), "--tracker", str(tracker),
                                       "--today", "2026-12-10", "--limit", "0", *flag],
                                      capture_output=True, text=True, timeout=30)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                outs[tuple(flag)] = [c["key"] for c in json.loads(proc.stdout)["selected"]]
        self.assertEqual(outs[()], ["acme-corp_backend-engineer"])
        self.assertNotIn("post-7234567890123456789_data-engineer", outs[("--all",)],
                         "rank_state.py candidates --all must exclude status 'lead'")
        self.assertIn("acme-corp_backend-engineer", outs[("--all",)])


class ApplyLabelsPostUrls(unittest.TestCase):
    def step1(self, path):
        text = path.read_text(encoding="utf-8")
        m = re.search(r"## Step 1: DRAFTER - Evaluate Fit(.*?)(?=## Step 2:)", text, re.DOTALL)
        self.assertTrue(m, f"Step 1 missing in {path}")
        return m.group(1)

    def test_host_plus_path_classification(self):
        for path in (REPO / ".claude" / "commands" / "apply.md",
                     REPO / ".agents" / "skills" / "apply" / "SKILL.md"):
            body = self.step1(path)
            section = body.split("### Source Host Verification", 1)[-1]
            for needle in ("linkedin.com/jobs/view/", LABEL, "linkedin.com/posts/",
                           "linkedin.com/feed/update/"):
                self.assertTrue(needle in section,
                                f"{needle!r} missing from Source Host Verification in {path.relative_to(REPO)}")


if __name__ == "__main__":
    unittest.main()
