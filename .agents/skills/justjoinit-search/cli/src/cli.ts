#!/usr/bin/env bun
// Self-contained CLI for searching Just Join IT (https://justjoin.it), the Polish IT job board,
// through its public server-rendered offer pages. No external CLI framework, zero runtime dependencies.
//
// Personal use only, low volume: one page request per search, one per detail.

import { runSearch, type SearchOpts } from "./commands/search.js"
import { runDetail, type DetailOpts } from "./commands/detail.js"
import { EMPLOYMENT_TYPES, EXPERIENCE_LEVELS, WORKPLACE_TYPES } from "./helpers.js"

interface Flags {
  _: string[]
  [k: string]: string | boolean | string[]
}

const BOOLEAN_FLAGS = new Set(["remote", "with-salary", "help", "h"])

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

const HELP = `justjoinit-cli - search Just Join IT (justjoin.it): Polish IT jobs, many remote / B2B with salary ranges

USAGE
  bun run src/cli.ts search [flags]
  bun run src/cli.ts detail <slug|url> [--format json|plain]

SEARCH FLAGS
  --query, -q <text>          Keyword (title, company, skill), server-side.
  --location, -l <city>       Polish city, e.g. warszawa, "Kraków", wroclaw. Default: all locations.
  --category <slug>           Tech category: ruby, python, javascript, java, go, php, net, devops, data, ai, ...
  --remote                    Only fully remote offers (same as --workplace remote).
  --workplace <w>             ${WORKPLACE_TYPES.join(" | ")}.
  --with-salary               Only offers that publish a salary.
  --experience <lvl>          ${Object.keys(EXPERIENCE_LEVELS).join(" | ")}.
  --employment-type <t>       ${Object.keys(EMPLOYMENT_TYPES).join(" | ")}.
  --jobage <days>             Only offers published within N days (server bucket 1/7/14/30 + exact client filter).
  --page <n>                  1-indexed page, 50 offers per page, newest first. Default 1.
  --limit, -n <n>             Cap results emitted.
  --format <fmt>              json (default) | table | plain.

EXAMPLES
  bun run src/cli.ts search -q "ruby on rails" --remote --format table
  bun run src/cli.ts search --category python --remote --employment-type b2b --with-salary --jobage 7
  bun run src/cli.ts search -q react -l warszawa --experience senior --format table
  bun run src/cli.ts detail <slug> --format plain

Personal use only: keep volume low.
`

const KNOWN_FLAGS: Record<string, Set<string>> = {
  search: new Set([
    "query", "location", "category", "remote", "workplace", "with-salary", "experience",
    "employment-type", "jobage", "page", "limit", "format", "help", "h",
  ]),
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
    for (const k of ["query", "location", "category", "workplace", "experience", "employment-type"]) {
      if (flags[k] !== undefined && typeof flags[k] !== "string") return fail(`--${k} requires a value`, "BAD_ARG")
    }
    let workplace = (flags.workplace as string | undefined)?.toLowerCase()
    if (workplace !== undefined && !(WORKPLACE_TYPES as readonly string[]).includes(workplace))
      return fail(`--workplace must be one of ${WORKPLACE_TYPES.join(", ")}, got "${workplace}"`, "BAD_ARG")
    if (flags.remote === true) {
      if (workplace !== undefined && workplace !== "remote")
        return fail(`--remote conflicts with --workplace ${workplace}`, "BAD_ARG")
      workplace = "remote"
    }
    const experience = (flags.experience as string | undefined)?.toLowerCase()
    if (experience !== undefined && !EXPERIENCE_LEVELS[experience])
      return fail(`--experience must be one of ${Object.keys(EXPERIENCE_LEVELS).join(", ")}, got "${experience}"`, "BAD_ARG")
    const employment = (flags["employment-type"] as string | undefined)?.toLowerCase()
    if (employment !== undefined && !EMPLOYMENT_TYPES[employment])
      return fail(`--employment-type must be one of ${Object.keys(EMPLOYMENT_TYPES).join(", ")}, got "${employment}"`, "BAD_ARG")
    const opts: SearchOpts = {
      query: (flags.query as string | undefined)?.trim() || undefined,
      location: (flags.location as string | undefined)?.trim() || undefined,
      category: (flags.category as string | undefined)?.trim() || undefined,
      workplace,
      withSalary: flags["with-salary"] === true,
      experience: experience ? EXPERIENCE_LEVELS[experience] : undefined,
      employmentType: employment ? EMPLOYMENT_TYPES[employment] : undefined,
      jobage,
      page: page ?? 1,
      limit,
      format: fmt as SearchOpts["format"],
    }
    return runSearch(opts)
  }

  if (cmd === "detail") {
    const id = (flags._ as string[])[1]
    if (!id) return fail("detail requires a <slug|url>", "NO_ID")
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
