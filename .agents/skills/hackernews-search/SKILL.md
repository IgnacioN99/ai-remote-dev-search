---
name: hackernews-search
version: 1.0.0
description: >-
  Searches the monthly Hacker News "Ask HN: Who is hiring?" threads (news.ycombinator.com),
  where companies post their own job ads, via the public Algolia API. Flags ads that
  restrict applicants (US only, EU only) and extracts published salary. Use ONLY when
  invoked from the /scrape workflow, or when the user explicitly names Hacker News,
  "HN" or "Who is hiring". For a general job search ("find jobs") use the /scrape skill.
context: fork
enabled: true  # set to false to keep this portal installed but have /scrape skip it
allowed-tools: Bash(bun run .agents/skills/hackernews-search/cli/src/cli.ts *)
---

# Hacker News "Who is hiring?" Search Skill

Searches the monthly **Ask HN: Who is hiring?** threads. Every top-level comment is a job ad posted
directly by the company (founders, engineering managers): no recruiters, no job-board middlemen,
and many state a salary range. English-language, mostly US/EU startups. No authentication, no API
key, **zero runtime dependencies**: just `bun`.

Data comes from the public Hacker News Algolia API (`hn.algolia.com/api/v1`), not by scraping
news.ycombinator.com, so the site's 30-second crawl-delay does not apply. Keep volume reasonable anyway
(a search reads 1-3 threads, about 2 API calls per thread).

## Commands

```bash
bun run .agents/skills/hackernews-search/cli/src/cli.ts search -q "<words>" [flags]
bun run .agents/skills/hackernews-search/cli/src/cli.ts detail <comment-id | item-url> [--format json|plain]
```

| Flag | Meaning |
|------|---------|
| `--query, -q` | Required. Every word must appear in the ad (whole words) |
| `--location, -l` | Word that must appear in the ad's first lines (e.g. `argentina`, `europe`) |
| `--jobage <days>` | Keep ads posted within N days; also widens how many threads are read |
| `--months <n>` | How many monthly threads to read (default 2) |
| `--remote` | Only ads whose header says REMOTE |
| `--open-only` | Drop ads that restrict applicants (US only, US/Canada, EU/UK only, US work authorization) unless they also say worldwide / LATAM / Argentina |
| `--min-salary <usd>` | Drop ads whose published annual salary floor is below this (ads with no stated salary are kept) |
| `--page`, `--limit` | 20 ads per page; client-side cap |
| `--format` | `json` (default), `table`, `plain` |

## Examples

```bash
# Remote Rails ads that don't exclude Argentina, last two threads
bun run .agents/skills/hackernews-search/cli/src/cli.ts search -q rails --remote --open-only --format table
# Ruby ads with a published salary of at least USD 7,000/month (84,000/yr) in the last 60 days
bun run .agents/skills/hackernews-search/cli/src/cli.ts search -q ruby --min-salary 84000 --jobage 60 --months 3 --format table
# Ads that explicitly welcome Latin America
bun run .agents/skills/hackernews-search/cli/src/cli.ts search -q engineer -l "latin america" --remote --format table
# Full text of one ad
bun run .agents/skills/hackernews-search/cli/src/cli.ts detail 50342697 --format plain
```

## Output

JSON `{ meta: { count, page, total, threads, adsScanned }, results: [...] }`. Each result has `id`
(the comment id), `title`, `company`, `location`, `date`, `url`, `remote`, `restriction` (e.g.
`"US only"` or null), `intlHint` (ad mentions worldwide/LATAM/Argentina), `salary` (as written), `thread`,
and a `snippet`. `detail` returns the full ad text.

## Notes

- Ads are free text; company/title/location/salary are best-effort heuristics over the first line
  (`Company | Role | Location | ...`). Always read the ad (`detail`) before relying on them.
- `restriction` only reflects what the first ~1,200 characters say. An ad with no restriction text may
  still require US residency or timezone overlap; `--open-only` reduces noise but does not prove eligibility.
- Pay "local average + X%" (some ads) means local-market pay for non-US hires, not the US range shown.
- Reply comments and job-seeker posts are ignored. New threads appear on the first days of each month.
- The `date` is the comment's posting time, so `--jobage` works as for other portals.
