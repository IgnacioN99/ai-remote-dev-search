// Data source: Remote Rocketship public job pages. No authentication required.
// Every /jobs/<topic>/ page and every /company/<slug>/jobs/<slug>/ page is a
// Next.js page that embeds its data as JSON in <script id="__NEXT_DATA__">, so we
// parse that JSON instead of scraping markup (see ../../url-reference.md).
// robots.txt disallows /api, so this CLI never touches it.

export const BASE_URL = "https://www.remoterocketship.com"

const UA = "Mozilla/5.0 (compatible; remoterocketship-cli/1.0)"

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
      redirect: "follow",
      signal: AbortSignal.timeout(20000),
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
    if (response.status === 404) return ""
    if (!response.ok) {
      throw new Error(`Request failed: ${response.status} ${response.statusText}`)
    }
    return response.text()
  }
  throw new Error("Request failed after max retries")
}

export interface JobCard {
  id: string // "<companySlug>/<jobSlug>"
  title: string
  company: string | null
  location: string | null
  date: string | null // YYYY-MM-DD (first seen by Remote Rocketship)
  url: string
  employmentType: string | null
  locationType: string | null
  salary: string | null
  techStack: string[]
  applyUrl: string | null
}

export interface JobDetail extends JobCard {
  description: string | null
  requirements: string | null
  benefits: string | null
  summary: string | null
  seniority: string | null
  experienceMonths: number | null
  requiredLanguages: string[]
  isActive: boolean
}

/** Pull the JSON object out of the page's __NEXT_DATA__ script tag. */
export function parseNextData(html: string): Record<string, any> | null {
  const m = html.match(/<script id="__NEXT_DATA__" type="application\/json">([\s\S]*?)<\/script>/)
  if (!m) return null
  try {
    return JSON.parse(m[1])
  } catch {
    return null
  }
}

/** Same string cleanup for every free-text field: normalize newlines, trim. */
function clean(text: unknown): string | null {
  if (typeof text !== "string") return null
  const t = text.replace(/\r\n?/g, "\n").replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim()
  return t || null
}

export function jobUrl(companySlug: string, jobSlug: string): string {
  return `${BASE_URL}/company/${companySlug}/jobs/${jobSlug}/`
}

function seniorityOf(j: Record<string, any>): string | null {
  const levels: string[] = []
  if (j.isEntryLevel) levels.push("entry")
  if (j.isJunior) levels.push("junior")
  if (j.isMidLevel) levels.push("mid")
  if (j.isSenior) levels.push("senior")
  if (j.isLead) levels.push("lead")
  return levels.length ? levels.join("/") : null
}

/** Convert one raw job object (listing or detail page) into a JobCard. */
export function toCard(j: Record<string, any>): JobCard | null {
  const companySlug = j.company?.slug
  const jobSlug = j.slug
  const title = clean(j.roleTitle)
  if (!companySlug || !jobSlug || !title) return null
  return {
    id: `${companySlug}/${jobSlug}`,
    title,
    company: clean(j.company?.name),
    location: clean(j.location),
    date: typeof j.created_at === "string" ? j.created_at.slice(0, 10) : null,
    url: jobUrl(companySlug, jobSlug),
    employmentType: clean(j.employmentType),
    locationType: clean(j.locationType),
    salary: clean(j.salaryRange?.salaryHumanReadableText),
    techStack: Array.isArray(j.techStack) ? j.techStack.filter((s: unknown) => typeof s === "string") : [],
    applyUrl: clean(j.url),
  }
}

/** Parse a /jobs/<topic>/ listing page. Each job is converted independently. */
export function parseListing(html: string): { cards: JobCard[]; total: number | null } | null {
  const data = parseNextData(html)
  const pp = data?.props?.pageProps
  if (!pp || !Array.isArray(pp.initialJobOpenings)) return null
  const cards: JobCard[] = []
  for (const raw of pp.initialJobOpenings) {
    try {
      const card = toCard({ ...raw, company: raw.company })
      if (card) cards.push(card)
    } catch {
      // one malformed job never breaks the rest
    }
  }
  return { cards, total: typeof pp.initialTotalJobCount === "number" ? pp.initialTotalJobCount : null }
}

/** Parse a single job page into a JobDetail. */
export function parseJobDetail(html: string, companySlug: string, jobSlug: string): JobDetail | null {
  const data = parseNextData(html)
  const j = data?.props?.pageProps?.jobOpening
  if (!j) return null
  const company = j.company ?? data?.props?.pageProps?.company ?? { slug: companySlug, name: null }
  const card = toCard({ ...j, company: { slug: company.slug ?? companySlug, name: company.name ?? null }, slug: j.slug ?? jobSlug })
  if (!card) return null
  const validUntil = typeof j.validUntilDate === "string" ? Date.parse(j.validUntilDate) : NaN
  const expired = !Number.isNaN(validUntil) && validUntil < Date.now()
  return {
    ...card,
    description: clean(j.roleDescription),
    requirements: clean(j.roleRequirements),
    benefits: clean(j.benefits),
    summary: clean(j.jobDescriptionSummary),
    seniority: seniorityOf(j),
    experienceMonths: typeof j.experienceRequirementsMonthsOfExperience === "number" ? j.experienceRequirementsMonthsOfExperience : null,
    requiredLanguages: Array.isArray(j.requiredLanguages) ? j.requiredLanguages : [],
    isActive: !j.dateDeleted && !expired,
  }
}

/** "Ruby on Rails" -> "ruby-on-rails" (the portal's topic-slug convention). */
export function slugify(query: string): string {
  return query
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
}

/**
 * Accept "<companySlug>/<jobSlug>" or a full job URL (with or without the
 * country prefix /us/ /ca/ /gb/ ...). Returns null when neither shape matches.
 */
export function normalizeId(input: string): { company: string; slug: string } | null {
  const url = input.match(/\/company\/([^/?#]+)\/jobs\/([^/?#]+)/)
  if (url) return { company: url[1], slug: url[2] }
  const bare = input.trim().replace(/^\/+|\/+$/g, "").match(/^([a-z0-9][a-z0-9._-]*)\/([a-z0-9][a-z0-9._-]*)$/i)
  if (bare) return { company: bare[1], slug: bare[2] }
  return null
}
