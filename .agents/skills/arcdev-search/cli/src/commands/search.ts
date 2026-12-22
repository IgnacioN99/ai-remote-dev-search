import {
  categorySlug,
  fetchPage,
  isCategoryAlias,
  listingPath,
  matchesQuery,
  parseListing,
  toResult,
  writeError,
  type JobResult,
  type Listing,
} from "../helpers.js"

export interface SearchOpts {
  query?: string
  category?: string
  country?: string
  jobType?: string
  jobage?: number
  page: number
  limit?: number
  format: "json" | "table" | "plain"
}

export function filterByAge(rows: JobResult[], days: number | undefined, now = Date.now()): JobResult[] {
  if (days === undefined) return rows
  return rows.filter((r) => !r.date || now - Date.parse(`${r.date}T00:00:00Z`) <= (days + 1) * 86_400_000)
}

function renderTable(rows: JobResult[]): string {
  if (rows.length === 0) return "No results."
  const cols: { header: string; width: number; cell: (r: JobResult) => string }[] = [
    { header: "TITLE", width: 40, cell: (r) => r.title },
    { header: "COMPANY", width: 18, cell: (r) => r.company ?? (r.source === "arc" ? "(via Arc)" : "-") },
    { header: "LOCATION", width: 24, cell: (r) => r.location },
    { header: "SALARY", width: 22, cell: (r) => r.salary_text ?? "-" },
    { header: "DATE", width: 10, cell: (r) => r.date ?? "-" },
    { header: "ID", width: 50, cell: (r) => r.id },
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
        `  ${r.company ?? (r.source === "arc" ? "(client hidden, via Arc)" : "-")} · ${r.location} · ${r.date ?? "-"}`,
        [r.type, r.level].filter(Boolean).length ? `  ${[r.type, r.level].filter(Boolean).join(" · ")}` : "",
        r.salary_text ? `  Salary: ${r.salary_text}` : "",
        r.tags.length ? `  Tags: ${r.tags.slice(0, 8).join(", ")}` : "",
        `  id: ${r.id}`,
        `  ${r.url}`,
      ]
        .filter(Boolean)
        .join("\n"),
    )
    .join("\n\n")
}

class SearchError extends Error {
  constructor(
    message: string,
    readonly code: string,
  ) {
    super(message)
  }
}

async function loadListing(category: string | undefined, opts: SearchOpts): Promise<Listing | null> {
  const res = await fetchPage(listingPath(category, opts.country, opts.jobType), isCategoryAlias)
  if (res.redirectTo !== null || res.status === 404) return null
  const listing = parseListing(res.html ?? "")
  if (!listing) throw new SearchError("Arc page has no job data - the page structure may have changed (see url-reference.md)", "SEARCH_FAILED")
  return listing
}

export async function runSearch(opts: SearchOpts): Promise<number> {
  try {
    let rows: JobResult[] = []
    let category: string | null = null
    let totalExternal: number | null = null
    // Arc serves one server-rendered page per listing (about 30 Arc + 30 external jobs);
    // ?page=2 redirects back to page 1, so later pages are empty rather than repeats.
    if (opts.page === 1) {
      let listing: Listing | null = null
      let clientQuery = opts.query
      if (opts.category) {
        listing = await loadListing(categorySlug(opts.category), opts)
        if (!listing)
          throw new SearchError(
            `Arc has no category "${opts.category}" (it redirects unknown categories to all jobs) - try a skill slug such as ruby-on-rails, python, reactjs, nodejs, devops`,
            "UNKNOWN_CATEGORY",
          )
      } else if (opts.query) {
        // The listing ignores free-text search (?search= returns the same jobs), so try the query as a
        // category first and fall back to filtering the all-jobs page.
        listing = await loadListing(categorySlug(opts.query), opts)
        if (listing) clientQuery = undefined
      }
      if (!listing) {
        listing = await loadListing(undefined, opts)
        if (!listing) throw new SearchError("Arc redirected the all-jobs listing unexpectedly", "SEARCH_FAILED")
      }
      category = listing.category
      totalExternal = listing.totalExternal
      const seen = new Set<string>()
      for (const { card, source } of listing.cards) {
        const r = toResult(card, source)
        if (seen.has(r.id)) continue
        seen.add(r.id)
        if (clientQuery && !matchesQuery(r, clientQuery)) continue
        rows.push(r)
      }
      rows = filterByAge(rows, opts.jobage).sort((a, b) => (b.date ?? "").localeCompare(a.date ?? ""))
    }
    const results = rows.slice(0, opts.limit ?? rows.length)

    if (opts.format === "table") process.stdout.write(renderTable(results) + "\n")
    else if (opts.format === "plain") process.stdout.write(renderPlain(results) + "\n")
    else
      process.stdout.write(
        JSON.stringify(
          { meta: { count: results.length, page: opts.page, category, total_external: totalExternal, has_more: false }, results },
          null,
          2,
        ) + "\n",
      )
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), e instanceof SearchError ? e.code : "SEARCH_FAILED")
    return 1
  }
}
