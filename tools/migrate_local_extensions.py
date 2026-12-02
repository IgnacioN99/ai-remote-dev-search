#!/usr/bin/env python3
"""Move user-created portals and templates into the gitignored local-* namespace.

/add-portal and /add-template used to write `.agents/skills/<board>-search/` and
`templates/<type>/<name>/`: untracked, non-ignored dirs that dirty the main checkout and can
collide with a future upstream portal or template. They now write
`.agents/skills/local-<board>-search/` and `templates/<type>/local-<name>/`, which .gitignore
covers. This tool renames the old dirs and keeps everything that refers to them working:

  * inside each moved dir (UTF-8 files only): `.agents/skills/<old>/` -> `.agents/skills/local-<old>/`
    or `templates/<type>/<old>/` -> `templates/<type>/local-<old>/`; the SKILL.md frontmatter
    `name: <old>` and the TEMPLATE.md `# Template: <old>` heading get the local- prefix;
  * job_scraper/seen_jobs.json and .claude/skills/job-scraper/job_scraper/seen_jobs.json: the
    `portal` field of every entry under `seen` (keys stay: dedupe is company+title), so the
    health check's yield history follows the new name;
  * .agents/state/portals.json: the override key is renamed;
  * .claude/skills/job-application-assistant/*.personal: template paths, so an active
    /add-template managed block keeps compiling.

.claude/settings.local.json is never edited: affected permission entries are printed with
their replacement for the user to apply via /permissions.

Candidates: immediate subdirs of .agents/skills/ holding SKILL.md, and of templates/<type>/
holding TEMPLATE.md, whose name does not start with `local-`, that have no tracked files and
are not ignored. Shipped (tracked) dirs are never touched. Every target is validated before
anything changes; an existing `local-<name>` aborts the run (exit 1). Each JSON or .personal
file is copied to documents/memory/backup-<UTC timestamp>-local-migration/<relpath>
(gitignored) before it is rewritten.

Usage:
  python3 tools/migrate_local_extensions.py            # dry run: `would move <old> -> <new>`
  python3 tools/migrate_local_extensions.py --apply    # `moved <old> -> <new>`
  python3 tools/migrate_local_extensions.py --repo PATH

Exit: 0 ok (also `nothing to migrate`), 1 name collision, 2 not a git repository. Stdlib only.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SEEN_FILES = ("job_scraper/seen_jobs.json", ".claude/skills/job-scraper/job_scraper/seen_jobs.json")
PORTALS_STATE = ".agents/state/portals.json"
PERSONAL_GLOB = ".claude/skills/job-application-assistant/*.personal"
LOCAL_SETTINGS = ".claude/settings.local.json"
SKIP_DIRS = {"node_modules", ".git"}


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(root), capture_output=True, text=True, timeout=30)


def toplevel(start: Path) -> Path | None:
    try:
        r = _git(start, "rev-parse", "--show-toplevel")
    except (OSError, subprocess.SubprocessError):
        return None
    return Path(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None


def _untracked_and_not_ignored(root: Path, rel: str) -> bool:
    if _git(root, "ls-files", "--", rel).stdout.strip():
        return False
    return _git(root, "check-ignore", "-q", "--", rel).returncode != 0


def candidates(root: Path) -> list[dict]:
    """[{kind, old, new, prefix_old, prefix_new}] with repo-relative POSIX paths."""
    out = []
    skills = root / ".agents" / "skills"
    if skills.is_dir():
        for d in sorted(skills.iterdir()):
            if d.is_dir() and not d.name.startswith("local-") and (d / "SKILL.md").is_file():
                rel = f".agents/skills/{d.name}"
                if _untracked_and_not_ignored(root, rel):
                    out.append({"kind": "portal", "name": d.name, "old": rel,
                                "new": f".agents/skills/local-{d.name}"})
    templates = root / "templates"
    if templates.is_dir():
        for t in sorted(templates.iterdir()):
            if not t.is_dir():
                continue
            for d in sorted(t.iterdir()):
                if d.is_dir() and not d.name.startswith("local-") and (d / "TEMPLATE.md").is_file():
                    rel = f"templates/{t.name}/{d.name}"
                    if _untracked_and_not_ignored(root, rel):
                        out.append({"kind": "template", "name": d.name, "old": rel,
                                    "new": f"templates/{t.name}/local-{d.name}"})
    return out


def rewrite_paths(text: str, moves: list[dict]) -> str:
    for m in moves:
        text = text.replace(m["old"] + "/", m["new"] + "/")
    return text


def rewrite_moved_dir(root: Path, move: dict) -> None:
    base = root / move["new"]
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            path = Path(dirpath) / fn
            try:
                text = path.read_bytes().decode("utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            new = rewrite_paths(text, [move])
            rel_in = path.relative_to(base).as_posix()
            if move["kind"] == "portal" and rel_in == "SKILL.md":
                new = _rename_frontmatter_name(new, move["name"])
            if move["kind"] == "template" and rel_in == "TEMPLATE.md":
                new = re.sub(rf"^(#[ \t]*Template:[ \t]*){re.escape(move['name'])}[ \t]*(?=\r?$)",
                             lambda mm: f"{mm.group(1)}local-{move['name']}", new, count=1, flags=re.M)
            if new != text:
                path.write_bytes(new.encode("utf-8"))


def _rename_frontmatter_name(text: str, old: str) -> str:
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return text
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            break
        m = re.match(rf"^(\s*name:\s*)['\"]?{re.escape(old)}['\"]?(\s*)$", lines[i])
        if m:
            lines[i] = f"{m.group(1)}local-{old}{m.group(2)}"
            break
    return "\n".join(lines)


class Backup:
    def __init__(self, root: Path, stamp: str):
        self.root = root
        self.dir = root / "documents" / "memory" / f"backup-{stamp}-local-migration"

    def save(self, rel: str) -> None:
        dest = self.dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.root / rel, dest)


def plan_state(root: Path, moves: list[dict]) -> list[tuple[str, str]]:
    """[(relpath, new content)] for state/.personal files that would change."""
    portal_names = {m["name"]: "local-" + m["name"] for m in moves if m["kind"] == "portal"}
    out = []
    for rel in SEEN_FILES:
        path = root / rel
        if not path.is_file() or not portal_names:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print(f"warning: {rel} is not readable JSON; left unchanged")
            continue
        seen = data.get("seen") if isinstance(data, dict) else None
        changed = False
        if isinstance(seen, dict):
            for entry in seen.values():
                if isinstance(entry, dict) and entry.get("portal") in portal_names:
                    entry["portal"] = portal_names[entry["portal"]]
                    changed = True
        if changed:
            out.append((rel, json.dumps(data, indent=2, ensure_ascii=False) + "\n"))
    state = root / PORTALS_STATE
    if state.is_file() and portal_names:
        try:
            data = json.loads(state.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        if isinstance(data, dict) and any(k in data for k in portal_names):
            renamed = {portal_names.get(k, k): v for k, v in data.items()}
            out.append((PORTALS_STATE, json.dumps(renamed, indent=2, sort_keys=True) + "\n"))
    tmoves = [m for m in moves if m["kind"] == "template"]
    if tmoves:
        for path in sorted(root.glob(PERSONAL_GLOB)):
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            new = rewrite_paths(text, tmoves)
            if new != text:
                out.append((path.relative_to(root).as_posix(), new))
    return out


def settings_hints(root: Path, moves: list[dict]) -> list[tuple[str, str]]:
    path = root / LOCAL_SETTINGS
    portal_moves = [m for m in moves if m["kind"] == "portal"]
    if not path.is_file() or not portal_moves:
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    hits = []
    try:
        data = json.loads(text)
        strings = []

        def walk(v):
            if isinstance(v, str):
                strings.append(v)
            elif isinstance(v, list):
                for x in v:
                    walk(x)
            elif isinstance(v, dict):
                for x in v.values():
                    walk(x)
        walk(data)
    except ValueError:
        strings = text.splitlines()
    for s in strings:
        new = rewrite_paths(s, portal_moves)
        if new != s:
            hits.append((s, new))
    return hits


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Move user portals/templates into the gitignored local-* namespace.")
    ap.add_argument("--repo", default=None, help="repository path (default: the repo holding this script)")
    ap.add_argument("--apply", action="store_true", help="perform the moves (default: dry run)")
    args = ap.parse_args(argv)
    start = Path(args.repo) if args.repo else Path(__file__).resolve().parent.parent
    root = toplevel(start) if start.is_dir() else None
    if root is None:
        print(f"migrate_local_extensions: not a git repository: {start}", file=sys.stderr)
        return 2
    moves = candidates(root)
    if not moves:
        print("nothing to migrate")
        return 0
    collisions = [m for m in moves if (root / m["new"]).exists()]
    if collisions:
        for m in collisions:
            print(f"collision: {m['new']} already exists (cannot move {m['old']})")
        print("Nothing changed. Rename or remove the existing local-* dir by hand, then rerun.")
        return 1
    updates = plan_state(root, moves)
    hints = settings_hints(root, moves)
    verb = "moved" if args.apply else "would move"
    if not args.apply:
        for m in moves:
            print(f"{verb} {m['old']} -> {m['new']}")
        for rel, _ in updates:
            print(f"would update {rel}")
    else:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = Backup(root, stamp)
        for rel, _ in updates:
            backup.save(rel)
        for m in moves:
            os.rename(root / m["old"], root / m["new"])
            rewrite_moved_dir(root, m)
            print(f"{verb} {m['old']} -> {m['new']}")
        for rel, content in updates:
            (root / rel).write_text(content, encoding="utf-8")
            print(f"updated {rel}")
        if updates:
            print(f"backups: {backup.dir.relative_to(root).as_posix()}/ (gitignored)")
    if hints:
        print(f"{LOCAL_SETTINGS} is never edited by this tool; update these entries yourself "
              "(/permissions):")
        for old, new in hints:
            print(f"  {old}  ->  {new}")
    if not args.apply:
        print("Dry run: nothing changed. Rerun with --apply to perform the moves.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
