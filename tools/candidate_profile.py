#!/usr/bin/env python3
"""Canonical Candidate Profile Parser and Single Source of Truth (SSOT).

Loads and extracts structured candidate data from CLAUDE.md,
01-candidate-profile.md, or an optional candidate_profile.json.
Provides a technology-agnostic interface for prime_job.py, gate_application.py,
and multi_scrape_runner.py.

current_employers() (CLI: --current-employer [--root DIR]) derives the employer(s) of the
role(s) whose period ends in present/current, for tools/recruiters.py's current-employer
exclusion (/scrape Step 1d). It never uses the fabricated fallback profile below nor a
template `[PLACEHOLDER]`: when nothing real is found it returns an empty list and a reason.

Salary floors (contractor and local/net) are read only from the profile: there is no
built-in default amount. An absent field, an empty one or a template `[PLACEHOLDER]`
renders as SALARY_NOT_SET ("not set in profile") in the facts dict and brief.md. The
labels accepted are listed in CONTRACTOR_SALARY_LABEL / LOCAL_SALARY_LABEL; the line may
be a top-level or an indented sub-bullet. The overlay-resolved CLAUDE.md is read first,
then the overlay-resolved 01-candidate-profile.md; a floor declared there wins over
candidate_profile.json, so a stale JSON copy cannot override the profile.
"""

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

try:  # run as a script (tools/ on sys.path) or imported as tools.candidate_profile
    from personal_overlay import resolve as _overlay
except ImportError:  # pragma: no cover - import-path variant
    from tools.personal_overlay import resolve as _overlay

ROOT_DIR = Path(__file__).resolve().parent.parent
CLAUDE_MD_PATH = ROOT_DIR / "CLAUDE.md"
PROFILE_MD_PATH = ROOT_DIR / ".claude" / "skills" / "job-application-assistant" / "01-candidate-profile.md"
CONFIG_JSON_PATH = ROOT_DIR / "candidate_profile.json"

# Rendered wherever a salary floor is expected but the profile declares none.
SALARY_NOT_SET = "not set in profile"

# Bold-label variants that declare each floor ("- **<label>:** <value>", optionally indented).
CONTRACTOR_SALARY_LABEL = (
    r"(?:Salary floor(?:\s*\((?:contractor|remote)[^)]*\))?"
    r"|Remote-global\s*/\s*Contractor\s*\(USD\)"
    r"|Salary baseline\s*\(Contractor\s*/\s*USD\))"
)
LOCAL_SALARY_LABEL = (
    r"(?:Salary floor\s*\((?:local|formal|employee)[^)]*\)"
    r"|Formal\b[^*\n]*"
    r"|Salary baseline\s*\(Argentina\s*/\s*Net\))"
)
_PLACEHOLDER_TOKEN = re.compile(r"\[[^\]]*\]")


def clean_salary(value: Any) -> str:
    """The declared floor, or "" when it is absent, empty or a template placeholder."""
    text = str(value or "").replace("**", "").strip()
    if not text or _PLACEHOLDER_TOKEN.search(text):
        return ""
    return text


def extract_salary(content: str, label: str) -> str:
    """Value of the first `- **<label>:** value` line (top-level or indented).

    A label line with no inline value takes its indented sub-bullets instead
    ("Floor: X; Target: Y"). Returns "" when absent or a placeholder."""
    lines = content.replace("\r\n", "\n").split("\n")
    head = re.compile(r"^([ \t]*)[-*][ \t]+\*\*" + label + r":?\*\*:?[ \t]*(.*)$", re.IGNORECASE)
    for i, line in enumerate(lines):
        m = head.match(line)
        if not m:
            continue
        indent, value = len(m.group(1).expandtabs()), m.group(2)
        if not value.strip():
            parts = []
            for nxt in lines[i + 1:]:
                sub = re.match(r"^([ \t]*)[-*][ \t]+(.*)$", nxt)
                if not sub or len(sub.group(1).expandtabs()) <= indent:
                    break
                parts.append(sub.group(2).replace("**", "").strip())
            value = "; ".join(p for p in parts if p)
        return clean_salary(value)
    return ""


def _force_utf8_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8")


_force_utf8_output()


