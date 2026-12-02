import {
  BASE_URL,
  htmlFetch,
  parseListing,
  slugify,
  writeError,
  type JobCard,
} from "../helpers.js"

export interface SearchOpts {
  query: string
  location?: string
  jobage?: number
  page: number
  limit?: number
  format: "json" | "table" | "plain"
}

// Broad topic page used when the query is not itself a topic slug: the portal's
// ?keywords= filter narrows it down.
const FALLBACK_TOPIC = "software-engineer"

export function topicUrl(topic: string, location?: string, keywords?: string): string {
  const params = new URLSearchParams()
  if (location) params.set("locations", location)
  if (keywords) params.set("keywords", keywords)
  const qs = params.toString()
  return `${BASE_URL}/jobs/${topic}/${qs ? `?${qs}` : ""}`
}

function renderTable(cards: JobCard[]): string {
  if (cards.length === 0) return "No results."
  const rows = cards.map((c) => {
    const id = c.id || ""
    const title = (c.title || "").slice(0, 40).padEnd(40)
    const company = (c.company || "—").slice(0, 22).padEnd(22)
    const loc = (c.location || "—").slice(0, 20).padEnd(20)
    return `${id}\n  ${title} ${company} ${loc} ${c.date || "—"}`
  })
  const header = "ID" + " ".repeat(10) + " " + "TITLE".padEnd(40) + " " + "COMPANY".padEnd(22) + " " + "LOCATION".padEnd(20) + " DATE"
  return [header, "-".repeat(header.length), ...rows].join("\n")
}

/** Drop jobs first seen more than `days` ago (the portal has no age filter). */
export function filterByAge(cards: JobCard[], days: number | undefined, now = Date.now()): JobCard[] {
  if (days === undefined) return cards
  const cutoff = now - days * 86400000
  return cards.filter((c) => (c.date ? Date.parse(c.date) >= cutoff - 86400000 : true))
}

export async function fetchCards(opts: SearchOpts): Promise<{ cards: JobCard[]; total: number | null } | null> {
  const slug = slugify(opts.query)
  if (!slug) return null
  // 1) the query as a topic page (ruby-on-rails, backend-engineer, ruby, ...)
  let html = await htmlFetch(topicUrl(slug, opts.location))
  let parsed = html ? parseListing(html) : null
  if (parsed) return parsed
  // 2) otherwise the broad topic page filtered by ?keywords=. The portal's
  // keyword filter takes a single token (a space makes it 404), so the longest
  // word goes to the server and every word must then appear in the job's
  // title / stack / company on our side - the full query is still honored.
  const tokens = opts.query.toLowerCase().split(/[^a-z0-9+#.]+/).filter(Boolean)
  if (tokens.length === 0) return null
  const server = [...tokens].sort((a, b) => b.length - a.length)[0]
  html = await htmlFetch(topicUrl(FALLBACK_TOPIC, opts.location, server))
  parsed = html ? parseListing(html) : null
  if (!parsed) return null
  return { ...parsed, cards: matchAllTokens(parsed.cards, tokens) }
}

export function matchAllTokens(cards: JobCard[], tokens: string[]): JobCard[] {
  return cards.filter((c) => {
    const hay = `${c.title} ${c.company ?? ""} ${c.techStack.join(" ")}`.toLowerCase()
    return tokens.every((t) => hay.includes(t))
  })
}

export async function runSearch(opts: SearchOpts): Promise<number> {
  try {
    let cards: JobCard[] = []
    let total: number | null = null
    // The portal paginates through a private /api (disallowed by robots.txt),
    // so only page 1 exists here; later pages return no results rather than
    // repeating page 1.
    if (opts.page === 1) {
      const res = await fetchCards(opts)
      if (!res) {
        writeError(`no Remote Rocketship results page for "${opts.query}"`, "SEARCH_FAILED")
        return 1
      }
      cards = filterByAge(res.cards, opts.jobage)
      total = res.total
    }
    if (opts.limit !== undefined && opts.limit >= 0) cards = cards.slice(0, opts.limit)

    if (opts.format === "table") {
      process.stdout.write(renderTable(cards) + "\n")
    } else if (opts.format === "plain") {
      process.stdout.write(
        cards
          .map(
            (c) =>
              `${c.title}\n  ${c.company || "—"} · ${c.location || "—"} · ${c.date || "—"}${c.employmentType ? ` · ${c.employmentType}` : ""}${c.salary ? ` · ${c.salary}` : ""}\n  id: ${c.id}\n  ${c.url}`,
          )
          .join("\n\n") + "\n",
      )
    } else {
      process.stdout.write(
        JSON.stringify({ meta: { count: cards.length, page: opts.page, total }, results: cards }, null, 2) + "\n",
      )
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "SEARCH_FAILED")
    return 1
  }
}
