# hackernews-cli

CLI over the monthly Hacker News "Ask HN: Who is hiring?" threads, via the public Algolia API.
Zero runtime dependencies; needs `bun`.

```bash
cd .agents/skills/hackernews-search/cli && bun install   # dev types only
bun run src/cli.ts search -q rails --remote --open-only --format table
bun run src/cli.ts detail <comment-id> --format plain
bun run test
```

See `../SKILL.md` for flags and `../url-reference.md` for the endpoints and parsing anchors.
