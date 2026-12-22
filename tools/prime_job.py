#!/usr/bin/env python3
"""Deterministic Application Brief Builder.

Deterministic context packaging and invariant-driven brief builder.
Takes a job vacancy (by application slug, URL, or company/role identifier),
extracts and cleans the job posting, crosses requirements against the
canonical candidate profile (CLAUDE.md / 01-candidate-profile.md),
retrieves relevant memory & insights from tools/remember.py, and outputs
a frozen, deterministic, token-budgeted brief.md.

Avoids token bloat (30k+ tokens across subagents) and prevents hallucinations
by establishing an immutable verified profile anchor for CV tailoring and cover letters.

Section 4 ends with an informational Knockout risk row: every explicit "N+ years
<language/framework>" requirement the dated profile roles fall short of, with the
arithmetic. Years come only from dated roles whose title or bullets name the tech;
overlapping roles count once and a year-only date counts from January. Limitations:
word numbers ("three years of Go"), the tech before the years ("Python (5+ years)"),
non-English postings, lowercase "node.js" and every tech after the first in a list
("JavaScript/TypeScript") are not extracted. The row never feeds a score.

Usage:
  python3 tools/prime_job.py codepath_staff-software-engineer
  python3 tools/prime_job.py documents/applications/bridgenext_senior-full-stack-engineer-rails-react-claude-code
  python3 tools/prime_job.py https://talent.fullstack.com/jobs/03113619-94e5-4f20-bb8f-73059cb3c49b/apply
"""

import argparse
import datetime
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
SEEN_JOBS_FILE = ROOT_DIR / "job_scraper" / "seen_jobs.json"
APPLICATIONS_DIR = ROOT_DIR / "documents" / "applications"
TRACKER_CSV = ROOT_DIR / "job_search_tracker.csv"
MEMORY_FILE = ROOT_DIR / "documents" / "memory" / "insights.jsonl"

# Import memory and profile tools
sys.path.insert(0, str(ROOT_DIR / "tools"))
try:
    from remember import get_active_insights
except ImportError:
    get_active_insights = lambda **kwargs: []

try:
    from candidate_profile import load_candidate_profile
    _PROFILE = load_candidate_profile(ROOT_DIR)
    CANDIDATE_FACTS = _PROFILE.to_facts_dict()
    CANDIDATE_FACTS["skills_primary"] = _PROFILE.primary_skills
    CANDIDATE_FACTS["skills_secondary"] = _PROFILE.secondary_skills
    CANDIDATE_FACTS["ai_policy"] = "Explicitly reference Claude Code when discussing agentic engineering or AI-assisted development."
except Exception:
    # Canonical fallback if profile tool is unavailable
    CANDIDATE_FACTS = {
        "name": "Candidate Name",
        "location": "Remote",
        "citizenship": "Authorized for remote contractor B2B engagements",
        "phone": "+1 555 123 4567",
        "email": "candidate@example.com",
        "linkedin": "https://www.linkedin.com/in/candidate",
        "github": "https://github.com/candidate",
        "notice_period": "2 weeks",
        "vacations": "None scheduled",
        # Never a built-in amount: a floor comes only from the profile.
        "salary_baseline_usd_contractor": "not set in profile",
        "salary_baseline_argentina_net": "not set in profile",
        "languages": {
            "English": "Professional Working Proficiency",
            "Spanish": "Working Proficiency",
        },
        "education": [
            "B.S. in Computer Science (or equivalent practical engineering experience)",
        ],
        "experience": [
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
        ],
        "skills_primary": [
            "Backend", "REST APIs", "SQL", "CI/CD"
        ],
        "skills_secondary": [
            "Docker", "Cloud", "Git", "AI Tooling"
        ],
        "ai_policy": "Explicitly reference AI-assisted engineering tools when discussing agentic engineering.",
    }

