# wellfound-cli

CLI for searching startup job listings on **Wellfound** (https://wellfound.com),
formerly AngelList Talent: startups with published salary, equity and the regions a
remote hire may live in.

**Data source**: the public `/role/r/<role>` (remote) and `/role/l/<role>/<place>`
listing pages, and `/jobs/<id>-<slug>` job pages. Listings are parsed from the page's
embedded `__NEXT_DATA__` JSON; a job's posting comes from its schema.org `JobPosting`
JSON-LD. No authentication. robots.txt disallows `/search` and `?role=`-style
parameters, which this CLI never uses.
**Dependencies**: none (plain `bun` + `fetch`). `bun install` is optional (dev types only).

> **Personal use only.** Wellfound's terms of use prohibit automated "scraping" and
> robots that load the site more than a human reasonably would. Keep volume to a few
> requests per run and never use this commercially or for bulk collection. Run it on
> your own responsibility.

## Installation

```bash
cd .agents/skills/wellfound-search/cli
bun install   # optional — dev types only
```

## Commands

| Command | Description |
|---------|-------------|
| `search` | List jobs for a role (`--query` required) |
| `detail` | Full description, salary and who can apply for one job |

See `../SKILL.md` for flags and examples, `../url-reference.md` for the page structure.

## Tests

```bash
bun run typecheck
bun run test    # parsing/unit tests plus a small live smoke test
```
