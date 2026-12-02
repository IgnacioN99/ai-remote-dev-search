#!/usr/bin/env bun
// Self-contained CLI for searching jobs on HiringCafe (https://hiring.cafe / https://hiringcafe.com).
// Uses HiringCafe's public MCP JSON-RPC 2.0 endpoint (`POST /api/mcp`) and `/job/<id>` pages.
// Zero external dependencies; runs anywhere `bun` is available.
//
// Personal use only (HiringCafe Terms and Conditions Section 6). Keep volume low and
// do not republish, sell, reproduce, or redistribute listings.

import {
  normalizeEmploymentType,
  normalizeRoleType,
  normalizeSalaryFrequency,
  normalizeSeniority,
  normalizeWorkplace,
  runSearch,
  type SearchOpts,
} from "./commands/search.js"
import { runDetail, type DetailOpts } from "./commands/detail.js"

interface Flags {
  _: string[]
  [k: string]: string | boolean | string[]
}

const BOOLEAN_ONLY_FLAGS = new Set(["posted-salary-only", "help", "h"])

function parseFlags(argv: string[]): Flags {
  const flags: Flags = { _: [] }
  const alias: Record<string, string> = { q: "query", l: "location", n: "limit" }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a.startsWith("--") || a.startsWith("-")) {
      const key = alias[a.replace(/^-+/, "")] ?? a.replace(/^-+/, "")
      if (BOOLEAN_ONLY_FLAGS.has(key)) {
        flags[key] = true
        continue
      }
      const next = argv[i + 1]
      if (next === undefined || next.startsWith("-")) {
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

const HELP = `hiringcafe-cli — search jobs on HiringCafe (hiring.cafe / hiringcafe.com)

USAGE
  bun run src/cli.ts search -q "<keywords>" [flags]
  bun run src/cli.ts detail <id|url> [--format json|plain]

SEARCH FLAGS
  --query, -q <text>         Job title, skill, or keywords. REQUIRED.
                             e.g. "Ruby on Rails", "Software Engineer", "AI Engineer".
  --location, -l <text>      City, state, country, or region (e.g. "Argentina",
                             "South America", "Latin America", "United States", "remote").
  --workplace <mode>         remote | hybrid | onsite.
  --remote [mode]            Alias for --workplace (or bare --remote for Remote).
  --jobage <days>            Posted within N calendar days (e.g. 1, 7, 14, 30).
  --employment-type <type>   full-time | part-time | contract | internship.
  --seniority <level>        no-experience | entry | mid | senior.
  --role-type <type>         ic (Individual Contributor) | manager (People Manager).
  --min-salary <amount>      Minimum salary (default USD/year; see --salary-frequency).
  --salary-frequency <freq>  yearly (default) | monthly | weekly | daily | hourly.
  --posted-salary-only       Only return postings with employer-published pay.
  --max-per-company <n>      Max jobs per employer (1-5, default 3).
  --page <n>                 1-indexed page number. Default 1.
  --limit, -n <n>            Cap results emitted (client-side, max 25).
  --format <fmt>             json (default) | table | plain.

EXAMPLES
  bun run src/cli.ts search -q "Ruby on Rails" --workplace remote --jobage 14 --format table
  bun run src/cli.ts search -q "Software Engineer" -l "Argentina" --format table
  bun run src/cli.ts search -q "AI Engineer" --workplace remote --min-salary 54000 --format table
  bun run src/cli.ts search -q "Fullstack Ruby" -l "South America" --workplace remote --format table
  bun run src/cli.ts detail 128a54ilqcj0qf9a --format plain

Personal use only — keep volume low (HiringCafe Terms and Conditions).
`

const KNOWN_FLAGS: Record<string, Set<string>> = {
  search: new Set([
    "query",
    "location",
    "workplace",
    "remote",
    "jobage",
    "employment-type",
    "seniority",
    "role-type",
    "min-salary",
    "salary-frequency",
    "posted-salary-only",
    "max-per-company",
    "page",
    "limit",
    "format",
    "help",
    "h",
  ]),
  detail: new Set(["format", "help", "h"]),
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
          error: `unknown flag --${key} for '${cmd}' - flags are never silently ignored; see --help for supported flags`,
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
        JSON.stringify({
          error: 'the --query/-q flag is required (e.g. -q "Ruby on Rails", -q "Software Engineer", or -q "AI Engineer")',
          code: "NO_QUERY",
        }) + "\n",
      )
      return 1
    }

    const parseIntFlag = (name: string, raw: string | boolean | string[], min = 1, max = 1_000_000_000): number | null => {
      const val = typeof raw === "string" ? Number(raw.trim()) : NaN
      if (!Number.isInteger(val) || val < min || val > max) {
        process.stderr.write(
          JSON.stringify({
            error: `--${name} must be a whole number between ${min} and ${max}, got "${raw}"`,
            code: "BAD_ARG",
          }) + "\n",
        )
        return null
      }
      return val
    }

    let jobage: number | undefined
    if (flags.jobage !== undefined) {
      const v = parseIntFlag("jobage", flags.jobage)
      if (v === null) return 1
      jobage = v
    }

    let page = 1
    if (flags.page !== undefined) {
      const v = parseIntFlag("page", flags.page)
      if (v === null) return 1
      page = v
    }

    let limit: number | undefined
    if (flags.limit !== undefined) {
      const v = parseIntFlag("limit", flags.limit)
      if (v === null) return 1
      limit = v
    }

    let minSalary: number | undefined
    if (flags["min-salary"] !== undefined) {
      const v = parseIntFlag("min-salary", flags["min-salary"])
      if (v === null) return 1
      minSalary = v
    }

    let maxPerCompany: number | undefined
    if (flags["max-per-company"] !== undefined) {
      const v = parseIntFlag("max-per-company", flags["max-per-company"], 1, 5)
      if (v === null) return 1
      maxPerCompany = v
    }

    let workplace: "Remote" | "Hybrid" | "Onsite" | undefined
    const wpRaw =
      typeof flags.workplace === "string"
        ? flags.workplace
        : flags.remote === true
          ? "remote"
          : typeof flags.remote === "string"
            ? flags.remote
            : undefined
    if (wpRaw !== undefined) {
      const norm = normalizeWorkplace(wpRaw)
      if (!norm) {
        process.stderr.write(
          JSON.stringify({
            error: `--workplace/--remote must be one of remote, hybrid, onsite; got "${wpRaw}"`,
            code: "BAD_ARG",
          }) + "\n",
        )
        return 1
      }
      workplace = norm
    }

    let employmentType: string | undefined
    if (flags["employment-type"] !== undefined) {
      const raw = typeof flags["employment-type"] === "string" ? flags["employment-type"] : ""
      const norm = normalizeEmploymentType(raw)
      if (!norm) {
        process.stderr.write(
          JSON.stringify({
            error: `--employment-type must be full-time, part-time, contract, internship, temporary, seasonal, or volunteer; got "${raw}"`,
            code: "BAD_ARG",
          }) + "\n",
        )
        return 1
      }
      employmentType = norm
    }

    let seniority: string | undefined
    if (flags.seniority !== undefined) {
      const raw = typeof flags.seniority === "string" ? flags.seniority : ""
      const norm = normalizeSeniority(raw)
      if (!norm) {
        process.stderr.write(
          JSON.stringify({
            error: `--seniority must be no-experience, entry, mid, or senior; got "${raw}"`,
            code: "BAD_ARG",
          }) + "\n",
        )
        return 1
      }
      seniority = norm
    }

    let roleType: string | undefined
    if (flags["role-type"] !== undefined) {
      const raw = typeof flags["role-type"] === "string" ? flags["role-type"] : ""
      const norm = normalizeRoleType(raw)
      if (!norm) {
        process.stderr.write(
          JSON.stringify({
            error: `--role-type must be ic or manager; got "${raw}"`,
            code: "BAD_ARG",
          }) + "\n",
        )
        return 1
      }
      roleType = norm
    }

    let salaryFrequency: string | undefined
    if (flags["salary-frequency"] !== undefined) {
      const raw = typeof flags["salary-frequency"] === "string" ? flags["salary-frequency"] : ""
      const norm = normalizeSalaryFrequency(raw)
      if (!norm) {
        process.stderr.write(
          JSON.stringify({
            error: `--salary-frequency must be yearly, monthly, weekly, daily, or hourly; got "${raw}"`,
            code: "BAD_ARG",
          }) + "\n",
        )
        return 1
      }
      salaryFrequency = norm
    }

    const fmt = (flags.format as string) || "json"
    const opts: SearchOpts = {
      query,
      location: typeof flags.location === "string" ? flags.location : undefined,
      workplace,
      jobage,
      employmentType,
      seniority,
      roleType,
      minSalary,
      salaryFrequency,
      postedSalaryOnly: Boolean(flags["posted-salary-only"]),
      maxPerCompany,
      page,
      limit,
      format: (["json", "table", "plain"].includes(fmt) ? fmt : "json") as SearchOpts["format"],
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
    const opts: DetailOpts = {
      id,
      format: (fmt === "plain" ? "plain" : "json") as DetailOpts["format"],
    }
    return runDetail(opts)
  }

  process.stderr.write(JSON.stringify({ error: `Unknown command "${cmd}"`, code: "BAD_CMD" }) + "\n")
  return 1
}

main()
  .then((code) => process.exit(code))
  .catch((e) => {
    process.stderr.write(
      JSON.stringify({
        error: e instanceof Error ? e.message : String(e),
        code: "INTERNAL_ERROR",
      }) + "\n",
    )
    process.exit(1)
  })
