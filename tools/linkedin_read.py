#!/usr/bin/env python3
"""Per-run opt-in marker of the read-only LinkedIn tier (/scrape Step 1d).

    python3 tools/linkedin_read.py start --accept-account-risk [--max-pages N] [--ttl-minutes M] [--following]
    python3 tools/linkedin_read.py grant <url>        # allow exactly one navigation to <url>
    python3 tools/linkedin_read.py check-url <url> [--empty]  # report the URL the page landed on
    python3 tools/linkedin_read.py status
    python3 tools/linkedin_read.py clear [--reason done|login|challenge]
    python3 tools/linkedin_read.py clear-cooldown [--confirm]  # ONLY on the user's explicit instruction

LinkedIn can restrict or suspend an account for automated activity even when the agent
only reads, so the tier starts only after the user's explicit yes for this run
(`--accept-account-risk`) and is bounded mechanically:

  * an expiring marker (.agents/state/linkedin_read.json, --ttl-minutes 1..60, default 30);
  * a hard per-run page cap (--max-pages 1..MAX_PAGES_CEILING, default 15);
  * one granted page at a time: `grant` names the single URL tools/submit_guard.py lets
    a browser navigate to next, and the guard consumes the grant on that navigation;
  * a report of every landed URL (`check-url`) before the next grant, and at least
    PACE_SECONDS between grants (`grant` blocks until they have passed);
  * an immediate stop on any LinkedIn challenge, login, signup or authwall page: the
    marker is deleted, and after a /checkpoint/ page (LinkedIn's security verification)
    no new run starts for COOLDOWN_HOURS (ledger .agents/state/linkedin_read_log.json,
    which records the reason; `clear-cooldown --confirm` removes a cooldown recorded with
    a wrong reason, run only on the user's explicit instruction).

Vanity handles (#49): a recruiter still stored under a LinkedIn member id gets a resolve
page /in/<member id>/ (granted by exact match, never as a prefix) instead of an activity
page, because the member id's activity page renders empty. When check-url reports that a
resolve page redirected to a bare /in/<vanity>/ profile, it stores the vanity handle through
tools/recruiters.py and allows that recruiter's activity page for the rest of the run. An
activity page that loads LinkedIn's own header and footer but no posts is reported with
`check-url <url> --empty`: the recruiter is flagged for re-resolution, the run goes on, and
no cooldown is recorded.

While the marker is active, tools/submit_guard.py turns the browser MCP servers read-only
(snapshot, text, screenshot, scroll and wait tools; no clicks, typing, camofox, browser
state export, or navigation other than the granted page) in Claude Code and Antigravity.
Playwright scrolls only with browser_mouse_wheel, vertically and bounded (scroll_refusal()).

`start` also refuses while the current employer is unconfirmed (tools/recruiters.py
employer) and builds the allowed list from `recruiters.py targets`: recruiters at the
current employer and unconfirmed recruiters are never in it.

There is deliberately no --repo option: the root is the repository holding this script.
It writes only the two gitignored files above, atomically. Stdlib only; never touches the
network or a browser.

Exit codes: 0 ok; 1 check-url found a challenge or an unexpected page; 2 usage or rule
refusal (risk not accepted, bad cap/ttl, URL not allowed); 3 precondition not met
(employer unconfirmed, nothing to read, checkpoint cooldown, marker already active, no
active marker for grant); 4 per-run page cap reached; 5 the previous page has not been
reported with check-url. Every command prints one JSON object on stdout.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / ".agents" / "state"
MARKER = STATE_DIR / "linkedin_read.json"
LEDGER = STATE_DIR / "linkedin_read_log.json"

MAX_PAGES_DEFAULT = 15
MAX_PAGES_CEILING = 25
TTL_DEFAULT_MINUTES = 30
TTL_MAX_MINUTES = 60
PACE_SECONDS = 12
COOLDOWN_HOURS = 24
# Scrolling a loaded page (infinite-scroll lists and feeds): the guard allows only
# playwright's browser_mouse_wheel (enabled by --caps=vision in .mcp.json), vertical only,
# at most MAX_SCROLL_DELTA pixels per call and MAX_SCROLLS_PER_PAGE calls per loaded page.
# The guard counts them in the marker's `scrolls_on_page` and resets it when a grant is used.
SCROLL_TOOL = "browser_mouse_wheel"
MAX_SCROLL_DELTA = 3000
MAX_SCROLLS_PER_PAGE = 30
PROBE_URL = "https://example.com/?linkedin-read-probe"

# URL shapes and how each was verified (2026-12-10).
# (a) Recruiter activity page /in/<handle>/recent-activity/<tab>/: an anonymous GET of
#     .../recent-activity/all/ and .../recent-activity/posts/ returned 301 to the profile
#     (the route exists for logged-out visitors); a web search result listed a public
#     cz.linkedin.com/in/<handle>/recent-activity/articles/ page; no LinkedIn help page
#     documents the logged-in URL (help answer a520701 describes only the UI path
#     'Activity > Show all posts'). Partially verified: `allowed` uses the prefix
#     /in/<handle>/recent-activity/ (any tab); ACTIVITY_TEMPLATE is the page the skill opens.
# (b) Following list: help answer a524326 says 'Click the My Network icon ... Click People
#     I Follow, under Manage my network'; no URL is documented. An anonymous GET of the URL
#     below redirected to /uas/login?session_redirect=..., but so did a bogus control path,
#     so the shape is UNVERIFIED. It lives in this one constant; when it does not land on
#     the list (check-url 'unexpected'), the skill falls back to manual adds.
# (c) Posts search with the 'Job posts' content type: help answer 154 describes only UI
#     steps (Jobs dropdown -> Posts -> Content type: Job posts); no URL parameter is
#     documented and anonymous searches redirect to login. UNVERIFIED, never baked into a
#     URL, and not part of the automatic tier (the manual tier prints the UI steps).
# (d) Post URLs: an anonymous GET of a public /feed/update/urn:li:activity:<id>/ returned
#     200 with a canonical /posts/<handle>_<slug>-activity-<id>-<4 chars> link; help answer
#     a1340792 describes how that slug is built. Verified (tools/job_key.py reads both).
# (e) Challenge/login shapes: anonymous probes showed redirects to
#     /uas/login?session_redirect=... and /signup/cold-join?session_redirect=..., and 200
#     pages at /authwall, /checkpoint/lg/login and /login; a bare /checkpoint/challenge/
#     returned 404 (real challenge URLs carry a token, hence the /checkpoint/ prefix);
#     repeated anonymous requests got HTTP 999 (LinkedIn's block status), which a browser
#     shows as an error page with an unchanged URL, so the skill treats a browser error page
#     as a challenge too (`clear --reason challenge`). An activity page that renders
#     LinkedIn's logged-in header and footer with no posts is not a block (#49: member-id
#     activity pages render exactly that); it is reported with `check-url --empty`.
# (f) Member-id profile /in/<ACoAA...>/: reported in #49 (logged-in session, not verified
#     here) to redirect to the vanity profile /in/<handle>/, while
#     /in/<ACoAA...>/recent-activity/all/ does not redirect and renders empty. Resolve pages
#     are granted by exact match only; a landing that did not redirect is 'unresolved'.
ACTIVITY_TEMPLATE = "/in/{handle}/recent-activity/all/"
ACTIVITY_PREFIX = "/in/{handle}/recent-activity/"
FOLLOWING_URLS = ["https://www.linkedin.com/mynetwork/network-manager/people-follow/following/"]
# The only place the challenge shapes live: path prefixes on any LinkedIn host, or a
# session_redirect in the query. Only /checkpoint/ starts the cooldown.
CHALLENGE_PATTERNS = {
    "path_prefixes": ("/checkpoint/", "/authwall", "/login", "/uas/", "/signup/", "/m/login"),
    "query_markers": ("session_redirect",),
}
CHECKPOINT_PREFIX = "/checkpoint/"

_LINKEDIN_HOST = re.compile(r"^(?:www\.|[a-z]{2}\.)?linkedin\.com$")
_ANY_LINKEDIN_HOST = re.compile(r"^(?:[a-z0-9-]+\.)*linkedin\.com$")
CLEAR_REASONS = ("done", "login", "challenge")
REFUSE_RISK = ("refused: LinkedIn can restrict or suspend your account for automated activity, "
               "even when the agent only reads (account restriction risk). Start the read-only "
               "tier only after the user says yes for this run: rerun with --accept-account-risk.")


def _force_utf8_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8")


def now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _parse_time(value) -> Optional[datetime.datetime]:
    try:
        when = datetime.datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=datetime.timezone.utc)


def canonical_url(url) -> Optional[str]:
    """'https://www.linkedin.com' + lowercased path with a trailing slash, for an http(s) URL on
    linkedin.com, www.linkedin.com or a two-letter country subdomain; query and fragment
    dropped. Anything else -> None. tools/submit_guard.py compares grants with this."""
    try:
        parts = urlsplit(str(url or "").strip())
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not _LINKEDIN_HOST.match(host):
        return None
    path = parts.path.lower() or "/"
    if not path.endswith("/"):
        path += "/"
    return "https://www.linkedin.com" + path


def display_url(url) -> Optional[str]:
    """canonical_url() with the path's case kept: what grant prints and the browser opens."""
    try:
        parts = urlsplit(str(url or "").strip())
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not _LINKEDIN_HOST.match(host):
        return None
    path = parts.path or "/"
    return "https://www.linkedin.com" + (path if path.endswith("/") else path + "/")


