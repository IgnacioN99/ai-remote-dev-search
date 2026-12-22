# arcdev-cli

Zero-dependency CLI for searching remote developer jobs on Arc (`https://arc.dev`) through its public server-rendered pages (`__NEXT_DATA__`).

```bash
bun install            # dev types only
bun run src/cli.ts search -q "ruby on rails" --format table
bun run src/cli.ts detail <id|url> --format plain
bun run typecheck && bun run test     # offline; PORTAL_LIVE=1 bun run test adds live smoke tests
```

- Remote-only board; `--category`, `--country`, `--job-type` are server-side, `-q` is tried as a category first
- One rendered page per listing (no pagination); unknown categories exit 1 instead of returning all jobs
- Personal use only: Arc's terms prohibit scraping. Keep volume low
- Offline parsing tests run against `tests/fixtures/` (trimmed, scrubbed page data)
- Errors: JSON on stderr, exit 1. See `../SKILL.md` and `../url-reference.md`
