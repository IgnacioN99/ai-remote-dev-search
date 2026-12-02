#!/usr/bin/env bun
// Self-contained CLI for searching jobs on Arbeitnow (https://www.arbeitnow.com) through its
// free public job-board API. No external CLI framework, zero runtime dependencies.
//
// The API terms ask clients not to abuse it: keep volume low (this CLI scans a few pages per search).

import { runSearch, type SearchOpts } from "./commands/search.js"
import { runDetail, type DetailOpts } from "./commands/detail.js"

interface Flags {
  _: string[]
  [k: string]: string | boolean | string[]
}

const BOOLEAN_FLAGS = new Set(["remote", "visa-sponsorship", "help", "h"])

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

const HELP = `arbeitnow-cli — search jobs on Arbeitnow (Germany / DACH, remote, visa sponsorship)

USAGE
  bun run src/cli.ts search [flags]
  bun run src/cli.ts detail <id|url> [--format json|plain]

SEARCH FLAGS
  --query, -q <text>      Keywords; every word must appear in title/company/tags/location/description.
  --location, -l <text>   Location substring filter, e.g. "Berlin", "München".
  --jobage <days>         Only postings created within the last N days.
  --remote                Only remote postings.
  --visa-sponsorship      Only postings flagged as offering visa sponsorship (server-side filter).
  --page <n>              1-indexed API page to start from (300 postings/page, newest first). Default 1.
  --scan <n>              API pages scanned per search, starting at --page (1-5). Default 3.
  --limit, -n <n>         Cap results emitted (client-side).
  --format <fmt>          json (default) | table | plain.

EXAMPLES
  bun run src/cli.ts search -q "python" --format table
  bun run src/cli.ts search -q "data engineer" -l "Berlin" --jobage 14 --format table
  bun run src/cli.ts search -q "software engineer" --remote --visa-sponsorship --limit 10
  bun run src/cli.ts detail <id> --format plain

Keep volume low — Arbeitnow's public API asks clients not to abuse it.
`

const KNOWN_FLAGS: Record<string, Set<string>> = {
  search: new Set(["query", "location", "jobage", "remote", "visa-sponsorship", "page", "scan", "limit", "format", "help", "h"]),
  detail: new Set(["format", "help", "h"]),
}

function fail(error: string, code: string): number {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
  return 1
}

function intFlag(name: string, raw: string | boolean | string[] | undefined, min: number, max?: number): number | undefined | null {
  if (raw === undefined) return undefined
  const val = typeof raw === "string" ? Number(raw.trim()) : NaN
  if (!Number.isInteger(val) || val < min || (max !== undefined && val > max)) {
    fail(`--${name} must be a whole number${max !== undefined ? ` between ${min} and ${max}` : ` of at least ${min}`}, got "${raw}"`, "BAD_ARG")
    return null
  }
  return val
}

async function main(): Promise<number> {
  const flags = parseFlags(process.argv.slice(2))
  const cmd = (flags._ as string[])[0]

  if (!cmd || flags.help || flags.h) {
    process.stdout.write(HELP)
    return cmd ? 0 : 1
  }

  const known = KNOWN_FLAGS[cmd]
  if (known) {
    for (const key of Object.keys(flags)) {
      if (key === "_" || known.has(key)) continue
      return fail(
        `unknown flag --${key} for '${cmd}' - flags are never silently ignored, because a discarded filter changes what the search returns; see --help for the supported flags`,
        "UNKNOWN_FLAG",
      )
    }
  }

  const fmt = (flags.format as string) || "json"
  if (cmd === "search" || cmd === "detail") {
    const allowed = cmd === "search" ? ["json", "table", "plain"] : ["json", "plain"]
    if (!allowed.includes(fmt)) return fail(`--format must be one of ${allowed.join(", ")}, got "${fmt}"`, "BAD_ARG")
  }

  if (cmd === "search") {
    const jobage = intFlag("jobage", flags.jobage, 1)
    const page = intFlag("page", flags.page, 1)
    const scan = intFlag("scan", flags.scan, 1, 5)
    const limit = intFlag("limit", flags.limit, 1)
    if (jobage === null || page === null || scan === null || limit === null) return 1
    for (const k of ["query", "location"]) {
      if (flags[k] !== undefined && typeof flags[k] !== "string") return fail(`--${k} requires a value`, "BAD_ARG")
    }
    const opts: SearchOpts = {
      query: flags.query as string | undefined,
      location: flags.location as string | undefined,
      jobage,
      remote: flags.remote === true,
      visa: flags["visa-sponsorship"] === true,
      page: page ?? 1,
      scan: scan ?? 3,
      limit,
      format: fmt as SearchOpts["format"],
    }
    return runSearch(opts)
  }

  if (cmd === "detail") {
    const id = (flags._ as string[])[1]
    if (!id) return fail("detail requires an <id|url>", "NO_ID")
    const opts: DetailOpts = { id, format: fmt === "plain" ? "plain" : "json" }
    return runDetail(opts)
  }

  return fail(`Unknown command "${cmd}"`, "BAD_CMD")
}

main()
  .then((code) => process.exit(code))
  .catch((e) => {
    process.stderr.write(JSON.stringify({ error: e instanceof Error ? e.message : String(e), code: "INTERNAL_ERROR" }) + "\n")
    process.exit(1)
  })