KNOWN_TECH_STACKS = [
    "ruby", "rails", "ruby on rails", "python", "django", "fastapi", "react", "typescript",
    "javascript", "node", "nodejs", "express", "nestjs", "vue", "angular", "elixir", "phoenix",
    "go", "golang", "java", "spring", "c++", "c#", ".net", "rust", "php", "laravel",
    "postgresql", "postgres", "mysql", "redis", "mongodb", "elasticsearch", "clickhouse",
    "docker", "kubernetes", "aws", "gcp", "azure", "graphql", "rest", "ci/cd", "rspec",
    "jest", "tailwind", "stimulus", "turbo", "sidekiq", "claude code", "llm", "ai"
]

# Alias spellings that name the same technology; canonical(x) maps each to one form.
TECH_ALIASES = {"golang": "go", "postgres": "postgresql", "nodejs": "node", "node.js": "node", "k8s": "kubernetes"}


def canonical(tech: str) -> str:
    return TECH_ALIASES.get(tech, tech)


# Generic terms that are never a stack gap or a years requirement (same set as
# gate_application.GENERIC_TECH).
GENERIC_TECH = {"ai", "llm", "rest", "ci/cd", "claude code"}
# Everyday English words: only the capitalised form ("Go", "Rust") names the tech
# (same set as gate_application.EVERYDAY_TECH).
EVERYDAY_TECH = {"go", "rust", "express", "spring", "node", "turbo", "phoenix", "stimulus"}

# Families of canonical techs; a gap is bridged via a profile skill in the same family.
TECH_FAMILIES = (
    ("ruby", "python", "javascript", "typescript", "node", "java", "go", "c++", "c#", "rust", "php", "elixir"),
    ("rails", "ruby on rails", "django", "fastapi", "express", "nestjs", "spring", ".net", "laravel", "phoenix", "sidekiq"),
    ("react", "vue", "angular", "tailwind", "stimulus", "turbo"),
    ("postgresql", "mysql", "redis", "mongodb", "elasticsearch", "clickhouse"),
    ("docker", "kubernetes", "aws", "gcp", "azure"),
    ("rspec", "jest"),
    ("graphql", "rest"),
)
CLOSEST_FALLBACK = "the closest grounded experience in the profile"


def _tech_forms(tech: str) -> List[str]:
    """Every spelling of a tech: itself, its canonical form and all aliases of that form."""
    canon = canonical(tech)
    forms = {tech, canon}
    forms.update(alias for alias, target in TECH_ALIASES.items() if target == canon)
    return sorted(forms)


def _skill_matches_tech(skill: str, tech: str) -> bool:
    """Whole-token match of a posting tech against one profile skill.

    'java' never matches 'JavaScript' and 'go' never matches 'Django'; 'rest' matches
    'REST APIs' and 'node' matches 'Node.js'. The profile skill is never tested as a
    substring of the posting token.
    """
    skill = " ".join(skill.lower().split())
    if canonical(skill) == canonical(tech):
        return True
    for form in _tech_forms(tech):
        if re.search(r"(?<![a-z0-9+#.])" + re.escape(form) + r"(?![a-z0-9+#])", skill):
            return True
    return False


def slugify(text: str) -> str:
    if not text:
        return ""
    import unicodedata
    decomposed = unicodedata.normalize("NFKD", str(text))
    ascii_only = decomposed.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", ascii_only.lower()).strip("-")


def extract_tech_keywords(text: str) -> List[str]:
    """Finds known technology keywords present in the text."""
    lower = text.lower()
    found = []
    for tech in KNOWN_TECH_STACKS:
        # Match word boundaries
        pattern = r"\b" + re.escape(tech) + r"\b"
        if re.search(pattern, lower):
            found.append(tech)
    return sorted(list(set(found)))


