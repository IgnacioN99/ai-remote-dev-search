# HiringCafe URL & API Reference

Reconnaissance recorded on 2026-11-06 for `https://hiring.cafe` (`https://hiringcafe.com`).

## 1. Domain & Access Rules

- **Redirect:** `https://hiring.cafe/*` returns `HTTP 308 Permanent Redirect` to `https://hiringcafe.com/*`. Always call `https://hiringcafe.com` directly to avoid an extra round-trip (and because `fetch` following a cross-origin 308 on `POST` may drop or re-issue headers).
- **`robots.txt` (`https://hiringcafe.com/robots.txt`):**
  - Explicitly allows: `/$`, `/job`, `/job/`, `/jobs`, `/jobs/`, `/ai-search/$`, `/recently-posted-jobs`, `/recently-posted-jobs/`.
  - Disallows: `/viewjob/`, `/org/`, `/company/`, `/b/`, `/req/`, `/board/`, `/*?searchState=*`, `/*?page=*`, `/*&page=*`, `/ai-search/*`.
  - `/api/mcp` and `/job/<id>` are **not** disallowed.
- **`llms.txt` (`https://hiringcafe.com/llms.txt`):** Public machine-readable index describing HiringCafe as a free job search engine indexing jobs directly from employer career sites.
- **Terms & Conditions (`https://hiringcafe.com/terms-and-conditions`):** Section 6 ("Intellectual Property") allows access for personal use and prohibits republishing, selling, reproducing, or redistributing material.
- **TLS / Runtime note:** Plain `curl` (OpenSSL TLS fingerprint) receives a Cloudflare `403` challenge on some HTML routes, whereas `bun`'s native `fetch` (BoringSSL) with `User-Agent: Mozilla/5.0 (compatible; hiringcafe-cli/1.0)` receives `200 OK` without requiring browser impersonation or third-party scraping proxies.

---

## 2. Search Endpoint (`POST https://hiringcafe.com/api/mcp`)

HiringCafe exposes an official, unauthenticated Model Context Protocol (MCP) JSON-RPC 2.0 server (`HiringCafe Job Search Claude Connector`, v1.0.0) at `https://hiringcafe.com/api/mcp`.

### Request Headers
```http
POST /api/mcp HTTP/2
Host: hiringcafe.com
User-Agent: Mozilla/5.0 (compatible; hiringcafe-cli/1.0)
Content-Type: application/json
Accept: application/json, text/event-stream
```

### Request Body (`tools/call` -> `search_jobs`)
```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "search_jobs",
    "arguments": {
      "search": "Ruby on Rails",
      "location": "South America",
      "workplace_types": ["Remote"],
      "employment_types": ["Full Time"],
      "seniority_levels": ["Senior Level"],
      "role_type": "Individual Contributor",
      "min_salary": 54000,
      "salary_frequency": "Yearly",
      "posted_salary_only": false,
      "posted_within_days": 14,
      "limit": 25,
      "max_per_company": 3
    }
  }
}
```

### Supported `search_jobs` Arguments

| Argument | Type | Values / Notes |
|----------|------|----------------|
| `search` | `string` | Job title or keywords (e.g. `"Ruby on Rails"`, `"Software Engineer"`, `"AI Engineer"`). |
| `location` | `string` | City (`"Buenos Aires"`), state (`"California"`), country (`"Argentina"`), region (`"South America"`, `"Latin America"`), or `"remote"`. |
| `workplace_types` | `string[]` | `"Remote"`, `"Hybrid"`, `"Onsite"`. |
| `employment_types` | `string[]` | `"Full Time"`, `"Part Time"`, `"Contract"`, `"Internship"`, `"Temporary"`, `"Seasonal"`, `"Volunteer"`. |
| `seniority_levels` | `string[]` | `"No Prior Experience Required"`, `"Entry Level"`, `"Mid Level"`, `"Senior Level"`. |
| `role_type` | `string` | `"Individual Contributor"` or `"People Manager"`. |
| `min_salary` | `number` | Minimum salary in the unit of `salary_frequency`. |
| `salary_frequency` | `string` | `"Yearly"` (default), `"Monthly"`, `"Weekly"`, `"Daily"`, `"Hourly"`. |
| `posted_salary_only` | `boolean` | Only return jobs where the employer published the pay range. |
| `posted_within_days` | `number` | Maximum posting age in calendar days (`1`, `7`, `14`, `21`, `30`, etc.). |
| `limit` | `number` | Number of jobs to return (`1`–`25`, default `10`). |
| `max_per_company` | `number` | Maximum jobs per employer (`1`–`5`, default `1`). |

