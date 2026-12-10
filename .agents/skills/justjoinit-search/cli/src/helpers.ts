// Data source: Just Join IT's public, server-rendered offer pages (Next.js App Router).
//   search: https://justjoin.it/job-offers/<location>[/<category>]?keyword=...  -> offers embedded in the
//           React Server Components payload (self.__next_f.push chunks)
//   detail: https://justjoin.it/job-offer/<slug>                                -> JSON-LD JobPosting
// No authentication. robots.txt disallows /api/ (never used here) and comma filter paths under
// /oferty-pracy/; /job-offers and /job-offer are allowed. Keep volume low: personal use only.

export const BASE_URL = "https://justjoin.it"

export function baseUrl(): string {
  const raw = (process.env.JUSTJOINIT_BASE_URL ?? "").trim()
  return (raw || BASE_URL).replace(/\/+$/, "")
}

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

const UA = "Mozilla/5.0 (compatible; justjoinit-cli/1.0)"

/** Server-side `published-date` buckets the site accepts. */
export const PUBLISHED_BUCKETS = [1, 7, 14, 30] as const

export const EXPERIENCE_LEVELS: Record<string, string> = {
  intern: "internship",
  internship: "internship",
  junior: "junior",
  mid: "mid",
  senior: "senior",
  expert: "expert",
  manager: "team-leader-manager",
  "c-level": "c-level",
}

export const EMPLOYMENT_TYPES: Record<string, string> = {
  b2b: "b2b",
  permanent: "permanent",
  "mandate-contract": "mandate-contract",
  "specific-task-contract": "specific-task-contract",
  internship: "internship",
}

export const WORKPLACE_TYPES = ["remote", "hybrid", "office"] as const

export interface SalaryEntry {
  from?: number | null
  to?: number | null
  currency?: string | null
  currencySource?: string | null
  type?: string | null
  unit?: string | null
  gross?: boolean | null
}

export interface JjitOffer {
  slug: string
  title?: string
  companyName?: string
  city?: string
  workplaceType?: string
  workingTime?: string
  experienceLevel?: string
  employmentTypes?: SalaryEntry[]
  requiredSkills?: string[]
  niceToHaveSkills?: string[]
  publishedAt?: string
  lastPublishedAt?: string
  expiredAt?: string
  applyUrl?: string | null
  multilocation?: { slug?: string; city?: string }[]
}

export interface Salary {
  type: string | null
  from: number | null
  to: number | null
  currency: string | null
  unit: string | null
  gross: boolean | null
}

export interface JobResult {
  id: string
  site: "justjoinit"
  title: string
  company: string | null
  location: string | null
  locations: string[]
  remote: boolean
  workplace_type: string | null
  working_time: string | null
  experience: string | null
  salary: Salary[]
  salary_text: string | null
  skills: string[]
  date: string | null
  expires: string | null
  url: string
  apply_url: string | null
}

export interface JobDetail {
  id: string
  site: "justjoinit"
  title: string
  company: string | null
  location: string | null
  locations: string[]
  remote: boolean
  employment_type: string[]
  applicant_location: string[]
  salary: Salary[]
  salary_text: string | null
  date: string | null
  expires: string | null
  url: string
  description: string | null
}

function sleep(ms: number): Promise<void> {
  return new Promise((r) => setTimeout(r, ms))
}

/**
 * GET an HTML page with exponential backoff + jitter on 429/5xx.
 * Returns null on 404 (unknown offer, unknown location/category, or a page past the end).
 */
export async function getHtml(pathAndQuery: string): Promise<string | null> {
  const url = `${baseUrl()}${pathAndQuery}`
  const maxRetries = 6
  let delay = 500
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    let response: Response
    try {
      response = await fetch(url, {
        headers: { "User-Agent": UA, Accept: "text/html" },
        redirect: "follow",
        signal: AbortSignal.timeout(30000),
      })
    } catch (e) {
      throw new Error(`could not reach Just Join IT at ${baseUrl()} (${e instanceof Error ? e.message : String(e)})`)
    }
    if (response.status === 429 || response.status >= 500) {
      if (attempt === maxRetries) throw new Error(`Just Join IT request failed: ${response.status} ${response.statusText}`)
      await sleep(delay + Math.floor(Math.random() * 500))
      delay = Math.min(delay * 2, 8000)
      continue
    }
    if (response.status === 404) return null
    if (!response.ok) throw new Error(`Just Join IT request failed: ${response.status} ${response.statusText}`)
    return response.text()
  }
  throw new Error("Just Join IT request failed after retries")
}

/** Lower-case ASCII slug: "Wrocław" -> "wroclaw", "Bielsko-Biała" -> "bielsko-biala". */
export function slugify(text: string): string {
  return text
    .toLowerCase()
    .replace(/ł/g, "l")
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
}

export interface SearchUrlOpts {
  query?: string
  location?: string
  category?: string
  workplace?: string
  withSalary?: boolean
  experience?: string
  employmentType?: string
  publishedDays?: number
  page: number
}

