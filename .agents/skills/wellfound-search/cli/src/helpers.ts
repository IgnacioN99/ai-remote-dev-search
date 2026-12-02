// Data source: Wellfound public role pages. No authentication required.
//   Listing: /role/r/<role> (remote), /role/l/<role>/<location>; both are Next.js pages whose
//            data sits in <script id="__NEXT_DATA__"> -> props.pageProps.apolloState.data.
//   Detail:  /jobs/<id>-<slug>; the posting is a schema.org JobPosting in <script type="application/ld+json">.
// robots.txt disallows /search and ?role= style parameters; this CLI uses neither.

export const BASE_URL = "https://wellfound.com"

const UA = "Mozilla/5.0 (compatible; wellfound-cli/1.0)"

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

/** Fetch HTML with exponential backoff on 429/5xx. Returns "" on a 404. */
export async function htmlFetch(url: string): Promise<string> {
  const maxRetries = 6
  let delay = 500
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    const response = await fetch(url, {
      headers: {
        "User-Agent": UA,
        Accept: "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
      },
      redirect: "manual",
      signal: AbortSignal.timeout(20000),
    })
    // An unknown role slug answers 3xx (to a generic page); report it as "not found"
    // instead of silently following into unrelated results.
    if (response.status >= 300 && response.status < 400) return ""
    if (response.status === 429 || response.status >= 500) {
      if (attempt === maxRetries) {
        throw new Error(`Request failed: ${response.status} ${response.statusText}`)
      }
      const jitter = Math.floor(Math.random() * 500)
      await new Promise((r) => setTimeout(r, delay + jitter))
      delay = Math.min(delay * 2, 8000)
      continue
    }
    if (response.status === 404) return ""
    if (!response.ok) {
      throw new Error(`Request failed: ${response.status} ${response.statusText}`)
    }
    return response.text()
  }
  throw new Error("Request failed after max retries")
}

export interface JobCard {
  id: string // "<listing-id>-<slug>"
  title: string
  company: string | null
  location: string | null
  date: string | null // YYYY-MM-DD the listing went live
  url: string
  jobType: string | null
  compensation: string | null
  remote: boolean
  remoteLocations: string[] // regions a remote hire may live in
  companySlug: string | null
  companySize: string | null
  yearsExperienceMin: number | null
}

export interface JobDetail {
  id: string
  title: string
  company: string | null
  location: string | null
  date: string | null
  url: string
  employmentType: string | null
  remote: boolean
  applicantLocations: string[]
  salary: string | null
  description: string | null
  validThrough: string | null
  isActive: boolean
}

/** Parse the JSON inside <script id="__NEXT_DATA__">. */
export function parseNextData(html: string): Record<string, any> | null {
  const m = html.match(/<script id="__NEXT_DATA__"[^>]*>([\s\S]*?)<\/script>/)
  if (!m) return null
  try {
    return JSON.parse(m[1])
  } catch {
    return null
  }
}

function asStrings(v: unknown): string[] {
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string" && x.length > 0) : []
}

function epochToDate(v: unknown): string | null {
  const n = typeof v === "string" ? Number(v) : typeof v === "number" ? v : NaN
  if (!Number.isFinite(n) || n <= 0) return null
  return new Date(n * 1000).toISOString().slice(0, 10)
}

export function jobUrl(id: string): string {
  return `${BASE_URL}/jobs/${id}`
}

