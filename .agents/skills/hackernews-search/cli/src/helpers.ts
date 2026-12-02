// Data source: the Hacker News Algolia API (https://hn.algolia.com/api), public, no key.
//   Threads:  GET /api/v1/search_by_date?tags=story,author_whoishiring  -> monthly "Ask HN: Who is hiring?" posts
//   Thread:   GET /api/v1/items/<id>  -> the thread with every comment (each top-level comment is one job ad)
//   Item:     GET /api/v1/items/<comment id>
// Ads are free text, so company/title/location/salary are best-effort heuristics over the first line.

export const API = "https://hn.algolia.com/api/v1"
export const HN_ITEM = "https://news.ycombinator.com/item?id="

const UA = "Mozilla/5.0 (compatible; hackernews-cli/1.0)"

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

/** GET JSON with exponential backoff on 429/5xx. Returns null on a 404. */
export async function jsonFetch<T = any>(url: string): Promise<T | null> {
  const maxRetries = 6
  let delay = 500
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    const response = await fetch(url, {
      headers: { "User-Agent": UA, Accept: "application/json" },
      signal: AbortSignal.timeout(30000),
    })
    if (response.status === 429 || response.status >= 500) {
      if (attempt === maxRetries) throw new Error(`Request failed: ${response.status} ${response.statusText}`)
      await new Promise((r) => setTimeout(r, delay + Math.floor(Math.random() * 500)))
      delay = Math.min(delay * 2, 8000)
      continue
    }
    if (response.status === 404) return null
    if (!response.ok) throw new Error(`Request failed: ${response.status} ${response.statusText}`)
    return (await response.json()) as T
  }
  throw new Error("Request failed after max retries")
}

export interface JobAd {
  id: string
  title: string | null
  company: string | null
  location: string | null
  date: string | null // YYYY-MM-DD
  url: string
  remote: boolean
  restriction: string | null // e.g. "US only" when the ad limits who may apply
  intlHint: boolean // ad mentions worldwide / LATAM / Argentina
  salary: string | null
  thread: string | null // e.g. "Ask HN: Who is hiring? (November 2026)"
  text: string
}

const ENTITIES: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " " }

