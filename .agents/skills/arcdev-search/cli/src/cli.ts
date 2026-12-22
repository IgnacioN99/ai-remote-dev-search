#!/usr/bin/env bun
// Self-contained CLI for searching remote developer jobs on Arc (https://arc.dev) through its public
// server-rendered job pages. No external CLI framework, zero runtime dependencies.
//
// Personal use only: Arc's terms prohibit scraping. One page request per search (two when a
// free-text query is not an Arc category), one or two per detail.

import { runSearch, type SearchOpts } from "./commands/search.js"
import { runDetail, type DetailOpts } from "./commands/detail.js"
import { JOB_TYPES } from "./helpers.js"

interface Flags {
  _: string[]
  [k: string]: string | boolean | string[]
}

const BOOLEAN_FLAGS = new Set(["help", "h"])

function parseFlags(argv: string[]): Flags {
  const flags: Flags = { _: [] }
  const alias: Record<string, string> = { q: "query", n: "limit" }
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

const HELP = `arcdev-cli - search remote developer jobs on Arc (arc.dev); every job is remote

USAGE
  bun run src/cli.ts search [flags]
  bun run src/cli.ts detail <id|url> [--format json|plain]

SEARCH FLAGS
  --query, -q <text>      A skill/role. Tried as an Arc category first (ruby-on-rails, python, reactjs...);
                          otherwise every word must appear in title/company/tags of the all-jobs page.
  --category <slug>       Arc category slug, server-side (unknown slug exits 1). Combine with -q to filter further.
  --country <ISO2>        Only jobs open to hires in this country, e.g. AR, BR, MX (server-side).
  --job-type <t>          ${JOB_TYPES.join(" | ")} (server-side).
  --jobage <days>         Only jobs posted within the last N days (client-side).
  --page <n>              Accepted for the portal contract; Arc renders one page, so only page 1 has results.
  --limit, -n <n>         Cap results emitted.
  --format <fmt>          json (default) | table | plain.

EXAMPLES
  bun run src/cli.ts search -q "ruby on rails" --format table
  bun run src/cli.ts search --category python --country AR --jobage 14
  bun run src/cli.ts search --country AR --job-type freelance --format table
  bun run src/cli.ts detail <id> --format plain

Personal use only: Arc's terms prohibit scraping. Keep volume to a few requests per run.
`

const KNOWN_FLAGS: Record<string, Set<string>> = {
  search: new Set(["query", "category", "country", "job-type", "jobage", "page", "limit", "format", "help", "h"]),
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
    const limit = intFlag("limit", flags.limit, 1)
    if (jobage === null || page === null || limit === null) return 1
    for (const k of ["query", "category", "country", "job-type"]) {
      if (flags[k] !== undefined && typeof flags[k] !== "string") return fail(`--${k} requires a value`, "BAD_ARG")
    }
    const country = (flags.country as string | undefined)?.trim()
    if (country !== undefined && !/^[a-z]{2}$/i.test(country))
      return fail(`--country must be a two-letter ISO country code such as AR, got "${country}"`, "BAD_ARG")
    const jobType = (flags["job-type"] as string | undefined)?.toLowerCase()
    if (jobType !== undefined && !(JOB_TYPES as readonly string[]).includes(jobType))
      return fail(`--job-type must be one of ${JOB_TYPES.join(", ")}, got "${jobType}"`, "BAD_ARG")
    const opts: SearchOpts = {
      query: (flags.query as string | undefined)?.trim() || undefined,
      category: (flags.category as string | undefined)?.trim() || undefined,
      country: country?.toUpperCase(),
      jobType,
      jobage,
      page: page ?? 1,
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
  // Set the exit code instead of calling process.exit(): exiting immediately can truncate a large
  // JSON document still being flushed to a pipe (observed at 64 KiB).
  .then((code) => {
    process.exitCode = code
  })
  .catch((e) => {
    process.stderr.write(JSON.stringify({ error: e instanceof Error ? e.message : String(e), code: "INTERNAL_ERROR" }) + "\n")
    process.exitCode = 1
  })