class CandidateProfile:
    """Structured representation of candidate's verified profile facts."""

    def __init__(
        self,
        name: str = "Candidate Name",
        role: str = "Software Engineer",
        location: str = "Remote",
        citizenship: str = "Global / Remote Contractor",
        phone: str = "",
        email: str = "",
        linkedin: str = "",
        github: str = "",
        notice_period: str = "2 weeks",
        vacations: str = "None scheduled",
        salary_contractor_usd: str = "",
        salary_local_net: str = "",
        salary_baseline_usd_contractor: str = "",
        salary_baseline_argentina_net: str = "",
        languages: Optional[Dict[str, str]] = None,
        education: Optional[List[str]] = None,
        experience: Optional[List[Dict[str, Any]]] = None,
        primary_skills: Optional[List[str]] = None,
        secondary_skills: Optional[List[str]] = None,
        databases: Optional[List[str]] = None,
        target_roles: Optional[List[str]] = None,
        seniority: Optional[List[str]] = None,
        employers: Optional[List[str]] = None,
        **kwargs: Any,
    ):
        self.name = name.strip()
        self.role = role.strip()
        self.location = location.strip()
        self.citizenship = citizenship.strip()
        self.phone = phone.strip()
        self.email = email.strip()
        self.linkedin = linkedin.strip()
        self.github = github.strip()
        self.notice_period = notice_period.strip()
        self.vacations = vacations.strip()
        # No built-in amount: "" means the profile declares no floor (see SALARY_NOT_SET).
        self.salary_contractor_usd = clean_salary(salary_baseline_usd_contractor or salary_contractor_usd)
        self.salary_local_net = clean_salary(salary_baseline_argentina_net or salary_local_net)
        self.languages = languages or {"English": "Professional"}
        self.education = education or []
        self.experience = experience or []
        self.primary_skills = primary_skills or ["Backend", "API", "Web Development"]
        self.secondary_skills = secondary_skills or []
        self.databases = databases or ["PostgreSQL"]
        self.target_roles = target_roles or ["Software Engineer", "Backend Developer"]
        self.seniority = seniority or ["Senior", "Mid"]
        self.employers = employers or []

    @property
    def clean_name(self) -> str:
        """Sanitized name for ATS filenames, e.g. 'JaneDoe'."""
        cleaned = re.sub(r"[^A-Za-z0-9]", "", self.name)
        return cleaned or "Candidate"

    @property
    def phone_digits(self) -> str:
        """Digits-only representation of phone number."""
        return re.sub(r"\D", "", self.phone)

    @property
    def all_skills(self) -> List[str]:
        """Unified list of primary + secondary + database skills."""
        seen = set()
        out = []
        for s in self.primary_skills + self.secondary_skills + self.databases:
            if s and s.lower() not in seen:
                seen.add(s.lower())
                out.append(s)
        return out

    def to_facts_dict(self) -> Dict[str, Any]:
        """Produces canonical candidate facts dictionary for brief.md."""
        return {
            "name": self.name,
            "location": self.location,
            "citizenship": self.citizenship,
            "phone": self.phone,
            "email": self.email,
            "linkedin": self.linkedin,
            "github": self.github,
            "notice_period": self.notice_period,
            "vacations": self.vacations,
            "salary_baseline_usd_contractor": self.salary_contractor_usd or SALARY_NOT_SET,
            "salary_baseline_argentina_net": self.salary_local_net or SALARY_NOT_SET,
            "languages": self.languages,
            "education": self.education,
            "experience": self.experience,
            "primary_skills": self.primary_skills,
            "secondary_skills": self.secondary_skills,
            "databases": self.databases,
            "target_roles": self.target_roles,
            "employers": self.employers,
        }


# Experience blocks e.g. - **Senior Software Engineer** (2024 - present) - **Tech Innovations Inc.**
EXPERIENCE_PATTERN = re.compile(
    r"-\s+\*\*([^\*]+)\*\*\s*\(([^\)]+)\)\s*-\s*\*\*([^\*]+)\*\*(.*?)(?=\n-\s+\*\*|\n###|\n##|\Z)",
    re.DOTALL,
)


