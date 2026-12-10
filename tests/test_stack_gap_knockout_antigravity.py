"""Eval for S-05 (P-11): Antigravity parity for the knockout-risk rule.

The rule is edited only in the .claude/ sources; `python3 tools/sync_agent_skills.py`
regenerates the .agents/skills copies Antigravity runs. This eval checks that the new
text actually reaches the generated rank, apply, scrape and linkedin-apply skills,
that the generator reports no drift, and that those copies stay free of Claude-only
tool names (the generator's FORBIDDEN_TOKENS).
"""

import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from tools import sync_agent_skills  # noqa: E402

AGENTS = REPO / ".agents" / "skills"
EXPECTED = {
    "rank": ('"knockout_risk"', "referral or direct contact"),
    "apply": ("Knockout risk", "informational, never a veto"),
    "scrape": ("knockout_risk",),
    "linkedin-apply": ("overlapping roles count once",),
}


def generated(name: str) -> str:
    return " ".join((AGENTS / name / "SKILL.md").read_text(encoding="utf-8").split())


class AntigravityParity(unittest.TestCase):
    def test_control_generated_copies_exist(self):
        for name in EXPECTED:
            with self.subTest(skill=name):
                self.assertTrue((AGENTS / name / "SKILL.md").is_file())

    def test_new_text_reaches_generated_copies(self):
        for name, phrases in EXPECTED.items():
            text = generated(name)
            for phrase in phrases:
                with self.subTest(skill=name, phrase=phrase):
                    self.assertTrue(phrase in text, f".agents/skills/{name}/SKILL.md missing {phrase!r}; re-run sync_agent_skills.py")

    def test_generated_copies_have_no_claude_only_tokens(self):
        for name in EXPECTED:
            text = (AGENTS / name / "SKILL.md").read_text(encoding="utf-8")
            for token in sync_agent_skills.FORBIDDEN_TOKENS:
                pattern = r"(?<!\w)" + re.escape(token) + ("" if token.endswith("_") else r"(?!\w)")
                with self.subTest(skill=name, token=token):
                    self.assertIsNone(re.search(pattern, text))

    def test_sync_check_is_clean(self):
        proc = subprocess.run(
            [sys.executable, str(REPO / "tools" / "sync_agent_skills.py"), "--check"],
            cwd=str(REPO), capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