def resolve_vacancy(target: str) -> Tuple[str, Dict[str, Any], str]:
    """Resolves vacancy metadata and posting body from target.
    
    Target can be:
    - Path to application folder
    - Folder slug (e.g. 'codepath_staff-software-engineer')
    - Vacancy URL
    - Company name
    
    Returns (slug, metadata_dict, posting_text).
    """
    target = target.strip()

    # 1. Target is a local directory or relative path
    candidate_path = Path(target)
    if candidate_path.is_dir():
        slug = candidate_path.name
        return _load_from_app_folder(candidate_path, slug)

    if (APPLICATIONS_DIR / target).is_dir():
        slug = target
        return _load_from_app_folder(APPLICATIONS_DIR / target, slug)

    # 2. Target is in seen_jobs.json by key or URL
    if SEEN_JOBS_FILE.exists():
        try:
            with open(SEEN_JOBS_FILE, "r", encoding="utf-8") as f:
                seen = json.load(f).get("seen", {})
                # Direct key match
                if target in seen:
                    item = seen[target]
                    slug = target if not target.startswith("http") else slugify(f"{item.get('company')}_{item.get('title')}")
                    return _load_from_seen_item(slug, item)

                # Direct URL match
                for k, item in seen.items():
                    if item.get("url") == target or k == target:
                        slug = slugify(f"{item.get('company')}_{item.get('title')}")
                        return _load_from_seen_item(slug, item)

                # Substring search in seen jobs
                for k, item in seen.items():
                    c_title = f"{item.get('company')} {item.get('title')}".lower()
                    if target.lower() in k.lower() or target.lower() in c_title:
                        slug = slugify(f"{item.get('company')}_{item.get('title')}")
                        return _load_from_seen_item(slug, item)
        except Exception as e:
            print(f"Warning: could not search seen_jobs: {e}", file=sys.stderr)

    # 3. Fallback: treat as company/title query
    slug = slugify(target)
    metadata = {
        "company": target.replace("_", " ").title(),
        "title": "Software Engineer",
        "url": "",
        "source": "manual",
    }
    return slug, metadata, ""


def _load_from_app_folder(folder: Path, slug: str) -> Tuple[str, Dict[str, Any], str]:
    posting_file = folder / "job_posting.md"
    if not posting_file.exists():
        posting_file = folder / "job_description.md"

    posting_text = posting_file.read_text(encoding="utf-8") if posting_file.exists() else ""

    status_file = folder / "status.md"
    meta_url = ""
    meta_company = slug.split("_")[0].replace("-", " ").title()
    meta_title = " ".join(slug.split("_")[1:]).replace("-", " ").title() if "_" in slug else ""

    if status_file.exists():
        st = status_file.read_text(encoding="utf-8")
        m_url = re.search(r"Posting URL:\s*(\S+)", st)
        if m_url:
            meta_url = m_url.group(1)
        m_role = re.search(r"Role:\s*(.*)", st)
        if m_role:
            meta_title = m_role.group(1).strip()

    metadata = {
        "company": meta_company,
        "title": meta_title,
        "url": meta_url,
        "folder": str(folder),
        "source": "application_folder",
    }
    return slug, metadata, posting_text


def _load_from_seen_item(slug: str, item: Dict[str, Any]) -> Tuple[str, Dict[str, Any], str]:
    # Check if application folder exists for posting text
    app_folder = APPLICATIONS_DIR / slug
    posting_text = ""
    if app_folder.is_dir():
        for pf in [app_folder / "job_posting.md", app_folder / "job_description.md"]:
            if pf.exists():
                posting_text = pf.read_text(encoding="utf-8")
                break

    if not posting_text:
        # Use description from seen_jobs if present
        posting_text = item.get("description") or item.get("snippet") or f"{item.get('title')} at {item.get('company')}"

    metadata = {
        "company": item.get("company", ""),
        "title": item.get("title", ""),
        "url": item.get("url", ""),
        "location": item.get("location", ""),
        "portal": item.get("portal", ""),
        "salary": item.get("salary", ""),
        "rank_score": item.get("rank_score", ""),
        "source": "seen_jobs",
    }
    return slug, metadata, posting_text