### Response Structure

`result` contains both:
1. `result._meta["hiringcafe.com/job-cards"]`:
   ```json
   {
     "jobs": [
       {
         "id": "128a54ilqcj0qf9a",
         "title": "Senior Ruby on Rails Engineer",
         "company": "AssureSoft",
         "logo": "https://s2.googleusercontent.com/s2/favicons?domain=assuresoft.com&sz=128",
         "meta": [
           "South America · Remote",
           "Pay not listed",
           "Full Time · Senior Level"
         ],
         "url": "https://hiringcafe.com/job/senior-ruby-on-rails-engineer-assuresoft-south-america-128a54ilqcj0qf9a?utm_source=claude&utm_medium=llm-app&utm_campaign=mcp"
       }
     ],
     "shown": 5,
     "returned": 5,
     "total": 25
   }
   ```
2. `result.content[0].text`: Markdown blocks separated by `\n---\n` containing per-job bullets:
   - `### [<title>](<url>)`
   - `**<company>**`
   - `- **Location:** <location>`
   - `- **Workplace:** <Remote|Hybrid|Onsite>`
   - `- **Compensation:** <compensation>` (optional)
   - `- **Employment type:** <employmentType>`
   - `- **Seniority:** <seniority>`
   - `- **Posted:** <YYYY-MM-DD>`
   - `- **Job ID:** <id>`
   - Trailing paragraph: requirements summary.

---

## 3. Detail Endpoints

### Primary: `GET https://hiringcafe.com/job/<id-or-slug>`

Accepts either the 16-character alphanumeric `requisition_id` (e.g. `128a54ilqcj0qf9a`) or the full SEO slug (`senior-ruby-on-rails-engineer-assuresoft-south-america-128a54ilqcj0qf9a`). Returns `404` when the posting does not exist.

Inside `<script id="__NEXT_DATA__" type="application/json">`, `props.pageProps.job` holds:
- `requisition_id`: 16-char ID (`"128a54ilqcj0qf9a"`)
- `id` / `objectID`: internal ATS composite key (`"grnhse_assuresoften_4726725006"`)
- `source`: ATS identifier (`"grnhse"`, `"ashby"`, `"lever"`, `"wd"`, etc.)
- `board_token`: employer ATS board token
- `apply_url`: direct employer ATS application URL
- `is_expired`: boolean
- `job_information`:
  - `title`: string
  - `description`: full HTML job description
- `v5_processed_job_data`:
  - `company_name`, `company_website`, `company_tagline`, `company_sector_and_industry`
  - `formatted_workplace_location`, `workplace_type` (`"Remote"`, `"Hybrid"`, `"Onsite"`)
  - `workplace_countries` (`string[]`), `workplace_continents` (`string[]`), `is_workplace_worldwide_ok` (`boolean`)
  - `commitment` (`string[]`, e.g. `["Full Time"]`), `seniority_level`, `role_type`, `job_category`
  - `yearly_min_compensation`, `yearly_max_compensation`, `monthly_min_compensation`, `monthly_max_compensation`, `hourly_min_compensation`, `hourly_max_compensation`, `listed_compensation_currency`, `listed_compensation_frequency`, `is_compensation_transparent`
  - `technical_tools` (`string[]`), `requirements_summary` (`string`), `min_industry_and_role_yoe` (`number`)
  - `language_requirements` (`string[]`), `visa_sponsorship` (`boolean`)
  - `estimated_publish_date` (`ISO string`) / `estimated_publish_date_millis` (`number`)

### Fallback: `POST https://hiringcafe.com/api/mcp` (`get_job_details`)

Calls `tools/call` with `name: "get_job_details"` and `arguments: { "job_id": "<16-char-id>" }`. Returns a Markdown document with `# [Title](url)`, `**Company**`, metadata bullets (`Location`, `Workplace`, `Employment type`, `Seniority`, `Role type`, `Category`, `Years of experience`, `Technical tools`, `Posted`, `Job ID`, `View & apply`), `## Requirements summary`, and `## Full description`.
