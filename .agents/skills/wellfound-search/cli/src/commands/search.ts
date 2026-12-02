import { BASE_URL, htmlFetch, parseListing, slugify, writeError, type JobCard } from "../helpers.js"

export interface SearchOpts {
  query: string
  location?: string
  jobage?: number
  page: number
  limit?: number
  format: "json" | "table" | "plain"
}

/** Remote-only listing by default; /role/l/<role>/<place> when a location is given. */
export function listingUrl(role: string, page: number, location?: string): string {
  const base = location ? `${BASE_URL}/role/l/${role}/${slugify(location)}` : `${BASE_URL}/role/r/${role}`
  return page > 1 ? `${base}?page=${page}` : base
}

/** Drop jobs that went live more than `days` ago (undated jobs are kept). */
export function filterByAge(cards: JobCard[], days: number | undefined, now = Date.now()): JobCard[] {
  if (days === undefined) return cards
  const cutoff = now - (days + 1) * 86400000
  return cards.filter((c) => (c.date ? Date.parse(c.date) >= cutoff : true))
}

function renderTable(cards: JobCard[]): string {
  if (cards.length === 0) return "No results."
  const rows = cards.map((c) => {
    const title = (c.title || "").slice(0, 40).padEnd(40)
    const company = (c.company || "—").slice(0, 22).padEnd(22)
    const loc = (c.location || "—").slice(0, 28).padEnd(28)
    return `${c.id}\n  ${title} ${company} ${loc} ${c.date || "—"} ${c.compensation || ""}`.trimEnd()
  })
  const header = "ID" + " ".repeat(10) + " TITLE".padEnd(41) + "COMPANY".padEnd(23) + "LOCATION".padEnd(29) + "DATE       PAY"
  return [header, "-".repeat(header.length), ...rows].join("\n")
}

export async function runSearch(opts: SearchOpts): Promise<number> {
  try {
    const role = slugify(opts.query)
    if (!role) {
      writeError(`could not build a Wellfound role from "${opts.query}"`, "BAD_ARG")
      return 1
    }
    const html = await htmlFetch(listingUrl(role, opts.page, opts.location))
    const parsed = html ? parseListing(html) : null
    if (!parsed) {
      writeError(
        `no Wellfound results page for role "${role}"${opts.location ? ` in "${opts.location}"` : ""} (role slugs must match Wellfound's, e.g. ruby-on-rails, backend-engineer)`,
        "SEARCH_FAILED",
      )
      return 1
    }
    let cards = filterByAge(parsed.cards, opts.jobage)
    if (opts.limit !== undefined && opts.limit >= 0) cards = cards.slice(0, opts.limit)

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
          { meta: { count: cards.length, page: opts.page, total: parsed.total, pageCount: parsed.pageCount }, results: cards },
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
