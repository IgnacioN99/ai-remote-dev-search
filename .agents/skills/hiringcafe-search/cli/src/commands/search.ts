import {
  callMcpTool,
  parseSearchResponse,
  writeError,
  type JobCard,
} from "../helpers.js"

export interface SearchOpts {
  query: string
  location?: string
  workplace?: string // "Remote" | "Hybrid" | "Onsite"
  jobage?: number
  employmentType?: string
  seniority?: string
  roleType?: string
  minSalary?: number
  salaryFrequency?: string
  postedSalaryOnly?: boolean
  maxPerCompany?: number
  page: number
  limit?: number
  format: "json" | "table" | "plain"
}

export function normalizeWorkplace(raw: string | undefined): "Remote" | "Hybrid" | "Onsite" | null {
  if (!raw) return null
  switch (raw.trim().toLowerCase()) {
    case "remote":
    case "true":
      return "Remote"
    case "hybrid":
      return "Hybrid"
    case "onsite":
    case "on-site":
    case "office":
      return "Onsite"
    default:
      return null
  }
}

export function normalizeEmploymentType(raw: string | undefined): string | null {
  if (!raw) return null
  switch (raw.trim().toLowerCase().replace(/[\s_-]+/g, "-")) {
    case "full-time":
    case "fulltime":
      return "Full Time"
    case "part-time":
    case "parttime":
      return "Part Time"
    case "contract":
    case "contractor":
      return "Contract"
    case "internship":
    case "intern":
      return "Internship"
    case "temporary":
      return "Temporary"
    case "seasonal":
      return "Seasonal"
    case "volunteer":
      return "Volunteer"
    default:
      return null
  }
}

export function normalizeSeniority(raw: string | undefined): string | null {
  if (!raw) return null
  switch (raw.trim().toLowerCase().replace(/[\s_-]+/g, "-")) {
    case "no-experience":
    case "no-prior-experience-required":
      return "No Prior Experience Required"
    case "entry":
    case "entry-level":
    case "junior":
      return "Entry Level"
    case "mid":
    case "mid-level":
    case "ssr":
      return "Mid Level"
    case "senior":
    case "senior-level":
    case "sr":
      return "Senior Level"
    default:
      return null
  }
}

export function normalizeRoleType(raw: string | undefined): string | null {
  if (!raw) return null
  switch (raw.trim().toLowerCase().replace(/[\s_-]+/g, "-")) {
    case "ic":
    case "individual-contributor":
      return "Individual Contributor"
    case "manager":
    case "people-manager":
      return "People Manager"
    default:
      return null
  }
}

export function normalizeSalaryFrequency(raw: string | undefined): string | null {
  if (!raw) return null
  switch (raw.trim().toLowerCase()) {
    case "yearly":
    case "annual":
    case "year":
      return "Yearly"
    case "monthly":
    case "month":
      return "Monthly"
    case "weekly":
    case "week":
      return "Weekly"
    case "daily":
    case "day":
      return "Daily"
    case "hourly":
    case "hour":
      return "Hourly"
    default:
      return null
  }
}

export function buildMcpSearchArgs(opts: SearchOpts): Record<string, unknown> {
  const args: Record<string, unknown> = {
    search: opts.query,
    limit: 25,
    max_per_company: opts.maxPerCompany ?? 3,
  }

  if (opts.location) {
    args.location = opts.location
  }
  if (opts.workplace) {
    args.workplace_types = [opts.workplace]
  }
  if (opts.jobage !== undefined && opts.jobage > 0 && opts.jobage < 9999) {
    args.posted_within_days = opts.jobage
  }
  if (opts.employmentType) {
    args.employment_types = [opts.employmentType]
  }
  if (opts.seniority) {
    args.seniority_levels = [opts.seniority]
  }
  if (opts.roleType) {
    args.role_type = opts.roleType
  }
  if (opts.minSalary !== undefined && opts.minSalary > 0) {
    args.min_salary = opts.minSalary
  }
  if (opts.salaryFrequency) {
    args.salary_frequency = opts.salaryFrequency
  }
  if (opts.postedSalaryOnly) {
    args.posted_salary_only = true
  }

  return args
}

function renderTable(cards: JobCard[]): string {
  if (cards.length === 0) return "No results."
  const rows = cards.map((c) => {
    const id = (c.id || "").slice(0, 16).padEnd(16)
    const title = (c.title || "").slice(0, 40).padEnd(40)
    const company = (c.company || "—").slice(0, 22).padEnd(22)
    const loc = (c.location || "—").slice(0, 26).padEnd(26)
    const date = (c.date || "—").padEnd(10)
    return `${id} ${title} ${company} ${loc} ${date}`
  })
  const header =
    "ID".padEnd(16) +
    " " +
    "TITLE".padEnd(40) +
    " " +
    "COMPANY".padEnd(22) +
    " " +
    "LOCATION".padEnd(26) +
    " DATE"
  return [header, "-".repeat(header.length), ...rows].join("\n")
}

export async function runSearch(opts: SearchOpts): Promise<number> {
  try {
    const mcpArgs = buildMcpSearchArgs(opts)
    const mcpResult = await callMcpTool("search_jobs", mcpArgs)
    const parsed = parseSearchResponse(mcpResult)

    let cards = parsed.cards
    // HiringCafe's MCP tool returns up to 25 items per call; paginate if `--page` > 1
    // and `--limit` is specified (or default page size 25).
    const pageSize = opts.limit && opts.limit > 0 && opts.limit <= 25 ? opts.limit : 25
    if (opts.page > 1) {
      const start = (opts.page - 1) * pageSize
      cards = cards.slice(start, start + pageSize)
    } else if (opts.limit !== undefined && opts.limit >= 0) {
      cards = cards.slice(0, opts.limit)
    }

    if (opts.format === "table") {
      process.stdout.write(renderTable(cards) + "\n")
    } else if (opts.format === "plain") {
      process.stdout.write(
        cards
          .map(
            (c) =>
              `${c.title}\n  ${c.company || "—"} · ${c.location || "—"} · ${c.date || "—"}${c.compensation ? ` · ${c.compensation}` : ""}\n  id: ${c.id}\n  ${c.url}`,
          )
          .join("\n\n") + "\n",
      )
    } else {
      process.stdout.write(
        JSON.stringify(
          {
            meta: {
              count: cards.length,
              page: opts.page,
              total: parsed.total,
            },
            results: cards,
          },
          null,
          2,
        ) + "\n",
      )
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "SEARCH_FAILED")
    return 1
  }
}
