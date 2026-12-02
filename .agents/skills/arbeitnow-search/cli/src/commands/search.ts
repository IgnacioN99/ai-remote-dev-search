import { apiGet, toResult, writeError, type ArbeitnowJob, type JobResult } from "../helpers.js"

export interface SearchOpts {
  query?: string
  location?: string
  jobage?: number
  remote: boolean
  visa: boolean
  page: number
  scan: number
  limit?: number
  format: "json" | "table" | "plain"
}

export function matchesQuery(job: ArbeitnowJob, query: string): boolean {
  const hay = [job.title, job.company_name, (job.tags || []).join(" "), job.location, job.description]
    .join(" ")
    .toLowerCase()
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  return words.every((w) => hay.includes(w))
}

function matchesLocation(job: ArbeitnowJob, location: string): boolean {
  return (job.location || "").toLowerCase().includes(location.toLowerCase())
}

function matchesJobage(job: ArbeitnowJob, days: number): boolean {
  if (!job.created_at) return true
  return Date.now() - job.created_at * 1000 <= days * 86_400_000
}

function renderTable(rows: JobResult[]): string {
  if (rows.length === 0) return "No results."
  const cols: { header: string; width: number; cell: (r: JobResult) => string }[] = [
    { header: "ID", width: 30, cell: (r) => r.id },
    { header: "TITLE", width: 40, cell: (r) => r.title },
    { header: "COMPANY", width: 24, cell: (r) => r.company ?? "—" },
    { header: "LOCATION", width: 20, cell: (r) => (r.remote ? `${r.location ?? ""} (remote)` : r.location ?? "—") },
    { header: "DATE", width: 10, cell: (r) => r.date ?? "—" },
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
        `  ${r.company ?? "—"} · ${r.location ?? "—"}${r.remote ? " · remote" : ""} · ${r.date ?? "—"}`,
        r.type ? `  Type: ${r.type}` : "",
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
    const seen = new Set<string>()
    const matching: ArbeitnowJob[] = []
    let scanned = 0
    let lastPage = opts.page
    let hasMore = false

    for (let p = opts.page; p < opts.page + opts.scan; p++) {
      const params: Record<string, string | number> = { page: p }
      if (opts.visa) params.visa_sponsorship = "true"
      const data = await apiGet(params)
      lastPage = p
      const jobs = data?.data ?? []
      hasMore = Boolean(data?.links?.next) && jobs.length > 0
      scanned += jobs.length
      for (const job of jobs) {
        if (!job.slug || seen.has(job.slug)) continue
        seen.add(job.slug)
        if (opts.query && !matchesQuery(job, opts.query)) continue
        if (opts.location && !matchesLocation(job, opts.location)) continue
        if (opts.remote && job.remote !== true) continue
        if (opts.jobage !== undefined && !matchesJobage(job, opts.jobage)) continue
        matching.push(job)
      }
      if (!hasMore) break
    }

    const results = matching.slice(0, opts.limit ?? matching.length).map(toResult)

    if (opts.format === "table") {
      process.stdout.write(renderTable(results) + "\n")
    } else if (opts.format === "plain") {
      process.stdout.write(renderPlain(results) + "\n")
    } else {
      process.stdout.write(
        JSON.stringify(
          { meta: { count: results.length, page: opts.page, last_page_scanned: lastPage, scanned, has_more: hasMore }, results },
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
