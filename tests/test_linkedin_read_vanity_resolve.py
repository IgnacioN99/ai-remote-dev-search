"""#49: a recruiter stored under a LinkedIn member id (/in/ACoAA.../) is resolved to its vanity
handle before its activity page is read, because the member id's activity page renders empty.

  * targets give a member-id entry a resolve_url (/in/<member id>/) and no activity_url;
  * linkedin_read grants the resolve page by exact match, the guard lets it load, and check-url
    stores the vanity handle it redirected to (member id kept for dedup) and allows that
    recruiter's activity page for the rest of the run;
  * an empty activity page (check-url --empty) flags the recruiter, keeps the run going and
    records no cooldown; a real /checkpoint/ page still records one;
  * clear-cooldown prints the recorded reason and needs --confirm;
  * grant prints the URL in its original case.

Runs the fixture's own copy of tools/ in a throwaway git repo (see test_linkedin_read_marker).
Synthetic ids and people only.
"""
import datetime
import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_linkedin_read_marker import Fixture, JANE, JANE_ACTIVITY  # noqa: E402

MEMBER_ID = "ACoAAExample123"
MEMBER_URL = f"https://www.linkedin.com/in/{MEMBER_ID}/"
MEMBER_ACTIVITY = f"https://www.linkedin.com/in/{MEMBER_ID}/recent-activity/all/"
CHECKPOINT = "https://www.linkedin.com/checkpoint/challenge/AgEx123?ut=abc"


class Base(Fixture):
    def seed_member(self):
        self.ok(self.tool("recruiters.py", "employer", "--confirm", "Acme Corp"))
        self.ok(self.tool("recruiters.py", "add", "--name", "Jane Doe", "--profile-url", MEMBER_URL,
                          "--employer", "Globex Staffing"))

    def seed_vanity_with_member_id(self):
        self.seed_member()
        self.ok(self.tool("recruiters.py", "set-handle", MEMBER_ID, "--profile-url", JANE))

    def recruiters(self):
        path = self.state / "followed_recruiters.json"
        return json.loads(path.read_text(encoding="utf-8"))["recruiters"]

    def targets(self):
        return json.loads(self.ok(self.tool("recruiters.py", "targets")).stdout)

    def unpace(self):
        """Backdate the last grant so the next grant does not wait out the 12-second pacing."""
        m = self.marker()
        m["last_grant_at"] = (datetime.datetime.now(datetime.timezone.utc)
                              - datetime.timedelta(minutes=1)).isoformat()
        self.marker_path.write_text(json.dumps(m), encoding="utf-8")

    def status(self):
        return json.loads(self.ok(self.tool("linkedin_read.py", "status")).stdout)

    def denied(self, url):
        return self.guard(url).get("hookSpecificOutput", {}).get("permissionDecision") == "deny"


class SetHandle(Base):
    def test_vanity_handle_is_stored_and_used_for_activity_url(self):
        self.seed_member()
        rid = self.recruiters()[0]["id"]
        out = json.loads(self.ok(self.tool("recruiters.py", "set-handle", MEMBER_ID,
                                           "--profile-url", JANE + "?trk=x")).stdout)
        self.assertEqual(out["status"], "resolved")
        entry = self.recruiters()[0]
        self.assertEqual((entry["id"], entry["handle"], entry["member_id"]),
                         (rid, "jane-doe-example", MEMBER_ID), "id frozen, member id kept")
        self.assertEqual(entry["profile_url"], JANE)
        target = self.targets()["targets"][0]
        self.assertEqual(target["activity_url"], JANE_ACTIVITY)
        self.assertIsNone(target["resolve_url"])
        # Re-importing the member-id link from the Following page is a duplicate, not a new entry.
        capture = json.dumps([{"name": "Jane Doe", "profile_url": MEMBER_URL}])
        out = json.loads(self.ok(self.tool("recruiters.py", "import-following", "-",
                                           stdin=capture)).stdout)
        self.assertEqual((out["imported"], out["skipped"]), (0, 1))
        self.assertEqual(len(self.recruiters()), 1)

    def test_set_handle_refuses_member_ids_and_duplicates(self):
        self.seed_member()
        self.ok(self.tool("recruiters.py", "add", "--name", "John Roe", "--profile-url",
                          "https://www.linkedin.com/in/john-roe-example/"))
        bad = self.tool("recruiters.py", "set-handle", MEMBER_ID, "--profile-url",
                        "https://www.linkedin.com/in/ACoAAOther456/")
        self.assertEqual(bad.returncode, 2, bad.stdout + bad.stderr)
        dup = self.tool("recruiters.py", "set-handle", MEMBER_ID, "--profile-url",
                        "https://www.linkedin.com/in/john-roe-example/")
        self.assertEqual(dup.returncode, 2, dup.stdout + dup.stderr)
        self.assertEqual(self.recruiters()[0]["handle"], MEMBER_ID)