def _allowed(canon: Optional[str], marker: dict) -> bool:
    """Activity pages by prefix; resolve pages (/in/<member id>/) by exact match only."""
    if canon is None:
        return False
    return canon in (marker.get("resolve") or {}) or \
        any(canon.startswith(prefix) for prefix in marker.get("allowed") or [])


def profile_root_handle(url) -> Optional[str]:
    """The handle (original case) of a bare LinkedIn profile URL /in/<handle>/, else None."""
    path = urlsplit(display_url(url) or "").path
    segments = [s for s in path.split("/") if s]
    return segments[1] if len(segments) == 2 and segments[0].lower() == "in" else None


def challenge_kind(url) -> Optional[str]:
    """'checkpoint' or 'login' when the URL is a LinkedIn challenge/login/authwall page."""
    try:
        parts = urlsplit(str(url or "").strip())
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    if not _ANY_LINKEDIN_HOST.match(host):
        return None
    path, query = parts.path.lower(), parts.query.lower()
    if path.startswith(CHECKPOINT_PREFIX):
        return "checkpoint"
    if path.startswith(CHALLENGE_PATTERNS["path_prefixes"]) or \
            any(marker in query for marker in CHALLENGE_PATTERNS["query_markers"]):
        return "login"
    return None


def _scroll_delta(value) -> Optional[float]:
    """A finite number (int/float, or a plain numeric string as an Antigravity argument may
    arrive); bool, NaN, inf and anything else -> None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        if not re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*", value):
            return None
        value = float(value)
    if not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if value == value and abs(value) != float("inf") else None


def scroll_refusal(args, marker) -> Optional[str]:
    """Why a browser_mouse_wheel call is not allowed in the read-only tier, or None when it
    is. Pure: tools/submit_guard.py records the scroll in the marker itself."""
    if not isinstance(args, dict) or not isinstance(marker, dict):
        return "the scroll call cannot be read"
    extra = sorted(str(k) for k in args if k not in ("deltaX", "deltaY"))
    if extra:
        return f"scroll accepts only deltaX and deltaY (got {', '.join(extra)})"
    if "deltaX" in args:
        dx = _scroll_delta(args["deltaX"])
        if dx is None or dx != 0:
            return "only vertical scrolling is allowed (deltaX must be 0 or absent)"
    dy = _scroll_delta(args.get("deltaY"))
    if dy is None or dy == 0 or abs(dy) > MAX_SCROLL_DELTA:
        return f"deltaY must be a non-zero number of at most {MAX_SCROLL_DELTA} pixels either way"
    if int(marker.get("pages_loaded") or 0) < 1:
        return "no granted page has been loaded yet"
    if int(marker.get("scrolls_on_page") or 0) >= MAX_SCROLLS_PER_PAGE:
        return (f"scroll cap reached for this page ({MAX_SCROLLS_PER_PAGE} scrolls); report it "
                "with check-url and grant the next page")
    return None


# --- files ---------------------------------------------------------------------------------

def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _delete_marker() -> None:
    try:
        MARKER.unlink()
    except FileNotFoundError:
        pass


def read_marker() -> tuple:
    """('inactive' | 'broken' | 'active', data or None). Expired -> inactive."""
    if not MARKER.exists():
        return "inactive", None
    try:
        data = json.loads(MARKER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "broken", None
    expires = _parse_time(data.get("expires_at")) if isinstance(data, dict) else None
    if expires is None:
        return "broken", None
    return ("active", data) if expires > now() else ("inactive", None)


def _ledger() -> dict:
    try:
        data = json.loads(LEDGER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"last_checkpoint_at": None}
    return data if isinstance(data, dict) else {"last_checkpoint_at": None}


def _record_checkpoint(reason: str) -> None:
    _write_json(LEDGER, {"last_checkpoint_at": now().isoformat(), "reason": reason})


def cooldown_until() -> Optional[datetime.datetime]:
    last = _parse_time(_ledger().get("last_checkpoint_at"))
    if last is None:
        return None
    until = last + datetime.timedelta(hours=COOLDOWN_HOURS)
    return until if until > now() else None


# --- commands ------------------------------------------------------------------------------

def _emit(obj: dict) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def _refuse(code: int, message: str, **extra) -> int:
    _emit(dict({"status": "refused", "error": message}, **extra))
    print(f"linkedin_read: {message}", file=sys.stderr)
    return code


def cmd_start(args) -> int:
    if not args.accept_account_risk:
        return _refuse(2, REFUSE_RISK)
    if not 1 <= args.max_pages <= MAX_PAGES_CEILING:
        return _refuse(2, f"--max-pages must be 1..{MAX_PAGES_CEILING}")
    if not 1 <= args.ttl_minutes <= TTL_MAX_MINUTES:
        return _refuse(2, f"--ttl-minutes must be 1..{TTL_MAX_MINUTES}")

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import recruiters  # noqa: E402  (S-03/S-07: targets and the employer confirmation)

    data = recruiters.load_state()
    employer = recruiters.employer_status(data)
    if employer["needs_confirmation"]:
        return _refuse(3, "the current employer is not confirmed: run python3 tools/recruiters.py "
                          "employer and confirm it with the user first", employer=employer)
    state, _ = read_marker()
    if state != "inactive":
        return _refuse(3, f"a LinkedIn-read marker is already {state}: finish that run or run "
                          "python3 tools/linkedin_read.py clear")
    until = cooldown_until()
    if until is not None:
        return _refuse(3, "LinkedIn showed a security check less than "
                          f"{COOLDOWN_HOURS} hours ago; no automated reading until "
                          f"{until.isoformat()} (use the manual tier)",
                       cooldown_until=until.isoformat())
    targets = recruiters.compute_targets(data)["targets"]
    # pages keep the handle's case (LinkedIn member ids are case-sensitive); allowed prefixes
    # and resolve pages are compared with canonical_url(), which lowercases the path.
    pages, allowed, resolve = [], [], {}
    for t in targets:
        if t.get("resolve_url"):
            pages.append(t["resolve_url"])
            resolve[canonical_url(t["resolve_url"])] = t["id"]
        else:
            pages.append("https://www.linkedin.com" + ACTIVITY_TEMPLATE.format(handle=t["handle"]))
            allowed.append(canonical_url("https://www.linkedin.com"
                                         + ACTIVITY_PREFIX.format(handle=t["handle"])))
    if args.following:
        allowed += [canonical_url(u) for u in FOLLOWING_URLS]
        pages = [canonical_url(u) for u in FOLLOWING_URLS] + pages
    if not allowed and not resolve:
        return _refuse(3, "nothing to read: no confirmed recruiter outside the current employer "
                          "(add or confirm recruiters, or pass --following to capture the list)")

    started = now().replace(microsecond=0)
    marker = {"version": 1, "started_at": started.isoformat(),
              "expires_at": (started + datetime.timedelta(minutes=args.ttl_minutes)).isoformat(),
              "max_pages": args.max_pages, "pages_granted": 0, "pages_loaded": 0, "pages_reported": 0,
              "granted_url": None, "allowed": allowed, "resolve": resolve, "last_grant_at": None,
              "scrolls_on_page": 0}
    _write_json(MARKER, marker)
    _emit({"status": "started", "expires_at": marker["expires_at"], "max_pages": args.max_pages,
           "pages": pages, "probe_url": PROBE_URL,
           "next": "navigate to probe_url: the guard must deny it (reason contains linkedin-read)"})
    return 0


def cmd_grant(args) -> int:
    state, marker = read_marker()
    if state != "active":
        return _refuse(3, f"no active LinkedIn-read marker ({state}); run start first")
    canon = canonical_url(args.url)
    if not _allowed(canon, marker):
        return _refuse(2, f"not an allowed page for this run: {args.url}")
    if int(marker.get("pages_granted") or 0) >= int(marker.get("max_pages") or 0):
        return _refuse(4, f"page cap reached ({marker.get('max_pages')} pages); clear the marker")
    if int(marker.get("pages_loaded") or 0) != int(marker.get("pages_reported") or 0):
        return _refuse(5, "report the page the browser landed on first: "
                          "python3 tools/linkedin_read.py check-url <url>")
    last = _parse_time(marker.get("last_grant_at"))
    if last is not None:
        wait = PACE_SECONDS - (now() - last).total_seconds()
        if wait > 0:
            time.sleep(wait)
    # Re-read after the pause: a check-url challenge may have cleared the marker meanwhile.
    state, fresh = read_marker()
    if state != "active":
        return _refuse(3, f"the LinkedIn-read marker is {state} now; stop")
    fresh.update(granted_url=canon, pages_granted=int(fresh.get("pages_granted") or 0) + 1,
                 last_grant_at=now().isoformat())
    _write_json(MARKER, fresh)
    # Print the URL in its original case (member ids are case-sensitive); the marker keeps
    # the lowercased canonical form the guard compares with.
    _emit({"granted_url": display_url(args.url),
           "pages_left": int(fresh["max_pages"]) - fresh["pages_granted"]})
    return 0


def _resolved_landing(marker: dict, url: str) -> Optional[tuple]:
    """(recruiter id, resolve page) when the page just loaded was a resolve page, else None."""
    if int(marker.get("pages_loaded") or 0) <= int(marker.get("pages_reported") or 0):
        return None
    last = marker.get("last_loaded_url")
    rid = (marker.get("resolve") or {}).get(last)
    return (rid, last) if rid else None


def _report(marker: dict, **out) -> int:
    marker["pages_reported"] = int(marker.get("pages_loaded") or 0)
    _write_json(MARKER, marker)
    out["pages_left"] = int(marker.get("max_pages") or 0) - int(marker.get("pages_granted") or 0)
    _emit(out)
    return 0


def _check_resolve(marker: dict, url: str, landing: tuple) -> Optional[int]:
    """check-url after a resolve page: store the vanity handle it redirected to."""
    rid, page = landing
    import recruiters  # noqa: E402  (tools/ is on sys.path: see main)

    handle = profile_root_handle(url)
    if canonical_url(url) == page or handle:  # a resolve page is granted once per run
        marker["resolve"] = {k: v for k, v in (marker.get("resolve") or {}).items() if k != page}
    if canonical_url(url) == page or (handle and recruiters.is_member_id(handle)):
        return _report(marker, status="unresolved", id=rid,
                       next="the profile did not redirect to a vanity handle: skip this "
                            "recruiter (no cooldown) and go on")
    if not handle:
        return None  # not a bare profile page: the generic check decides (unexpected)
    data = recruiters.load_state()
    try:
        recruiters.set_handle(data, rid, url)
    except ValueError as exc:
        return _report(marker, status="unresolved", id=rid, error=str(exc),
                       next="skip this recruiter (no cooldown) and go on")
    recruiters.save_state(data)
    marker.setdefault("allowed", []).append(
        canonical_url("https://www.linkedin.com" + ACTIVITY_PREFIX.format(handle=handle)))
    return _report(marker, status="resolved", id=rid,
                   activity_url="https://www.linkedin.com" + ACTIVITY_TEMPLATE.format(handle=handle),
                   next="grant and read activity_url")


def _mark_empty(marker: dict, url: str) -> int:
    import recruiters  # noqa: E402

    match = re.match(r"^/in/([^/]+)/recent-activity/", urlsplit(display_url(url) or "").path)
    data = recruiters.load_state()
    try:
        entry = recruiters.mark_empty(data, match.group(1) if match else "")
    except ValueError as exc:
        return _report(marker, status="empty", flagged=None, error=str(exc))
    recruiters.save_state(data)
    return _report(marker, status="empty", flagged=entry.get("id"),
                   next="no cooldown: go on with the next page; the recruiter is re-resolved "
                        "through its member id on the next run")


def cmd_check_url(args) -> int:
    kind = challenge_kind(args.url)
    if kind:
        _delete_marker()
        if kind == "checkpoint":
            _record_checkpoint("check-url landed on a LinkedIn /checkpoint/ page")
        _emit({"status": "challenge", "cooldown": kind == "checkpoint", "url": args.url,
               "next": "stop now; continue in the manual tier" + (
                   " (a login page: the user logs in by hand in the browser window first)"
                   if kind == "login" else "")})
        return 1
    state, marker = read_marker()
    if state == "broken":
        _delete_marker()
        _emit({"status": "unexpected", "reason": "the marker was unreadable and has been cleared"})
        return 1
    if state != "active":
        _emit({"status": "inactive"})
        return 0
    landing = _resolved_landing(marker, args.url)
    if landing is not None:  # a resolve page, even reported --empty, is never an activity page
        code = _check_resolve(marker, args.url, landing)
        if code is not None:
            return code
    canon = canonical_url(args.url)
    if canon is None or not any(canon.startswith(prefix) for prefix in marker.get("allowed") or []):
        _delete_marker()
        _emit({"status": "unexpected", "url": args.url,
               "next": "the page is not one this run may read; the marker is cleared. Continue in "
                       "the manual tier."})
        return 1
    if args.empty:
        return _mark_empty(marker, args.url)
    return _report(marker, status="ok")


def cmd_status(args) -> int:
    state, marker = read_marker()
    until = cooldown_until()
    out = {"active": state == "active"}
    if state == "active":
        out.update(marker)
    elif state == "broken":
        out["broken"] = True
    out["cooldown_until"] = until.isoformat() if until else None
    _emit(out)
    return 0


def cmd_clear(args) -> int:
    existed = MARKER.exists()
    _delete_marker()
    if args.reason == "challenge":
        _record_checkpoint("clear --reason challenge (security check, CAPTCHA, unusual-activity "
                           "notice or error page seen in the browser)")
    _emit({"status": "cleared", "had_marker": existed, "reason": args.reason,
           "cooldown": args.reason == "challenge"})
    return 0


def cmd_clear_cooldown(args) -> int:
    """Remove a cooldown recorded with a wrong reason. Only on the user's explicit instruction."""
    ledger = _ledger()
    until = cooldown_until()
    record = {"last_checkpoint_at": ledger.get("last_checkpoint_at"),
              "reason": ledger.get("reason") or "not recorded",
              "cooldown_until": until.isoformat() if until else None}
    if until is None:
        _emit(dict({"status": "no-cooldown"}, **record))
        return 0
    if not args.confirm:
        return _refuse(2, "this removes the 24-hour cooldown after a LinkedIn security check; "
                          "run it only when the user explicitly says the recorded reason is wrong, "
                          "with --confirm", **record)
    _write_json(LEDGER, {"last_checkpoint_at": None,
                         "cleared": dict(record, cleared_at=now().isoformat())})
    _emit(dict({"status": "cooldown-cleared"}, **record))
    return 0


