---
name: wellfound-search
version: 1.0.0
description: >-
  Searches and looks up startup job postings on Wellfound (wellfound.com, formerly
  AngelList Talent), with published salary, equity and the regions a remote hire may
  live in. Use ONLY when invoked from the /scrape workflow, or when the user explicitly
  names Wellfound or AngelList. For a general job search ("find jobs", "search jobs")
  use the /scrape skill instead.
context: fork
enabled: true  # set to false to keep this portal installed but have /scrape skip it
allowed-tools: Bash(bun run .agents/skills/wellfound-search/cli/src/cli.ts *)
---

# Wellfound Search Skill

Search live startup job listings from **Wellfound** (https://wellfound.com). English-language,
startup-focused, and unusually transparent: most listings publish a **salary range and equity**,
and remote listings state **which regions a remote hire may live in** (for example
"Remote (Latin America)" or "Remote (United States)"), so you can tell at a glance whether
Argentina is eligible. No authentication, no API key, **zero runtime dependencies**: just `bun`.

## ⚠️ Personal use only

Wellfound's terms of use prohibit automated "scraping" of its content and robots that load the site
more than a human reasonably would. Its `robots.txt` permits the role and job pages used here
(it disallows `/search` and `?role=`-style parameters, which this skill never uses), but **keep volume
to a few requests per run** (one listing page, a handful of `detail` calls), and do not use it
commercially or for bulk data collection. Run it on your own responsibility.

## When to use this skill

- Find startup roles with a published salary range, by role (Ruby on Rails, backend, full stack...)
- Check which regions a remote role accepts before spending time on it
- Read the full description of a specific listing

## Commands

### Search

```bash
bun run .agents/skills/wellfound-search/cli/src/cli.ts search --query "<role>" [flags]
```

Key flags:
- `--query <text>` / `-q <text>` — **required.** A Wellfound role: `ruby on rails`, `backend engineer`,
  `full stack engineer`... It becomes a role slug; an unknown role exits 1 (Wellfound redirects unknown slugs).
- `--location <text>` / `-l <text>` — place filter, e.g. `"south america"`, `argentina`, `"united kingdom"`.
  Default: remote-only roles.
- `--jobage <days>` — keep jobs that went live within N days (client-side; uses the listing's go-live date).
- `--page <n>` — 1-indexed page (about 20 companies per page). Later pages drift toward adjacent roles.
- `--limit <n>` / `-n <n>` — cap results emitted.
- `--format json|table|plain` — default `json`.

### Detail

```bash
bun run .agents/skills/wellfound-search/cli/src/cli.ts detail <id-slug|url> [--format json|plain]
```

`id` is the `id` from `search` results (e.g. `3138266-senior-software-engineer-ruby-on-rails`); a
`wellfound.com/jobs/...` URL also works. Returns the full description, salary, employment type,
`applicantLocations` (who may apply), `validThrough` and `isActive`.

## Examples

```bash
# Remote Rails roles that went live in the last two weeks
bun run .agents/skills/wellfound-search/cli/src/cli.ts search -q "ruby on rails" --jobage 14 --format table

# Rails roles open to South America
bun run .agents/skills/wellfound-search/cli/src/cli.ts search -q "ruby on rails" -l "south america" --format table

# Argentina-specific
bun run .agents/skills/wellfound-search/cli/src/cli.ts search -q "ruby on rails" -l argentina --format plain

# Remote backend roles, second page
bun run .agents/skills/wellfound-search/cli/src/cli.ts search -q "backend engineer" --page 2 --limit 10

# Full posting, including who can apply
bun run .agents/skills/wellfound-search/cli/src/cli.ts detail 3138266-senior-software-engineer-ruby-on-rails --format plain
```

## Output formats

| Format | Description |
|--------|-------------|
| `json` | `{ "meta": { count, page, total, pageCount }, "results": [...] }`; each result has `id`, `title`, `company`, `location`, `date`, `url`, plus `jobType`, `compensation`, `remote`, `remoteLocations`, `companySlug`, `companySize`, `yearsExperienceMin` |
| `table` | id, then title/company/location/date/pay |
| `plain` | Readable block per job |

## Notes

- **Results are each company's highlighted jobs under the role**, so a Rails company can show an adjacent
  role (data engineer, golang) next to its Rails opening. Check the title.
- `location` for remote jobs is `Remote (<accepted regions>)`: the regions a remote hire may live in, which
  is the field to read for Argentina eligibility. On `detail`, `applicantLocations` carries the same.
- `compensation` is the listing's own text (`$70k – $80k • No equity`, currency and equity included);
  `null` when not published.
- `date` is the go-live date of the listing, and some listings are years old: use `--jobage`.
- The `detail` `location` field can pair a region with an odd country (for example "West Coast, New
  Zealand") because of how Wellfound fills the schema.org address; trust `applicantLocations` instead.
- Parsing anchors and quirks live in `url-reference.md`.
