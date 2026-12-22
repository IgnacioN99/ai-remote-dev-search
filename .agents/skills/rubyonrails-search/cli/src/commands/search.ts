import { getJson, listingPath, toResult, writeError, type JobResult, type RorJob } from "../helpers.js"

export interface SearchOpts {
  query?: string
  location?: string
  jobage?: number
  remote: boolean
  term?: number
  category?: number
  page: number
  limit?: number
  format: "json" | "table" | "plain"
}

/** Client-side filters: the board ignores remote/location/age parameters. */
export function filterResults(rows: JobResult[], opts: Pick<SearchOpts, "remote" | "location" | "jobage">, now = Date.now()): JobResult[] {
  return rows.filter((r) => {
    if (opts.remote && !r.remote) return false
    if (opts.location && !(r.location ?? "").toLowerCase().includes(opts.location.toLowerCase())) return false
    if (opts.jobage !== undefined && r.date) {
      const age = now - Date.parse(`${r.date}T00:00:00Z`)
      if (age > (opts.jobage + 1) * 86_400_000) return false
    }
    return true
  })
}

function renderTable(rows: JobResult[]): string {
  if (rows.length === 0) return "No results."
  const cols: { header: string; width: number; cell: (r: JobResult) => string }[] = [
    { header: "ID", width: 6, cell: (r) => r.id },
    { header: "TITLE", width: 38, cell: (r) => r.title },
    { header: "COMPANY", width: 20, cell: (r) => r.company ?? "-" },
    { header: "LOCATION", width: 26, cell: (r) => `${r.location ?? "-"}${r.arrangement ? ` (${r.arrangement})` : ""}` },
    { header: "SALARY", width: 24, cell: (r) => r.salary ?? "-" },
    { header: "DATE", width: 10, cell: (r) => r.date ?? "-" },
  ]
  const row = (cells: string[]) => cells.map((c, i) => c.slice(0, cols[i].width).padEnd(cols[i].width)).join("  ")
  const header = row(cols.map((c) => c.header))
  return [header, "-".repeat(header.length), ...rows.map((r) => row(cols.map((c) => c.cell(r))))].join("\n")
}

function renderPlain(rows: JobResult[]): string {
  if (rows.length === 0) return "No results."
  return rows
    .map((r) =>
      [
        r.title,
        `  ${r.company ?? "-"} · ${r.location ?? "-"}${r.arrangement ? ` · ${r.arrangement}` : ""} · ${r.date ?? "-"}`,
        [r.type, r.level].filter(Boolean).length ? `  ${[r.type, r.level].filter(Boolean).join(" · ")}` : "",
        r.salary ? `  Salary: ${r.salary}${r.salary_currency ? ` ${r.salary_currency}` : ""}` : "",
        `  id: ${r.id}`,
        `  ${r.url}`,
      ]
        .filter(Boolean)
        .join("\n"),
    )
    .join("\n\n")
}

export async function runSearch(opts: SearchOpts): Promise<number> {
  try {
    let all: JobResult[] = []
    let total = 0
    // jobs.json returns every active job in one response (no pagination; ?page=2 is a 404),
    // so pages after the first are empty rather than a repeat of page 1.
    if (opts.page === 1) {
      const data = await getJson<RorJob[]>(listingPath({ query: opts.query, term: opts.term, category: opts.category }))
      if (data !== null && !Array.isArray(data)) throw new Error("Rails Job Board returned an unexpected response (not a job array)")
      const jobs = data ?? []
      total = jobs.length
      all = filterResults(jobs.filter((j) => j && j.id !== undefined).map(toResult), opts)
    }
    const results = all.slice(0, opts.limit ?? all.length)

    if (opts.format === "table") process.stdout.write(renderTable(results) + "\n")
    else if (opts.format === "plain") process.stdout.write(renderPlain(results) + "\n")
    else
      process.stdout.write(
        JSON.stringify({ meta: { count: results.length, page: opts.page, total, has_more: false }, results }, null, 2) + "\n",
      )
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "SEARCH_FAILED")
    return 1
  }
}
