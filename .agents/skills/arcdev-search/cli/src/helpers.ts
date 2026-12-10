// Data source: Arc's public, server-rendered job pages (Next.js pages router, __NEXT_DATA__ JSON).
//   search: https://arc.dev/remote-jobs[/<category>]?countryCode=XX&jobTypes=...
//   detail: https://arc.dev/remote-jobs/details/<slug>-<key>  (Arc-vetted jobs)
//           https://arc.dev/remote-jobs/j/<slug>-<key>        (jobs Arc aggregates from company sites)
// No authentication. robots.txt allows these paths, but Arc's terms prohibit scripts that scrape
// the platform: personal use only, a couple of requests per run.

export const BASE_URL = "https://arc.dev"

export function baseUrl(): string {
  const raw = (process.env.ARCDEV_BASE_URL ?? "").trim()
  return (raw || BASE_URL).replace(/\/+$/, "")
}

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

const UA = "Mozilla/5.0 (compatible; arcdev-cli/1.0)"

/** `jobTypes` values the listing accepts (observed). */
export const JOB_TYPES = ["fulltime", "permanent", "freelance", "contract"] as const

export interface ArcCategory {
  name?: string
  urlString?: string
}

/** A job card from the listing's `arcJobs` (Arc-vetted, client often hidden) or `externalJobs`. */
export interface ArcCard {
  randomKey: string
  urlString: string
  title?: string
  jobType?: string
  experienceLevel?: string
  experienceLevels?: string[]
  requiredCountries?: string[]
  postedAt?: number
  minAnnualSalary?: number | null
  maxAnnualSalary?: number | null
  minHourlyRate?: number | null
  maxHourlyRate?: number | null
  timeZone?: string | null
  overlapHours?: number | null
  company?: { name?: string | null; urlString?: string | null } | null
  categories?: ArcCategory[]
}

export type Source = "arc" | "external"

export interface Salary {
  min_annual: number | null
  max_annual: number | null
  min_hourly: number | null
  max_hourly: number | null
}

export interface JobResult {
  id: string
  site: "arcdev"
  source: Source
  title: string
  company: string | null
  location: string
  countries: string[]
  remote: true
  type: string | null
  level: string | null
  salary: Salary | null
  salary_text: string | null
  timezone: string | null
  overlap_hours: number | null
  tags: string[]
  date: string | null
  url: string
}

export interface JobDetail extends JobResult {
  apply_url: string | null
  description: string | null
}

export interface FetchResult {
  status: number
  /** Path the content was finally served from (after redirects we chose to follow). */
  path: string
  html: string | null
  /** Set when a redirect was not followed (see fetchPage `follow`). */
  redirectTo: string | null
}

function sleep(ms: number): Promise<void> {
  return new Promise((r) => setTimeout(r, ms))
}

/**
 * GET a page with manual redirects (Arc answers unknown categories and wrong detail namespaces with a 308
 * to a *different* page, which must not be mistaken for a result). `follow(from, to)` decides per hop.
 * Exponential backoff + jitter on 429/5xx; 404 returns `{ status: 404, html: null }`.
 */
export async function fetchPage(
  path: string,
  follow: (fromPath: string, toPath: string) => boolean = () => false,
): Promise<FetchResult> {
  let current = path
  for (let hop = 0; hop <= 3; hop++) {
    const url = `${baseUrl()}${current}`
    const maxRetries = 6
    let delay = 500
    let response: Response | null = null
    for (let attempt = 0; attempt <= maxRetries; attempt++) {
      try {
        response = await fetch(url, {
          headers: { "User-Agent": UA, Accept: "text/html" },
          redirect: "manual",
          signal: AbortSignal.timeout(30000),
        })
      } catch (e) {
        throw new Error(`could not reach Arc at ${baseUrl()} (${e instanceof Error ? e.message : String(e)})`)
      }
      if (response.status === 429 || response.status >= 500) {
        if (attempt === maxRetries) throw new Error(`Arc request failed: ${response.status} ${response.statusText}`)
        await sleep(delay + Math.floor(Math.random() * 500))
        delay = Math.min(delay * 2, 8000)
        continue
      }
      break
    }
    const res = response!
    if (res.status >= 300 && res.status < 400) {
      const loc = res.headers.get("location")
      if (!loc) throw new Error(`Arc answered ${res.status} without a Location header`)
      const target = new URL(loc, url)
      const toPath = `${target.pathname}${target.search}`
      if (!follow(current, toPath)) return { status: res.status, path: current, html: null, redirectTo: toPath }
      current = toPath
      continue
    }
    if (res.status === 404) return { status: 404, path: current, html: null, redirectTo: null }
    if (!res.ok) throw new Error(`Arc request failed: ${res.status} ${res.statusText}`)
    return { status: res.status, path: current, html: await res.text(), redirectTo: null }
  }
  throw new Error(`Arc redirected too many times starting from ${path}`)
}

