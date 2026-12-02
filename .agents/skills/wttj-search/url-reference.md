# Welcome to the Jungle API reference

Public, unauthenticated JSON API. Verified live 2026-11-06. Approach cross-checked against
the `wttj-search` skill in `anjolok1997/ai-job-search-uk` (code re-written, not copied).

## Search

`GET https://api.welcometothejungle.com/api/v3/public/jobs?job_title=<q>&page=<n>`

| Param | Meaning |
|-------|---------|
| `job_title` | Free-text query (required) |
| `page` | 1-indexed, 10 per page (`per_page` fixed) |
| `location` | Accepted but ignored: results stay global |

Response: `{ data: [...], metadata: { total, page, per_page, page_count } }`. Job fields used:
`name`, `slug`, `organization{slug,name}`, `office{city,country_code}`, `offices[]`, `remote`
(`fulltime|partial|punctual|no|unknown`), `contract_type`, `published_at`, `experience_min`,
`salary_min/max/currency/period`. No description in search results.

## Detail

`GET https://api.welcometothejungle.com/api/v3/organizations/<orgSlug>/jobs/<jobSlug>` returns
`{ job: {...} }` with the HTML `description`, `education_level`, `apply_url`. Unknown job = 404.

## Public listing URL

`https://www.welcometothejungle.com/en/companies/<orgSlug>/jobs/<jobSlug>` (human view only).

## Access notes

- `www.welcometothejungle.com/robots.txt` disallows `/*?` and `*/jobs?query=*`; the website's
  search is client-side Algolia with keys from runtime config. The CLI uses neither.
- `api.welcometothejungle.com/robots.txt` returns 404 (no rules).
- Server-side filtering by country/remote is not available; the CLI filters client-side and scans up to 15 pages.