def main(argv: Optional[list] = None) -> int:
    _force_utf8_output()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("start", help="opt in for this run and write the marker")
    p.add_argument("--accept-account-risk", action="store_true",
                   help="the user said yes to the account-restriction risk for this run")
    p.add_argument("--max-pages", type=int, default=MAX_PAGES_DEFAULT)
    p.add_argument("--ttl-minutes", type=int, default=TTL_DEFAULT_MINUTES)
    p.add_argument("--following", action="store_true", help="also allow the Following page")
    p.set_defaults(func=cmd_start)
    p = sub.add_parser("grant", help="allow exactly one navigation to an allowed page")
    p.add_argument("url")
    p.set_defaults(func=cmd_grant)
    p = sub.add_parser("check-url", help="report the URL the browser landed on")
    p.add_argument("url")
    p.add_argument("--empty", action="store_true",
                   help="the activity page showed LinkedIn's header and footer but no posts")
    p.set_defaults(func=cmd_check_url)
    p = sub.add_parser("status", help="marker and cooldown state")
    p.set_defaults(func=cmd_status)
    p = sub.add_parser("clear", help="end the run (delete the marker)")
    p.add_argument("--reason", choices=CLEAR_REASONS, default="done")
    p.set_defaults(func=cmd_clear)
    p = sub.add_parser("clear-cooldown", help="remove a wrongly recorded cooldown (user's explicit "
                                              "instruction only)")
    p.add_argument("--confirm", action="store_true", help="the user asked for it explicitly")
    p.set_defaults(func=cmd_clear_cooldown)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