class ResolveRun(Base):
    def test_member_id_is_resolved_by_redirect_then_vanity_activity_is_read(self):
        self.seed_member()  # today's on-disk shape: handle = member id, no new fields
        started = json.loads(self.ok(self.start("--accept-account-risk", "--max-pages", "4")).stdout)
        self.assertEqual(started["pages"], [MEMBER_URL])
        for url in (MEMBER_ACTIVITY, MEMBER_URL + "details/experience/", JANE_ACTIVITY):
            proc = self.tool("linkedin_read.py", "grant", url)
            self.assertEqual(proc.returncode, 2, f"{url}: {proc.stdout}{proc.stderr}")
        granted = json.loads(self.ok(self.tool("linkedin_read.py", "grant", MEMBER_URL)).stdout)
        self.assertEqual(granted["granted_url"], MEMBER_URL)
        self.assertEqual(self.marker()["granted_url"], MEMBER_URL.lower(),
                         "the marker keeps the canonical form the guard compares with")
        self.assertFalse(self.denied(MEMBER_URL), "the granted member-id profile must load")
        report = json.loads(self.ok(self.tool("linkedin_read.py", "check-url",
                                              "https://www.linkedin.com/in/jane-doe-example/")).stdout)
        self.assertEqual(report["status"], "resolved")
        self.assertEqual(report["activity_url"], JANE_ACTIVITY)
        entry = self.recruiters()[0]
        self.assertEqual((entry["handle"], entry["member_id"]), ("jane-doe-example", MEMBER_ID))
        self.assertTrue(self.marker_path.exists())
        self.unpace()
        again = self.tool("linkedin_read.py", "grant", MEMBER_URL)
        self.assertEqual(again.returncode, 2, "a resolve page is granted once per run")
        self.ok(self.tool("linkedin_read.py", "grant", JANE_ACTIVITY))
        self.assertFalse(self.denied(JANE_ACTIVITY), "the resolved activity page must load")
        self.assertEqual(json.loads(self.ok(self.tool("linkedin_read.py", "check-url",
                                                      JANE_ACTIVITY)).stdout)["status"], "ok")
        self.ok(self.tool("linkedin_read.py", "clear", "--reason", "done"))

    def test_antigravity_guard_lets_the_granted_resolve_page_load(self):
        self.seed_member()
        self.ok(self.start("--accept-account-risk", "--max-pages", "3"))
        self.ok(self.tool("linkedin_read.py", "grant", MEMBER_URL))
        payload = {"toolCall": {"id": "t1", "name": "call_mcp_tool", "args": {
            "ServerName": "playwright", "ToolName": "browser_navigate",
            "Arguments": {"url": MEMBER_URL}}}, "conversationId": "conv-1"}
        env = dict(self.env, SUBMIT_GUARD_ROOT=str(self.root))
        proc = subprocess.run([sys.executable, str(self.root / "tools" / "submit_guard.py"),
                               "--antigravity"], input=json.dumps(payload), capture_output=True,
                              text=True, env=env, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotEqual(json.loads(proc.stdout.strip() or "{}").get("decision"), "deny",
                            proc.stdout)
        self.assertEqual(self.marker()["pages_loaded"], 1, "the grant was consumed")
        out = json.loads(self.ok(self.tool("linkedin_read.py", "check-url", JANE)).stdout)
        self.assertEqual(out["status"], "resolved")

    def test_no_redirect_is_unresolved_without_cooldown(self):
        self.seed_member()
        self.ok(self.start("--accept-account-risk", "--max-pages", "3"))
        self.ok(self.tool("linkedin_read.py", "grant", MEMBER_URL))
        self.assertFalse(self.denied(MEMBER_URL))
        proc = self.ok(self.tool("linkedin_read.py", "check-url", MEMBER_URL))
        self.assertEqual(json.loads(proc.stdout)["status"], "unresolved")
        self.assertTrue(self.status()["active"], "the run goes on")
        self.assertIsNone(self.status()["cooldown_until"])
        self.assertEqual(self.recruiters()[0]["handle"], MEMBER_ID)


class EmptyAndChallenge(Base):
    def test_empty_page_flags_the_recruiter_and_never_locks(self):
        self.seed_vanity_with_member_id()
        self.ok(self.start("--accept-account-risk", "--max-pages", "3"))
        self.ok(self.tool("linkedin_read.py", "grant", JANE_ACTIVITY))
        self.assertFalse(self.denied(JANE_ACTIVITY))
        proc = self.ok(self.tool("linkedin_read.py", "check-url", JANE_ACTIVITY, "--empty"))
        out = json.loads(proc.stdout)
        self.assertEqual(out["status"], "empty")
        self.assertEqual(out["flagged"], self.recruiters()[0]["id"])
        status = self.status()
        self.assertTrue(status["active"], "an empty page does not end the run")
        self.assertIsNone(status["cooldown_until"], "an empty page is not a challenge")
        entry = self.recruiters()[0]
        self.assertEqual((entry["needs_resolve"], entry["last_outcome"]), (True, "empty"))
        self.assertFalse((self.state / "linkedin_read_log.json").exists())
        # Next run: re-resolved through the stored member id.
        self.ok(self.tool("linkedin_read.py", "clear", "--reason", "done"))
        self.assertEqual(self.targets()["targets"][0]["resolve_url"], MEMBER_URL)
        self.ok(self.start("--accept-account-risk", "--max-pages", "3"))

    def test_empty_report_after_a_resolve_page_is_unresolved_not_unexpected(self):
        self.seed_member()
        self.ok(self.start("--accept-account-risk", "--max-pages", "3"))
        self.ok(self.tool("linkedin_read.py", "grant", MEMBER_URL))
        self.assertFalse(self.denied(MEMBER_URL))
        out = json.loads(self.ok(self.tool("linkedin_read.py", "check-url", MEMBER_URL,
                                           "--empty")).stdout)
        self.assertEqual(out["status"], "unresolved")
        self.assertTrue(self.status()["active"])

    def test_mark_empty_without_member_id_records_outcome_only(self):
        self.seed()  # vanity handles added by hand: no member id to resolve through
        out = json.loads(self.ok(self.tool("recruiters.py", "mark-empty",
                                           "jane-doe-example")).stdout)
        self.assertEqual(out["recruiter"]["last_outcome"], "empty")
        self.assertNotIn("needs_resolve", out["recruiter"], "nothing could ever clear the flag")
        target = self.targets()["targets"][0]
        self.assertEqual(target["activity_url"], JANE_ACTIVITY)

    def test_checkpoint_still_records_the_cooldown_with_a_reason(self):
        self.seed_vanity_with_member_id()
        self.ok(self.start("--accept-account-risk", "--max-pages", "3"))
        proc = self.tool("linkedin_read.py", "check-url", CHECKPOINT)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertTrue(json.loads(proc.stdout)["cooldown"])
        self.assertIsNotNone(self.status()["cooldown_until"])
        ledger = json.loads((self.state / "linkedin_read_log.json").read_text(encoding="utf-8"))
        self.assertIn("checkpoint", ledger["reason"])
        self.assertEqual(self.start("--accept-account-risk", "--max-pages", "3").returncode, 3)
        self.ok(self.tool("linkedin_read.py", "clear", "--reason", "challenge"))
        self.assertIsNotNone(self.status()["cooldown_until"])


class ClearCooldown(Base):
    def test_clear_cooldown_requires_confirm_and_prints_the_reason(self):
        self.seed_vanity_with_member_id()
        none = json.loads(self.ok(self.tool("linkedin_read.py", "clear-cooldown")).stdout)
        self.assertEqual(none["status"], "no-cooldown")
        self.ok(self.tool("linkedin_read.py", "clear", "--reason", "challenge"))
        refused = self.tool("linkedin_read.py", "clear-cooldown")
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        out = json.loads(refused.stdout)
        self.assertIn("challenge", out["reason"])
        self.assertIsNotNone(out["last_checkpoint_at"])
        self.assertIsNotNone(self.status()["cooldown_until"], "no --confirm, nothing cleared")
        cleared = json.loads(self.ok(self.tool("linkedin_read.py", "clear-cooldown",
                                               "--confirm")).stdout)
        self.assertEqual(cleared["status"], "cooldown-cleared")
        self.assertIsNone(self.status()["cooldown_until"])
        self.ok(self.start("--accept-account-risk", "--max-pages", "2"))

    def test_legacy_ledger_without_reason(self):
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "linkedin_read_log.json").write_text(json.dumps(
            {"last_checkpoint_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}),
            encoding="utf-8")
        refused = self.tool("linkedin_read.py", "clear-cooldown")
        self.assertEqual(refused.returncode, 2)
        self.assertEqual(json.loads(refused.stdout)["reason"], "not recorded")
        self.ok(self.tool("linkedin_read.py", "clear-cooldown", "--confirm"))
        self.assertIsNone(self.status()["cooldown_until"])


class GrantCase(Base):
    def test_grant_prints_the_original_case(self):
        self.seed()
        self.ok(self.start("--accept-account-risk", "--max-pages", "2"))
        out = json.loads(self.ok(self.tool(
            "linkedin_read.py", "grant",
            "https://de.linkedin.com/in/Jane-Doe-Example/recent-activity/all?trk=x")).stdout)
        self.assertEqual(out["granted_url"],
                         "https://www.linkedin.com/in/Jane-Doe-Example/recent-activity/all/")
        self.assertEqual(self.marker()["granted_url"], JANE_ACTIVITY)


class Redaction(unittest.TestCase):
    def test_member_id_is_a_redaction_term(self):
        import tempfile
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        import report_issue
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "followed_recruiters.json"
            path.write_text(json.dumps({"recruiters": [
                {"name": "Jane Doe", "handle": "jane-doe-example", "member_id": MEMBER_ID}]}),
                encoding="utf-8")
            self.assertIn(MEMBER_ID, report_issue.load_recruiter_terms(path))


if __name__ == "__main__":
    unittest.main()
