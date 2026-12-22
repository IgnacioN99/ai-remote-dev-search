"""S-05 (P-03): post-sourced leads get their own identity in seen_jobs.json.

`tools/job_key.py --post-id <post URL or activity id>` keys a lead on the post when the
hiring company is not named (`post-<id>_<role>`), so company-less posts no longer collide on
`unknown-company_<title>` and the roles of one multi-role post get distinct keys. Both
LinkedIn post URL shapes are read, including a slash-terminated one. `--audit` checks a
post entry's key against the post-aware rule and never flags leads that share a post
(their `url` is empty; the post lives in `source_url`).

Runs the real CLI. Synthetic data only.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOOL = REPO / "tools" / "job_key.py"
POST_A = "https://www.linkedin.com/posts/jane-doe-example_hiring-activity-7234567890123456789-AbCd/"
POST_B = "https://www.linkedin.com/feed/update/urn:li:activity:7234567890123456790/"
CANONICAL = r"^[a-z0-9][a-z0-9-]*_[a-z0-9][a-z0-9-]*$"


def key(*args):
    proc = subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True, timeout=30)
    return proc.returncode, proc.stdout.strip(), proc.stderr


class PostKeys(unittest.TestCase):
    def k(self, company, title, post):
        rc, out, err = key("--company", company, "--title", title, "--post-id", post)
        self.assertEqual(rc, 0, f"job_key.py --post-id is not supported: {err.strip()[-300:]}")
        self.assertRegex(out, CANONICAL)
        return out

    def test_company_less_posts_do_not_collide(self):
        a = self.k("", "Backend Engineer", POST_A)
        b = self.k("", "Backend Engineer", POST_B)
        self.assertEqual(a, "post-7234567890123456789_backend-engineer")
        self.assertEqual(b, "post-7234567890123456790_backend-engineer")

    def test_roles_of_one_post_get_distinct_keys(self):
        self.assertNotEqual(self.k("", "Backend Engineer", POST_A), self.k("", "Data Engineer", POST_A))

    def test_named_company_keeps_the_normal_key(self):
        self.assertEqual(self.k("Acme Corp", "Backend Engineer", POST_A), "acme-corp_backend-engineer")

    def test_missing_role_and_bare_ids(self):
        self.assertEqual(self.k("", "", "7234567890123456789"), "post-7234567890123456789_untitled")
        self.assertEqual(self.k("Acme Corp", "", POST_B), "acme-corp_post-7234567890123456790")

    def test_unreadable_post_id_is_a_usage_error(self):
        rc, _, _ = key("--company", "", "--title", "Backend Engineer", "--post-id",
                       "https://www.linkedin.com/in/jane-doe-example/")
        self.assertEqual(rc, 2)


class Audit(unittest.TestCase):
    def test_multi_role_leads_pass_the_audit(self):
        seen = {
            "post-7234567890123456789_backend-engineer": {
                "title": "Backend Engineer", "company": "", "url": "", "source": "post",
                "source_url": POST_A, "status": "lead", "first_seen": "2026-12-01"},
            "post-7234567890123456789_data-engineer": {
                "title": "Data Engineer", "company": "", "url": "", "source": "post",
                "source_url": POST_A, "status": "lead", "first_seen": "2026-12-01"},
            "acme-corp_platform-engineer": {
                "title": "Platform Engineer", "company": "Acme Corp",
                "url": "https://www.linkedin.com/jobs/view/4123456789", "source": "post",
                "source_url": POST_B, "status": "new", "first_seen": "2026-12-01"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seen_jobs.json"
            path.write_text(json.dumps({"seen": seen}), encoding="utf-8")
            rc, out, err = key("--audit", str(path))
        self.assertEqual(rc, 0, out + err)
        report = json.loads(out)
        self.assertEqual(report["duplicate_urls"], {})
        self.assertEqual(report["keys_not_matching_current_rule"], 0,
                         "post entries must be checked against the post-aware key rule")


if __name__ == "__main__":
    unittest.main()
