#!/usr/bin/env python3
"""Followed LinkedIn recruiters for /scrape Step 1d, stored per user in the gitignored
.agents/state/followed_recruiters.json.

    python3 tools/recruiters.py add --name NAME --profile-url URL [--employer EMPLOYER]
    python3 tools/recruiters.py import-following FILE|-     # JSON [{"name", "profile_url"}]
    python3 tools/recruiters.py confirm <id|handle> --employer EMPLOYER
    python3 tools/recruiters.py remove <id|handle>
    python3 tools/recruiters.py set-handle <id|handle|member id> --profile-url URL
    python3 tools/recruiters.py mark-empty <id|handle|member id>
    python3 tools/recruiters.py list [--json]
    python3 tools/recruiters.py employer [--confirm NAME [--alias ALIAS ...] | --none]
    python3 tools/recruiters.py targets [--json]
    python3 tools/recruiters.py check-lead --company NAME

Recruiters are added by hand (`add`) or from the agent's capture of LinkedIn's "People I
follow" page (`import-following`, employer unconfirmed). The user confirms each
recruiter's employer (`confirm`); a confirmation older than STALE_DAYS is flagged stale
for re-confirmation, never dropped.

Handle case: LinkedIn vanity handles (/in/jane-doe/) are case-insensitive, but the opaque
member ids the Following page links to (/in/ACoAA.../) are case-sensitive, so the stored
handle, profile_url and activity_url keep the case of the captured URL. Lookup and dedup
still compare handles case-insensitively (and the id hashes the lowercased handle): a vanity
handle added twice in different case stays one entry. Two member ids that differ only in
case are distinct to LinkedIn, but such a collision between two people the user follows is
negligible, while case-insensitive matching is what lets a re-import repair a legacy entry.
Entries stored before this rule hold member ids lowercased beyond recovery: `list` flags
them `needs_reimport` and `targets` skips them (counted, with a message) until the user
re-runs `import-following` or re-adds the URL, which repairs the entry in place (employer
and confirmed_on kept).

Vanity handles (#49): the activity page of a member id (/in/ACoAA.../recent-activity/all/)
renders empty even in a logged-in session, while /in/<member id>/ redirects to the vanity
profile. So an entry whose handle is still a member id is a resolve target: `targets` gives
it a `resolve_url` (/in/<member id>/) and no `activity_url`; tools/linkedin_read.py check-url
stores the vanity handle the redirect landed on (set_handle), and `set-handle` does the same
by hand. The member id stays in `member_id` for dedup (lookup matches id, handle or member
id; the id never changes). `mark-empty` records an empty activity page and flags the entry
`needs_resolve`, so the next run resolves it again through its member id.

Current-employer exclusion (the user's rule): `employer` shows the current employer that
tools/candidate_profile.py derives from the profile (never its fabricated fallback, never
a placeholder) and needs the user's confirmation (`--confirm`, or `--none` when not
employed); it must be confirmed again whenever the derived value changes. Until then
`targets` and `check-lead` exit 3. `targets` lists the recruiters to read this run:
unconfirmed recruiters and recruiters at the current employer are left out and counted
(exclusion a). `check-lead` exits 1 for a lead hiring for the current employer (exclusion
b). Names match after normalization and legal-suffix stripping ('Acme Corp Inc.' and
'ACME Corporation' match 'Acme Corp'), or through a confirmed alias.

Recruiter names, handles and the confirmed employer are personal or third-party data:
they live only in this gitignored file (and the conversation), never in a tracked file
or an issue (tools/report_issue.py redacts them). There is deliberately no --repo option:
the root is the repository holding this script, so the output path is fixed. Dates are
local dates (datetime.date.today()). Stdlib only, no network, no browser.

Exit codes: 0 ok; 1 check-lead: the lead is excluded; 2 usage error or rejected URL;
3 precondition not met (the current employer is not confirmed, or changed).
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import tempfile
import unicodedata
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from candidate_profile import current_employers  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".agents" / "state" / "followed_recruiters.json"
STALE_DAYS = 180
ACTIVITY_TEMPLATE = "https://www.linkedin.com/in/{handle}/recent-activity/all/"
LEGAL_SUFFIXES = {"inc", "incorporated", "corp", "corporation", "co", "company", "llc", "ltd",
                  "limited", "plc", "gmbh", "ag", "sa", "sas", "srl", "sl", "bv", "nv", "as",
                  "aps", "ab", "oy", "spa", "pty", "sarl", "kk"}
_LINKEDIN_HOST = re.compile(r"^(?:www\.|[a-z]{2}\.)?linkedin\.com$")


def _force_utf8_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8")


def today() -> datetime.date:
    return datetime.date.today()


# --- state ---------------------------------------------------------------------------------

def load_state(path: Path = STATE) -> dict:
    """The stored list; a missing or unreadable file reads as an empty one."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        data = {}
    recruiters = data.get("recruiters")
    data["version"] = 1
    data["recruiters"] = [r for r in recruiters if isinstance(r, dict)] if isinstance(recruiters, list) else []
    return data


