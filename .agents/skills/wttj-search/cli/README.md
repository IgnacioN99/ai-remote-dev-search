# wttj-cli

CLI for searching jobs on Welcome to the Jungle (WTTJ, ex-Otta) through its public JSON API.

- **Data source:** `api.welcometothejungle.com/api/v3` (see `../url-reference.md`)
- **Authentication:** none. **Dependencies:** none (`bun` + `fetch`); `bun install` only adds dev types.
- **Personal use only:** keep volume low, no commercial or bulk use.

```bash
cd .agents/skills/wttj-search/cli && bun install
bun run src/cli.ts search -q "ruby on rails" --remote fulltime --format table
bun run src/cli.ts detail <org/slug> --format plain
bun run test     # offline helper tests, flag validation, one live smoke test
bun run typecheck
```

Run `bun run src/cli.ts --help` for all flags.