def _extract_field(text: str, pattern: str, default: str = "") -> str:
    m = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    return m.group(1).strip() if m else default


def parse_profile_from_markdown(content: str) -> CandidateProfile:
    """Parses markdown content (from CLAUDE.md or 01-candidate-profile.md) into CandidateProfile."""
    # Name
    name = _extract_field(content, r"^-\s+\*\*Name:\*\*\s*(.+)$")
    if not name:
        m = re.search(r"^#\s+(?:Job Application Assistant for\s+)?([A-Za-z\s]+)$", content, re.MULTILINE)
        if m:
            name = m.group(1).strip()
    if not name:
        name = "Candidate Name"

    # Identity fields
    location = _extract_field(content, r"^-\s+\*\*(?:Location\s*(?:/\s*Address)?):\*\*\s*(.+)$", "Remote")
    citizenship = _extract_field(content, r"^-\s+\*\*Citizenship:\*\*\s*(.+)$", "Authorized for remote contractor B2B")
    phone = _extract_field(content, r"^-\s+\*\*Phone:\*\*\s*(.+)$", "")
    email = _extract_field(content, r"^-\s+\*\*Email:\*\*\s*(.+)$", "")
    linkedin = _extract_field(content, r"^-\s+\*\*LinkedIn:\*\*\s*(.+)$", "")
    github = _extract_field(content, r"^-\s+\*\*GitHub:\*\*\s*(.+)$", "")
    notice = _extract_field(content, r"^-\s+\*\*(?:Notice Period\s*(?:/\s*Availability)?):\*\*\s*(.+)$", "2 weeks")
    vacations = _extract_field(content, r"^-\s+\*\*(?:Planned Vacations\s*(?:/\s*Time Off)?):\*\*\s*(.+)$", "None scheduled")

    # Clean markdown formatting in extracted fields
    linkedin = re.sub(r"[\[\]\(\)]", "", linkedin).strip()
    github = re.sub(r"[\[\]\(\)]", "", github).strip()
    if "http" in linkedin:
        m_li = re.search(r"https?://[^\s\)]+", linkedin)
        if m_li:
            linkedin = m_li.group(0)
    if "http" in github:
        m_gh = re.search(r"https?://[^\s\)]+", github)
        if m_gh:
            github = m_gh.group(0)

    # Compensation: profile values only, never a built-in amount.
    contractor_sal = extract_salary(content, CONTRACTOR_SALARY_LABEL)
    local_sal = extract_salary(content, LOCAL_SALARY_LABEL)

    # Technical Skills
    primary_str = _extract_field(content, r"^-\s+\*\*Primary:\*\*\s*(.+)$")
    secondary_str = _extract_field(content, r"^-\s+\*\*Secondary:\*\*\s*(.+)$")
    db_str = _extract_field(content, r"^-\s+\*\*Databases:\*\*\s*(.+)$")

    primary_skills = [s.strip() for s in primary_str.split(",") if s.strip()] if primary_str else [
        "Ruby on Rails", "Ruby", "PostgreSQL", "RSpec", "REST APIs", "CI/CD"
    ]
    secondary_skills = [s.strip() for s in secondary_str.split(",") if s.strip()] if secondary_str else [
        "React", "TypeScript", "JavaScript", "HTML/CSS", "Redis"
    ]
    databases = [s.strip() for s in db_str.split(",") if s.strip()] if db_str else ["PostgreSQL", "Redis"]

    # Target Roles
    roles_str = _extract_field(content, r"^-\s+\*\*Target roles:\*\*\s*(.+)$")
    target_roles = [r.strip() for r in roles_str.split(",") if r.strip()] if roles_str else [
        "Backend Developer", "Full Stack Developer", "Software Engineer"
    ]

    # Experience parse
    experience = []
    exp_blocks = EXPERIENCE_PATTERN.findall(content)
    for role_title, period, comp, body in exp_blocks:
        bullets = [b.strip().lstrip("-* ").strip() for b in body.split("\n") if b.strip().startswith(("-", "*"))]
        experience.append({
            "role": role_title.strip(),
            "company": comp.strip(),
            "period": period.strip(),
            "location": "Remote",
            "bullets": bullets or ["Delivered high performance features in agile sprints."],
        })

    # Default fallback experience if none parsed
    if not experience:
        experience = [
            {
                "role": "Senior Software Engineer",
                "company": "Tech Innovations Inc.",
                "period": "2024 - present",
                "location": "Remote",
                "bullets": [
                    "Architected and deployed high-throughput backend services and REST/gRPC APIs.",
                    "Optimized database queries, indexes, and caching strategies, reducing endpoint latency.",
                    "Expanded automated test suites in CI/CD pipelines, increasing coverage and deployment confidence.",
                ],
            },
            {
                "role": "Software Engineer",
                "company": "CloudScale Solutions",
                "period": "2021 - 2024",
                "location": "Remote",
                "bullets": [
                    "Developed backend business logic and integrated frontend applications.",
                    "Collaborated cross-functionally with product and design teams in agile sprints.",
                    "Maintained automated test coverage and documentation across services.",
                ],
            },
        ]

    # Extract clean employers from parsed experience
    employers = []
    for exp in experience:
        c = exp.get("company", "").strip()
        if c and c not in employers:
            employers.append(c)

    languages = {
        "English": "Professional Working Proficiency",
        "Spanish": "Working Proficiency",
    }
    education = [
        "B.S. in Computer Science (or equivalent practical engineering experience)",
    ]

    return CandidateProfile(
        name=name,
        location=location,
        citizenship=citizenship,
        phone=phone,
        email=email,
        linkedin=linkedin,
        github=github,
        notice_period=notice,
        vacations=vacations,
        salary_contractor_usd=contractor_sal,
        salary_local_net=local_sal,
        languages=languages,
        education=education,
        experience=experience,
        primary_skills=primary_skills,
        secondary_skills=secondary_skills,
        databases=databases,
        target_roles=target_roles,
        employers=employers,
    )


