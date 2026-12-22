# justjoinit-cli

Zero-dependency CLI for searching Just Join IT (`https://justjoin.it`), the Polish IT job board, through its public server-rendered offer pages.

```bash
bun install            # dev types only
bun run src/cli.ts search -q "ruby on rails" --remote --format table
bun run src/cli.ts detail <slug|url> --format plain
bun run typecheck && bun run test     # offline; PORTAL_LIVE=1 bun run test adds live smoke tests
```

- Search parses the offers array out of the page's Next.js RSC payload; detail reads the JSON-LD JobPosting
- Never calls `/api/` (robots.txt disallows it); personal use, keep volume low
- Offline parsing tests run against `tests/fixtures/` (trimmed, scrubbed page copies)
- Errors: JSON on stderr, exit 1. See `../SKILL.md` and `../url-reference.md`
