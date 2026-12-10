# rubyonrails-cli

Zero-dependency CLI for searching the Rails Job Board (`https://jobs.rubyonrails.org`) through its public JSON feed (`/jobs.json`, `/jobs/<id>.json`).

```bash
bun install            # dev types only
bun run src/cli.ts search --remote --format table
bun run src/cli.ts detail <id|url> --format plain
bun run typecheck && bun run test     # offline; PORTAL_LIVE=1 bun run test adds live smoke tests
```

- Ruby on Rails jobs only, mostly remote; about 10 active postings, all returned by one request
- `-q`, `--type`, `--level` are server-side; `--remote`, `-l`, `--jobage` filter client-side
- Offline parsing tests run against `tests/fixtures/jobs.json` (trimmed, scrubbed copy of the feed)
- Errors: JSON on stderr, exit 1. See `../SKILL.md` and `../url-reference.md`
