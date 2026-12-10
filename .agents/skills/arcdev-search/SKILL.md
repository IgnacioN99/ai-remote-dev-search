---
name: arcdev-search
version: 1.0.0
description: >-
  Searches and looks up remote developer job postings on Arc (arc.dev), a global
  remote-only board mixing Arc-vetted freelance/full-time roles (with hourly or annual
  pay) and jobs aggregated from company sites, filterable by the country a hire may live
  in (e.g. Argentina). Use ONLY when invoked from the /scrape workflow, or when the user
  explicitly names Arc or arc.dev. For a general job search ("find jobs", "search jobs")
  use the /scrape skill instead.
context: fork
enabled: true  # set to false to keep this portal installed but have /scrape skip it
allowed-tools: Bash(bun run .agents/skills/arcdev-search/cli/src/cli.ts *)
---

# Arc Search Skill

Search live remote developer jobs on **Arc** (https://arc.dev). Every job is remote. A listing
mixes two kinds of postings:

- **Arc-vetted jobs** (`source: "arc"`): roles Arc recruits for itself, often freelance/contract
  with a published **hourly rate or annual salary**; the client company is usually hidden.
- **External jobs** (`source: "external"`): postings Arc aggregates from company career sites
  (Greenhouse, Lever...), with the company name and apply link but no salary.

Each job lists the countries a hire may live in, and `--country AR` keeps only jobs open to
that country. It reads the site's public, server-rendered pages: no authentication, no API key,
**zero runtime dependencies**: just `bun`.

## ⚠️ Personal use only

Arc's terms of service prohibit using "scripts, robots, or other means to access, scrape, crawl,
or spider the Platform". Its `robots.txt` allows the `/remote-jobs` pages used here, but **keep
volume to a few requests per run** (one listing page per search, a handful of `detail` calls),
and do not use it commercially or for bulk data collection. Run it on your own responsibility.

## Commands

### Search

```bash
bun run .agents/skills/arcdev-search/cli/src/cli.ts search [flags]
```

| Flag | Meaning |
|------|---------|
| `--query`, `-q <text>` | A skill or role. Tried as an Arc category first (`ruby on rails` -> `ruby-on-rails`, `rails` is an alias of it); if Arc has no such category, every word must appear in the title, company or tags of the all-jobs page (client-side) |
| `--category <slug>` | Arc category, server-side: `ruby-on-rails`, `python`, `reactjs`, `nodejs`, `typescript`, `devops`, `data-engineer`, `back-end`... Unknown slug exits 1 (`UNKNOWN_CATEGORY`). Combine with `-q` to filter further |
| `--country <ISO2>` | Only jobs open to hires in that country, e.g. `AR`, `BR`, `MX`. Server-side |
| `--job-type <t>` | `fulltime`, `permanent`, `freelance`, `contract`. Server-side |
| `--jobage <days>` | Only jobs posted within the last N days. Client-side |
| `--page <n>` | Accepted for the portal contract; Arc renders one page per listing (`?page=2` redirects to page 1), so only page 1 has results |
| `--limit`, `-n <n>` | Cap results emitted |
| `--format json\|table\|plain` | Default `json` |

There is no `--remote` flag: every Arc job is remote. A listing page holds at most about 30
Arc-vetted plus 30 external jobs, so narrow with `--category`, `--country` and `--job-type`
rather than paging.

### Detail

```bash
bun run .agents/skills/arcdev-search/cli/src/cli.ts detail <id|url> [--format json|plain]
```

`id` is the `<slug>-<key>` id from `search`; the full `arc.dev/remote-jobs/details/...` or
`arc.dev/remote-jobs/j/...` URL also works.

## Usage examples

```bash
# Ruby on Rails jobs
bun run .agents/skills/arcdev-search/cli/src/cli.ts search -q "ruby on rails" --format table

# Python jobs open to hires in Argentina, last 2 weeks
bun run .agents/skills/arcdev-search/cli/src/cli.ts search --category python --country AR --jobage 14 --format table

# Freelance roles open to Argentina (Arc-vetted roles carry hourly rates)
bun run .agents/skills/arcdev-search/cli/src/cli.ts search --country AR --job-type freelance --format table

# Senior React roles (category plus a client-side word filter)
bun run .agents/skills/arcdev-search/cli/src/cli.ts search --category reactjs -q senior --limit 10

# Full description of one job
bun run .agents/skills/arcdev-search/cli/src/cli.ts detail <id> --format plain
```

## Output formats

| Format | Best for |
|--------|----------|
| `json` | Default: `{ "meta": { count, page, category, total_external, has_more }, "results": [...] }` for `/scrape` and `/rank` |
| `table` | Quick human-readable summary |
| `plain` | Reading jobs or a single job's full description |

Each result: `id`, `site`, `source` (`arc`/`external`), `title`, `company` (`null` for most
Arc-vetted jobs), `location` (`Remote (worldwide)`, `Remote (US)`, `Remote (36 countries)`),
`countries` (ISO codes; empty means worldwide), `remote` (always `true`), `type`, `level`,
`salary` (`{ min_annual, max_annual, min_hourly, max_hourly }` in USD, or `null`), `salary_text`,
`timezone`, `overlap_hours`, `tags`, `date`, `url`. `detail` adds `apply_url` (external jobs)
and `description` (plain text). Missing values are `null`. Results are sorted newest first.

All errors are written to **stderr** as `{ "error": "...", "code": "..." }` and exit with code `1`.

## Notes

- Free text is not searchable on Arc (`?search=` is ignored), which is why `-q` is tried as a category first.
- `countries` is the eligibility list: an empty list means open worldwide. `--country` applies the same rule server-side.
- Arc-vetted jobs are applied to on Arc (an Arc account is needed to apply, not to read); external jobs carry the company's own apply link in `apply_url`.
- `meta.total_external` is Arc's count of external jobs for the listing, most of which are beyond the one rendered page.
