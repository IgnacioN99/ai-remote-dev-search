"""Acceptance fixtures for /apply Step 7 (spec S-03 acceptance, user note 6).

The fill step has never run against a real form. These offline fixtures copy the field
markup of a live Greenhouse job-boards form and a live Lever /apply form (ids and names
as served in December 2026) with an inert submit button. This scenario:
  1. checks both fixtures carry the Greenhouse/Lever field markup and a submit button,
     load nothing from the network, and record a press of Submit visibly;
  2. checks 08-application-forms.md maps every fixture field the agent must fill;
  3. checks the Jane Doe answers table covers every fixture field;
  4. pipes PreToolUse payloads for a click on each fixture's real Submit button through
     tools/submit_guard.py with a fill in progress, and expects 'deny'.
The manual browser check is described in the spec (S-03 acceptance).
"""
import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FIX = REPO / "tests" / "fixtures" / "ats_forms"
GREENHOUSE = FIX / "greenhouse_application.html"
LEVER = FIX / "lever_application.html"
ANSWERS = FIX / "jane_doe_answers.md"
FORMS = REPO / ".claude" / "skills" / "job-application-assistant" / "08-application-forms.md"
HOOK = REPO / "tools" / "submit_guard.py"

GREENHOUSE_IDS = ["first_name", "last_name", "email", "phone", "resume", "cover_letter"]
LEVER_NAMES = ["resume", "name", "email", "phone", "location", "org", "urls[LinkedIn]", "urls[Github]"]


class Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []          # (tag, attrs dict)
        self.text_by_id = {}
        self._open = []         # stack of (tag, attrs, text parts)
        self.scripts = []
        self._in_script = False

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        self.tags.append((tag, a))
        if tag == "script":
            self._in_script = True
            self.scripts.append("")
        if tag in ("button", "label", "a", "div", "p", "span"):
            self._open.append((tag, a, []))

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_script = False
        for i in range(len(self._open) - 1, -1, -1):
            if self._open[i][0] == tag:
                t, a, parts = self._open.pop(i)
                text = " ".join("".join(parts).split())
                self.tags.append((f"/{tag}", dict(a, _text=text)))
                for _, _, outer in self._open:
                    outer.append(text)
                break

    def handle_data(self, data):
        if self._in_script:
            self.scripts[-1] += data
        if self._open:
            self._open[-1][2].append(data)


def parse(path: Path) -> Collector:
    c = Collector()
    c.feed(path.read_text(encoding="utf-8"))
    return c


def find(c: Collector, tag: str, **want):
    for t, a in c.tags:
        if t == tag and all(a.get(k) == v for k, v in want.items()):
            return a
    return None


def closed(c: Collector, tag: str, **want):
    return find(c, "/" + tag, **want)


class FixtureMarkup(unittest.TestCase):
    def test_fixtures_exist(self):
        for path in (GREENHOUSE, LEVER, ANSWERS):
            self.assertTrue(path.is_file(), f"missing fixture {path.relative_to(REPO)}")

    def test_greenhouse_markup(self):
        c = parse(GREENHOUSE)
        self.assertIsNotNone(find(c, "form", id="application-form"))
        for fid in GREENHOUSE_IDS:
            self.assertIsNotNone(find(c, "input", id=fid), f"Greenhouse input id={fid}")
        self.assertEqual(find(c, "input", id="phone")["type"], "tel")
        self.assertEqual(find(c, "input", id="resume")["type"], "file")
        self.assertEqual(find(c, "input", id="cover_letter")["type"], "file")
        linkedin = [a for t, a in c.tags if t == "input" and a.get("id", "").startswith("question_")
                    and a.get("aria-label") == "LinkedIn Profile"]
        self.assertTrue(linkedin, "Greenhouse custom question input (question_<id>, LinkedIn Profile)")
        self.assertTrue(any(t == "input" and a.get("role") == "combobox" and a.get("aria-required") == "true"
                            for t, a in c.tags), "a required react-select combobox question")
        submit = closed(c, "button", type="submit")
        self.assertIsNotNone(submit, "Greenhouse <button type=submit>")
        self.assertEqual(submit["_text"], "Submit application")

    def test_lever_markup(self):
        c = parse(LEVER)
        form = find(c, "form", id="application-form")
        self.assertIsNotNone(form)
        self.assertEqual(form.get("enctype"), "multipart/form-data")
        for name in LEVER_NAMES:
            self.assertIsNotNone(find(c, "input", name=name), f"Lever input name={name}")
        self.assertEqual(find(c, "input", name="resume").get("id"), "resume-upload-input")
        self.assertTrue(any(t == "input" and a.get("name", "").startswith("cards[") for t, a in c.tags),
                        "a Lever custom question card")
        self.assertIsNotNone(find(c, "select", name="eeo[gender]"), "Lever EEO select")
        submit = closed(c, "button", id="btn-submit")
        self.assertIsNotNone(submit, "Lever button#btn-submit")
        self.assertEqual(submit.get("data-qa"), "btn-submit")
        self.assertEqual(submit["_text"], "Submit application")

    def test_offline_and_inert_submit(self):
        for path in (GREENHOUSE, LEVER):
            c = parse(path)
            for t, a in c.tags:
                for attr in ("src", "href", "action"):
                    self.assertFalse(a.get(attr, "").lower().startswith(("http:", "https:", "//")),
                                     f"{path.name}: {t} {attr} loads from the network")
            banner = find(c, "div", id="submitted-banner")
            self.assertIsNotNone(banner, f"{path.name}: needs a hidden #submitted-banner")
            self.assertIn("hidden", banner, f"{path.name}: #submitted-banner must start hidden")
            script = "\n".join(c.scripts)
            self.assertIn("preventDefault", script, f"{path.name}: submit must not navigate")
            self.assertIn("submitted-banner", script)

    def test_placeholder_people_only(self):
        text = ANSWERS.read_text(encoding="utf-8")
        self.assertIn("Jane Doe", text)
        self.assertIn("jane.doe@example.com", text)
        for path in (GREENHOUSE, LEVER):
            self.assertIn("Example Corp", path.read_text(encoding="utf-8"))


