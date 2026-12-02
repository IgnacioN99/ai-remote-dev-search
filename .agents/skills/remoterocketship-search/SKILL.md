---
name: remoterocketship-search
version: 1.0.0
description: >-
  Searches and looks up remote tech job postings on Remote Rocketship
  (remoterocketship.com), a global remote-only board with per-country filters
  (e.g. Argentina, Latin America, Worldwide). Use ONLY when invoked from the
  /scrape workflow, or when the user explicitly names Remote Rocketship. For a
  general job search ("find jobs", "search jobs") use the /scrape skill instead.
context: fork
enabled: true  # set to false to keep this portal installed but have /scrape skip it
allowed-tools: Bash(bun run .agents/skills/remoterocketship-search/cli/src/cli.ts *)
---

# Remote Rocketship Search Skill

Search live job listings from **Remote Rocketship** (https://www.remoterocketship.com):
a global, English-language, **remote-only** board that aggregates postings straight
from company careers pages (Greenhouse, Ashby, Lever...). Its location filter
distinguishes *Argentina*, *Latin America*, *Worldwide* and country-restricted
roles, which makes it useful for finding employers that actually hire contractors
in Argentina. No authentication, no API key, **zero runtime dependencies** — just `bun`.

## ⚠️ Personal use only

`robots.txt` permits the listing and job pages used here (it disallows `/api`,
accounts and similar, which this CLI never touches), but this reads public pages,
so **keep volume low** and do not use it commercially or for bulk data collection.

## When to use this skill

- Find remote roles by topic/skill, filtered to a region such as Argentina or Worldwide
- Spot employers that post **Argentina-specific contractor roles** (e.g. via Deel)
- Read the full description, requirements and benefits of a specific listing

## Commands

### Search

```bash
bun run .agents/skills/remoterocketship-search/cli/src/cli.ts search --query "<topic>" [flags]
```

Key flags:
- `--query <text>` / `-q <text>` — **required.** A topic or skill. Topics the portal knows
  (`ruby on rails`, `ruby`, `backend engineer`, `software engineer`...) map to its topic pages.
  Anything else falls back to the broad `software-engineer` page filtered by keyword
  (the longest word goes to the portal; every word must then appear in the title, stack or company).
- `--location <text>` / `-l <text>` — region filter: `Argentina`, `Worldwide`, `"Latin America"`, `Europe`, `Brazil`...
- `--jobage <days>` — keep jobs first seen within N days (client-side; `date` is when Remote Rocketship first saw the job).
- `--page <n>` — accepted for contract compatibility, but **only page 1 has results**: the portal
  paginates via a private `/api` that robots.txt disallows. Use `--location` and more specific topics to narrow instead.
- `--limit <n>` / `-n <n>` — cap results emitted (a page holds at most 20).
- `--format json|table|plain` — default `json`.

### Detail

```bash
bun run .agents/skills/remoterocketship-search/cli/src/cli.ts detail <company/job-slug|url> [--format json|plain]
```

`id` is the `company/job-slug` value from `search` results (e.g.
`greenhouse-software/software-engineer-contract-argentina-remote`); a full job URL
(with or without a `/us/`, `/ca/`, `/gb/` prefix) also works. Returns description,
requirements, benefits, seniority, stack, salary (when published), `isActive`, and the
original apply link (`applyUrl`).

## Examples

```bash
# Rails roles that accept Argentina
bun run .agents/skills/remoterocketship-search/cli/src/cli.ts search -q "ruby on rails" -l Argentina --format table

# Worldwide-remote backend roles first seen in the last two weeks
bun run .agents/skills/remoterocketship-search/cli/src/cli.ts search -q "backend engineer" -l Worldwide --jobage 14 --limit 10 --format json

# Latin-America Ruby roles
bun run .agents/skills/remoterocketship-search/cli/src/cli.ts search -q "ruby" -l "Latin America" --format table

# Full description of one listing
bun run .agents/skills/remoterocketship-search/cli/src/cli.ts detail greenhouse-software/software-engineer-contract-argentina-remote --format plain
```

## Output formats

| Format | Description |
|--------|-------------|
| `json` | `{ "meta": { count, page, total }, "results": [...] }`; each result has `id`, `title`, `company`, `location`, `date`, `url`, plus `employmentType`, `locationType`, `salary`, `techStack`, `applyUrl` |
| `table` | `id` then title/company/location/date |
| `plain` | Readable block per job |

## Notes

- `location` is the portal's region label (`Argentina`, `Latin America`, `Worldwide`, `Brazil`,
  `North America`...). `Worldwide` is the portal's tag, not a guarantee the employer contracts
  in every country — check the description.
- Many roles are **contractor engagements through a contractor of record** (`employmentType: contract`):
  read the benefits before treating them as formal employment.
- `salary` is only set when the posting publishes a range; `null` otherwise.
- Postings with `isActive: false` (deleted or past `validUntilDate`) should be treated as closed.
- Parsing anchors and quirks live in `url-reference.md`.
