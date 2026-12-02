# Wellfound — URL & data reference

Base: `https://wellfound.com`. Cloudflare fronts the site but answers the honest
`User-Agent: Mozilla/5.0 (compatible; wellfound-cli/1.0)` with HTTP 200 (checked 2026-11-06).

## Access and terms (checked 2026-11-06)

- `robots.txt` (User-agent `*`) disallows `/search`, `/auth/`, `/u/`, `/projects/`, `/onboarding`, `/jobs/applications`,
  `/jobs/signup` and any URL with `?role=`, `?jobId=`, `?jobSlug=`, `?inFrame=`, `?preview=`. It **allows** `/role/...` and `/jobs/<id>-<slug>`.
- The Terms of Use prohibit copying content through "automated or non-automated harvesting, collection or scraping" and using
  "any automated system (including a spider, robot, or offline reader)" in a way that loads the servers more than a human. The user
  chose to proceed for personal, low-volume use; SKILL.md and the README carry the warning. Keep it to a few requests per run.

## Listing

| URL | Meaning |
|-----|---------|
| `/role/r/<role>` | remote-only jobs for a role slug (`ruby-on-rails`, `backend-engineer`, ...) |
| `/role/l/<role>/<place>` | jobs for a place slug (`argentina`, `south-america`, `united-kingdom`) |
| `/role/<role>` | all jobs for a role (remote or not) |
| `?page=<n>` | pagination; works on all three. Later pages drift to adjacent roles. |

Unknown role slugs answer **303** (to a generic page); the CLI treats any 3xx as "no such role" rather than following it.

Data: `<script id="__NEXT_DATA__">` → `props.pageProps.apolloState.data`, an Apollo cache keyed by `__typename:id`.

- `ROOT_QUERY.talent["seoLandingPageJobSearchResults({...})"]` (the key embeds the page/role/remote/location variables) →
  `{ startups: [{__ref}], totalJobCount, totalStartupCount, perPage, pageCount }`. The CLI finds the key by the
  `JobSearchResults(` fragment plus a `startups` array, since the exact name varies per page type.
- `StartupResult:<id>`: `name`, `slug`, `companySize`, `highConcept`, `highlightedJobListings: [{__ref}]`.
- `JobListingSearchResult:<id>`: `id`, `slug`, `title`, `jobType`, `liveStartAt` (epoch seconds), `remote`,
  `acceptedRemoteLocationNames[]`, `locationNames[]`, `compensation` (display text), `yearsExperienceMin/Max`, `description` (markdown).
  The cache also holds extra `JobListingSearchResult` entries not referenced by the page's startups; only the referenced ones are the page's results.

## Detail

`GET /jobs/<id>-<slug>` (404 for an unknown id). The page has no `__NEXT_DATA__`; the posting is a schema.org `JobPosting` in
`<script type="application/ld+json">`: `title`, `employmentType` (`FULL_TIME`...), `hiringOrganization.name`, `datePosted`,
`description` (HTML), `jobLocation[]` (address region/country), `jobLocationType` (`TELECOMMUTE` = remote),
`applicantLocationRequirements` (**who may apply**, e.g. `Country: United States`), `baseSalary` (min/max/unit), optional `validThrough`.

## Quirks

- The listing text `compensation` carries equity too (`$70k – $80k • No equity`); the detail `baseSalary` is numeric only.
- `jobLocation.address.addressCountry` can disagree with the region (a known data-entry quirk); prefer `applicantLocations`.
- Listings can be years old (2016-2025 entries appear under role pages); `liveStartAt` drives `date` and `--jobage`.
- If the markup changes, check that `__NEXT_DATA__` still contains `apolloState.data.ROOT_QUERY.talent` and that the job page still has a `JobPosting` JSON-LD block.