/** Parse a listing page: the startups on this page and their highlighted job listings. */
export function parseListing(html: string): { cards: JobCard[]; total: number | null; pageCount: number | null } | null {
  const data = parseNextData(html)
  const state = data?.props?.pageProps?.apolloState?.data
  const talent = state?.ROOT_QUERY?.talent
  if (!state || !talent || typeof talent !== "object") return null
  const key = Object.keys(talent).find((k) => /JobSearchResults\(/.test(k) && Array.isArray((talent as any)[k]?.startups))
  if (!key) return null
  const results = (talent as any)[key]
  const cards: JobCard[] = []
  for (const sref of results.startups) {
    try {
      const startup = state[sref?.__ref]
      if (!startup) continue
      for (const lref of startup.highlightedJobListings ?? []) {
        const j = state[lref?.__ref]
        if (!j || !j.id || !j.title || !j.slug) continue
        const id = `${j.id}-${j.slug}`
        const remoteLocations = asStrings(j.acceptedRemoteLocationNames)
        const places = asStrings(j.locationNames)
        const remote = j.remote === true
        const location = remote
          ? remoteLocations.length
            ? `Remote (${remoteLocations.join(", ")})`
            : places.length
              ? `Remote (${places.join(", ")})`
              : "Remote"
          : places.join(", ") || null
        cards.push({
          id,
          title: String(j.title).trim(),
          company: typeof startup.name === "string" ? startup.name : null,
          location,
          date: epochToDate(j.liveStartAt),
          url: jobUrl(id),
          jobType: typeof j.jobType === "string" ? j.jobType : null,
          compensation: typeof j.compensation === "string" && j.compensation.trim() ? j.compensation.trim() : null,
          remote,
          remoteLocations,
          companySlug: typeof startup.slug === "string" ? startup.slug : null,
          companySize: typeof startup.companySize === "string" ? startup.companySize : null,
          yearsExperienceMin: typeof j.yearsExperienceMin === "number" ? j.yearsExperienceMin : null,
        })
      }
    } catch {
      // one malformed startup never breaks the rest
    }
  }
  const num = (v: unknown) => (typeof v === "number" ? v : typeof v === "string" && v !== "" ? Number(v) : null)
  return { cards, total: num(results.totalJobCount), pageCount: num(results.pageCount) }
}

/** Convert the posting's HTML description to readable text. */
export function htmlToText(html: string): string {
  return decodeEntities(
    html
      .replace(/<\s*br\s*\/?>/gi, "\n")
      .replace(/<\/(p|div|h[1-6]|ul|ol)>/gi, "\n\n")
      .replace(/<li[^>]*>/gi, "• ")
      .replace(/<\/li>/gi, "\n")
      .replace(/<[^>]+>/g, ""),
  )
    .replace(/[ \t]+\n/g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
}

function decodeEntities(text: string): string {
  const cp = (n: number) => (n >= 0 && n <= 0x10ffff ? String.fromCodePoint(n) : "")
  return text
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;|&apos;/g, "'")
    .replace(/&nbsp;/g, " ")
    .replace(/&#(\d+);/g, (_, d) => cp(parseInt(d, 10)))
    .replace(/&#[xX]([0-9a-fA-F]+);/g, (_, h) => cp(parseInt(h, 16)))
    .replace(/&amp;/g, "&")
}

function ldJobPosting(html: string): Record<string, any> | null {
  for (const m of html.matchAll(/<script type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/g)) {
    try {
      const d = JSON.parse(m[1])
      for (const x of Array.isArray(d) ? d : [d]) if (x?.["@type"] === "JobPosting") return x
    } catch {
      // try the next block
    }
  }
  return null
}

function salaryText(b: any): string | null {
  const v = b?.value
  if (!v || (v.minValue == null && v.maxValue == null)) return null
  const cur = b.currency ? `${b.currency} ` : ""
  const unit = v.unitText ? ` per ${String(v.unitText).toLowerCase()}` : ""
  return `${cur}${v.minValue ?? "?"} - ${v.maxValue ?? "?"}${unit}`
}

/** Parse a job page's JobPosting JSON-LD. */
export function parseJobDetail(html: string, id: string): JobDetail | null {
  const ld = ldJobPosting(html)
  if (!ld || !ld.title) return null
  const places: string[] = []
  for (const loc of Array.isArray(ld.jobLocation) ? ld.jobLocation : ld.jobLocation ? [ld.jobLocation] : []) {
    const a = loc?.address
    const parts = [a?.addressRegion, a?.addressCountry].filter((x) => typeof x === "string" && x)
    if (parts.length) places.push(parts.join(", "))
  }
  const reqs = Array.isArray(ld.applicantLocationRequirements) ? ld.applicantLocationRequirements : ld.applicantLocationRequirements ? [ld.applicantLocationRequirements] : []
  const applicantLocations = reqs.map((r: any) => r?.name).filter((x: unknown): x is string => typeof x === "string")
  const validThrough = typeof ld.validThrough === "string" ? ld.validThrough.slice(0, 10) : null
  return {
    id,
    title: String(ld.title).trim(),
    company: typeof ld.hiringOrganization?.name === "string" ? ld.hiringOrganization.name : null,
    location: places.join(" | ") || null,
    date: typeof ld.datePosted === "string" ? ld.datePosted.slice(0, 10) : null,
    url: jobUrl(id),
    employmentType: typeof ld.employmentType === "string" ? ld.employmentType : null,
    remote: ld.jobLocationType === "TELECOMMUTE",
    applicantLocations,
    salary: salaryText(ld.baseSalary),
    description: typeof ld.description === "string" ? htmlToText(ld.description) : null,
    validThrough,
    isActive: !validThrough || Date.parse(validThrough) >= Date.now() - 86400000,
  }
}

/** "Ruby on Rails" -> "ruby-on-rails" (Wellfound's role-slug convention). */
export function slugify(text: string): string {
  return text
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
}

/** Accept "<id>-<slug>", a bare numeric id, or a wellfound.com/jobs URL. */
export function normalizeId(input: string): string | null {
  const url = input.match(/\/jobs\/(\d+(?:-[a-z0-9-]+)?)/i)
  if (url) return url[1]
  const bare = input.trim().match(/^(\d+(?:-[a-z0-9-]+)?)$/i)
  return bare ? bare[1] : null
}
