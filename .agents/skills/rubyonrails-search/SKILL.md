---
name: rubyonrails-search
version: 1.0.0
description: >-
  Searches and looks up Ruby on Rails job postings on the official Rails Job Board
  (jobs.rubyonrails.org), a small global, English-language board of mostly remote Rails
  roles with published salaries. Use ONLY when invoked from the /scrape workflow, or when
  the user explicitly names the Rails Job Board or jobs.rubyonrails.org. For a general job
  search ("find jobs", "search jobs") use the /scrape skill instead.
context: fork
enabled: true  # set to false to keep this portal installed but have /scrape skip it
allowed-tools: Bash(bun run .agents/skills/rubyonrails-search/cli/src/cli.ts *)
---

# Rails Job Board Search Skill

Search live job listings from the **Rails Job Board** (https://jobs.rubyonrails.org), the
job board linked from rubyonrails.org. Every posting is a Ruby on Rails role; most are remote,
and many publish a salary and the regions a remote hire may live in (for example
"Latin America" or "United States, Canada, Mexico"). It reads the board's own public JSON
feed: no authentication, no API key, **zero runtime dependencies**: just `bun`.

The board is small (about 10 active postings at a time), so one search returns every
active job that matches. Run it with no `--query` to see the whole board.

## Terms

`robots.txt` allows every path and the JSON feed is linked from the site. This is a small
community board: keep volume low (one request per search, one per `detail`), personal use.

## Commands

### Search

```bash
bun run .agents/skills/rubyonrails-search/cli/src/cli.ts search [flags]
```

| Flag | Meaning |
|------|---------|
| `--query`, `-q <text>` | Keywords matched by the board (title, company, description, location). Server-side |
| `--remote` | Only fully remote jobs (hybrid and onsite dropped). Client-side |
| `--location`, `-l <text>` | Location substring, e.g. `"Latin America"`, `Europe`. Client-side |
| `--jobage <days>` | Only jobs posted within the last N days. Client-side |
| `--type <t>` | `full-time`, `part-time`, `contract`, `freelance`, `internship`. Server-side |
| `--level <l>` | `senior`, `mid`, `junior`. Server-side |
| `--page <n>` | Accepted for the portal contract; the feed holds every active job, so only page 1 has results |
| `--limit`, `-n <n>` | Cap results emitted |
| `--format json\|table\|plain` | Default `json` |

### Detail

```bash
bun run .agents/skills/rubyonrails-search/cli/src/cli.ts detail <id|url> [--format json|plain]
```

`id` is the numeric id from `search` (the `<id>-<slug>` form and the full job URL also work).

## Usage examples

```bash
# The whole board, newest first
bun run .agents/skills/rubyonrails-search/cli/src/cli.ts search --format table

# Remote roles open to Latin America
bun run .agents/skills/rubyonrails-search/cli/src/cli.ts search -q "latin america" --remote --format table

# Mid-level roles posted in the last 30 days
bun run .agents/skills/rubyonrails-search/cli/src/cli.ts search --level mid --jobage 30

# Contract work only
bun run .agents/skills/rubyonrails-search/cli/src/cli.ts search --type contract --format table

# Full description of one posting
bun run .agents/skills/rubyonrails-search/cli/src/cli.ts detail 44709 --format plain
```

## Output formats

| Format | Best for |
|--------|----------|
| `json` | Default: `{ "meta": { count, page, total, has_more }, "results": [...] }` for `/scrape` and `/rank` |
| `table` | Quick human-readable summary |
| `plain` | Reading postings or a single job's full description |

Each search result: `id`, `site`, `title`, `company`, `location`, `remote`, `arrangement`
(`remote`/`hybrid`/`onsite`), `type`, `level`, `salary`, `salary_currency`, `salary_period`,
`date`, `url`, `apply_url`, `company_website`. `detail` adds `apply_email` and `description`
(plain text). Missing values are `null`. `meta.total` counts the jobs the board matched before
the client-side filters.

All errors are written to **stderr** as `{ "error": "...", "code": "..." }` and exit with code `1`.

## Notes

- `salary` is the employer's free text (`"$150,000-$225,000"`, `"58000"`, `"$60K - $300K/year + equity"`),
  passed through as written. `salary_period` is unreliable (the board defaults it to `monthly` even for yearly
  figures): read the number, not the period.
- `location` says where a remote hire may live, not where the office is. Check it before applying from outside the US.
- Some postings apply by e-mail (`apply_email`) instead of a URL.
