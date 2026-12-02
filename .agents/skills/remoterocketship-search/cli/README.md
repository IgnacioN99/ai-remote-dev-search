# remoterocketship-cli

CLI for searching remote tech job listings on **Remote Rocketship**
(https://www.remoterocketship.com) — a global, English-language, remote-only board
with strong Ruby/Rails coverage and per-country filters (e.g. Argentina).

**Data source**: the public `/jobs/<topic>/` listing pages and
`/company/<slug>/jobs/<slug>/` job pages. Each is a Next.js page that embeds its
data as JSON in `<script id="__NEXT_DATA__">`, so the CLI parses that JSON rather
than scraping markup. No authentication. robots.txt permits these paths and
disallows `/api`, which this CLI never calls.
**Dependencies**: none (plain `bun` + `fetch`). `bun install` is optional and only
pulls dev type definitions.

> **Personal use only.** This reads Remote Rocketship's public pages; keep volume
> low and do not use it commercially or for bulk data collection.

## Installation

```bash
cd .agents/skills/remoterocketship-search/cli
bun install   # optional — dev types only
```

## Commands

| Command | Description |
|---------|-------------|
| `search` | Search remote listings (`--query` required) |
| `detail` | Full description, requirements and benefits of one job |

See `../SKILL.md` for flags and examples, `../url-reference.md` for the page structure.

## Tests

```bash
bun run typecheck
bun run test    # parsing/unit tests plus a small live smoke test
```