def profile_salary_floors(base: Path) -> Dict[str, str]:
    """{"contractor": str, "local": str} declared in the overlay-resolved markdown profile.

    CLAUDE.md is read first; a floor it does not declare is taken from
    01-candidate-profile.md. "" means neither declares it (or only a placeholder)."""
    floors = {"contractor": "", "local": ""}
    labels = {"contractor": CONTRACTOR_SALARY_LABEL, "local": LOCAL_SALARY_LABEL}
    for path in (_overlay(base / "CLAUDE.md"),
                 _overlay(base / ".claude" / "skills" / "job-application-assistant" / "01-candidate-profile.md")):
        if all(floors.values()):
            break
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for key, label in labels.items():
            floors[key] = floors[key] or extract_salary(content, label)
    return floors


def _apply_profile_floors(profile: CandidateProfile, base: Path) -> CandidateProfile:
    """The markdown profile (overlay-resolved) is the source of truth for salary floors:
    a floor it declares wins over candidate_profile.json; otherwise the loaded value stays."""
    floors = profile_salary_floors(base)
    profile.salary_contractor_usd = floors["contractor"] or profile.salary_contractor_usd
    profile.salary_local_net = floors["local"] or profile.salary_local_net
    return profile


def load_candidate_profile(root: Optional[Path] = None) -> CandidateProfile:
    """Loads candidate profile prioritizing candidate_profile.json, then CLAUDE.md, then 01-candidate-profile.md.

    Markdown sources honor the personal overlay: `X.personal` is read instead of
    `X` when it exists (see tools/personal_overlay.py). Salary floors are the
    exception to the JSON-first order: a floor declared in the markdown profile
    wins (see profile_salary_floors), and none is ever invented.
    """
    base = root or ROOT_DIR

    # 1. Config JSON if available
    cfg_file = base / "candidate_profile.json"
    if cfg_file.is_file():
        try:
            with open(cfg_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return _apply_profile_floors(CandidateProfile(**data), base)
        except Exception:
            pass

    # 2. CLAUDE.md, 3. 01-candidate-profile.md
    for path in (_overlay(base / "CLAUDE.md"),
                 _overlay(base / ".claude" / "skills" / "job-application-assistant" / "01-candidate-profile.md")):
        if path.is_file():
            try:
                content = path.read_text(encoding="utf-8").replace("\r\n", "\n")
                return _apply_profile_floors(parse_profile_from_markdown(content), base)
            except Exception:
                pass

    # Default fallback
    return CandidateProfile(
        name="Candidate Name",
        phone="+1 555 123 4567",
        email="candidate@example.com",
        location="Remote",
        employers=["Tech Innovations Inc.", "CloudScale Solutions"],
        primary_skills=["Backend", "REST APIs", "SQL", "CI/CD"],
        secondary_skills=["Docker", "Cloud", "Git"],
    )


# The end of a period ("2023 - present") that means the role is still held.
PRESENT_TOKENS = {"present", "current", "now", "today", "ongoing", "actual", "actualidad",
                  "presente", "heute", "nu"}
_PERIOD_SPLIT = re.compile(r"\s*(?:-|\u2013|\u2014|\bto\b)\s*", re.IGNORECASE)


def _period_is_current(period: str) -> bool:
    end = _PERIOD_SPLIT.split(str(period or "").strip())[-1]
    return end.strip().strip(".,;:()").casefold() in PRESENT_TOKENS


def current_employers(root: Optional[Path] = None) -> Dict[str, Any]:
    """{"employers": [...], "source": <file relative to root> | None, "reason": str | None}.

    Sources in load_candidate_profile's order: candidate_profile.json's experience
    entries, then the overlay-resolved CLAUDE.md, then the overlay-resolved
    01-candidate-profile.md. The first source with at least one non-placeholder
    experience entry decides. Unlike load_candidate_profile, never falls back to the
    fabricated default profile; companies containing `[` (template placeholders) are
    ignored. An empty list always carries a reason."""
    base = Path(root) if root else ROOT_DIR
    found_source = placeholders_only = False

    def entries_from_json(path: Path) -> List[tuple]:
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data.get("experience") if isinstance(data, dict) else None
        return [(str(e.get("company") or ""), str(e.get("period") or ""))
                for e in (items if isinstance(items, list) else []) if isinstance(e, dict)]

    def entries_from_markdown(path: Path) -> List[tuple]:
        content = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        return [(comp, period) for _role, period, comp, _body in EXPERIENCE_PATTERN.findall(content)]

    sources = [(base / "candidate_profile.json", entries_from_json),
               (_overlay(base / "CLAUDE.md"), entries_from_markdown),
               (_overlay(base / ".claude" / "skills" / "job-application-assistant" / "01-candidate-profile.md"),
                entries_from_markdown)]
    for path, reader in sources:
        if not path.is_file():
            continue
        found_source = True
        try:
            entries = reader(path)
        except (OSError, ValueError):
            continue
        real = [(c.strip(), p) for c, p in entries if c.strip() and "[" not in c]
        if not real:
            placeholders_only = placeholders_only or bool(entries)
            continue
        try:
            source = path.relative_to(base).as_posix()
        except ValueError:
            source = path.name
        employers: List[str] = []
        for company, period in real:
            if _period_is_current(period) and company not in employers:
                employers.append(company)
        reason = None if employers else f"no role in {source} whose period ends in present/current"
        return {"employers": employers, "source": source, "reason": reason}
    if not found_source:
        reason = "no profile source (candidate_profile.json, CLAUDE.md or 01-candidate-profile.md)"
    elif placeholders_only:
        reason = "the profile holds template placeholders only (fill in Professional Experience)"
    else:
        reason = "no experience entry found in the profile"
    return {"employers": [], "source": None, "reason": reason}


def main(argv: Optional[List[str]] = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        import argparse

        ap = argparse.ArgumentParser(description="Candidate profile SSOT.")
        ap.add_argument("--current-employer", action="store_true", required=True,
                        help="print the derived current employer(s) as JSON")
        ap.add_argument("--root", type=Path, help="repo root to read (default: this checkout)")
        args = ap.parse_args(argv)
        print(json.dumps(current_employers(args.root), ensure_ascii=False))
        return 0
    profile = load_candidate_profile()
    print(f"Loaded Profile: {profile.name} ({profile.clean_name})")
    print(f"Email: {profile.email} | Phone: {profile.phone}")
    print(f"Primary Skills: {', '.join(profile.primary_skills)}")
    print(f"Employers: {', '.join(profile.employers)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
