"""Eval for S-07: the new rules reach overlaid workspaces.

Every job-application-assistant template this change edits carries a
framework_version above its pre-change value, so `personal_overlay.status`
(what `tools/doctor.py` reports) flags a stale `.personal` copy; and the
generated `.agents/skills` copies are in sync with the edited `.claude` sources.
Versions are compared as "greater than the baseline", not equality, so another
concurrent change bumping the same file does not break this eval.
"""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from tools import personal_overlay  # noqa: E402

SKILL_REL = ".claude/skills/job-application-assistant"
BASELINE = {
    "03-writing-style.md": "1.2.0",
    "04-job-evaluation.md": "1.2.8",
    "05-cv-templates.md": "1.4.7",
    "06-cover-letter-templates.md": "1.0.4",
    "07-interview-prep.md": "1.0.1",
    "08-application-forms.md": "1.0.1",
}


def vt(v):
    return tuple(int(x) for x in v.split("."))


class OverlayReach(unittest.TestCase):
    def test_edited_templates_bump_framework_version(self):
        for name, base in BASELINE.items():
            with self.subTest(file=name):
                text = (REPO / SKILL_REL / name).read_text(encoding="utf-8").replace("\r\n", "\n")
                ver = personal_overlay.framework_version(text)
                self.assertIsNotNone(ver, f"{name} lost its framework_version")
                self.assertGreater(vt(ver), vt(base), f"{name} framework_version {ver} not bumped above {base}")

    def test_stale_personal_copy_of_04_is_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest = root / SKILL_REL
            dest.mkdir(parents=True)
            shutil.copy(REPO / SKILL_REL / "04-job-evaluation.md", dest / "04-job-evaluation.md")
            (dest / "04-job-evaluation.md.personal").write_text(
                "---\nframework_version: 1.2.8\n---\n\n# Job Evaluation Framework (Jane Doe copy)\n",
                encoding="utf-8",
            )
            rows = {r["path"]: r for r in personal_overlay.status(root)}
            self.assertTrue(rows[f"{SKILL_REL}/04-job-evaluation.md"]["stale"],
                            "a .personal 04 copy at the pre-change version must be reported stale")

    def test_apply_step1_carries_the_rules_outside_the_overlay(self):
        text = (REPO / ".claude" / "commands" / "apply.md").read_text(encoding="utf-8").replace("\r\n", "\n")
        start = text.index("## Step 1:")
        step1 = " ".join(text[start:text.index("\n## Step 2:", start)].split())
        for phrase in ("at most one band", "human (spoken/written) languages only"):
            with self.subTest(phrase=phrase):
                self.assertTrue(phrase in step1, "apply.md Step 1 missing " + repr(phrase))

    def test_generated_agent_copies_in_sync(self):
        proc = subprocess.run(
            [sys.executable, str(REPO / "tools" / "sync_agent_skills.py"), "--check"],
            cwd=str(REPO), capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