def analyze_skill_match(posting_text: str) -> Dict[str, List[str]]:
    techs = extract_tech_keywords(posting_text)
    primary = {s.lower() for s in CANDIDATE_FACTS["skills_primary"]}
    secondary = {s.lower() for s in CANDIDATE_FACTS["skills_secondary"]}
    all_candidate = primary | secondary | {"solid", "mvc", "api", "query optimization", "tdd"}

    direct_matches = []
    adjacent = []
    gaps = []

    for t in techs:
        t_low = t.lower()
        if any(_skill_matches_tech(c, t_low) for c in primary):
            direct_matches.append(t)
        elif any(_skill_matches_tech(c, t_low) for c in secondary):
            adjacent.append(t)
        else:
            gaps.append(t)

    return {
        "direct_matches": direct_matches,
        "adjacent": adjacent,
        "gaps": gaps,
        "all_detected": techs,
    }


def _profile_skills() -> List[str]:
    return list(CANDIDATE_FACTS.get("skills_primary") or []) + list(CANDIDATE_FACTS.get("skills_secondary") or [])


def closest_profile_skill(tech: str) -> str:
    """First profile skill (primary, then secondary) in the same TECH_FAMILIES family as tech."""
    canon = canonical(tech)
    family = next((fam for fam in TECH_FAMILIES if canon in fam), ())
    for skill in _profile_skills():
        if any(member != canon and _skill_matches_tech(skill, member) for member in family):
            return skill.strip()
    return CLOSEST_FALLBACK


def tailoring_angles(gaps: List[str]) -> List[str]:
    """Section 5 lines: one bridge prompt per stack gap, then the agentic-delivery angle."""
    angles: List[str] = []
    emitted: Set[str] = set()
    for gap in gaps:
        canon = canonical(gap)
        if canon in GENERIC_TECH or canon in emitted:
            continue
        emitted.add(canon)
        angles.append(
            f"**Gap: {canon}** - state it plainly; bridge via {closest_profile_skill(canon)} "
            "(`03-writing-style.md`, Stack-gap framing)."
        )
    if not angles:
        angles.append("**No stack gaps detected:** lead with the Section 4 direct matches, each backed by a Section 3 fact.")
    angles.append(
        "**Agentic delivery with Claude Code:** name Claude Code explicitly and show spec- and eval-driven "
        "delivery (written specs, tests or evals that check the output, review of Claude Code changes "
        "before merge), citing one grounded example from Section 3."
    )
    return [f"{n}. {text}" for n, text in enumerate(angles, 1)]


# --- Knockout risk: explicit "N+ years <tech>" requirements vs dated roles ---

_YEARS_QUALIFIERS = "professional|commercial|production|hands-on|industry|working|solid|proven"
_YEARS_PREPOSITIONS = "with|in|using|writing|building|developing"


def _years_tech_alternation() -> str:
    tokens = sorted((t for t in KNOWN_TECH_STACKS if t not in GENERIC_TECH), key=lambda t: (-len(t), t))
    return "|".join(
        "(?-i:" + re.escape(t.capitalize()) + ")" if t in EVERYDAY_TECH else re.escape(t) for t in tokens
    )


YEARS_REQUIREMENT = re.compile(
    r"(?<![\w.])(\d{1,2})(?:\s*(?:\+|plus))?"
    r"(?:\s*(?:-|–|to)\s*\d{1,2}\s*\+?)?"
    r"\s*(?:years?|yrs?)'?"
    r"(?:\s+of)?"
    r"(?:\s+(?:" + _YEARS_QUALIFIERS + r"))*"
    r"(?:\s+(?:experience|exp)\b)?"
    r"(?:\s+(?:" + _YEARS_PREPOSITIONS + r"))*"
    r"\s+(" + _years_tech_alternation() + r")(?![A-Za-z0-9+#-])",
    re.IGNORECASE,
)

_MONTH_NAMES = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)
_NOW_WORDS = {"present", "current", "now", "today"}


