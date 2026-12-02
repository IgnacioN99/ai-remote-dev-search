# Remote Rocketship — URL & data reference

Base: `https://www.remoterocketship.com`. Pages are server-rendered Next.js; all data is in
`<script id="__NEXT_DATA__" type="application/json">` → `props.pageProps`. The honest
`User-Agent: Mozilla/5.0 (compatible; remoterocketship-cli/1.0)` is accepted (HTTP 200).

## robots.txt (checked 2026-11-06)

Disallowed: `/api` (except `/api/`, `/api-docs`), `/account`, `/applied-jobs`, `/saved-jobs`,
`/onboard*`, `/join`, `/google`, `/linkedin`, and a few others. **Allowed**: `/jobs/...` and
`/company/.../jobs/...`. The CLI only fetches those two shapes.

## Search / listing

`GET /jobs/<topic-slug>/[?locations=<value>][&keywords=<token>]`

| Part | Notes |
|------|-------|
| `<topic-slug>` | kebab-case topic. Known to exist: `ruby-on-rails`, `ruby`, `backend-engineer`, `software-engineer`. Unknown slugs return **404**. |
| `locations` | Region/country filter; verified `Argentina` (24 Rails results), `Worldwide`. The singular `location` param is ignored. Also `/country/<name>/jobs/<topic>/` works. |
| `keywords` | **Single token only** — a space (`%20` or `+`) returns 404. |
| pagination | **None available.** `page`, `p`, `offset`, `start` are all ignored (page 1 returned every time); the site paginates through `/api`, which robots.txt disallows. |
| sort | Not controllable; results are returned in the site's own order. |

Response: `pageProps.initialJobOpenings` (20 jobs), `initialTotalJobCount` (total matching the filter),
`initialWeeklyNewCount`. Per job (listing):

| Field | Meaning |
|-------|---------|
| `roleTitle`, `slug`, `company.slug`, `company.name` | title / identifiers (`id` = `company.slug/slug`) |
| `created_at` | first seen by Remote Rocketship (used as `date`) |
| `location`, `locationType`, `employmentType` | region label, `remote`, `full-time`/`contract`... |
| `salaryRange.salaryHumanReadableText` | published range, else `null` |
| `techStack[]`, `requiredLanguages[]`, `isJunior/isMidLevel/isSenior/isLead` | stack and level flags |
| `url` | original posting (apply link) |

## Detail

`GET /company/<company-slug>/jobs/<job-slug>/` (also served under `/us/`, `/ca/`, `/gb/` prefixes; the
unprefixed form works for all and is canonical).
Data in `pageProps.jobOpening`: everything above plus `roleDescription`, `roleRequirements`, `benefits`,
`jobDescriptionSummary`, `experienceRequirementsMonthsOfExperience`, `dateDeleted`, `validUntilDate`.
Closed: `dateDeleted` set or `validUntilDate` in the past. HTML-visible "Still open on <company> site" is
derived server-side and not parsed.

## Quirks

- The `-2`, `-3` suffix on job slugs is the portal's duplicate-title disambiguator (two Greenhouse Argentina
  contractor roles share a title); the id keeps it, so ids are unique.
- `locationCountries` / `locationUSStates` are usually `null`; rely on `location`.
- Per-country description fields (`roleDescriptionBrazil`, `...France`, `...Germany`) are translations; the
  English `roleDescription` is the one used.
- If the markup changes, check first that `__NEXT_DATA__` still exists and still holds `initialJobOpenings`.
