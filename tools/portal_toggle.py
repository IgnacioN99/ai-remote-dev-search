#!/usr/bin/env python3
"""Portal on/off, stored per user in the gitignored .agents/state/portals.json.

    python3 tools/portal_toggle.py list [--json]          # every installed portal and its state
    python3 tools/portal_toggle.py get <portal>           # prints true|false
    python3 tools/portal_toggle.py set <portal> true|false
    python3 tools/portal_toggle.py clear [<portal>]       # drop one override, or all of them
    python3 tools/portal_toggle.py migrate                # one-time: move tracked toggles here

A portal is any `.agents/skills/<name>/cli/src/cli.ts` (filesystem scan, so the gitignored
`local-*` portals made by /add-portal are included). Its shipped default is the `enabled:` value
in the first `---` frontmatter block of `<name>/SKILL.md` (missing key or frontmatter: true).
The effective state is the override in portals.json when present, else that default.

This tool is the only writer of portals.json, and it never writes a tracked file - except
`migrate`, which restores a tracked portal SKILL.md to HEAD after moving a hand-edited
`enabled:` value into the override. There is deliberately no --repo option: the root is always
the repository holding this script, so the output path is fixed. Stdlib only, no network.

Exit codes: 0 ok; 1 `migrate` left files with other changes untouched; 2 usage error
(unknown portal, bad value).
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / ".agents" / "skills"
STATE = ROOT / ".agents" / "state" / "portals.json"
STATE_REL = ".agents/state/portals.json"
ENABLED_LINE = re.compile(r"^\s*enabled:\s*(true|false)\s*(#.*)?$", re.IGNORECASE)
TRACKED_SKILL = re.compile(r"^\.agents/skills/([^/]+)/SKILL\.md$")


def frontmatter_enabled(text: str) -> bool:
    """`enabled:` from the first `---` block; missing key, frontmatter or bad value -> True."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return True
    for line in lines[1:]:
        if line.strip() == "---":
            break
        m = ENABLED_LINE.match(line)
        if m:
            return m.group(1).lower() == "true"
    return True


def discover() -> dict[str, bool]:
    """{portal name: shipped default}, from the filesystem (gitignore is not consulted)."""
    out: dict[str, bool] = {}
    if not SKILLS.is_dir():
        return out
    with os.scandir(SKILLS) as it:
        for entry in it:
            if not entry.is_dir() or not (Path(entry.path) / "cli" / "src" / "cli.ts").is_file():
                continue
            try:
                text = (Path(entry.path) / "SKILL.md").read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                text = ""
            out[entry.name] = frontmatter_enabled(text)
    return dict(sorted(out.items()))


def load_overrides() -> dict[str, bool]:
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, bool)}


def save_overrides(data: dict[str, bool]) -> None:
    if not data:
        if STATE.exists():
            STATE.unlink()
        return
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def parse_bool(value: str) -> bool | None:
    v = value.strip().lower()
    return {"true": True, "false": False}.get(v)


def cmd_list(as_json: bool) -> int:
    overrides = load_overrides()
    rows = []
    for name, default in discover().items():
        override = overrides.get(name)
        rows.append({"name": name, "default": default, "override": override,
                     "enabled": default if override is None else override})
    if as_json:
        print(json.dumps({"portals": rows}, indent=2))
    else:
        for r in rows:
            state = "enabled" if r["enabled"] else "disabled"
            source = "default" if r["override"] is None else "override"
            print(f"{r['name']}\t{state}\t{source}")
    return 0


def _unknown(name: str) -> int:
    print(f"portal_toggle: unknown portal {name!r} (no .agents/skills/{name}/cli/src/cli.ts); "
          "see `python3 tools/portal_toggle.py list`", file=sys.stderr)
    return 2


def cmd_get(name: str) -> int:
    portals = discover()
    if name not in portals:
        return _unknown(name)
    override = load_overrides().get(name)
    print("true" if (portals[name] if override is None else override) else "false")
    return 0


def cmd_set(name: str, value: str) -> int:
    flag = parse_bool(value)
    if flag is None:
        print(f"portal_toggle: value must be true or false, got {value!r}", file=sys.stderr)
        return 2
    if name not in discover():
        return _unknown(name)
    data = load_overrides()
    data[name] = flag
    save_overrides(data)
    print(f"{name}: {'enabled' if flag else 'disabled'} (override in {STATE_REL})")
    return 0


def cmd_clear(name: str | None) -> int:
    if name is None:
        if STATE.exists():
            STATE.unlink()
        print(f"cleared all portal overrides ({STATE_REL})")
        return 0
    data = load_overrides()
    if name in data:
        del data[name]
        save_overrides(data)
    print(f"{name}: override cleared (shipped default applies)")
    return 0


def _git(args: list[str], text: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(ROOT), capture_output=True, text=text, timeout=30)


def cmd_migrate() -> int:
    """Move hand-edited `enabled:` lines in tracked portal SKILL.md files into the override."""
    r = _git(["ls-files", "-z", "--", ".agents/skills"])
    if r.returncode != 0:
        print(f"portal_toggle: git ls-files failed: {r.stderr.strip()}", file=sys.stderr)
        return 2
    tracked = sorted(p for p in r.stdout.split("\0") if TRACKED_SKILL.match(p))
    data = load_overrides()
    moved, left = 0, []
    for rel in tracked:
        head = _git(["show", f"HEAD:{rel}"], text=False)
        if head.returncode != 0:
            continue
        path = ROOT / rel
        try:
            current = path.read_bytes()
        except OSError:
            left.append(rel)
            continue
        if current == head.stdout:
            continue
        try:
            old_text, new_text = head.stdout.decode("utf-8"), current.decode("utf-8")
        except UnicodeDecodeError:
            left.append(rel)
            continue
        delta = [d[2:] for d in difflib.ndiff(old_text.splitlines(), new_text.splitlines())
                 if d[:2] in ("- ", "+ ")]
        if not delta:
            continue  # line endings only (core.autocrlf): nothing to move
        if not all(ENABLED_LINE.match(line) for line in delta):
            left.append(rel)
            continue
        name = TRACKED_SKILL.match(rel).group(1)
        value = frontmatter_enabled(new_text)
        data[name] = value
        save_overrides(data)
        path.write_bytes(head.stdout)
        moved += 1
        print(f"moved {rel}: enabled: {'true' if value else 'false'} -> {STATE_REL} "
              f"({name}); {rel} restored to HEAD")
    for rel in left:
        print(f"left untouched (changes other than the enabled: line): {rel}")
    if not moved and not left:
        print("nothing to migrate: no tracked portal SKILL.md has a local enabled: edit")
    return 1 if left else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Portal on/off in the gitignored .agents/state/portals.json.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_list = sub.add_parser("list", help="list installed portals and their effective state")
    p_list.add_argument("--json", action="store_true")
    sub.add_parser("get", help="print true|false").add_argument("portal")
    p_set = sub.add_parser("set", help="store an override")
    p_set.add_argument("portal")
    p_set.add_argument("value")
    sub.add_parser("clear", help="drop one override, or all").add_argument("portal", nargs="?")
    sub.add_parser("migrate", help="move tracked enabled: edits into the override (one-time)")
    args = ap.parse_args(argv)
    if args.cmd == "list":
        return cmd_list(args.json)
    if args.cmd == "get":
        return cmd_get(args.portal)
    if args.cmd == "set":
        return cmd_set(args.portal, args.value)
    if args.cmd == "clear":
        return cmd_clear(args.portal)
    return cmd_migrate()


if __name__ == "__main__":
    sys.exit(main())
