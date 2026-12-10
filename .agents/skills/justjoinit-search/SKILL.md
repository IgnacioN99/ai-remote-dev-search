---
name: justjoinit-search
version: 1.0.0
description: >-
  Searches and looks up IT job offers on Just Join IT (justjoin.it), the largest Polish
  IT job board, with many remote and B2B-contract roles that publish salary ranges
  (oferty pracy IT, praca zdalna). Use ONLY when invoked from the /scrape workflow, or
  when the user explicitly names Just Join IT or justjoin.it. For a general job search
  ("find jobs", "search jobs") use the /scrape skill instead.
context: fork
enabled: true  # set to false to keep this portal installed but have /scrape skip it
allowed-tools: Bash(bun run .agents/skills/justjoinit-search/cli/src/cli.ts *)
---

# Just Join IT Search Skill

Search live IT job offers on **Just Join IT** (https://justjoin.it), the main job board for the
Polish tech market. Offers are mostly in English, many are **fully remote** and on **B2B
contracts**, and most publish a **salary range** (hourly, daily or monthly; PLN, EUR or USD).
It reads the site's public, server-rendered offer pages: no authentication, no API key,
**zero runtime dependencies**: just `bun`.

## ⚠️ Personal use only

`robots.txt` allows the `/job-offers` and `/job-offer` pages used here and disallows `/api/`
(the site's private JSON API, which this skill never calls). The terms page is itself
disallowed for crawlers, so it was not machine-checked. Treat this as **personal use only**:
keep volume to a few requests per run (one page per search, a handful of `detail` calls),
no commercial use or bulk data collection. Run it on your own responsibility.

Remote offers are usually **Poland-based remote** (B2B with a Polish entity, or applicants
in Poland/EU): `detail` reports `applicant_location` when the employer sets it. Check it
before applying from outside the EU.

## Commands

### Search

```bash
bun run .agents/skills/justjoinit-search/cli/src/cli.ts search [flags]
```

| Flag | Meaning |
|------|---------|
| `--query`, `-q <text>` | Keyword: title, company, skill. Server-side |
| `--location`, `-l <city>` | Polish city (`warszawa`, `"Kraków"`, `wroclaw`, `gdansk`...). Default: all locations |
| `--category <slug>` | Tech category: `ruby`, `python`, `javascript`, `java`, `go`, `php`, `net`, `devops`, `data`, `ai`, `mobile`, `testing`, `security`, `pm`, `ux`... |
| `--remote` | Only fully remote offers (same as `--workplace remote`) |
| `--workplace <w>` | `remote`, `hybrid`, `office` |
| `--with-salary` | Only offers that publish a salary |
| `--experience <lvl>` | `intern`, `junior`, `mid`, `senior`, `expert`, `manager`, `c-level` |
| `--employment-type <t>` | `b2b`, `permanent`, `mandate-contract`, `specific-task-contract`, `internship` |
| `--jobage <days>` | Only offers published within N days (server bucket 1/7/14/30 days, then an exact client-side filter) |
| `--page <n>` | 1-indexed page, 50 offers per page, newest first. Past the last page: empty results |
| `--limit`, `-n <n>` | Cap results emitted |
| `--format json\|table\|plain` | Default `json` |

All filters except the exact `--jobage` cut are applied by the site. An unknown `--location`
or `--category` exits 1 (`SEARCH_FAILED`) instead of silently returning everything.

### Detail

```bash
bun run .agents/skills/justjoinit-search/cli/src/cli.ts detail <slug|url> [--format json|plain]
```

`slug` is the `id` from `search` results; the full `https://justjoin.it/job-offer/...` URL also works.

## Usage examples

```bash
# Remote Ruby on Rails offers, newest first
bun run .agents/skills/justjoinit-search/cli/src/cli.ts search -q "ruby on rails" --remote --format table

# Remote Python B2B offers with a published salary, last 7 days
bun run .agents/skills/justjoinit-search/cli/src/cli.ts search --category python --remote --employment-type b2b --with-salary --jobage 7

# Senior React roles in Kraków
bun run .agents/skills/justjoinit-search/cli/src/cli.ts search -q react -l "Kraków" --experience senior --format table

# Next page of remote JavaScript offers
bun run .agents/skills/justjoinit-search/cli/src/cli.ts search --category javascript --remote --page 2 --format table

# Full description of one offer
bun run .agents/skills/justjoinit-search/cli/src/cli.ts detail momentum-senior-ruby-on-rails-developer-wroclaw-ruby-460c5d0f --format plain
```

## Output formats

| Format | Best for |
|--------|----------|
| `json` | Default: `{ "meta": { count, page, total, has_more }, "results": [...] }` for `/scrape` and `/rank` |
| `table` | Quick human-readable summary |
| `plain` | Reading offers or a single offer's full description |

Each search result: `id` (slug), `site`, `title`, `company`, `location` (main city),
`locations` (every city of a multi-city offer), `remote`, `workplace_type`, `working_time`,
`experience`, `salary` (list of `{ type, from, to, currency, unit, gross }`, one per contract
type, in the employer's own currency), `salary_text` (e.g. `15000-20000 PLN/month (b2b)`),
`skills`, `date`, `expires`, `url`, `apply_url` (external apply link, else `null`).
`detail` returns `title`, `company`, `location(s)`, `remote`, `employment_type`,
`applicant_location`, `salary`, `salary_text`, `date`, `expires`, `url` and `description`
(plain text). Missing values are `null` (lists are empty).

All errors are written to **stderr** as `{ "error": "...", "code": "..." }` and exit with code `1`.

## Notes

- `meta.total` is the site's own count, which counts a multi-city offer once per city, so it can exceed the offers you can page through.
- The same role is often posted once per category (Housecall Pro posts one slug per stack); dedupe by title + company if needed.
- `salary` holds only the employer's original currency; the site's PLN/EUR/USD conversions are dropped. `gross: false` on B2B means net of VAT.
- `date` is the offer's last publication date (`lastPublishedAt`, equal to the offer page's `datePosted`); the listing's `publishedAt` is a promotion bump that can be in the future, so it is not used.
