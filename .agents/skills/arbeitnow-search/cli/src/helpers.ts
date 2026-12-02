// Data source: Arbeitnow free public job-board API (GET https://www.arbeitnow.com/api/job-board-api)
// No authentication. The API terms ask clients not to abuse it and to link back to the site.

export const DEFAULT_API_URL = "https://www.arbeitnow.com/api/job-board-api"

export function apiUrl(): string {
  const raw = (process.env.ARBEITNOW_API_URL ?? "").trim()
  return raw || DEFAULT_API_URL
}

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

const UA = "Mozilla/5.0 (compatible; arbeitnow-cli/1.0)"

export interface ArbeitnowJob {
  slug: string
  company_name?: string
  title?: string
  description?: string
  remote?: boolean
  url?: string
  tags?: string[]
  job_types?: string[]
  location?: string
  created_at?: number
}

export interface ArbeitnowResponse {
  data?: ArbeitnowJob[]
  links?: { next?: string | null }
  meta?: { current_page?: number; per_page?: number }
}

export interface JobResult {
  id: string
  site: "arbeitnow"
  title: string
  company: string | null
  location: string | null
  remote: boolean
  type: string | null
  url: string
  apply_url: string
  date: string | null
  tags: string[]
  description: string | null
}

function sleep(ms: number): Promise<void> {
  return new Promise((r) => setTimeout(r, ms))
}

/**
 * GET one page of the job-board API with exponential backoff + jitter on 429/5xx.
 * Returns null on 404 (e.g. a page beyond the end) instead of throwing.
 */
export async function apiGet(
  params: Record<string, string | number> = {},
): Promise<ArbeitnowResponse | null> {
  const query = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== "") query.set(k, String(v))
  }
  const qStr = query.toString()
  const url = qStr ? `${apiUrl()}?${qStr}` : apiUrl()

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
      throw new Error(
        `could not reach the Arbeitnow API at ${apiUrl()} (${e instanceof Error ? e.message : String(e)})`,
      )
    }

    if (response.status === 429 || response.status >= 500) {
      if (attempt === maxRetries) {
        throw new Error(`Arbeitnow API request failed: ${response.status} ${response.statusText}`)
      }
      await sleep(delay + Math.floor(Math.random() * 500))
      delay = Math.min(delay * 2, 8000)
      continue
    }
    if (response.status === 404) return null
    if (!response.ok) {
      throw new Error(`Arbeitnow API request failed: ${response.status} ${response.statusText}`)
    }
    const data = (await response.json().catch(() => null)) as ArbeitnowResponse | null
    if (!data || !Array.isArray(data.data)) {
      throw new Error("Arbeitnow API returned an unexpected response (no 'data' array)")
    }
    return data
  }
  throw new Error("Arbeitnow API request failed after retries")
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
  // Some postings ship their markup HTML-escaped (&lt;p&gt;...): decode once first so the tags
  // are real tags again and get stripped below.
  const source = /&lt;\/?[a-z]/i.test(html) && !/<[a-z][^>]*>/i.test(html) ? decodeHtmlEntities(html) : html
  const withBreaks = source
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

/** Accepts a slug, a numeric trailing id, or a full arbeitnow.com job URL; returns the slug. */
export function extractSlug(input: string): string | null {
  const trimmed = input.trim()
  if (!trimmed) return null
  let path = trimmed
  try {
    if (/^https?:\/\//i.test(trimmed)) path = new URL(trimmed).pathname
  } catch {
    return null
  }
  const last = path.split("/").filter(Boolean).pop()
  return last ? last.toLowerCase() : null
}

/** The numeric suffix of a slug ("...-stuttgart-376745" -> "376745"), if any. */
export function numericSuffix(slug: string): string | null {
  const m = slug.match(/-(\d+)$/)
  return m ? m[1] : /^\d+$/.test(slug) ? slug : null
}

export function toResult(job: ArbeitnowJob): JobResult {
  const url = job.url || `https://www.arbeitnow.com/jobs/${job.slug}`
  return {
    id: job.slug,
    site: "arbeitnow",
    title: decodeHtmlEntities(job.title || "(untitled)"),
    company: job.company_name ? decodeHtmlEntities(job.company_name) : null,
    location: job.location?.trim() || null,
    remote: job.remote === true,
    type: job.job_types && job.job_types.length > 0 ? job.job_types.join(", ") : null,
    url,
    apply_url: url,
    date: job.created_at ? new Date(job.created_at * 1000).toISOString().slice(0, 10) : null,
    tags: job.tags || [],
    description: cleanHtml(job.description),
  }
}
