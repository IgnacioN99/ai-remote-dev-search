# arbeitnow-cli

Zero-dependency CLI for searching jobs on Arbeitnow (`https://www.arbeitnow.com`) through its free public API (`/api/job-board-api`).

```bash
bun install            # dev types only
bun run src/cli.ts search -q "python" --format table
bun run src/cli.ts detail <slug|url> --format plain
bun run typecheck && bun run test
```

- Germany / DACH; remote and visa-sponsorship filters
- The API has no keyword search, so `-q`, `-l`, `--remote`, `--jobage` filter the scanned pages client-side (`--scan` pages from `--page`, 300 jobs each)
- Keep volume low: the API terms ask clients not to abuse it
- Errors: JSON on stderr, exit 1. See `../SKILL.md` and `../url-reference.md`
