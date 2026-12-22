// Data source: the Rails Job Board's public JSON feed (https://jobs.rubyonrails.org/jobs.json)
// and per-job JSON (https://jobs.rubyonrails.org/jobs/<id>.json). No authentication.
// robots.txt allows every path. Keep volume low: one request per search, one per detail.

export const BASE_URL = "https://jobs.rubyonrails.org"

export function baseUrl(): string {
  const raw = (process.env.RUBYONRAILS_BASE_URL ?? "").trim()
  return (raw || BASE_URL).replace(/\/+$/, "")
}

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

const UA = "Mozilla/5.0 (compatible; rubyonrails-cli/1.0)"

/** Job types ("term") and seniority levels ("category") the board filters on server-side. */
export const TERMS: Record<string, number> = {
  "full-time": 1,
  "part-time": 2,
  freelance: 3,
  contract: 4,
  internship: 5,
}
export const LEVELS: Record<string, number> = { senior: 300, mid: 301, "mid-level": 301, junior: 302 }

export interface RorJob {
  id: number
  title?: string
  description?: string
  location?: string
  arrangement?: string
  salary?: string
  salary_currency?: string
  salary_period?: string
  company?: string
  company_website?: string
  application_type?: string
  application_url?: string | null
  application_email?: string | null
  term?: { id?: number; name?: string } | null
  category?: { id?: number; name?: string } | null
  url?: string
  created_at?: string
}

export interface JobResult {
  id: string
  site: "rubyonrails"
  title: string
  company: string | null
  location: string | null
  remote: boolean
  arrangement: string | null
  type: string | null
  level: string | null
  salary: string | null
  salary_currency: string | null
  salary_period: string | null
  date: string | null
  url: string
  apply_url: string | null
  company_website: string | null
}

export interface JobDetail extends JobResult {
  apply_email: string | null
  description: string | null
}

function sleep(ms: number): Promise<void> {
  return new Promise((r) => setTimeout(r, ms))
}

/**
 * GET a JSON document with exponential backoff + jitter on 429/5xx.
 * Returns null on 404 (unknown job, or a page past the end) instead of throwing.
 */
export async function getJson<T>(pathAndQuery: string): Promise<T | null> {
  const url = `${baseUrl()}${pathAndQuery}`
  const maxRetries = 6
  let delay = 500
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    let response: Response
    try {
      response = await fetch(url, {
        headers: { "User-Agent": UA, Accept: "application/json" },
        redirect: "follow",
        signal: AbortSignal.timeout(20000),
      })
    } catch (e) {
      throw new Error(`could not reach the Rails Job Board at ${baseUrl()} (${e instanceof Error ? e.message : String(e)})`)
    }
    if (response.status === 429 || response.status >= 500) {
      if (attempt === maxRetries) throw new Error(`Rails Job Board request failed: ${response.status} ${response.statusText}`)
      await sleep(delay + Math.floor(Math.random() * 500))
      delay = Math.min(delay * 2, 8000)
      continue
    }
    if (response.status === 404) return null
    if (!response.ok) throw new Error(`Rails Job Board request failed: ${response.status} ${response.statusText}`)
    const data = (await response.json().catch(() => undefined)) as T | undefined
    if (data === undefined) throw new Error("Rails Job Board returned a response that is not JSON")
    return data
  }
  throw new Error("Rails Job Board request failed after retries")
}

/** Build the jobs.json query string from server-side filters. */
export function listingPath(opts: { query?: string; term?: number; category?: number }): string {
  const params = new URLSearchParams()
  if (opts.query) params.set("q", opts.query)
  if (opts.term !== undefined) params.set("term", String(opts.term))
  if (opts.category !== undefined) params.set("category", String(opts.category))
  const qs = params.toString()
  return qs ? `/jobs.json?${qs}` : "/jobs.json"
}

/** Markdown description -> readable plain text (emphasis markers dropped, links kept as "text (url)"). */
export function markdownToText(md: string | null | undefined): string | null {
  if (!md) return null
  const text = md
    .replace(/\r\n?/g, "\n")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label: string, href: string) => (label === href ? href : `${label} (${href})`))
    .replace(/^#{1,6}\s*/gm, "")
    .replace(/^\s*[*+]\s+/gm, "- ")
    .replace(/(\*\*\*|\*\*|\*|___|__)(\S(?:.*?\S)?)\1/g, "$2")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/<[^>]+>/g, "")
    .replace(/[ \t]+$/gm, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
  return text || null
}

/** Accepts a numeric id, a "<id>-<slug>" id, or a jobs.rubyonrails.org job URL; returns the numeric id. */
export function extractId(input: string): string | null {
  const trimmed = input.trim()
  if (!trimmed) return null
  let last = trimmed
  if (/^https?:\/\//i.test(trimmed)) {
    try {
      last = new URL(trimmed).pathname.split("/").filter(Boolean).pop() ?? ""
    } catch {
      return null
    }
  }
  const m = last.replace(/\.json$/i, "").match(/^(\d+)(?:-|$)/)
  return m ? m[1] : null
}

function nonEmpty(v: string | null | undefined): string | null {
  const t = (v ?? "").trim()
  return t ? t : null
}

export function toResult(job: RorJob): JobResult {
  const pageUrl = job.url ? job.url.replace(/\.json$/i, "") : `${BASE_URL}/jobs/${job.id}`
  const salary = nonEmpty(job.salary)
  const arrangement = nonEmpty(job.arrangement)?.toLowerCase() ?? null
  return {
    id: String(job.id),
    site: "rubyonrails",
    title: nonEmpty(job.title) ?? "(untitled)",
    company: nonEmpty(job.company),
    location: nonEmpty(job.location),
    remote: arrangement === "remote",
    arrangement,
    type: nonEmpty(job.term?.name),
    level: nonEmpty(job.category?.name),
    salary,
    // Currency and period come with every job even when no salary is published: only report them with a salary.
    salary_currency: salary ? nonEmpty(job.salary_currency) : null,
    salary_period: salary ? nonEmpty(job.salary_period) : null,
    date: job.created_at ? job.created_at.slice(0, 10) : null,
    url: pageUrl,
    apply_url: nonEmpty(job.application_url ?? undefined),
    company_website: nonEmpty(job.company_website),
  }
}

export function toDetail(job: RorJob): JobDetail {
  return {
    ...toResult(job),
    apply_email: nonEmpty(job.application_email ?? undefined),
    description: markdownToText(job.description),
  }
}
