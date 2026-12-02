import { API, jsonFetch, matchesQuery, parseAd, writeError, type JobAd } from "../helpers.js"

export interface SearchOpts {
  query: string
  location?: string
  jobage?: number
  months?: number
  remote: boolean
  openOnly: boolean
  minSalary?: number
  page: number
  limit?: number
  format: "json" | "table" | "plain"
}

const PAGE_SIZE = 20

export interface Thread {
  id: string
  title: string
  date: string
}

/** The most recent "Ask HN: Who is hiring?" threads, newest first. */
export async function listThreads(count: number): Promise<Thread[]> {
  const data = await jsonFetch<{ hits: any[] }>(
    `${API}/search_by_date?tags=story,author_whoishiring&hitsPerPage=${Math.max(count * 3, 9)}`,
  )
  const hits = data?.hits ?? []
  return hits
    .filter((h) => /^Ask HN: Who is hiring\?/i.test(h.title ?? ""))
    .slice(0, count)
    .map((h) => ({ id: String(h.objectID), title: h.title as string, date: String(h.created_at).slice(0, 10) }))
}

/** Parse the lower bound of a salary string into monthly-agnostic annual USD-ish thousands: "$150K - 180K" -> 150000. */
export function salaryFloor(s: string | null): number | null {
  if (!s) return null
  if (/hr|hour/i.test(s)) return null
  const nums = (s.match(/\d+(?:[.,]\d+)?/g) ?? []).map((n) => Number(n.replace(",", "")))
  if (nums.length === 0) return null
  const k = /k/i.test(s)
  const lo = Math.min(...nums)
  return k || lo < 1000 ? lo * 1000 : lo
}

export function filterAds(ads: JobAd[], opts: Pick<SearchOpts, "query" | "location" | "jobage" | "remote" | "openOnly" | "minSalary">, now = Date.now()): JobAd[] {
  const cutoff = opts.jobage !== undefined ? now - (opts.jobage + 1) * 86400000 : null
  return ads.filter((a) => {
    if (cutoff !== null && a.date && Date.parse(a.date) < cutoff) return false
    if (!matchesQuery(a.text, opts.query)) return false
    if (opts.location && !matchesQuery(a.text.slice(0, 600), opts.location)) return false
    if (opts.remote && !a.remote) return false
    if (opts.openOnly && a.restriction && !a.intlHint) return false
    if (opts.minSalary !== undefined) {
      const floor = salaryFloor(a.salary)
      if (floor !== null && floor < opts.minSalary) return false
    }
    return true
  })
}

function brief(a: JobAd) {
  const { text, ...rest } = a
  return { ...rest, snippet: text.replace(/\s+/g, " ").slice(0, 280) }
}

function renderTable(ads: JobAd[]): string {
  if (ads.length === 0) return "No results."
  const header = "ID".padEnd(10) + "COMPANY".padEnd(24) + "TITLE".padEnd(34) + "LOCATION".padEnd(26) + "FLAG".padEnd(16) + "PAY"
  const rows = ads.map(
    (a) =>
      a.id.padEnd(10) +
      (a.company || "—").slice(0, 22).padEnd(24) +
      (a.title || "—").slice(0, 32).padEnd(34) +
      (a.location || "—").slice(0, 24).padEnd(26) +
      (a.restriction ? `⚠ ${a.restriction}` : a.intlHint ? "intl-ok" : "").slice(0, 15).padEnd(16) +
      (a.salary || ""),
  )
  return [header, "-".repeat(header.length), ...rows].join("\n")
}

export async function runSearch(opts: SearchOpts): Promise<number> {
  try {
    // --months bounds how many monthly threads are read; --jobage alone implies enough threads to cover it.
    const months = opts.months ?? (opts.jobage !== undefined ? Math.min(Math.ceil(opts.jobage / 30) + 1, 6) : 2)
    const threads = await listThreads(months)
    if (threads.length === 0) {
      writeError("could not find any 'Ask HN: Who is hiring?' thread via the Algolia API", "SEARCH_FAILED")
      return 1
    }
    const ads: JobAd[] = []
    for (const t of threads) {
      const data = await jsonFetch<{ children?: any[] }>(`${API}/items/${t.id}`)
      for (const c of data?.children ?? []) {
        try {
          const ad = parseAd(c, t.title)
          if (ad) ads.push(ad)
        } catch {
          // one malformed comment must not break the rest
        }
      }
    }
    ads.sort((a, b) => (b.date ?? "").localeCompare(a.date ?? ""))
    const matched = filterAds(ads, opts)
    const start = (opts.page - 1) * PAGE_SIZE
    let pageAds = matched.slice(start, start + PAGE_SIZE)
    if (opts.limit !== undefined) pageAds = pageAds.slice(0, opts.limit)

    if (opts.format === "table") {
      process.stdout.write(renderTable(pageAds) + "\n")
    } else if (opts.format === "plain") {
      process.stdout.write(
        pageAds
          .map(
            (a) =>
              `${a.title || a.company || "(untitled)"} — ${a.company || "—"}\n  ${a.location || "—"} · ${a.date || "—"}${a.salary ? ` · ${a.salary}` : ""}${a.restriction ? ` · ⚠ ${a.restriction}` : ""}\n  id: ${a.id}\n  ${a.url}`,
          )
          .join("\n\n") + "\n",
      )
    } else {
      process.stdout.write(
        JSON.stringify(
          {
            meta: {
              count: pageAds.length,
              page: opts.page,
              total: matched.length,
              threads: threads.map((t) => t.title),
              adsScanned: ads.length,
            },
            results: pageAds.map(brief),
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
