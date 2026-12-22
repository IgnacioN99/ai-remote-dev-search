#!/usr/bin/env bun
// Self-contained CLI for searching the Rails Job Board (https://jobs.rubyonrails.org) through its
// public JSON feed. No external CLI framework, zero runtime dependencies.
//
// Keep volume low: one request per search, one per detail.

import { runSearch, type SearchOpts } from "./commands/search.js"
import { runDetail, type DetailOpts } from "./commands/detail.js"
import { LEVELS, TERMS } from "./helpers.js"

interface Flags {
  _: string[]
  [k: string]: string | boolean | string[]
}

const BOOLEAN_FLAGS = new Set(["remote", "help", "h"])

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

const HELP = `rubyonrails-cli - search the Rails Job Board (jobs.rubyonrails.org): Ruby on Rails jobs, mostly remote

USAGE
  bun run src/cli.ts search [flags]
  bun run src/cli.ts detail <id|url> [--format json|plain]

SEARCH FLAGS
  --query, -q <text>      Keywords, matched by the board (title, company, description, location).
  --remote                Only fully remote jobs (hybrid and onsite dropped; client-side).
  --location, -l <text>   Location substring filter, e.g. "Latin America", "Europe" (client-side).
  --jobage <days>         Only jobs posted within the last N days (client-side).
  --type <t>              ${Object.keys(TERMS).join(" | ")} (server-side).
  --level <l>             senior | mid | junior (server-side).
  --page <n>              1-indexed. The feed holds every active job, so only page 1 has results.
  --limit, -n <n>         Cap results emitted.
  --format <fmt>          json (default) | table | plain.

EXAMPLES
  bun run src/cli.ts search --format table
  bun run src/cli.ts search -q "latin america" --remote --format table
  bun run src/cli.ts search --level mid --jobage 30
  bun run src/cli.ts detail 44709 --format plain
`

const KNOWN_FLAGS: Record<string, Set<string>> = {
  search: new Set(["query", "location", "jobage", "remote", "type", "level", "page", "limit", "format", "help", "h"]),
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
    for (const k of ["query", "location", "type", "level"]) {
      if (flags[k] !== undefined && typeof flags[k] !== "string") return fail(`--${k} requires a value`, "BAD_ARG")
    }
    const type = flags.type as string | undefined
    const level = flags.level as string | undefined
    if (type !== undefined && TERMS[type.toLowerCase()] === undefined)
      return fail(`--type must be one of ${Object.keys(TERMS).join(", ")}, got "${type}"`, "BAD_ARG")
    if (level !== undefined && LEVELS[level.toLowerCase()] === undefined)
      return fail(`--level must be one of senior, mid, junior, got "${level}"`, "BAD_ARG")
    const opts: SearchOpts = {
      query: (flags.query as string | undefined)?.trim() || undefined,
      location: (flags.location as string | undefined)?.trim() || undefined,
      jobage,
      remote: flags.remote === true,
      term: type ? TERMS[type.toLowerCase()] : undefined,
      category: level ? LEVELS[level.toLowerCase()] : undefined,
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
