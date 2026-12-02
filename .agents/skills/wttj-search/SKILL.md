---
name: wttj-search
version: 1.0.0
description: >
  Searches Welcome to the Jungle (WTTJ, formerly Otta; welcometothejungle.com), a
  worldwide startup/scale-up and tech job board strong in France and Europe, via
  its public JSON API. Used ONLY when invoked from the /scrape workflow or when the
  user explicitly names Welcome to the Jungle, WTTJ or Otta. Generic phrases like
  "find jobs" must route to /scrape, not to this skill.
context: fork
allowed-tools: Bash(bun run .agents/skills/wttj-search/cli/src/cli.ts *)
---

# Welcome to the Jungle Search Skill

Searches live listings on [Welcome to the Jungle](https://www.welcometothejungle.com) through
its **public JSON API** (`api.welcometothejungle.com`). No authentication, no API key, zero
runtime dependencies - only `bun`.

## Personal use only

The API host publishes no `robots.txt`, but `www.welcometothejungle.com/robots.txt` disallows
query-string URLs, so this CLI never fetches the website's search pages, only the JSON API.
Keep volume low, no commercial or bulk collection, and run it on your own responsibility.

## Commands

### search

```bash
bun run .agents/skills/wttj-search/cli/src/cli.ts search --query "<text>" [flags]
```

| Flag | Meaning |
|------|---------|
| `--query`, `-q` | Keywords. **Required** (the API needs a `job_title`). |
| `--country`, `-c` | Comma-separated ISO codes of the job's offices (`AR,US,GB`). Client-side filter. Default worldwide. |
| `--remote` | `fulltime` (fully remote), `partial`, `punctual`, `no`, `unknown`. Client-side filter. |
| `--jobage <days>` | Posted within N days (client-side). |
| `--page <n>` | 1-indexed API page to start from (10 results per page). |
| `--limit`, `-n` | Cap on results (default 30). The CLI scans up to 15 pages to fill it. |
| `--format` | `json` (default), `table`, `plain`. |

There is no location parameter: the server ignores it, so use `--country` / `--remote`.

### detail

```bash
bun run .agents/skills/wttj-search/cli/src/cli.ts detail <org/slug|url> [--format json|plain]
```

Pass the `id` from a search result (`<org>/<slug>`) or a public WTTJ job URL. Returns the
description, contract, remote policy, experience, salary and apply link.

## Examples

```bash
bun run .agents/skills/wttj-search/cli/src/cli.ts search -q "ruby on rails" --remote fulltime --format table
bun run .agents/skills/wttj-search/cli/src/cli.ts search -q "full stack developer" -c "US,GB,DE" --jobage 14 --format table
bun run .agents/skills/wttj-search/cli/src/cli.ts search -q "react typescript" --remote fulltime -n 15 --format plain
bun run .agents/skills/wttj-search/cli/src/cli.ts search -q "backend engineer" -c AR --format table
bun run .agents/skills/wttj-search/cli/src/cli.ts detail wunder-capital/senior-backend-engineer_boulder-co_5icmz3pm --format plain
```

## Output

| Format | Best for |
|--------|----------|
| `json` | `{ "meta": { "count", "page", "lastPageScanned" }, "results": [...] }`; each result has `id`, `title`, `company`, `location`, `date`, `url` (null when missing) plus `remote`, `contractType`, `experienceMin`, `salary`. |
| `table` | Quick scanning |
| `plain` | Reading a posting (`detail`) |

Errors go to **stderr** as `{ "error": "...", "code": "..." }` with exit code 1.

## Notes

- Mostly France/Europe and US listings; few Latin America roles, so expect small result sets with `-c AR`.
- `--remote fulltime` means fully remote, but the job may still be restricted to the office's country: read the description.
- Many postings are in French. Search with English and French terms (`développeur ruby`).
- Search results carry no description; use `detail`.
- 429/5xx are retried with exponential backoff.
- Endpoint and field notes live in `url-reference.md`.
