---
name: hiringcafe-search
version: 1.0.0
description: >-
  Searches and looks up job postings on HiringCafe (hiring.cafe / hiringcafe.com),
  which indexes live openings directly from employer ATS career sites across the
  US, Latin America, Argentina, Europe, and worldwide remote. Use ONLY when
  invoked from the /scrape workflow, or when the user explicitly names HiringCafe
  or hiring.cafe. For a general job search ("find jobs", "search jobs", "buscar
  trabajo", "empleos") use the /scrape skill instead.
context: fork
enabled: true  # set to false to keep this portal installed but have /scrape skip it
allowed-tools: Bash(bun run .agents/skills/hiringcafe-search/cli/src/cli.ts *)
---

# HiringCafe Search Skill

Search live job listings on **HiringCafe** (`hiring.cafe` / `hiringcafe.com`), a job search engine that indexes millions of openings directly from employers' own applicant tracking systems (Greenhouse, Ashby, Lever, Workday, etc.) across global remote, Latin America, Argentina, the US, and Europe. No authentication, no API key, and **zero runtime dependencies** — it runs directly with `bun`.

## ⚠️ Personal use only

HiringCafe's Terms and Conditions (`https://hiringcafe.com/terms-and-conditions`, Section 6) permit accessing material on HiringCafe for your own personal use, and prohibit republishing, selling, reproducing, or redistributing content. **Keep volume low and do not use this tool commercially or for bulk data collection.** Run it on your own responsibility.

## When to use this skill

- Search HiringCafe for software engineering, AI engineering, Ruby on Rails, or full-stack roles globally, remotely, or in a specific country/city (e.g. `"Argentina"`, `"South America"`, `"Latin America"`, `"United States"`, `"remote"`)
- Filter by workplace arrangement (`remote`, `hybrid`, `onsite`), posting recency (`--jobage`), seniority, employment type, or published minimum salary (`--min-salary`)
- Retrieve the full job description, structured requirements, compensation breakdown, and direct employer ATS application URL (`applyUrl`) for any HiringCafe job ID or URL

## Commands

### Search job listings

```bash
bun run .agents/skills/hiringcafe-search/cli/src/cli.ts search -q "<keywords>" [flags]
```

Key flags:
- `--query <text>` / `-q <text>` — **required.** Job title, skill, or keywords (e.g. `"Ruby on Rails"`, `"Software Engineer"`, `"AI Engineer"`, `"Fullstack Ruby"`).
- `--location <text>` / `-l <text>` — city, state, country, or region (e.g. `"Argentina"`, `"South America"`, `"Latin America"`, `"United States"`, `"remote"`). Omit to search globally.
- `--workplace <mode>` / `--remote [mode]` — `remote`, `hybrid`, or `onsite` (passing `--remote` with no value or `--remote true` defaults to `remote`).
- `--jobage <days>` — only postings published within the last N calendar days (e.g. `1`, `7`, `14`, `30`).
- `--employment-type <type>` — `full-time`, `part-time`, `contract`, or `internship`.
- `--seniority <level>` — `no-experience`, `entry`, `mid`, or `senior`.
- `--role-type <type>` — `ic` (`Individual Contributor`) or `manager` (`People Manager`).
- `--min-salary <amount>` — minimum salary (in USD/year by default, or in the unit set by `--salary-frequency`).
- `--salary-frequency <freq>` — `yearly` (default), `monthly`, `weekly`, `daily`, or `hourly`.
- `--posted-salary-only` — only return postings where the employer published a transparent salary range.
- `--max-per-company <n>` — maximum jobs returned from a single employer (`1`–`5`, default `3`).
- `--page <n>` — 1-indexed page number (default `1`).
- `--limit <n>` / `-n <n>` — cap total results emitted (client-side, up to 25 per query).
- `--format json|table|plain` — default `json`.

### Fetch full job detail

```bash
bun run .agents/skills/hiringcafe-search/cli/src/cli.ts detail <id|url> [--format json|plain]
```

`id` is the 16-character HiringCafe requisition ID from `search` results (e.g. `128a54ilqcj0qf9a`), a full slug (`senior-ruby-on-rails-engineer-assuresoft-south-america-128a54ilqcj0qf9a`), or a `https://hiringcafe.com/job/...` / `https://hiring.cafe/job/...` URL. Returns the full description, direct employer ATS apply URL (`applyUrl`), compensation, workplace countries/continents, technical tools, language requirements, and active status.

## Usage examples

```bash
# Remote Ruby on Rails roles posted in the last 14 days
bun run .agents/skills/hiringcafe-search/cli/src/cli.ts search -q "Ruby on Rails" --workplace remote --jobage 14 --format table

# Remote roles in South America / Latin America for Fullstack Ruby
bun run .agents/skills/hiringcafe-search/cli/src/cli.ts search -q "Fullstack Ruby" -l "South America" --workplace remote --format table

# Software Engineer openings in Argentina (Buenos Aires / remote)
bun run .agents/skills/hiringcafe-search/cli/src/cli.ts search -q "Software Engineer" -l "Argentina" --jobage 14 --format table

# Remote AI Engineer roles paying at least USD $54,000/year ($4,500/month)
bun run .agents/skills/hiringcafe-search/cli/src/cli.ts search -q "AI Engineer" --workplace remote --min-salary 54000 --format table

# Full details and direct ATS apply link for a specific posting
bun run .agents/skills/hiringcafe-search/cli/src/cli.ts detail 128a54ilqcj0qf9a --format plain
```

## Output formats

| Format | Best for |
|--------|----------|
| `json` | Default — programmatic use by `/scrape`, passing IDs to `detail` |
| `table` | Quick human-readable scanning |
| `plain` | Reading a single job's full detail (`detail` command) |

All errors are written to **stderr** as `{ "error": "...", "code": "..." }` and the process exits with code `1`.

## Notes

- **Canonical domain:** `https://hiring.cafe` permanently redirects (`308`) to `https://hiringcafe.com`.
- **Search endpoint:** Uses HiringCafe's official public JSON-RPC 2.0 MCP endpoint (`POST https://hiringcafe.com/api/mcp`, tool `search_jobs`), which returns up to 25 structured job matches per query without authentication.
- **Detail endpoint:** Fetches `GET https://hiringcafe.com/job/<id>` (explicitly `Allow: /job/` in `robots.txt`) and reads `__NEXT_DATA__.props.pageProps.job` for the full HTML description, structured `v5_processed_job_data`, and the direct employer ATS `apply_url` (with automatic fallback to `POST https://hiringcafe.com/api/mcp` `get_job_details`).
- **Runtime note (`bun` vs `curl`):** Cloudflare's bot filter on `hiringcafe.com` challenges `curl`'s default OpenSSL TLS fingerprint on HTML routes, whereas `bun`'s native `fetch` (BoringSSL TLS stack) with the honest `Mozilla/5.0 (compatible; hiringcafe-cli/1.0)` User-Agent succeeds directly with zero external dependencies.
