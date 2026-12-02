#!/usr/bin/env bun
// Self-contained CLI for searching jobs on Welcome to the Jungle (WTTJ, ex-Otta)
// via its public JSON API. No auth, no API key, zero runtime dependencies.

import { runSearch, type SearchOpts } from "./commands/search.js"
import { runDetail, type DetailOpts } from "./commands/detail.js"

interface Flags {
  _: string[]
  [k: string]: string | boolean | string[]
}

function parseFlags(argv: string[]): Flags {
  const flags: Flags = { _: [] }
  const alias: Record<string, string> = { q: "query", c: "country", n: "limit" }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a.startsWith("-")) {
      const key = alias[a.replace(/^-+/, "")] ?? a.replace(/^-+/, "")
      const next = argv[i + 1]
      // A negative number is a value (so the numeric guard can reject it), not a flag.
      if (next === undefined || (next.startsWith("-") && !/^-\d/.test(next))) {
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

const HELP = `wttj-cli - search jobs on Welcome to the Jungle (worldwide board)

USAGE
  bun run src/cli.ts search --query "<text>" [flags]
  bun run src/cli.ts detail <org/slug|url> [--format json|plain]

SEARCH FLAGS
  --query, -q <text>      Keywords (job title or skill). REQUIRED (WTTJ's API needs a job_title).
  --country, -c <codes>   Comma-separated ISO country codes of the job's offices, e.g. "AR,US,GB".
                          Client-side filter. Default: worldwide.
  --remote <policy>       fulltime (fully remote) | partial | punctual | no | unknown. Client-side filter.
  --jobage <days>         Keep only jobs posted within N days (client-side). Default: all.
  --page <n>              1-indexed API page to start scanning from (10 results/page). Default 1.
  --limit, -n <n>         Cap results emitted (the CLI scans up to 15 pages to fill it). Default 30.
  --format <fmt>          json (default) | table | plain.

EXAMPLES
  bun run src/cli.ts search -q "ruby on rails" --remote fulltime --format table
  bun run src/cli.ts search -q "full stack" -c "GB,DE" --jobage 14 --format table
  bun run src/cli.ts detail cyberwatch-1/developpeur-se-back-ruby-on-rails-h-f_massy --format plain

Uses the WTTJ public API. Keep volume low.
`

const KNOWN_FLAGS: Record<string, Set<string>> = {
  search: new Set(["query", "country", "remote", "jobage", "page", "limit", "format", "help", "h"]),
  detail: new Set(["format", "help", "h"]),
}

const REMOTE_VALUES = ["fulltime", "partial", "punctual", "no", "unknown"]

function fail(error: string, code: string): number {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
  return 1
}

async function main(): Promise<number> {
  const flags = parseFlags(process.argv.slice(2))
  const cmd = (flags._ as string[])[0]

  if (!cmd || flags.help || flags.h) {
    process.stdout.write(HELP)
    return cmd ? 0 : 1
  }

  // Unknown flags are rejected, never silently dropped: a discarded filter changes the results.
  const known = KNOWN_FLAGS[cmd]
  if (known) {
    for (const key of Object.keys(flags)) {
      if (key === "_" || known.has(key)) continue
      return fail(`unknown flag --${key} for '${cmd}' - see --help for the supported flags`, "UNKNOWN_FLAG")
    }
  }

  if (cmd === "search") {
    const query = typeof flags.query === "string" ? flags.query.trim() : ""
    if (!query) return fail('--query/-q is required (WTTJ search needs a job_title), e.g. -q "ruby on rails"', "NO_QUERY")

    for (const key of ["jobage", "page", "limit"]) {
      const raw = flags[key]
      if (raw === undefined) continue
      if (typeof raw !== "string" || !/^\d+$/.test(raw) || (key !== "limit" && Number(raw) < 1)) {
        const shown = raw === true ? "(missing value)" : String(raw)
        return fail(`--${key} must be a whole number${key === "limit" ? "" : " of at least 1"}, got "${shown}"`, "BAD_ARG")
      }
    }

    let countries: string[] = []
    if (flags.country !== undefined) {
      if (typeof flags.country !== "string") return fail("--country needs a value, e.g. -c AR,US", "BAD_ARG")
      countries = flags.country.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean)
      if (countries.length === 0 || countries.some((c) => !/^[A-Z]{2}$/.test(c))) {
        return fail(`--country must be comma-separated 2-letter ISO codes, got "${flags.country}"`, "BAD_ARG")
      }
    }

    let remote: string | undefined
    if (flags.remote !== undefined) {
      if (typeof flags.remote !== "string" || !REMOTE_VALUES.includes(flags.remote)) {
        return fail(`--remote must be one of ${REMOTE_VALUES.join(", ")}`, "BAD_ARG")
      }
      remote = flags.remote
    }

    const fmt = (flags.format as string) || "json"
    if (!["json", "table", "plain"].includes(fmt)) return fail(`--format must be json, table or plain, got "${fmt}"`, "BAD_ARG")

    const opts: SearchOpts = {
      query,
      countries,
      remote,
      jobage: typeof flags.jobage === "string" ? parseInt(flags.jobage, 10) : 9999,
      page: typeof flags.page === "string" ? parseInt(flags.page, 10) : 1,
      limit: typeof flags.limit === "string" ? parseInt(flags.limit, 10) : undefined,
      format: fmt as SearchOpts["format"],
    }
    return runSearch(opts)
  }

  if (cmd === "detail") {
    const id = (flags._ as string[])[1]
    if (!id) return fail("detail requires an <org/slug|url>", "NO_ID")
    const fmt = (flags.format as string) || "json"
    const opts: DetailOpts = { id, format: fmt === "plain" ? "plain" : "json" }
    return runDetail(opts)
  }

  return fail(`Unknown command "${cmd}"`, "BAD_CMD")
}

main()
  .then((code) => process.exit(code))
  .catch((e) => {
    process.stderr.write(
      JSON.stringify({ error: e instanceof Error ? e.message : String(e), code: "INTERNAL_ERROR" }) + "\n",
    )
    process.exit(1)
  })