export interface NextData {
  page?: string
  props?: { pageProps?: Record<string, unknown> }
}

export function parseNextData(html: string): NextData | null {
  const m = html.match(/<script id="__NEXT_DATA__" type="application\/json"[^>]*>([\s\S]*?)<\/script>/)
  if (!m) return null
  try {
    return JSON.parse(m[1]) as NextData
  } catch {
    return null
  }
}

/** Lower-case category slug: "Ruby on Rails" -> "ruby-on-rails", "C++" -> "c_plus_plus", "C#" -> "c_sharp". */
export function categorySlug(text: string): string {
  return text
    .toLowerCase()
    .trim()
    .replace(/\+\+/g, "_plus_plus")
    .replace(/#/g, "_sharp")
    .replace(/\.js\b/g, "js")
    .replace(/[^a-z0-9_]+/g, "-")
    .replace(/^-+|-+$/g, "")
}

export function listingPath(category: string | undefined, country?: string, jobType?: string): string {
  const p = new URLSearchParams()
  if (country) p.set("countryCode", country.toUpperCase())
  if (jobType) p.set("jobTypes", jobType)
  const qs = p.toString()
  return `/remote-jobs${category ? `/${category}` : ""}${qs ? `?${qs}` : ""}`
}

/** Follow only category-to-category redirects (aliases such as rails -> ruby-on-rails), never to the bare listing. */
export function isCategoryAlias(_from: string, to: string): boolean {
  return /^\/remote-jobs\/[^/?]+(\?|$)/.test(to) && !/^\/remote-jobs\/(details|j|page)\b/.test(to)
}

export interface Listing {
  cards: { card: ArcCard; source: Source }[]
  totalExternal: number | null
  category: string | null
}

export function parseListing(html: string): Listing | null {
  const data = parseNextData(html)
  const pp = data?.props?.pageProps
  if (!pp || !data?.page?.startsWith("/remote-jobs")) return null
  const arc = Array.isArray(pp.arcJobs) ? (pp.arcJobs as ArcCard[]) : []
  const ext = Array.isArray(pp.externalJobs) ? (pp.externalJobs as ArcCard[]) : []
  if (!Array.isArray(pp.arcJobs) && !Array.isArray(pp.externalJobs)) return null
  const valid = (c: ArcCard) => Boolean(c && c.randomKey && c.urlString)
  return {
    cards: [
      ...arc.filter(valid).map((card) => ({ card, source: "arc" as const })),
      ...ext.filter(valid).map((card) => ({ card, source: "external" as const })),
    ],
    totalExternal: typeof pp.totalExternalJobCount === "number" ? pp.totalExternalJobCount : null,
    category: typeof pp.categoryUrlString === "string" ? pp.categoryUrlString : null,
  }
}

function epochDay(sec: number | null | undefined): string | null {
  return typeof sec === "number" && sec > 0 ? new Date(sec * 1000).toISOString().slice(0, 10) : null
}

function money(n: number): string {
  return n >= 1000 ? `${Math.round(n / 1000)}k` : String(n)
}

export function salaryOf(c: Pick<ArcCard, "minAnnualSalary" | "maxAnnualSalary" | "minHourlyRate" | "maxHourlyRate">): Salary | null {
  const s: Salary = {
    min_annual: c.minAnnualSalary ?? null,
    max_annual: c.maxAnnualSalary ?? null,
    min_hourly: c.minHourlyRate ?? null,
    max_hourly: c.maxHourlyRate ?? null,
  }
  return Object.values(s).some((v) => v !== null) ? s : null
}

export function salaryText(s: Salary | null): string | null {
  if (!s) return null
  const range = (a: number | null, b: number | null, fmt: (n: number) => string) =>
    a !== null && b !== null && a !== b ? `${fmt(a)}-${fmt(b)}` : fmt((a ?? b)!)
  const parts: string[] = []
  if (s.min_annual !== null || s.max_annual !== null) parts.push(`USD ${range(s.min_annual, s.max_annual, money)}/year`)
  if (s.min_hourly !== null || s.max_hourly !== null) parts.push(`USD ${range(s.min_hourly, s.max_hourly, String)}/hour`)
  return parts.join(" or ")
}

export function jobId(card: Pick<ArcCard, "urlString" | "randomKey">): string {
  return `${card.urlString}-${card.randomKey}`
}

export function jobUrl(id: string, source: Source): string {
  return `${BASE_URL}/remote-jobs/${source === "arc" ? "details" : "j"}/${id}`
}

export function toResult(card: ArcCard, source: Source): JobResult {
  const countries = [...(card.requiredCountries ?? [])]
  const salary = salaryOf(card)
  const id = jobId(card)
  const levels = card.experienceLevels?.length ? card.experienceLevels.join(", ") : card.experienceLevel ?? null
  return {
    id,
    site: "arcdev",
    source,
    title: (card.title ?? "").trim() || "(untitled)",
    company: card.company?.name?.trim() || null,
    location: countries.length === 0 ? "Remote (worldwide)" : countries.length <= 8 ? `Remote (${countries.join(", ")})` : `Remote (${countries.length} countries)`,
    countries,
    remote: true,
    type: card.jobType ?? null,
    level: levels || null,
    salary,
    salary_text: salaryText(salary),
    timezone: card.timeZone ?? null,
    overlap_hours: card.overlapHours ?? null,
    tags: (card.categories ?? []).map((c) => c.name).filter((n): n is string => Boolean(n)),
    date: epochDay(card.postedAt),
    url: jobUrl(id, source),
  }
}

/** Every query word must appear in the title, company or tags (case-insensitive). */
export function matchesQuery(r: JobResult, query: string): boolean {
  const hay = [r.title, r.company ?? "", r.tags.join(" ")].join(" ").toLowerCase()
  return query
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((w) => hay.includes(w))
}

/** Parse "<slug>-<key>", or an arc.dev job URL (which also tells the namespace). */
export function parseJobRef(input: string): { id: string; source: Source | null } | null {
  const trimmed = input.trim()
  if (!trimmed) return null
  let source: Source | null = null
  let last = trimmed
  if (/^https?:\/\//i.test(trimmed)) {
    let path: string
    try {
      path = new URL(trimmed).pathname
    } catch {
      return null
    }
    const m = path.match(/^\/remote-jobs\/(details|j)\/([^/]+)\/?$/)
    if (!m) return null
    source = m[1] === "details" ? "arc" : "external"
    last = m[2]
  }
  return /^[a-z0-9][a-z0-9-]*-[a-z0-9]{6,}$/i.test(last) ? { id: last.toLowerCase(), source } : null
}

/** Markdown description -> readable plain text. */
export function markdownToText(md: string | null | undefined): string | null {
  if (!md) return null
  const text = md
    .replace(/\r\n?/g, "\n")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label: string, href: string) => (label === href ? href : `${label} (${href})`))
    .replace(/^#{1,6}\s*/gm, "")
    .replace(/^-{3,}\s*$/gm, "")
    .replace(/^\s*[*+]\s+/gm, "- ")
    .replace(/(\*\*\*|\*\*|\*|___|__)(\S(?:.*?\S)?)\1/g, "$2")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\\([\\`*_{}[\]()#+\-.!])/g, "$1")
    .replace(/<[^>]+>/g, "")
    .replace(/[ \t]+$/gm, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
  return text || null
}

interface DetailJob extends ArcCard {
  description?: string | null
  url?: string | null
  jobLink?: string | null
  companyName?: string | null
  contractType?: string | null
  createdAt?: number
  timezone?: string | null
  closed?: boolean
}

/**
 * Map a detail page to JobDetail. Only whitelisted fields are read: the page also carries the Arc
 * recruiter's name and outreach tokens, which are never emitted.
 */
export function parseDetail(html: string, source: Source): JobDetail | null {
  const data = parseNextData(html)
  const job = data?.props?.pageProps?.job as DetailJob | undefined
  const expectedPage = source === "arc" ? "/remote-jobs/details/" : "/remote-jobs/j/"
  if (!job || !job.randomKey || !job.urlString || !data?.page?.startsWith(expectedPage)) return null
  const pageCompany = data.props?.pageProps?.company as { name?: string } | null | undefined
  const card: ArcCard = {
    ...job,
    jobType: job.jobType ?? job.contractType ?? undefined,
    postedAt: job.postedAt ?? job.createdAt,
    timeZone: job.timeZone ?? job.timezone ?? null,
    company: { name: job.company?.name ?? job.companyName ?? pageCompany?.name ?? null },
  }
  return {
    ...toResult(card, source),
    apply_url: job.url || job.jobLink || null,
    description: markdownToText(job.description),
  }
}
