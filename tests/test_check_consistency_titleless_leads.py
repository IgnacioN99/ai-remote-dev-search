"""S-09 (P-08): check_consistency must not let a title-less seen entry (a post lead whose
role was not stated) match every tracker row of the same company.

Runs the real CLI (`tools/check_consistency.py --fix` with explicit paths) on a tracker
row and seen_jobs entries in the shapes /apply and /scrape write. Synthetic data only.
"""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HEADERS = ["date", "company", "sector", "role", "role_type", "channel", "status", "contact_person",
           "fit_rating", "notes", "cv_file", "cover_letter_file", "source", "deadline"]


class TitlelessLead(unittest.TestCase):
    def run_fix(self, seen):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            tracker = tmp / "job_search_tracker.csv"
            with open(tracker, "w", encoding="utf-8", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=HEADERS)
                w.writeheader()
                w.writerow({"date": "2026-12-01", "company": "Acme Corp", "sector": "Tech",
                            "role": "Backend Engineer", "role_type": "Full-time", "channel": "portal",
                            "status": "applied", "contact_person": "", "fit_rating": "80", "notes": "",
                            "cv_file": "", "cover_letter_file": "",
                            "source": "https://jobs.example.com/acme/backend-engineer", "deadline": ""})
            seen_path = tmp / "seen_jobs.json"
            seen_path.write_text(json.dumps({"seen": seen}), encoding="utf-8")
            apps = tmp / "applications"
            apps.mkdir()
            proc = subprocess.run([sys.executable, str(REPO / "tools" / "check_consistency.py"), "--fix",
                                   "--tracker", str(tracker), "--seen-jobs", str(seen_path),
                                   "--applications-dir", str(apps)],
                                  capture_output=True, text=True, timeout=60)
            self.assertNotIn("Traceback", proc.stderr, proc.stderr)
            return json.loads(seen_path.read_text(encoding="utf-8"))["seen"]

    def test_titleless_lead_keeps_its_status(self):
        seen = self.run_fix({
            "acme-corp_post-7234567890123456789": {
                "title": "", "company": "Acme Corp", "url": "", "source": "post",
                "source_url": "https://www.linkedin.com/feed/update/urn:li:activity:7234567890123456789/",
                "status": "lead", "first_seen": "2026-12-05"},
        })
        self.assertEqual(seen["acme-corp_post-7234567890123456789"]["status"], "lead",
                         "--fix copied the tracker status onto an unrelated title-less entry")

    def test_titled_entry_still_matches(self):
        seen = self.run_fix({
            "acme-corp_backend-engineer": {
                "title": "Backend Engineer", "company": "Acme Corp",
                "url": "https://www.linkedin.com/jobs/view/4123456789", "status": "new",
                "first_seen": "2026-11-28"},
        })
        self.assertEqual(seen["acme-corp_backend-engineer"]["status"], "applied")


if __name__ == "__main__":
    unittest.main()
