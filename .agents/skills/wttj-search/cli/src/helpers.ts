// Data source: Welcome to the Jungle (WTTJ, ex-Otta) public JSON API. No auth, no key.
// Search:  GET https://api.welcometothejungle.com/api/v3/public/jobs?job_title=<q>&page=<n>
//          (per_page is fixed at 10; any location param is ignored by the server,
//           so country / remote filtering is done client-side.)
// Detail:  GET https://api.welcometothejungle.com/api/v3/organizations/<org>/jobs/<slug>
//          (the public HTML pages are not what this CLI fetches.)
// The api.* host serves no robots.txt (404); www.welcometothejungle.com's robots.txt
// disallows query-string URLs, which this CLI never requests.

export const API = "https://api.welcometothejungle.com/api/v3"
export const SEARCH_URL = `${API}/public/jobs`
export const SITE = "https://www.welcometothejungle.com/en/companies"

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

const UA = "Mozilla/5.0 (compatible; welcometothejungle-cli/1.0)"

/** Fetch JSON with exponential backoff on 429/5xx. Returns null on a 404. */
export async function jsonFetch(url: string): Promise<any | null> {
  const maxRetries = 6
  let delay = 500
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    const response = await fetch(url, {
      headers: { "User-Agent": UA, Accept: "application/json", "Accept-Language": "en-US,en;q=0.9" },
      redirect: "follow",
      signal: AbortSignal.timeout(15000),
    })
    if (response.status === 429 || response.status >= 500) {
      if (attempt === maxRetries) {
        throw new Error(`Request failed: ${response.status} ${response.statusText}`)
      }
      const jitter = Math.floor(Math.random() * 500)
      await new Promise((r) => setTimeout(r, delay + jitter))
      delay = Math.min(delay * 2, 8000)
      continue
    }
    if (response.status === 404) return null
    if (!response.ok) {
      throw new Error(`Request failed: ${response.status} ${response.statusText}`)
    }
    return response.json()
  }
  throw new Error("Request failed after max retries")
}

export interface JobCard {
  id: string // "<orgSlug>/<jobSlug>" - the reference the detail command consumes
  title: string
  company: string | null
  location: string | null
  date: string | null
  url: string
  remote: string | null // fulltime | partial | punctual | no | unknown (WTTJ's own values)
  contractType: string | null
  experienceMin: number | null
  salary: string | null
}

export interface JobDetail extends JobCard {
  description: string | null
  educationLevel: string | null
  applyUrl: string | null
}

function numericEntity(cp: number): string {
  return cp >= 0 && cp <= 0x10ffff ? String.fromCodePoint(cp) : ""
}

export function decodeHtmlEntities(text: string): string {
  return text
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&apos;/g, "'")
    .replace(/&#(\d+);/g, (_, dec) => numericEntity(parseInt(dec, 10)))
    .replace(/&#[xX]([0-9a-fA-F]+);/g, (_, hex) => numericEntity(parseInt(hex, 16)))
    .replace(/&nbsp;/g, " ")
}

/** Turn the HTML description WTTJ returns into readable plain text. */
export function htmlToText(html: string): string {
  const withBreaks = html
    .replace(/<\s*br\s*\/?>/gi, "\n")
    .replace(/<\/(p|li|ul|ol|div|h\d)>/gi, "\n")
  return decodeHtmlEntities(withBreaks.replace(/<!--[\s\S]*?-->/g, " ").replace(/<[^>]+>/g, " "))
    .replace(/[ \t]+/g, " ")
    .replace(/ *\n */g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
}

interface Office {
  city?: string
  country_code?: string
}

function offices(raw: any): Office[] {
  const list: Office[] = []
  if (raw?.office) list.push(raw.office)
  if (Array.isArray(raw?.offices)) list.push(...raw.offices)
  return list
}

/** Country codes (upper-case ISO-3166 alpha-2) across all of a job's offices. */
export function countryCodes(raw: any): string[] {
  return offices(raw)
    .map((o) => (o?.country_code || "").toUpperCase())
    .filter(Boolean)
}

/** True when `countries` is empty or any of the job's offices is in one of them. */
export function matchesCountry(raw: any, countries: string[]): boolean {
  if (countries.length === 0) return true
  const codes = countryCodes(raw)
  return countries.some((c) => codes.includes(c))
}

/** True when `remote` is empty or equals the job's WTTJ remote policy. */
export function matchesRemote(raw: any, remote: string | undefined): boolean {
  if (!remote) return true
  return (raw?.remote || "unknown") === remote
}

function formatLocation(raw: any): string | null {
  const first = offices(raw)[0]
  const parts = first ? [first.city, first.country_code].filter(Boolean) : []
  const place = parts.join(", ")
  if (raw?.remote === "fulltime") return place ? `Remote (${place})` : "Remote"
  return place || null
}

function formatSalary(raw: any): string | null {
  const min = raw?.salary_min
  const max = raw?.salary_max
  if (min == null && max == null) return null
  const cur = raw?.salary_currency || ""
  const per = raw?.salary_period ? `/${String(raw.salary_period).replace("yearly", "yr").replace("monthly", "mo")}` : ""
  const money = (n: number) => `${cur} ${n.toLocaleString("en-US")}`.trim()
  if (min != null && max != null && min !== max) return `${money(min)}-${money(max)}${per}`
  return `${money(min ?? max)}${per}`
}

/** Map a raw search/detail job object to a JobCard (missing values are null). */
export function mapCard(raw: any): JobCard {
  const orgSlug = raw?.organization?.slug || ""
  const jobSlug = raw?.slug || ""
  return {
    id: orgSlug && jobSlug ? `${orgSlug}/${jobSlug}` : jobSlug,
    title: raw?.name ? decodeHtmlEntities(String(raw.name)).trim() : "(untitled)",
    company: raw?.organization?.name ? String(raw.organization.name).trim() : null,
    location: formatLocation(raw),
    date: raw?.published_at || null,
    url: orgSlug && jobSlug ? `${SITE}/${orgSlug}/jobs/${jobSlug}` : SITE,
    remote: raw?.remote || null,
    contractType: raw?.contract_type || null,
    experienceMin: typeof raw?.experience_min === "number" ? raw.experience_min : null,
    salary: formatSalary(raw),
  }
}

/** Parse "<org>/<slug>", an API URL, or a public WTTJ URL into {org, slug}. */
export function parseDetailRef(input: string): { org: string; slug: string } | null {
  const s = input.trim()
  const url =
    s.match(/organizations\/([^/]+)\/jobs\/([^/?#]+)/i) ||
    s.match(/companies\/([^/]+)\/jobs\/([^/?#]+)/i)
  if (url) return { org: url[1], slug: url[2] }
  const bare = s.match(/^([^/\s]+)\/([^/\s?#]+)$/)
  if (bare) return { org: bare[1], slug: bare[2] }
  return null
}

/** Map a raw detail `job` object to a JobDetail. */
export function parseJobDetail(raw: any): JobDetail {
  const card = mapCard(raw)
  return {
    ...card,
    description: raw?.description ? htmlToText(String(raw.description)) || null : null,
    educationLevel: raw?.education_level || null,
    applyUrl: raw?.apply_url || card.url,
  }
}
