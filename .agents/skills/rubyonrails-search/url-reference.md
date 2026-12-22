# Rails Job Board URL & API reference

Checked 2026-12-10. Re-verify here first if the CLI starts returning errors.

## Access
- Site: `https://jobs.rubyonrails.org` (public, no login needed to read postings)
- `robots.txt`: only a comment line, so every path is allowed.
- The site links its own feeds: `/jobs.json` and `/jobs.rss`. `/jobs.atom` returns 406.
- About 10 active postings at a time.

## Search endpoint
`GET https://jobs.rubyonrails.org/jobs.json`

Returns a JSON **array** of every active job, newest first. No pagination: `?page=2` returns 404 `{"error":"Not found"}`.

| Param | Effect |
|-------|--------|
| `q` | Keyword search, server-side (`q=latin` returned 2 of 10, `q=zzzqqq` returned 0) |
| `term` | Job type: `1` Full-time, `2` Part-time, `3` Freelance, `4` Contract, `5` Internship (from the homepage filter links `/?term=N`) |
| `category` | Seniority: `300` Senior, `301` Mid-level, `302` Junior (`/?category=N`) |
| `arrangement`, `remote` | **Ignored** (hybrid jobs still returned): the CLI filters `arrangement` client-side |

## Detail endpoint
`GET https://jobs.rubyonrails.org/jobs/<id>.json` (the slug suffix is optional). Unknown id: 404.
The HTML page is the same path without `.json`.

## Job fields

| Field | Notes |
|-------|-------|
| `id` | Integer, used as CLI `id` |
| `title` | May carry trailing spaces (trimmed) |
| `description` | Markdown with `\r\n` line breaks |
| `location` | Free text; for remote jobs it names the eligible regions |
| `arrangement` | `remote` / `hybrid` / `onsite` |
| `salary` | Free text, often empty |
| `salary_currency`, `salary_period` | Always present, even without a salary; `salary_period` defaults to `monthly` and is unreliable |
| `company`, `company_website` | Plain text / URL |
| `application_type` | `url` (then `application_url`) or `email` (then `application_email`) |
| `term`, `category` | `{ id, name }`: job type and seniority |
| `url` | `https://jobs.rubyonrails.org/jobs/<id>-<slug>.json` (the CLI strips `.json` for the human page) |
| `created_at` | ISO 8601 timestamp |
| `logo`, `preview_image_url`, `plan` | Not used (`plan` is the paid listing tier) |
