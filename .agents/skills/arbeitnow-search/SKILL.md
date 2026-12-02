---
name: arbeitnow-search
version: 1.0.0
description: >-
  Searches and looks up job postings on Arbeitnow (arbeitnow.com), a job board for
  Germany and the DACH region with many English-language, remote and visa-sponsorship
  postings (Stellenangebote, Jobsuche Deutschland). Use ONLY when invoked from the
  /scrape workflow, or when the user explicitly names Arbeitnow. For a general job
  search ("find jobs", "search jobs") use the /scrape skill instead.
context: fork
enabled: true  # set to false to keep this portal installed but have /scrape skip it
allowed-tools: Bash(bun run .agents/skills/arbeitnow-search/cli/src/cli.ts *)
---

# Arbeitnow Search Skill

Search live job listings from Arbeitnow's free public job-board API
(`https://www.arbeitnow.com/api/job-board-api`). No authentication, no API key, and
**zero runtime dependencies** — it runs with just `bun`.

Market: Germany / DACH. Postings are mostly German or English; many are remote or flag
visa sponsorship, which makes the board useful for candidates relocating to Germany.

## Terms

`robots.txt` allows all paths and the API is documented as free and public. Its terms ask
clients **not to abuse it** and to link back to Arbeitnow, so keep volume low: a search
scans 3 API pages (3 requests) by default, and `detail` scans at most 15. Personal use.

## Commands

### Search job listings

```bash
bun run .agents/skills/arbeitnow-search/cli/src/cli.ts search [flags]
```

| Flag | Meaning |
|------|---------|
| `--query`, `-q <text>` | Keywords; every word must appear in title/company/tags/location/description (client-side) |
| `--location`, `-l <text>` | Location substring filter, e.g. `Berlin` (client-side; postings often say `Berlin / Remote`) |
| `--jobage <days>` | Only postings created within the last N days (client-side) |
| `--remote` | Only postings flagged remote |
| `--visa-sponsorship` | Only postings flagged with visa sponsorship (server-side filter) |
| `--page <n>` | 1-indexed API page to start from (300 postings per page, newest first). Default 1 |
| `--scan <n>` | API pages scanned per search from `--page` (1-5). Default 3 |
| `--limit`, `-n <n>` | Cap results emitted |
| `--format json\|table\|plain` | Default `json` |

The API has **no server-side keyword search**, so filtering is done on the newest
`scan x 300` postings. A rare keyword may need `--scan 5` or `--page 6`.

### Fetch full job detail

```bash
bun run .agents/skills/arbeitnow-search/cli/src/cli.ts detail <id|url> [--format json|plain]
```

`id` is the slug from `search` results (the numeric suffix alone also works), or the full
job URL. The API has no single-job endpoint, so detail scans the newest 15 pages; an
expired posting returns `NOT_FOUND`.

## Usage examples

```bash
# Python roles anywhere in the newest ~900 postings
bun run .agents/skills/arbeitnow-search/cli/src/cli.ts search -q "python" --format table

# Data engineers in Berlin posted in the last 2 weeks
bun run .agents/skills/arbeitnow-search/cli/src/cli.ts search -q "data engineer" -l "Berlin" --jobage 14 --format table

# Remote software roles that sponsor visas
bun run .agents/skills/arbeitnow-search/cli/src/cli.ts search -q "software engineer" --remote --visa-sponsorship --limit 10

# Munich, deeper scan
bun run .agents/skills/arbeitnow-search/cli/src/cli.ts search -q "backend" -l "München" --scan 5 --format table

# Full description of one posting
bun run .agents/skills/arbeitnow-search/cli/src/cli.ts detail it-systemadministrator-microsoft-365-stuttgart-376745 --format plain
```

## Output formats

| Format | Best for |
|--------|----------|
| `json` | Default — `{ "meta": { count, page, last_page_scanned, scanned, has_more }, "results": [...] }` for `/scrape` and `/rank` |
| `table` | Quick human-readable summary |
| `plain` | Inspecting postings / a single job's full description |

Each result: `id` (slug), `site`, `title`, `company`, `location`, `remote`, `type`, `url`,
`apply_url`, `date`, `tags`, `description` (plain text). Missing values are `null`.

All errors are written to **stderr** as `{ "error": "...", "code": "..." }` and exit with code `1`.

## Notes

- `location` is free text and sometimes `null` (remote-only postings); combine `--remote` with `-q` instead of `-l` for those.
- `type` mixes German/English labels (e.g. `Unbefristeter arbeitsvertrag, berufserfahren`).
- Descriptions end with Arbeitnow's own "Find Jobs in Germany on Arbeitnow" backlink line.
- Some postings ship their HTML escaped; the CLI normalizes both forms.
- Apply happens on the Arbeitnow posting page (`apply_url` = `url`).
