import {
  SEARCH_URL,
  jsonFetch,
  mapCard,
  matchesCountry,
  matchesRemote,
  writeError,
  type JobCard,
} from "../helpers.js"

export interface SearchOpts {
  query: string
  countries: string[] // upper-case ISO alpha-2, client-side filter; [] = worldwide
  remote?: string // fulltime | partial | punctual | unknown (client-side)
  jobage: number
  page: number
  limit?: number
  format: "json" | "table" | "plain"
}

const DEFAULT_LIMIT = 30
// Client-side filters are sparse, so scan forward across pages to fill --limit.
const MAX_PAGES = 15

function renderTable(cards: JobCard[]): string {
  if (cards.length === 0) return "No results."
  const rows = cards.map((c) => {
    const title = (c.title || "").slice(0, 40).padEnd(40)
    const company = (c.company || "-").slice(0, 22).padEnd(22)
    const loc = (c.location || "-").slice(0, 24).padEnd(24)
    const remote = (c.remote || "-").padEnd(9)
    return `${title} ${company} ${loc} ${remote} ${(c.date || "-").slice(0, 10)}`
  })
  const header = `${"TITLE".padEnd(40)} ${"COMPANY".padEnd(22)} ${"LOCATION".padEnd(24)} ${"REMOTE".padEnd(9)} DATE`
  return [header, "-".repeat(header.length), ...rows].join("\n")
}

export async function runSearch(opts: SearchOpts): Promise<number> {
  try {
    const want = opts.limit !== undefined ? opts.limit : DEFAULT_LIMIT
    const cutoff = opts.jobage < 9999 ? Date.now() - opts.jobage * 86400000 : null
    const seen = new Set<string>()
    const cards: JobCard[] = []
    let lastPage = opts.page

    for (let i = 0; i < MAX_PAGES && cards.length < want; i++) {
      const page = opts.page + i
      lastPage = page
      const body = await jsonFetch(`${SEARCH_URL}?job_title=${encodeURIComponent(opts.query)}&page=${page}`)
      const data: any[] = Array.isArray(body?.data) ? body.data : []
      if (data.length === 0) break

      for (const raw of data) {
        if (!matchesCountry(raw, opts.countries) || !matchesRemote(raw, opts.remote)) continue
        const card = mapCard(raw)
        if (seen.has(card.id)) continue
        if (cutoff !== null && card.date) {
          const t = Date.parse(card.date)
          if (!isNaN(t) && t < cutoff) continue
        }
        seen.add(card.id)
        cards.push(card)
      }

      const pageCount = body?.metadata?.page_count
      if (typeof pageCount === "number" && page >= pageCount) break
    }

    const out = cards.slice(0, want)

    if (opts.format === "table") {
      process.stdout.write(renderTable(out) + "\n")
    } else if (opts.format === "plain") {
      process.stdout.write(
        out
          .map(
            (c) =>
              `${c.title}\n  ${c.company || "-"} · ${c.location || "-"} · ${c.remote || "-"} · ${c.date || "-"}\n  id: ${c.id}\n  ${c.url}`,
          )
          .join("\n\n") + "\n",
      )
    } else {
      process.stdout.write(
        JSON.stringify({ meta: { count: out.length, page: opts.page, lastPageScanned: lastPage }, results: out }, null, 2) + "\n",
      )
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "SEARCH_FAILED")
    return 1
  }
}
