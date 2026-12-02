# Arbeitnow URL & API reference

Checked 2026-11-06. Re-verify here first if the CLI starts returning errors.

## Access
- Site: `https://www.arbeitnow.com` (public, no login required)
- `robots.txt`: `User-agent: *` / `Disallow:` (nothing) / `Disallow: /*?__hstc`. The API path is allowed.
- API terms (from `meta.terms`): "free public API for jobs, please do not abuse. I would appreciate linking back to the site." Docs: `https://www.arbeitnow.com/blog/job-board-api`
- Jobs update hourly, ordered by `created_at` descending.

## Endpoint
`GET https://www.arbeitnow.com/api/job-board-api`

| Param | Effect |
|-------|--------|
| `page` | 1-indexed page, 300 jobs per page. `links.next` is `null` on the last page |
| `visa_sponsorship=true` | Server-side filter (fewer results). **Only filter observed to work** |
| `search`, `q`, `remote` | **Ignored** server-side (identical results to unfiltered) — the CLI filters client-side |

No detail endpoint: the CLI finds a single job by scanning pages for its slug.

## Response
```
{ "data": [Job], "links": { "first", "last", "prev", "next" }, "meta": { "current_page", "per_page": 300, "terms", "info", ... } }
```

Job fields:

| Field | Notes |
|-------|-------|
| `slug` | Unique id, ends in a numeric id (`...-stuttgart-376745`) — used as CLI `id` |
| `title`, `company_name` | Plain text |
| `description` | HTML (usually real tags; sometimes HTML-escaped `&lt;p&gt;`) |
| `remote` | boolean |
| `url` | `https://www.arbeitnow.com/jobs/companies/<company>/<slug>` |
| `tags` | Category strings, e.g. `Sales`, `IT Security` |
| `job_types` | German/English labels |
| `location` | Free text, may be empty |
| `created_at` | Unix epoch seconds |

## Quirks
- Empty `location` for some remote postings.
- Descriptions end with `Find <a href="https://www.arbeitnow.com">Jobs in Germany</a> on Arbeitnow`.
