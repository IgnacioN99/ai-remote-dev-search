// Data sources:
// 1. Search: HiringCafe's public MCP JSON-RPC 2.0 endpoint (`POST https://hiringcafe.com/api/mcp`, tool `search_jobs`).
// 2. Detail: HiringCafe's public job page (`GET https://hiringcafe.com/job/<id>`, `__NEXT_DATA__.props.pageProps.job`),
//    with automatic fallback to `POST https://hiringcafe.com/api/mcp` (`get_job_details`).
// Zero authentication and zero runtime dependencies; runs natively under `bun`.

export const BASE_URL = "https://hiringcafe.com"
export const MCP_URL = `${BASE_URL}/api/mcp`
export const JOB_PAGE_URL = `${BASE_URL}/job`

export const UA = "Mozilla/5.0 (compatible; hiringcafe-cli/1.0)"

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

export interface JobCard {
  id: string
  title: string
  company: string | null
  location: string | null
  date: string | null
  url: string
  workplace: string | null
  compensation: string | null
  employmentType: string | null
  seniority: string | null
  requirementsSummary: string | null
}

export interface JobDetail extends JobCard {
  description: string | null
  applyUrl: string | null
  atsSource: string | null
  roleType: string | null
  category: string | null
  yearsExperience: number | null
  technicalTools: string[]
  workplaceCountries: string[]
  workplaceContinents: string[]
  worldwideOk: boolean | null
  languageRequirements: string[]
  visaSponsorship: boolean | null
  isActive: boolean
}

export interface McpJobCardMeta {
  id?: string
  title?: string
  company?: string | null
  logo?: string | null
  meta?: string[]
  url?: string
}

export interface McpSearchResponse {
  result?: {
    content?: Array<{ type?: string; text?: string }>
    _meta?: {
      "hiringcafe.com/job-cards"?: {
        jobs?: McpJobCardMeta[]
        shown?: number
        returned?: number
        total?: number
      }
    }
    isError?: boolean
  }
  error?: {
    code?: number
    message?: string
  }
}

/**
 * Perform an HTTP request with exponential backoff + jitter on 429 and 5xx.
 * Returns `null` on 404.
 */
export async function fetchWithRetry(
  url: string,
  init: RequestInit = {},
): Promise<Response | null> {
  const maxRetries = 6
  let delay = 500

  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    const response = await fetch(url, {
      ...init,
      headers: {
        "User-Agent": UA,
        "Accept-Language": "en-US,en;q=0.9",
        ...(init.headers || {}),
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

    if (response.status === 404) return null
    if (!response.ok) {
      throw new Error(`Request failed: ${response.status} ${response.statusText}`)
    }
    return response
  }

  throw new Error("Request failed after max retries")
}

/** Call a tool on HiringCafe's public JSON-RPC 2.0 MCP endpoint. */
export async function callMcpTool(
  name: string,
  args: Record<string, unknown>,
): Promise<McpSearchResponse["result"]> {
  const res = await fetchWithRetry(MCP_URL, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json, text/event-stream",
    },
    body: JSON.stringify({
      jsonrpc: "2.0",
      id: 1,
      method: "tools/call",
      params: {
        name,
        arguments: args,
      },
    }),
  })

  if (!res) {
    throw new Error("MCP endpoint returned 404")
  }

  const payload = (await res.json()) as McpSearchResponse
  if (payload.error) {
    throw new Error(payload.error.message || "MCP JSON-RPC error")
  }
  if (payload.result?.isError) {
    const msg = payload.result.content?.[0]?.text || "MCP tool returned an error"
    throw new Error(msg)
  }
  return payload.result
}