/** Smallest server-side `published-date` bucket that covers N days, or undefined beyond 30. */
export function publishedBucket(days: number | undefined): number | undefined {
  if (days === undefined) return undefined
  return PUBLISHED_BUCKETS.find((b) => b >= days)
}

export function searchPath(o: SearchUrlOpts): string {
  const segments = ["job-offers", o.location ? slugify(o.location) : "all-locations"]
  if (o.category) segments.push(slugify(o.category))
  const p = new URLSearchParams()
  if (o.query) p.set("keyword", o.query)
  if (o.workplace) p.set("remote-work-options", o.workplace)
  if (o.withSalary) p.set("with-salary", "yes")
  if (o.experience) p.set("experience-levels", o.experience)
  if (o.employmentType) p.set("employment-types", o.employmentType)
  if (o.publishedDays !== undefined) p.set("published-date", String(o.publishedDays))
  p.set("sortBy", "newest")
  if (o.page > 1) p.set("page", String(o.page))
  return `/${segments.join("/")}?${p.toString()}`
}

/** Concatenate the React Server Components payload pushed by `self.__next_f.push([1,"..."])` scripts. */
export function decodeFlight(html: string): string {
  const re = /self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)/g
  let out = ""
  for (const m of html.matchAll(re)) {
    try {
      out += JSON.parse(`"${m[1]}"`) as string
    } catch {
      // A chunk that is not a valid JSON string literal is skipped; the rest still parse.
    }
  }
  return out
}

/**
 * Return the JSON array that follows `"<key>":[` in text, matched with a string-aware
 * bracket scanner (the payload mixes JSON with RSC row markers, so it cannot be parsed whole).
 */
export function extractArray<T = unknown>(text: string, key: string, from = 0): T[] | null {
  const marker = `"${key}":[`
  const start = text.indexOf(marker, from)
  if (start === -1) return null
  const open = start + marker.length - 1
  let depth = 0
  let inString = false
  for (let i = open; i < text.length; i++) {
    const c = text[i]
    if (inString) {
      if (c === "\\") i++
      else if (c === '"') inString = false
      continue
    }
    if (c === '"') inString = true
    else if (c === "[" || c === "{") depth++
    else if (c === "]" || c === "}") {
      depth--
      if (depth === 0) {
        try {
          return JSON.parse(text.slice(open, i + 1)) as T[]
        } catch {
          return null
        }
      }
    }
  }
  return null
}

export interface ListingPage {
  offers: JjitOffer[]
  /** Offer-location count shown on the page ("66 job offers"): multi-city offers count once per city. */
  total: number | null
}

export function parseListing(html: string): ListingPage | null {
  const flight = decodeFlight(html)
  const offers = extractArray<JjitOffer>(flight, "offers")
  if (!offers) return null
  const count = flight.match(/"count":(\d+),"heading"/)
  return { offers: offers.filter((o) => o && typeof o.slug === "string"), total: count ? Number(count[1]) : null }
}

function round(n: number): number {
  return Math.round(n)
}

/** Only the employer's own figures (`currencySource: "original"`), not the site's currency conversions. */
export function originalSalaries(entries: SalaryEntry[] | undefined): Salary[] {
  return (entries ?? [])
    .filter((e) => e && (e.currencySource ?? "original") === "original" && (e.from != null || e.to != null))
    .map((e) => ({
      type: e.type ?? null,
      from: e.from != null ? round(e.from) : null,
      to: e.to != null ? round(e.to) : null,
      currency: e.currency ?? null,
      unit: e.unit ?? null,
      gross: typeof e.gross === "boolean" ? e.gross : null,
    }))
}