def save_state(data: dict, path: Path = STATE) -> None:
    """Atomic: a temp file in the same directory, then os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# --- URLs and names ------------------------------------------------------------------------

def canonical_profile(url: str) -> Optional[tuple]:
    """(handle, https://www.linkedin.com/in/<handle>/) for a member profile URL, else None."""
    try:
        parts = urlsplit(str(url or "").strip())
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme.lower() not in ("http", "https") or not _LINKEDIN_HOST.match(host):
        return None
    segments = [s for s in parts.path.split("/") if s]
    if len(segments) < 2 or segments[0].lower() != "in":
        return None
    handle = segments[1]
    return handle, f"https://www.linkedin.com/in/{handle}/"


def recruiter_id(handle: str) -> str:
    """Hash of the lowercased handle: stable across case, and equal to the ids stored before
    handles kept their case, so a repaired entry keeps its id."""
    return "r-" + hashlib.sha1(handle.lower().encode("utf-8")).hexdigest()[:8]


def is_member_id(handle) -> bool:
    """A LinkedIn opaque member id (ACoAA...), as opposed to a vanity handle."""
    return str(handle or "").lower().startswith("acoaa")


def needs_reimport(handle) -> bool:
    """A LinkedIn member id (ACoAA...) stored lowercased by an older version: its case, and
    so its activity page, cannot be recovered; re-import or re-add the profile URL."""
    handle = str(handle or "")
    return handle.lower().startswith("acoaa") and handle == handle.lower()


REIMPORT_HINT = ("re-run `python3 tools/recruiters.py import-following` from the Following page, "
                 "or re-add the profile URL with `python3 tools/recruiters.py add`; the entry is "
                 "repaired in place (employer confirmation kept)")


def normalize_company(name: str) -> str:
    """NFKD->ASCII, casefold, & -> and, punctuation -> spaces, trailing legal suffixes off."""
    text = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode("ascii")
    text = text.casefold().replace("&", " and ")
    tokens = re.sub(r"[^a-z0-9]+", " ", text).split()
    while len(tokens) > 1 and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def _is_stale(confirmed_on) -> bool:
    try:
        when = datetime.date.fromisoformat(str(confirmed_on))
    except ValueError:
        return False
    return (today() - when).days > STALE_DAYS


def _find(data: dict, key: str) -> Optional[dict]:
    key = str(key or "").strip().lower()
    if not key:
        return None
    for entry in data["recruiters"]:
        if key in (str(entry.get("id", "")).lower(), str(entry.get("handle", "")).lower(),
                   str(entry.get("member_id") or "").lower()):
            return entry
    return None


def resolve_member_id(entry: dict) -> Optional[str]:
    """The member id whose /in/<id>/ page must be opened to learn the vanity handle, or None.

    An entry whose handle is still a member id always needs it; a vanity entry only after
    mark-empty flagged it and when a usable (original-case) member id is stored."""
    handle = str(entry.get("handle") or "")
    if is_member_id(handle):
        return None if needs_reimport(handle) else handle
    member = str(entry.get("member_id") or "")
    if entry.get("needs_resolve") and is_member_id(member) and not needs_reimport(member):
        return member
    return None


def set_handle(data: dict, key: str, profile_url: str) -> dict:
    """Store the vanity handle of the entry `key` (id, handle or member id); the member id
    moves to `member_id`, the id is unchanged. ValueError for a bad URL, a member id, an
    unknown entry or a handle another entry already has."""
    canon = canonical_profile(profile_url)
    if canon is None:
        raise ValueError(f"not a LinkedIn member profile URL (/in/<handle>/): {profile_url}")
    handle, url = canon
    if is_member_id(handle):
        raise ValueError("that is a member id, not a vanity handle: give the URL the profile "
                         "page redirected to")
    entry = _find(data, key)
    if entry is None:
        raise ValueError(f"no recruiter {key!r} in the list")
    other = _find(data, handle)
    if other is not None and other is not entry:
        raise ValueError(f"the handle is already listed under {other.get('id')}: remove one entry first")
    old = str(entry.get("handle") or "")
    if is_member_id(old) and not entry.get("member_id"):
        entry["member_id"] = old
    entry["handle"], entry["profile_url"] = handle, url
    entry.pop("needs_resolve", None)
    entry["last_outcome"], entry["last_outcome_on"] = "resolved", today().isoformat()
    return entry


def mark_empty(data: dict, key: str) -> dict:
    """Record an empty activity page; flag the entry for re-resolution when a usable member id
    is stored (otherwise nothing could clear the flag). ValueError if unknown."""
    entry = _find(data, key)
    if entry is None:
        raise ValueError(f"no recruiter {key!r} in the list")
    member = str(entry.get("member_id") or "")
    if is_member_id(member) and not needs_reimport(member):
        entry["needs_resolve"] = True
    entry["last_outcome"], entry["last_outcome_on"] = "empty", today().isoformat()
    return entry


# --- current employer (S-07) ---------------------------------------------------------------

def employer_status(data: Optional[dict] = None) -> dict:
    data = load_state() if data is None else data
    derived = current_employers(ROOT)
    confirmed = data.get("current_employer") if isinstance(data.get("current_employer"), dict) else None
    needs = confirmed is None or list(confirmed.get("derived") or []) != list(derived["employers"])
    return {"derived": derived["employers"], "source": derived["source"], "reason": derived["reason"],
            "confirmed": confirmed, "needs_confirmation": needs}


def current_names(data: dict) -> set:
    """Normalized names of the confirmed current employer and its aliases (empty: no exclusion)."""
    current = data.get("current_employer")
    if not isinstance(current, dict) or not current.get("name"):
        return set()
    names = {normalize_company(current["name"])}
    names.update(normalize_company(a) for a in current.get("aliases") or [] if isinstance(a, str))
    names.discard("")
    return names


def is_current_employer(company: str, data: dict) -> bool:
    norm = normalize_company(company)
    return bool(norm) and norm in current_names(data)


def compute_targets(data: Optional[dict] = None) -> dict:
    """This run's recruiters; call only after employer_status() reports no confirmation need."""
    data = load_state() if data is None else data
    targets, excluded, unconfirmed, reimport, resolve = [], 0, 0, 0, 0
    for entry in data["recruiters"]:
        if not entry.get("employer"):
            unconfirmed += 1
            continue
        if is_current_employer(entry["employer"], data):
            excluded += 1
            continue
        handle = entry.get("handle", "")
        if needs_reimport(handle):
            reimport += 1
            continue
        member = resolve_member_id(entry)
        resolve += bool(member)
        targets.append({"id": entry.get("id"), "handle": handle, "name": entry.get("name"),
                        "needs_resolve": bool(member),
                        # a member id's activity page renders empty (#49): resolve it first
                        "activity_url": None if member else ACTIVITY_TEMPLATE.format(handle=handle),
                        "resolve_url": f"https://www.linkedin.com/in/{member}/" if member else None,
                        "last_outcome": entry.get("last_outcome"),
                        "stale": _is_stale(entry.get("confirmed_on"))})
    result = {"targets": targets, "excluded_current_employer": excluded, "unconfirmed": unconfirmed,
              "needs_reimport": reimport, "needs_resolve": resolve}
    if reimport:
        result["message"] = (f"{reimport} recruiter(s) skipped: their LinkedIn member id was stored "
                             f"lowercased and its activity page cannot be opened; {REIMPORT_HINT}.")
    return result


# --- commands ------------------------------------------------------------------------------

def _emit(obj: dict) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def _fail(message: str, code: int) -> int:
    print(f"recruiters: {message}", file=sys.stderr)
    return code


def _new_entry(name: str, handle: str, url: str, employer: Optional[str], via: str) -> dict:
    employer = (employer or "").strip() or None
    return {"id": recruiter_id(handle), "name": name.strip(), "handle": handle, "profile_url": url,
            "employer": employer, "confirmed_on": today().isoformat() if employer else None,
            "added_via": via, "added_on": today().isoformat()}


def _repair(entry: dict, handle: str, url: str) -> bool:
    """Give a needs_reimport entry its original-case handle back; employer data untouched."""
    if not needs_reimport(entry.get("handle")) or needs_reimport(handle):
        return False
    entry["handle"], entry["profile_url"] = handle, url
    return True


def cmd_add(args) -> int:
    canon = canonical_profile(args.profile_url)
    if canon is None:
        return _fail(f"not a LinkedIn member profile URL (/in/<handle>/): {args.profile_url}", 2)
    if not args.name.strip():
        return _fail("--name is empty", 2)
    handle, url = canon
    data = load_state()
    existing = _find(data, handle)
    if existing:
        if _repair(existing, handle, url):
            if not existing.get("employer") and (args.employer or "").strip():
                existing["employer"] = args.employer.strip()
                existing["confirmed_on"] = today().isoformat()
            save_state(data)
            _emit({"status": "repaired", "recruiter": existing})
            return 0
        _emit({"status": "already listed", "id": existing["id"], "handle": existing.get("handle")})
        return 0
    entry = _new_entry(args.name, handle, url, args.employer, "manual")
    data["recruiters"].append(entry)
    save_state(data)
    _emit({"status": "added", "recruiter": entry})
    return 0


def cmd_import_following(args) -> int:
    try:
        raw = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
        items = json.loads(raw)
    except (OSError, ValueError) as exc:
        return _fail(f"cannot read the capture: {exc}", 2)
    if not isinstance(items, list):
        return _fail("the capture must be a JSON array of {\"name\", \"profile_url\"}", 2)
    data = load_state()
    imported = repaired = skipped = 0
    for item in items:
        name = item.get("name") if isinstance(item, dict) else None
        canon = canonical_profile(item.get("profile_url")) if isinstance(item, dict) else None
        if not isinstance(name, str) or not name.strip() or canon is None:
            skipped += 1
            continue
        existing = _find(data, canon[0])
        if existing is not None:
            if _repair(existing, canon[0], canon[1]):
                repaired += 1
            else:
                skipped += 1
            continue
        data["recruiters"].append(_new_entry(name, canon[0], canon[1], None, "following-page"))
        imported += 1
    if imported or repaired:
        save_state(data)
    _emit({"imported": imported, "repaired": repaired, "skipped": skipped})
    return 0


def cmd_confirm(args) -> int:
    if not args.employer.strip():
        return _fail("--employer is empty", 2)
    data = load_state()
    entry = _find(data, args.recruiter)
    if entry is None:
        return _fail(f"no recruiter {args.recruiter!r} in the list", 2)
    entry["employer"] = args.employer.strip()
    entry["confirmed_on"] = today().isoformat()
    save_state(data)
    _emit({"status": "confirmed", "recruiter": entry})
    return 0


def cmd_remove(args) -> int:
    data = load_state()
    entry = _find(data, args.recruiter)
    if entry is None:
        return _fail(f"no recruiter {args.recruiter!r} in the list", 2)
    data["recruiters"].remove(entry)
    save_state(data)
    _emit({"status": "removed", "id": entry.get("id")})
    return 0


def _set_or_mark(args, action) -> int:
    data = load_state()
    try:
        entry = action(data)
    except ValueError as exc:
        return _fail(str(exc), 2)
    save_state(data)
    _emit({"status": entry.get("last_outcome"), "recruiter": entry})
    return 0


def cmd_set_handle(args) -> int:
    return _set_or_mark(args, lambda data: set_handle(data, args.recruiter, args.profile_url))


def cmd_mark_empty(args) -> int:
    return _set_or_mark(args, lambda data: mark_empty(data, args.recruiter))


def cmd_list(args) -> int:
    data = load_state()
    rows = [dict(r, unconfirmed=not r.get("employer"), stale=_is_stale(r.get("confirmed_on")),
                 needs_reimport=needs_reimport(r.get("handle")),
                 needs_resolve=bool(resolve_member_id(r)) or bool(r.get("needs_resolve")))
            for r in data["recruiters"]]
    reimport = sum(1 for r in rows if r["needs_reimport"])
    hint = (f"{reimport} recruiter(s) flagged needs_reimport (member id stored lowercased, "
            f"activity page unreachable): {REIMPORT_HINT}.") if reimport else None
    if args.json:
        _emit(dict({"recruiters": rows}, **({"message": hint} if hint else {})))
        return 0
    if not rows:
        print("No followed recruiters listed. Add one with `recruiters.py add` or import the "
              "Following page with `recruiters.py import-following`.")
        return 0
    print(f"{'id':<11} {'handle':<32} {'employer':<28} flags")
    for r in rows:
        flags = ",".join(f for f, on in (("unconfirmed", r["unconfirmed"]), ("stale", r["stale"]),
                                          ("needs_reimport", r["needs_reimport"]),
                                          ("needs_resolve", r["needs_resolve"])) if on)
        print(f"{r.get('id', ''):<11} {r.get('handle', ''):<32} {str(r.get('employer') or '-'):<28} {flags}")
    if hint:
        print(hint)
    return 0


def cmd_employer(args) -> int:
    data = load_state()
    if args.confirm is not None or args.none:
        if args.confirm is not None and not args.confirm.strip():
            return _fail("--confirm needs a company name (use --none when not employed)", 2)
        derived = current_employers(ROOT)
        data["current_employer"] = {
            "name": None if args.none else args.confirm.strip(),
            "aliases": [] if args.none else [a.strip() for a in args.alias or [] if a.strip()],
            "derived": derived["employers"], "source": derived["source"],
            "confirmed_on": today().isoformat()}
        save_state(data)
    _emit(employer_status(data))
    return 0


def _needs_confirmation(data: dict) -> Optional[int]:
    status = employer_status(data)
    if status["needs_confirmation"]:
        _emit(dict(status, error="confirm the current employer first: "
                                 "python3 tools/recruiters.py employer --confirm \"<name>\" (or --none)"))
        return 3
    return None


def cmd_targets(args) -> int:
    data = load_state()
    refused = _needs_confirmation(data)
    if refused is not None:
        return refused
    _emit(compute_targets(data))
    return 0


def cmd_check_lead(args) -> int:
    data = load_state()
    refused = _needs_confirmation(data)
    if refused is not None:
        return refused
    if is_current_employer(args.company, data):
        _emit({"excluded": True, "reason": "current employer"})
        return 1
    _emit({"excluded": False})
    return 0


def main(argv: Optional[list] = None) -> int:
    _force_utf8_output()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add", help="add a recruiter by hand")
    p.add_argument("--name", required=True)
    p.add_argument("--profile-url", required=True)
    p.add_argument("--employer")
    p.set_defaults(func=cmd_add)
    p = sub.add_parser("import-following", help="import a Following-page capture (JSON array)")
    p.add_argument("file", help="JSON file, or - for stdin")
    p.set_defaults(func=cmd_import_following)
    p = sub.add_parser("confirm", help="confirm a recruiter's employer")
    p.add_argument("recruiter", help="id or handle")
    p.add_argument("--employer", required=True)
    p.set_defaults(func=cmd_confirm)
    p = sub.add_parser("remove", help="remove a recruiter")
    p.add_argument("recruiter", help="id or handle")
    p.set_defaults(func=cmd_remove)
    p = sub.add_parser("set-handle", help="store a recruiter's vanity handle (member id kept)")
    p.add_argument("recruiter", help="id, handle or member id")
    p.add_argument("--profile-url", required=True, help="the vanity profile URL (/in/<handle>/)")
    p.set_defaults(func=cmd_set_handle)
    p = sub.add_parser("mark-empty", help="record an empty activity page (flags needs_resolve)")
    p.add_argument("recruiter", help="id, handle or member id")
    p.set_defaults(func=cmd_mark_empty)
    p = sub.add_parser("list", help="list recruiters with unconfirmed/stale/needs_reimport/"
                                    "needs_resolve flags")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)
    p = sub.add_parser("employer", help="show or confirm the current employer")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--confirm", metavar="NAME")
    group.add_argument("--none", action="store_true", help="not employed: no exclusion")
    p.add_argument("--alias", action="append", metavar="ALIAS")
    p.set_defaults(func=cmd_employer)
    p = sub.add_parser("targets", help="this run's recruiters (exclusion a)")
    p.add_argument("--json", action="store_true", help="JSON output (the default)")
    p.set_defaults(func=cmd_targets)
    p = sub.add_parser("check-lead", help="exit 1 when a lead hires for the current employer")
    p.add_argument("--company", required=True)
    p.set_defaults(func=cmd_check_lead)
    args = ap.parse_args(argv)
    if getattr(args, "alias", None) and getattr(args, "confirm", None) is None:
        ap.error("--alias needs --confirm")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