/** Fetch a job detail HTML page (`GET https://hiringcafe.com/job/<id>`). Returns `""` on 404. */
export async function htmlFetch(url: string): Promise<string> {
  const res = await fetchWithRetry(url, {
    method: "GET",
    headers: {
      Accept: "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    },
  })
  if (!res) return ""
  return res.text()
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
    .replace(/\u00a0/g, " ")
}

export function htmlToText(html: string): string {
  if (!html) return ""
  const withStructure = html
    .replace(/<\s*br\s*\/?>/gi, "\n")
    .replace(/<\s*li[^>]*>/gi, "\n• ")
    .replace(/<\/(p|div|h[1-6]|ul|ol|tr|section|article)>/gi, "\n\n")
    .replace(/<[^>]+>/g, "")
  return decodeHtmlEntities(withStructure)
    .replace(/[ \t]+\n/g, "\n")
    .replace(/\n[ \t]+/g, "\n")
    .replace(/[ \t]{2,}/g, " ")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
}

/** Strip tracking query parameters (`?utm_source=...`) from a HiringCafe job URL. */
export function canonicalJobUrl(rawUrl: string, fallbackId: string): string {
  if (!rawUrl) return `${JOB_PAGE_URL}/${fallbackId}`
  try {
    const u = new URL(rawUrl, BASE_URL)
    return `${BASE_URL}${u.pathname}`
  } catch {
    return rawUrl.split("?")[0] || `${JOB_PAGE_URL}/${fallbackId}`
  }
}

/**
 * Normalize a HiringCafe job identifier from:
 * - a 16-char alphanumeric requisition ID (`128a54ilqcj0qf9a`)
 * - a full slug (`senior-ruby-on-rails-engineer-assuresoft-south-america-128a54ilqcj0qf9a`)
 * - a full URL (`https://hiringcafe.com/job/...` or `https://hiring.cafe/job/...`)
 */
export function normalizeId(input: string): { reqId: string; slugOrId: string } | null {
  const trimmed = (input || "").trim()
  if (!trimmed) return null

  let candidate = trimmed
  if (/^https?:\/\//i.test(trimmed)) {
    try {
      const u = new URL(trimmed)
      const m = u.pathname.match(/\/(?:job|req|viewjob)\/([^/?#]+)/i)
      if (!m) return null
      candidate = decodeURIComponent(m[1])
    } catch {
      return null
    }
  } else {
    candidate = candidate.split("?")[0].replace(/^\/+|\/+$/g, "")
    const m = candidate.match(/^(?:job|req|viewjob)\/([^/?#]+)$/i)
    if (m) candidate = m[1]
  }

  // Direct 16-char alphanumeric requisition ID (lowercase letters + digits, length 12..24)
  if (/^[a-z0-9]{12,24}$/i.test(candidate) && /\d/.test(candidate)) {
    return { reqId: candidate.toLowerCase(), slugOrId: candidate.toLowerCase() }
  }

  // Slug ending in `-<16-char-id>`
  const slugMatch = candidate.match(/-([a-z0-9]{12,24})$/i)
  if (slugMatch && /\d/.test(slugMatch[1])) {
    return { reqId: slugMatch[1].toLowerCase(), slugOrId: candidate }
  }

  return null
}

/**
 * Parse the MCP `search_jobs` response (`content[0].text` Markdown chunks +
 * `_meta["hiringcafe.com/job-cards"]`) into normalized `JobCard[]`.
 * Each Markdown card is parsed independently so a malformed chunk never breaks the rest.
 */
export function parseSearchResponse(result: McpSearchResponse["result"]): {
  total: number
  cards: JobCard[]
} {
  if (!result) return { total: 0, cards: [] }

  const metaCards = result._meta?.["hiringcafe.com/job-cards"]
  const metaById = new Map<string, McpJobCardMeta>()
  for (const item of metaCards?.jobs || []) {
    if (item?.id) metaById.set(item.id, item)
  }

  const markdown = result.content?.[0]?.text || ""
  const headerTotalMatch = markdown.match(/\(showing\s+\d+\s+of\s+([\d,]+)\s+matches\)/i)
  const parsedHeaderTotal = headerTotalMatch
    ? parseInt(headerTotalMatch[1].replace(/,/g, ""), 10)
    : undefined

  // Split markdown into individual `### [` job sections
  const chunks = markdown.split(/\n(?=### \[)/)
  const cards: JobCard[] = []
  const seenIds = new Set<string>()

  for (const chunk of chunks) {
    if (!chunk.trimStart().startsWith("### [")) continue

    const headingMatch = chunk.match(/^### \[([^\]]+)\]\(([^)]+)\)/m)
    const idMatch = chunk.match(/^- \*\*Job ID:\*\*\s*(\S+)/m)
    const rawUrl = headingMatch?.[2]?.trim() || ""
    const idFromHeading = rawUrl ? normalizeId(rawUrl)?.reqId : null
    const id = (idMatch?.[1]?.trim() || idFromHeading || "").toLowerCase()
    if (!id) continue

    const metaItem = metaById.get(id)
    const title = (headingMatch?.[1]?.trim() || metaItem?.title || "").trim()
    if (!title) continue

    const companyMatch = chunk.match(/^### \[[^\]]+\]\([^)]+\)\r?\n\*\*([^*]+)\*\*/m)
    const company = (companyMatch?.[1]?.trim() || metaItem?.company || null) ?? null

    const field = (label: string): string | null => {
      const re = new RegExp(`^- \\*\\*${label}:\\*\\*\\s*(.+)$`, "im")
      const m = chunk.match(re)
      return m ? m[1].trim() || null : null
    }

    const rawLoc = field("Location")
    const workplace = field("Workplace")
    const compensation = field("Compensation")
    const employmentType = field("Employment type")
    const seniority = field("Seniority")
    const date = field("Posted")

    let location: string | null = rawLoc
    if (rawLoc && workplace && !rawLoc.toLowerCase().includes(workplace.toLowerCase())) {
      location = `${rawLoc} (${workplace})`
    } else if (!rawLoc && workplace) {
      location = workplace
    }

    // Extract trailing summary paragraph after `- **Job ID:** ...`
    let requirementsSummary: string | null = null
    const afterJobId = chunk.split(/^- \*\*Job ID:\*\*.*$/m)[1]
    if (afterJobId) {
      const cleaned = afterJobId.replace(/\n---\s*$/, "").trim()
      if (cleaned) requirementsSummary = cleaned
    }

    seenIds.add(id)
    cards.push({
      id,
      title,
      company,
      location: location || null,
      date: date || null,
      url: canonicalJobUrl(rawUrl || metaItem?.url || "", id),
      workplace: workplace || null,
      compensation: compensation || null,
      employmentType: employmentType || null,
      seniority: seniority || null,
      requirementsSummary,
    })
  }

  // Fallback if `_meta.jobs` has entries that weren't in the markdown text
  for (const item of metaCards?.jobs || []) {
    if (!item?.id || !item?.title || seenIds.has(item.id)) continue
    const locMeta = item.meta?.[0] ? item.meta[0].replace(/\s*·\s*/g, " · ") : null
    const payMeta =
      item.meta?.[1] && !/pay not listed/i.test(item.meta[1]) ? item.meta[1] : null
    cards.push({
      id: item.id,
      title: item.title,
      company: item.company ?? null,
      location: locMeta,
      date: null,
      url: canonicalJobUrl(item.url || "", item.id),
      workplace: null,
      compensation: payMeta,
      employmentType: null,
      seniority: null,
      requirementsSummary: null,
    })
  }

  const total =
    typeof metaCards?.total === "number"
      ? metaCards.total
      : typeof parsedHeaderTotal === "number"
        ? parsedHeaderTotal
        : cards.length

  return { total, cards }
}

function formatCompensationFromV5(v5: Record<string, any>): string | null {
  const currency = typeof v5.listed_compensation_currency === "string" ? v5.listed_compensation_currency : "USD"
  const pairs: Array<[string, unknown, unknown]> = [
    ["yr", v5.yearly_min_compensation, v5.yearly_max_compensation],
    ["mo", v5.monthly_min_compensation, v5.monthly_max_compensation],
    ["hr", v5.hourly_min_compensation, v5.hourly_max_compensation],
  ]
  for (const [unit, minVal, maxVal] of pairs) {
    const min = typeof minVal === "number" && minVal > 0 ? minVal : null
    const max = typeof maxVal === "number" && maxVal > 0 ? maxVal : null
    if (min !== null && max !== null) {
      return min === max
        ? `${currency} ${min.toLocaleString("en-US")}/${unit}`
        : `${currency} ${min.toLocaleString("en-US")} – ${max.toLocaleString("en-US")}/${unit}`
    }
    if (min !== null) return `${currency} ${min.toLocaleString("en-US")}+/${unit}`
    if (max !== null) return `Up to ${currency} ${max.toLocaleString("en-US")}/${unit}`
  }
  return null
}

/**
 * Parse `<script id="__NEXT_DATA__">` from `GET https://hiringcafe.com/job/<id>`
 * into a structured `JobDetail`. Returns `null` if no job payload is present.
 */
export function parseJobDetailFromHtml(html: string, fallbackId: string): JobDetail | null {
  if (!html) return null
  const m = html.match(/<script id="__NEXT_DATA__"[^>]*>([\s\S]*?)<\/script>/i)
  if (!m) return null

  try {
    const data = JSON.parse(m[1])
    const job = data?.props?.pageProps?.job
    if (!job || typeof job !== "object") return null

    const v5: Record<string, any> = job.v5_processed_job_data || {}
    const info: Record<string, any> = job.job_information || {}

    const id = String(job.requisition_id || fallbackId)
    const title = String(info.title || v5.core_job_title || "").trim()
    if (!title) return null

    const company =
      typeof v5.company_name === "string" && v5.company_name.trim()
        ? v5.company_name.trim()
        : null
    const workplace =
      typeof v5.workplace_type === "string" && v5.workplace_type.trim()
        ? v5.workplace_type.trim()
        : null
    const rawLoc =
      typeof v5.formatted_workplace_location === "string" && v5.formatted_workplace_location.trim()
        ? v5.formatted_workplace_location.trim()
        : null
    const location =
      rawLoc && workplace && !rawLoc.toLowerCase().includes(workplace.toLowerCase())
        ? `${rawLoc} (${workplace})`
        : rawLoc || workplace || null

    let date: string | null = null
    if (typeof v5.estimated_publish_date === "string" && v5.estimated_publish_date.length >= 10) {
      date = v5.estimated_publish_date.slice(0, 10)
    } else if (typeof v5.estimated_publish_date_millis === "number") {
      date = new Date(v5.estimated_publish_date_millis).toISOString().slice(0, 10)
    }

    const commitment = Array.isArray(v5.commitment)
      ? v5.commitment.filter(Boolean).join(", ") || null
      : typeof v5.commitment === "string"
        ? v5.commitment
        : null

    const description =
      typeof info.description === "string" ? htmlToText(info.description) || null : null

    return {
      id,
      title,
      company,
      location,
      date,
      url: `${JOB_PAGE_URL}/${id}`,
      workplace,
      compensation: formatCompensationFromV5(v5),
      employmentType: commitment,
      seniority: typeof v5.seniority_level === "string" ? v5.seniority_level : null,
      requirementsSummary:
        typeof v5.requirements_summary === "string" ? v5.requirements_summary : null,
      description,
      applyUrl: typeof job.apply_url === "string" ? job.apply_url : null,
      atsSource: typeof job.source === "string" ? job.source : null,
      roleType: typeof v5.role_type === "string" ? v5.role_type : null,
      category: typeof v5.job_category === "string" ? v5.job_category : null,
      yearsExperience:
        typeof v5.min_industry_and_role_yoe === "number" ? v5.min_industry_and_role_yoe : null,
      technicalTools: Array.isArray(v5.technical_tools)
        ? v5.technical_tools.map(String)
        : [],
      workplaceCountries: Array.isArray(v5.workplace_countries)
        ? v5.workplace_countries.map(String)
        : [],
      workplaceContinents: Array.isArray(v5.workplace_continents)
        ? v5.workplace_continents.map(String)
        : [],
      worldwideOk:
        typeof v5.is_workplace_worldwide_ok === "boolean" ? v5.is_workplace_worldwide_ok : null,
      languageRequirements: Array.isArray(v5.language_requirements)
        ? v5.language_requirements.map(String)
        : [],
      visaSponsorship:
        typeof v5.visa_sponsorship === "boolean" ? v5.visa_sponsorship : null,
      isActive: !job.is_expired,
    }
  } catch {
    return null
  }
}

/**
 * Fallback parser for MCP `get_job_details` Markdown response.
 */
export function parseJobDetailFromMcpMarkdown(markdown: string, fallbackId: string): JobDetail | null {
  if (!markdown || !markdown.trim().startsWith("# [")) return null

  const headingMatch = markdown.match(/^# \[([^\]]+)\]\(([^)]+)\)/m)
  if (!headingMatch) return null

  const title = headingMatch[1].trim()
  const rawUrl = headingMatch[2].trim()
  const companyMatch = markdown.match(/^# \[[^\]]+\]\([^)]+\)\r?\n\*\*([^*]+)\*\*/m)
  const company = companyMatch?.[1]?.trim() || null

  const field = (label: string): string | null => {
    const re = new RegExp(`^- \\*\\*${label}:\\*\\*\\s*(.+)$`, "im")
    const m = markdown.match(re)
    return m ? m[1].trim() || null : null
  }

  const id = (field("Job ID") || fallbackId).toLowerCase()
  const rawLoc = field("Location")
  const workplace = field("Workplace")
  const location =
    rawLoc && workplace && !rawLoc.toLowerCase().includes(workplace.toLowerCase())
      ? `${rawLoc} (${workplace})`
      : rawLoc || workplace || null

  const toolsRaw = field("Technical tools")
  const technicalTools = toolsRaw
    ? toolsRaw
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean)
    : []

  const yoeRaw = field("Years of experience")
  const yearsExperience = yoeRaw && /^\d+$/.test(yoeRaw) ? parseInt(yoeRaw, 10) : null

  const reqSecMatch = markdown.match(/## Requirements summary\r?\n([\s\S]*?)(?=\r?\n## Full description|$)/i)
  const requirementsSummary = reqSecMatch?.[1]?.trim() || null

  const descSecMatch = markdown.match(/## Full description\r?\n([\s\S]*)$/i)
  const description = descSecMatch?.[1]?.trim() || null

  return {
    id,
    title,
    company,
    location,
    date: field("Posted"),
    url: canonicalJobUrl(rawUrl, id),
    workplace,
    compensation: field("Compensation"),
    employmentType: field("Employment type"),
    seniority: field("Seniority"),
    requirementsSummary,
    description,
    applyUrl: null,
    atsSource: null,
    roleType: field("Role type"),
    category: field("Category"),
    yearsExperience,
    technicalTools,
    workplaceCountries: [],
    workplaceContinents: [],
    worldwideOk: null,
    languageRequirements: [],
    visaSponsorship: null,
    isActive: true,
  }
}
