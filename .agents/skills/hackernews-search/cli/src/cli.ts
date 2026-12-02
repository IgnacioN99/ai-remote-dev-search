#!/usr/bin/env bun
// Self-contained CLI for the monthly Hacker News "Ask HN: Who is hiring?" threads, via the public
// Algolia API. No external CLI framework, zero runtime dependencies.

import { runSearch, type SearchOpts } from "./commands/search.js"
import { runDetail, type DetailOpts } from "./commands/detail.js"

interface Flags {
  _: string[]
  [k: string]: string | boolean | string[]
}

const BOOLEAN_FLAGS = new Set(["remote", "open-only", "help", "h"])

function parseFlags(argv: string[]): Flags {
  const flags: Flags = { _: [] }
  const alias: Record<string, string> = { q: "query", l: "location", n: "limit" }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a.startsWith("-")) {
      const key = alias[a.replace(/^-+/, "")] ?? a.replace(/^-+/, "")
      const next = argv[i + 1]
      if (BOOLEAN_FLAGS.has(key) || next === undefined || next.startsWith("-")) {
        flags[key] = true
      } else {
        flags[key] = next
        i++
      }
    } else {
      ;(flags._ as string[]).push(a)
    }
  }
  return flags
}

const HELP = `hackernews-cli — search the monthly Hacker News "Who is hiring?" threads

USAGE
  bun run src/cli.ts search --query "<keywords>" [flags]
  bun run src/cli.ts detail <comment-id | item-url> [--format json|plain]

SEARCH FLAGS
  --query, -q <text>      REQUIRED. Every word must appear in the ad, e.g. "rails", "ruby remote".
  --location, -l <text>   Word that must appear in the ad's first lines, e.g. argentina, europe.
  --jobage <days>         Keep ads posted within N days (also widens how many monthly threads are read).
  --months <n>            How many monthly threads to read (default 2, or derived from --jobage).
  --remote                Only ads that say REMOTE in the header.
  --open-only             Drop ads that restrict applicants (US only, US/Canada, EU only, work-authorization)
                          unless they also mention worldwide / LATAM / Argentina.
  --min-salary <usd>      Drop ads whose published salary floor is below this annual USD amount
                          (ads with no stated salary are kept). Example: 84000 (= 7,000/month).
  --page <n>              1-indexed page (20 ads per page).
  --limit, -n <n>         Cap results emitted (client-side).
  --format <fmt>          json (default) | table | plain.

EXAMPLES
  bun run src/cli.ts search -q rails --remote --open-only --format table
  bun run src/cli.ts search -q "ruby" --min-salary 84000 --jobage 30
  bun run src/cli.ts detail 50342697 --format plain
`

const KNOWN_FLAGS: Record<string, Set<string>> = {
  search: new Set(["query", "location", "jobage", "months", "remote", "open-only", "min-salary", "page", "limit", "format", "help", "h"]),
  detail: new Set(["format", "help", "h"]),
}

function parsePositive(name: string, raw: string | boolean | string[]): number | null {
  const val = typeof raw === "string" ? Number(raw.trim()) : NaN
  if (!Number.isInteger(val) || val < 1) {
    process.stderr.write(
      JSON.stringify({ error: `--${name} must be a whole number of at least 1, got "${raw}"`, code: "BAD_ARG" }) + "\n",
    )
    return null
  }
  return val
}

async function main(): Promise<number> {
  const argv = process.argv.slice(2)
  const flags = parseFlags(argv)
  const cmd = (flags._ as string[])[0]

  if (!cmd || flags.help || flags.h) {
    process.stdout.write(HELP)
    return cmd ? 0 : 1
  }

  const knownFlags = KNOWN_FLAGS[cmd]
  if (knownFlags) {
    for (const key of Object.keys(flags)) {
      if (key === "_" || knownFlags.has(key)) continue
      process.stderr.write(
        JSON.stringify({
          error: `unknown flag --${key} for '${cmd}' - flags are never silently ignored, because a discarded filter changes what the search returns; see --help for the supported flags`,
          code: "UNKNOWN_FLAG",
        }) + "\n",
      )
      return 1
    }
  }

  if (cmd === "search") {
    const query = typeof flags.query === "string" ? flags.query.trim() : ""
    if (!query) {
      process.stderr.write(
        JSON.stringify({ error: 'the --query/-q flag is required (e.g. -q "rails")', code: "NO_QUERY" }) + "\n",
      )
      return 1
    }
    const fmt = (flags.format as string) || "json"
    const opts: SearchOpts = {
      query,
      location: typeof flags.location === "string" ? flags.location : undefined,
      remote: flags.remote === true,
      openOnly: flags["open-only"] === true,
      page: 1,
      format: (["json", "table", "plain"].includes(fmt) ? fmt : "json") as SearchOpts["format"],
    }
    for (const [flag, setter] of [
      ["jobage", (v: number) => (opts.jobage = v)],
      ["months", (v: number) => (opts.months = v)],
      ["page", (v: number) => (opts.page = v)],
      ["limit", (v: number) => (opts.limit = v)],
      ["min-salary", (v: number) => (opts.minSalary = v)],
    ] as const) {
      if (flags[flag] !== undefined) {
        const v = parsePositive(flag, flags[flag])
        if (v === null) return 1
        setter(v)
      }
    }
    return runSearch(opts)
  }

  if (cmd === "detail") {
    const id = (flags._ as string[])[1]
    if (!id) {
      process.stderr.write(JSON.stringify({ error: "detail requires an <id|url>", code: "NO_ID" }) + "\n")
      return 1
    }
    const fmt = (flags.format as string) || "json"
    const opts: DetailOpts = { id, format: (fmt === "plain" ? "plain" : "json") as DetailOpts["format"] }
    return runDetail(opts)
  }

  process.stderr.write(JSON.stringify({ error: `Unknown command "${cmd}"`, code: "BAD_CMD" }) + "\n")
  return 1
}

main()
  .then((code) => process.exit(code))
  .catch((e) => {
    process.stderr.write(
      JSON.stringify({ error: e instanceof Error ? e.message : String(e), code: "INTERNAL_ERROR" }) + "\n",
    )
    process.exit(1)
  })