def extract_years_requirements(text: str) -> List[Dict[str, Any]]:
    """Explicit 'N+ years <tech>' requirements as [{tech, years}], first-appearance order.

    A range uses its lower bound; a tech required twice keeps the highest years.
    """
    found: Dict[str, int] = {}
    for m in YEARS_REQUIREMENT.finditer(text or ""):
        tech = canonical(m.group(2).lower())
        years = int(m.group(1))
        found[tech] = max(years, found.get(tech, 0))
    return [{"tech": tech, "years": years} for tech, years in found.items()]


def _parse_period_point(point: str, today: datetime.date) -> Optional[int]:
    point = point.strip()
    if point.lower() in _NOW_WORDS:
        return today.year * 12 + today.month
    m = re.fullmatch(r"([A-Za-z]{3,})\.?\s+(\d{4})", point)
    if m:
        word = m.group(1).lower()
        for idx, name in enumerate(_MONTH_NAMES, 1):
            if name.startswith(word):
                return int(m.group(2)) * 12 + idx
        return None
    m = re.fullmatch(r"(\d{1,2})/(\d{4})", point)
    if m and 1 <= int(m.group(1)) <= 12:
        return int(m.group(2)) * 12 + int(m.group(1))
    m = re.fullmatch(r"(\d{4})", point)
    if m:
        return int(m.group(1)) * 12 + 1
    return None


def parse_period(period: str, today: datetime.date) -> Optional[Tuple[int, int]]:
    """(start, end) month indexes (year*12 + month) of a role period, or None when unparseable."""
    parts = re.split(r"\s*[-–—]\s*|\s+to\s+", (period or "").strip(), flags=re.IGNORECASE)
    if len(parts) != 2:
        return None
    start = _parse_period_point(parts[0], today)
    end = _parse_period_point(parts[1], today)
    if start is None or end is None or end < start:
        return None
    return start, end


def _role_names_tech(exp: Dict[str, Any], tech: str) -> bool:
    text = str(exp.get("role") or "") + " " + " ".join(str(b) for b in exp.get("bullets") or [])
    for form in _tech_forms(tech):
        if form in EVERYDAY_TECH:
            pattern = re.compile(r"(?<![A-Za-z0-9+#.-])" + re.escape(form.capitalize()) + r"(?![A-Za-z0-9+#-])")
        else:
            pattern = re.compile(r"(?<![A-Za-z0-9+#.-])" + re.escape(form) + r"(?![A-Za-z0-9+#-])", re.IGNORECASE)
        if pattern.search(text):
            return True
    return False


def _merged_months(intervals: List[Tuple[int, int]]) -> int:
    total = 0
    cur_start: Optional[int] = None
    cur_end = 0
    for start, end in sorted(intervals):
        if cur_start is None or start > cur_end:
            if cur_start is not None:
                total += cur_end - cur_start
            cur_start, cur_end = start, end
        else:
            cur_end = max(cur_end, end)
    if cur_start is not None:
        total += cur_end - cur_start
    return total


def _years_display(months: int) -> str:
    return f"{(months * 10 // 12) / 10:.1f}"


def knockout_risk_items(posting_text: str, today: datetime.date) -> List[str]:
    """One item per explicit years requirement the dated roles fall short of (informational)."""
    experience = [e for e in (CANDIDATE_FACTS.get("experience") or []) if isinstance(e, dict)]
    items: List[str] = []
    for req in extract_years_requirements(posting_text):
        tech, years = req["tech"], req["years"]
        dated: List[Tuple[Dict[str, Any], Tuple[int, int]]] = []
        undated: List[str] = []
        for exp in experience:
            if not _role_names_tech(exp, tech):
                continue
            interval = parse_period(str(exp.get("period") or ""), today)
            if interval is None:
                undated.append(str(exp.get("role") or "").strip())
            else:
                dated.append((exp, interval))
        undated_note = f"; not counted (undated): {', '.join(undated)}" if undated else ""
        head = f"{tech}: posting asks {years}+ years; "
        if not dated:
            if any(_skill_matches_tech(skill, tech) for skill in _profile_skills()):
                items.append(head + "in profile skills, but no dated role names it: not derivable, ask the user" + undated_note)
            else:
                items.append(head + f"dated roles naming it show 0.0 years (no dated role names it{undated_note})")
            continue
        total = _merged_months([interval for _, interval in dated])
        if total >= years * 12:
            continue
        arith = ", ".join(
            f"{str(exp.get('role') or '').strip()} {str(exp.get('period') or '').strip()}: {_years_display(end - start)}"
            for exp, (start, end) in dated
        )
        items.append(head + f"dated roles naming it show {_years_display(total)} years ({arith}{undated_note})")
    return items


