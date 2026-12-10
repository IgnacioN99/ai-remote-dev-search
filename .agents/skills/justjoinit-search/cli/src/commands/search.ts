import { getHtml, parseListing, publishedBucket, searchPath, toResult, writeError, type JobResult } from "../helpers.js"

export interface SearchOpts {
  query?: string
  location?: string
  category?: string
  workplace?: string
  withSalary: boolean
  experience?: string
  employmentType?: string
  jobage?: number
  page: number
  limit?: number
  format: "json" | "table" | "plain"
}

/** Exact --jobage on top of the coarser server-side bucket (1/7/14/30 days). */
export function filterByAge(rows: JobResult[], days: number | undefined, now = Date.now()): JobResult[] {
  if (days === undefined) return rows
  return rows.filter((r) => !r.date || now - Date.parse(`${r.date}T00:00:00Z`) <= (days + 1) * 86_400_000)
}

function renderTable(rows: JobResult[]): string {
  if (rows.length === 0) return "No results."
  const cols: { header: string; width: number; cell: (r: JobResult) => string }[] = [
    { header: "TITLE", width: 36, cell: (r) => r.title },
    { header: "COMPANY", width: 20, cell: (r) => r.company ?? "-" },
    { header: "LOCATION", width: 18, cell: (r) => `${r.location ?? "-"}${r.workplace_type ? ` (${r.workplace_type})` : ""}` },
    { header: "SALARY", width: 30, cell: (r) => r.salary_text ?? "-" },
    { header: "DATE", width: 10, cell: (r) => r.date ?? "-" },
    { header: "ID", width: 60, cell: (r) => r.id },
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
        `  ${r.company ?? "-"} · ${r.locations.join(", ") || "-"}${r.workplace_type ? ` · ${r.workplace_type}` : ""} · ${r.date ?? "-"}`,
        r.salary_text ? `  Salary: ${r.salary_text}` : "",
        r.skills.length ? `  Skills: ${r.skills.join(", ")}` : "",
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
    const path = searchPath({
      query: opts.query,
      location: opts.location,
      category: opts.category,
      workplace: opts.workplace,
      withSalary: opts.withSalary,
      experience: opts.experience,
      employmentType: opts.employmentType,
      publishedDays: publishedBucket(opts.jobage),
      page: opts.page,
    })
    const html = await getHtml(path)
    let offers: JobResult[] = []
    let total: number | null = null
    if (html === null) {
      // 404: past the last page (normal), or an unknown location/category on page 1.
      if (opts.page === 1) {
        writeError(
          `Just Join IT has no listing page at ${path} - check --location (a Polish city, e.g. warszawa) and --category (e.g. ruby, python)`,
          "SEARCH_FAILED",
        )
        return 1
      }
    } else {
      const listing = parseListing(html)
      if (!listing) {
        if (!/"count":0,"heading"/.test(html.replace(/\\"/g, '"'))) {
          throw new Error("Just Join IT page has no offers list - the page structure may have changed (see url-reference.md)")
        }
        total = 0
      } else {
        total = listing.total
        offers = listing.offers.map(toResult)
      }
    }
    const filtered = filterByAge(offers, opts.jobage)
    const results = filtered.slice(0, opts.limit ?? filtered.length)
    const hasMore = offers.length >= 50

    if (opts.format === "table") process.stdout.write(renderTable(results) + "\n")
    else if (opts.format === "plain") process.stdout.write(renderPlain(results) + "\n")
    else
      process.stdout.write(
        JSON.stringify({ meta: { count: results.length, page: opts.page, total, has_more: hasMore }, results }, null, 2) + "\n",
      )
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "SEARCH_FAILED")
    return 1
  }
}