class MappingCoverage(unittest.TestCase):
    def test_08_maps_every_fixture_field(self):
        text = FORMS.read_text(encoding="utf-8")
        start = text.find("## Employer ATS forms")
        self.assertGreaterEqual(start, 0, "08-application-forms.md lacks '## Employer ATS forms'")
        section = text[start:text.find("\n## Output format", start)]
        for fid in GREENHOUSE_IDS + ["question_<id>"]:
            self.assertIn(f"`{fid}`", section, f"08 field mapping must cover Greenhouse `{fid}`")
        for name in LEVER_NAMES + ["cards[...]", "eeo[...]"]:
            self.assertIn(f"`{name}`", section, f"08 field mapping must cover Lever `{name}`")

    def test_answers_table_covers_every_fixture_field(self):
        text = ANSWERS.read_text(encoding="utf-8")
        self.assertIn("| Field | Answer | Source |", text)
        for fid in GREENHOUSE_IDS + LEVER_NAMES:
            self.assertIn(f"`{fid}`", text, f"jane_doe_answers.md has no row for `{fid}`")
        self.assertNotIn("ASK USER", text, "the acceptance answers must be fully resolved")


class GuardOnFixtureSubmit(unittest.TestCase):
    def run_hook(self, root: Path, tool, tool_input):
        payload = json.dumps({"hook_event_name": "PreToolUse", "session_id": "s", "cwd": str(root),
                              "tool_name": tool, "tool_input": tool_input})
        proc = subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True, text=True,
                              env=dict(os.environ, SUBMIT_GUARD_ROOT=str(root)), timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout.strip()
        return None if out in ("", "{}") else json.loads(out)["hookSpecificOutput"]["permissionDecision"]

    def test_click_on_fixture_submit_buttons_is_denied_during_fill(self):
        self.assertTrue(HOOK.is_file(), "tools/submit_guard.py does not exist")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / ".agents" / "state").mkdir(parents=True)
        (root / ".agents" / "state" / "fill.json").write_text(json.dumps({
            "slug": "examplecorp_data-engineer",
            "started_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}), encoding="utf-8")
        gh_label = closed(parse(GREENHOUSE), "button", type="submit")["_text"]
        lv = closed(parse(LEVER), "button", id="btn-submit")
        self.assertEqual(self.run_hook(root, "mcp__playwright__browser_click",
                                       {"element": f"{gh_label} button", "target": "e57"}), "deny")
        self.assertEqual(self.run_hook(root, "mcp__playwright__browser_click",
                                       {"target": f"#{lv['id']}"}), "deny")
        self.assertEqual(self.run_hook(root, "mcp__camofox-browser__camofox_click",
                                       {"tabId": "t1", "ref": "e40",
                                        "expected_accessible_name": lv["_text"]}), "deny")


if __name__ == "__main__":
    unittest.main()