export function salaryText(salaries: Salary[]): string | null {
  if (salaries.length === 0) return null
  return salaries
    .map((s) => {
      const range = s.from != null && s.to != null && s.from !== s.to ? `${s.from}-${s.to}` : String(s.from ?? s.to)
      return `${range} ${s.currency ?? ""}/${s.unit ?? "?"}${s.type ? ` (${s.type})` : ""}`.replace(/ \//, "/")
    })
    .join("; ")
}

function day(iso: string | null | undefined): string | null {
  if (!iso) return null
  const m = iso.match(/^\d{4}-\d{2}-\d{2}/)
  return m ? m[0] : null
}

export function offerUrl(slug: string): string {
  return `${BASE_URL}/job-offer/${slug}`
}

export function toResult(o: JjitOffer): JobResult {
  const salary = originalSalaries(o.employmentTypes)
  const cities = (o.multilocation ?? []).map((m) => m.city).filter((c): c is string => Boolean(c))
  const locations = [...new Set(cities.length ? cities : o.city ? [o.city] : [])]
  return {
    id: o.slug,
    site: "justjoinit",
    title: (o.title ?? "").trim() || "(untitled)",
    company: o.companyName?.trim() || null,
    location: o.city?.trim() || locations[0] || null,
    locations,
    remote: o.workplaceType === "remote",
    workplace_type: o.workplaceType ?? null,
    working_time: o.workingTime ?? null,
    experience: o.experienceLevel ?? null,
    salary,
    salary_text: salaryText(salary),
    skills: [...(o.requiredSkills ?? [])],
    // `publishedAt` is a bump/refresh timestamp that can sit in the future; `lastPublishedAt`
    // matches the offer page's JSON-LD datePosted.
    date: day(o.lastPublishedAt) ?? day(o.publishedAt),
    expires: day(o.expiredAt),
    url: offerUrl(o.slug),
    apply_url: o.applyUrl || null,
  }
}

/** Accepts an offer slug or a justjoin.it offer URL; returns the slug. */
export function extractSlug(input: string): string | null {
  const trimmed = input.trim()
  if (!trimmed) return null
  let path = trimmed
  if (/^https?:\/\//i.test(trimmed)) {
    try {
      path = new URL(trimmed).pathname
    } catch {
      return null
    }
  }
  const last = path.split("/").filter(Boolean).pop() ?? ""
  return /^[a-z0-9][a-z0-9-]*$/i.test(last) ? last.toLowerCase() : null
}

function numericEntity(cp: number): string {
  return cp >= 0 && cp <= 0x10ffff ? String.fromCodePoint(cp) : ""
}

export function decodeHtmlEntities(text: string): string {
  return text
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&apos;/g, "'")
    .replace(/&nbsp;/g, " ")
    .replace(/&#(\d+);/g, (_, dec) => numericEntity(parseInt(dec, 10)))
    .replace(/&#[xX]([0-9a-fA-F]+);/g, (_, hex) => numericEntity(parseInt(hex, 16)))
    .replace(/&amp;/g, "&")
}

/** HTML description -> readable text (tags stripped, entities decoded, paragraph breaks kept). */
export function cleanHtml(html: string | null | undefined): string | null {
  if (!html) return null
  const withBreaks = html
    .replace(/<\s*br\s*\/?>/gi, "\n")
    .replace(/<\s*li[^>]*>/gi, "- ")
    .replace(/<\/(p|li|ul|ol|div|h\d)>/gi, "\n")
  const text = decodeHtmlEntities(withBreaks.replace(/<[^>]+>/g, ""))
    .replace(/[ \t]+/g, " ")
    .replace(/ *\n */g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
  return text || null
}

interface LdPlace {
  address?: { addressLocality?: string; addressCountry?: string }
}

interface LdJobPosting {
  "@type"?: string
  title?: string
  description?: string
  datePosted?: string
  validThrough?: string
  employmentType?: string | string[]
  jobLocationType?: string
  baseSalary?: {
    currency?: string
    value?: { unitText?: string; minValue?: number; maxValue?: number; value?: number }
  }
  hiringOrganization?: { name?: string }
  jobLocation?: LdPlace | LdPlace[]
  applicantLocationRequirements?: { name?: string } | { name?: string }[]
}

function asArray<T>(v: T | T[] | undefined | null): T[] {
  return v == null ? [] : Array.isArray(v) ? v : [v]
}

/** Find the JobPosting JSON-LD block on an offer page. */
export function findJobPosting(html: string): LdJobPosting | null {
  const re = /<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/gi
  for (const m of html.matchAll(re)) {
    try {
      for (const node of asArray(JSON.parse(m[1]) as LdJobPosting | LdJobPosting[])) {
        if (node && node["@type"] === "JobPosting") return node
      }
    } catch {
      // ignore a malformed block; another may hold the posting
    }
  }
  return null
}

export function parseDetail(html: string, slug: string): JobDetail | null {
  const jp = findJobPosting(html)
  if (!jp) return null
  const locations = [
    ...new Set(asArray(jp.jobLocation).map((p) => p?.address?.addressLocality).filter((c): c is string => Boolean(c))),
  ]
  const v = jp.baseSalary?.value
  const salary: Salary[] =
    v && (v.minValue != null || v.maxValue != null || v.value != null)
      ? [
          {
            type: null,
            from: v.minValue ?? v.value ?? null,
            to: v.maxValue ?? v.value ?? null,
            currency: jp.baseSalary?.currency ?? null,
            unit: v.unitText ? v.unitText.toLowerCase() : null,
            gross: null,
          },
        ]
      : []
  return {
    id: slug,
    site: "justjoinit",
    title: (jp.title ?? "").trim() || "(untitled)",
    company: jp.hiringOrganization?.name?.trim() || null,
    location: locations[0] ?? null,
    locations,
    remote: jp.jobLocationType === "TELECOMMUTE",
    employment_type: asArray(jp.employmentType),
    applicant_location: asArray(jp.applicantLocationRequirements)
      .map((r) => r?.name)
      .filter((n): n is string => Boolean(n)),
    salary,
    salary_text: salaryText(salary),
    date: day(jp.datePosted),
    expires: day(jp.validThrough),
    url: offerUrl(slug),
    description: cleanHtml(jp.description),
  }
}