export function decodeEntities(s: string): string {
  return s
    .replace(/&#x([0-9a-f]+);/gi, (_, h) => String.fromCodePoint(parseInt(h, 16)))
    .replace(/&#(\d+);/g, (_, d) => String.fromCodePoint(Number(d)))
    .replace(/&([a-z]+);/gi, (m, n) => ENTITIES[n.toLowerCase()] ?? m)
}

/** HN comment HTML -> plain text: <p> and <br> become line breaks, links keep their full href. */
export function htmlToText(html: string): string {
  return decodeEntities(
    html
      .replace(/<a [^>]*href="([^"]+)"[^>]*>[\s\S]*?<\/a>/gi, " $1 ")
      .replace(/<\/?(p|div|li|pre|ul|ol)[^>]*>/gi, "\n")
      .replace(/<br\s*\/?>/gi, "\n")
      .replace(/<[^>]+>/g, ""),
  )
    .replace(/[ \t]+/g, " ")
    .replace(/ ?\n ?/g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
}

const ROLE_RE = /engineer|developer|\bdev\b|programmer|architect|manager|designer|scientist|analyst|\bsre\b|devops|lead|founding|full[- ]?stack|back[- ]?end|front[- ]?end|\bcto\b/i
const LOC_RE = /remote|onsite|on-site|hybrid|\b(us|usa|uk|eu|emea|apac|latam)\b|worldwide|anywhere|europe|canada|germany|berlin|london|new york|nyc|san francisco|\bsf\b|, ?[A-Z]{2}\b|\b[A-Z][a-z]+, [A-Z][a-z]+/i
const URL_ONLY_RE = /^(https?:\/\/|www\.)\S+$/i

/** Split the first line "Company | Role | Location | ..." into company, role and location. */
export function parseHeader(text: string): { company: string | null; title: string | null; location: string | null } {
  const first = text.split("\n").find((l) => l.trim()) ?? ""
  const parts = first
    .split(/\s+\|\s+|\s+[-–—]\s+(?=\S)|\s*\|\s*/)
    .map((p) => p.trim())
    .filter((p) => p && !URL_ONLY_RE.test(p))
  if (parts.length === 0) return { company: null, title: null, location: null }
  const company = parts[0].replace(/\s*\(?https?:\/\/\S+\)?/g, "").replace(/\(\s*\)/g, "").trim().slice(0, 80) || null
  const rest = parts.slice(1)
  const title = rest.find((p) => ROLE_RE.test(p)) ?? null
  const loc = rest.filter((p) => p !== title && LOC_RE.test(p) && !/^(full|part)[- ]?time$/i.test(p) && !/^\$/.test(p))
  return { company, title: title ? title.slice(0, 120) : null, location: loc.length ? loc.join(" | ").slice(0, 120) : null }
}

const RESTRICTION_PATTERNS: Array<[RegExp, string]> = [
  [/\b(us|usa|u\.s\.a?\.?|united states)[- ]?(only|based only)\b/i, "US only"],
  [/\bremote\s*\(\s*(us|usa|u\.s\.|united states)\s*(only)?\s*\)/i, "US only"],
  [/\bremote\s*[-–:,]?\s*(us|usa)\b(?!\s*(\/|,|and|or)\s*(eu|europe|uk|worldwide|global))/i, "US only"],
  [/\b(us|usa)\s*\/\s*canada\b|\bcanada\s*\/\s*(us|usa)\b|\bus or canada\b|\bus and canada\b/i, "US/Canada only"],
  [/\bnorth america\b.*\bonly\b|\bremote\s*\(\s*north america\s*\)/i, "North America only"],
  [/\bremote\s*\(\s*(eu|europe|emea|uk|eu\/uk)[^)]*\)|\b(eu|europe)[- ]?(only|based)\b|\beu timezones?\b/i, "EU/UK only"],
  [/\b(authorized|eligible|legally entitled) to work in the (us|united states|u\.s\.)\b|\bmust (be|reside|live)[^.\n]{0,40}\b(us|united states|u\.s\.)\b|\bus work authorization\b/i, "US work authorization"],
  [/\bno (visa )?sponsorship\b.*\b(us|united states)\b/i, "US work authorization"],
]

const INTL_RE = /\bworldwide\b|\banywhere in the world\b|\bglobal(ly)?\b|\blatam\b|latin america|south america|\bargentina\b|\bremote\s*\(\s*(global|anywhere|worldwide)/i

export function detectRestriction(text: string): string | null {
  const head = text.slice(0, 1200)
  for (const [re, label] of RESTRICTION_PATTERNS) if (re.test(head)) return label
  return null
}

const SALARY_RE =
  /(?:[$€£]|usd\s?|eur\s?|gbp\s?)\s?\d{2,3}(?:[.,]\d{3})?\s?[kK]?(?:\s?[-–—]\s?(?:[$€£]|usd\s?|eur\s?|gbp\s?)?\s?\d{2,3}(?:[.,]\d{3})?\s?[kK]?)?(?:\s?(?:\/|per\s)\s?(?:yr|year|mo|month|hr|hour))?(?:\s?(?:USD|EUR|GBP))?/i

export function detectSalary(text: string): string | null {
  const head = text.slice(0, 1500)
  const m = head.match(SALARY_RE)
  if (!m) return null
  const s = m[0].trim()
  // Skip lone small amounts like "$50" that are not a salary.
  const nums = (s.match(/\d+(?:[.,]\d+)?/g) ?? []).map((n) => Number(n.replace(",", "")))
  const max = Math.max(...nums)
  const hasK = /k/i.test(s)
  if (!hasK && max < 1000 && !/hr|hour/i.test(s)) return null
  return s
}

export function parseAd(raw: { id: number | string; text?: string | null; created_at?: string | null }, thread: string | null = null): JobAd | null {
  if (!raw.text) return null
  const text = htmlToText(raw.text)
  if (!text) return null
  // Job-seeker posts ("Location: ... / Willing to relocate: ...") sometimes land in the hiring thread.
  if (/^\s*location\s*:/i.test(text) && /willing to relocate|résumé|resume\/cv/i.test(text.slice(0, 600))) return null
  const { company, title, location } = parseHeader(text)
  const head = text.slice(0, 400)
  const remote = /\bremote\b/i.test(head) && !/\bno remote\b|\bremote(?: work)? is not\b/i.test(head)
  return {
    id: String(raw.id),
    title,
    company,
    location,
    date: raw.created_at ? raw.created_at.slice(0, 10) : null,
    url: HN_ITEM + raw.id,
    remote,
    restriction: detectRestriction(text),
    intlHint: INTL_RE.test(text.slice(0, 1500)),
    salary: detectSalary(text),
    thread,
    text,
  }
}

export function parseItemId(idOrUrl: string): string | null {
  const m = idOrUrl.match(/(?:[?&]id=)?(\d{4,})\s*$/)
  return m ? m[1] : null
}

/** All query tokens must appear as whole words/phrases (case-insensitive). */
export function matchesQuery(text: string, query: string): boolean {
  const tokens = query.toLowerCase().split(/\s+/).filter(Boolean)
  const hay = text.toLowerCase()
  return tokens.every((t) => {
    const esc = t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
    return new RegExp(`(^|[^a-z0-9])${esc}([^a-z0-9]|$)`).test(hay)
  })
}