def knockout_risk_row(posting_text: str, today: datetime.date) -> str:
    items = knockout_risk_items(posting_text, today)
    label = "- **Knockout risk (explicit years requirements; informational, never a veto):** "
    if not items:
        return label + "None detected"
    return label + " | ".join(items) + (
        " - answer screening questions from dated roles only and ask the user when unsure; consider a "
        "referral or direct contact instead of a cold ATS submission; never changes the fit score."
    )


def _salary_fact(key: str) -> str:
    """A profile salary floor for the brief; "not set in profile" when the profile has none."""
    value = str(CANDIDATE_FACTS.get(key) or "").strip()
    if not value or re.search(r"\[[^\]]*\]", value):
        return "not set in profile"
    return value


def build_deterministic_brief(
    slug: str,
    metadata: Dict[str, Any],
    posting_text: str,
    memory_file: Path = MEMORY_FILE,
) -> str:
    """Builds a frozen, deterministic application brief markdown document."""
    company = metadata.get("company") or "Target Company"
    title = metadata.get("title") or "Target Role"
    url = metadata.get("url") or "N/A"
    portal = metadata.get("portal") or "Direct"
    loc = metadata.get("location") or "Remote"
    salary = metadata.get("salary") or "Unspecified in posting"

    analysis = analyze_skill_match(posting_text)

    # Query relevant memory insights
    company_slug = slugify(company)
    tech_tags = analysis["all_detected"]
    insights = []
    try:
        active = get_active_insights(memory_file=memory_file)
        for ins in active:
            ins_comp = ins.get("company") or ""
            ins_tags = ins.get("tags") or []
            if company_slug and company_slug in ins_comp:
                insights.append(ins)
            elif any(t in ins_tags for t in tech_tags):
                insights.append(ins)
    except Exception:
        insights = []

    doc: List[str] = []
    doc.append(f"# Deterministic Application Brief: {company} — {title}")
    doc.append("> Frozen context package for agentic tailoring. Token-budgeted & SSOT anchored.")
    doc.append("")

    # Section 1: Vacancy Metadata
    doc.append("## 1. Vacancy Metadata")
    doc.append(f"- **Company:** {company}")
    doc.append(f"- **Role / Title:** {title}")
    doc.append(f"- **Posting URL:** {url}")
    doc.append(f"- **Location / Arrangement:** {loc}")
    doc.append(f"- **Posting Salary:** {salary}")
    doc.append(f"- **Tracking Slug:** `{slug}`")
    doc.append("")

    # Section 2: Hard Constraints & Candidate Rules
    doc.append("## 2. Hard Constraints & Deal-Breakers (Candidate Rules)")
    doc.append(f"- **Candidate:** {CANDIDATE_FACTS['name']} ({CANDIDATE_FACTS['location']})")
    doc.append(f"- **Contact:** {CANDIDATE_FACTS.get('email', '')} | {CANDIDATE_FACTS.get('phone', '')}")
    doc.append(f"- **Authorization:** {CANDIDATE_FACTS['citizenship']}")
    doc.append(f"- **Availability / Notice Period:** {CANDIDATE_FACTS['notice_period']}")
    doc.append(f"- **Contractor Salary Floor:** {_salary_fact('salary_baseline_usd_contractor')}")
    doc.append(f"- **Local Salary Floor (Net):** {_salary_fact('salary_baseline_argentina_net')}")
    lang_str = ", ".join(f"{k} ({v})" for k, v in CANDIDATE_FACTS.get("languages", {}).items())
    doc.append(f"- **Languages:** {lang_str}")
    doc.append(f"- **AI Reference Policy:** {CANDIDATE_FACTS['ai_policy']}")
    doc.append("")

    # Section 3: Candidate Profile Facts (Immutable Verifiable Facts)
    doc.append("## 3. Candidate Profile Facts (Immutable SSOT Evidence)")
    for exp in CANDIDATE_FACTS["experience"]:
        doc.append(f"### {exp['role']} — {exp['company']} ({exp['period']})")
        for b in exp["bullets"]:
            doc.append(f"- {b}")
    doc.append("")
    doc.append("### Education & Verified Studies")
    for edu in CANDIDATE_FACTS["education"]:
        doc.append(f"- {edu}")
    doc.append("")

    # Section 4: Skills Matrix & Gap Analysis
    doc.append("## 4. Skills Match & Gaps Matrix")
    direct_str = ", ".join(analysis["direct_matches"]) if analysis["direct_matches"] else "None explicitly detected"
    adj_str = ", ".join(analysis["adjacent"]) if analysis["adjacent"] else "None explicitly detected"
    gap_str = ", ".join(analysis["gaps"]) if analysis["gaps"] else "No obvious skill gaps detected"
    doc.append(f"- **Direct Core Matches:** {direct_str}")
    doc.append(f"- **Secondary / Adjacent Skills:** {adj_str}")
    doc.append(f"- **Not in profile (state honestly; bridge with transferable work):** {gap_str}")
    doc.append(knockout_risk_row(posting_text, datetime.date.today()))
    doc.append("")

    # Section 5: Key Tailoring Angles (derived from the posting's stack gaps)
    doc.append("## 5. Key Tailoring Angles (STAR Evidence Points)")
    doc.extend(tailoring_angles(analysis["gaps"]))
    doc.append("")

    # Section 6: Relevant Memory & Insights
    doc.append("## 6. Relevant Memory & Insights (Learnings from Past Runs)")
    if insights:
        for ins in insights:
            tags_disp = ", ".join(ins.get("tags") or [])
            comp_disp = ins.get("company") or "general"
            doc.append(f"- **[{comp_disp.upper()}] (Tags: {tags_disp}):** {ins.get('text')}")
    else:
        doc.append("- No specific historical insights recorded for this company or stack yet. (Use `python3 tools/remember.py` to record new learnings).")
    doc.append("")

    return "\n".join(doc)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Deterministic Application Brief Builder (token-budgeted context package)."
    )
    parser.add_argument(
        "target",
        help="Application folder, slug (e.g. codepath_staff-software-engineer), or vacancy URL",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        help="Path where brief.md should be written (defaults to documents/applications/<slug>/brief.md)",
    )
    parser.add_argument(
        "--stdout",
        action="store_true",
        help="Print generated brief to stdout instead of writing to disk",
    )
    parser.add_argument(
        "--memory-file",
        type=Path,
        default=MEMORY_FILE,
        help=f"Path to insights JSONL ledger (default: {MEMORY_FILE})",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        slug, metadata, posting_text = resolve_vacancy(args.target)
        brief_content = build_deterministic_brief(
            slug=slug,
            metadata=metadata,
            posting_text=posting_text,
            memory_file=args.memory_file,
        )

        if args.stdout:
            print(brief_content)
            return 0

        # Determine output path
        out_path = args.output
        if not out_path:
            target_dir = APPLICATIONS_DIR / slug
            target_dir.mkdir(parents=True, exist_ok=True)
            out_path = target_dir / "brief.md"

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(brief_content, encoding="utf-8")
        print(f"[OK] Deterministic brief generated: {out_path}")
        return 0

    except Exception as e:
        print(f"Error building brief: {e}", file=sys.stderr)
        return 1


def _force_utf8_output() -> None:
    """Write UTF-8 whatever the host's default encoding is."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8")


if __name__ == "__main__":
    _force_utf8_output()
    sys.exit(main())
