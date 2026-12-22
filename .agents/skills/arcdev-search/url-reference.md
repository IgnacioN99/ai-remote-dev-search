# Arc (arc.dev) URL & page-data reference

Checked 2026-12-10. Re-verify here first if the CLI starts returning errors.

## Access
- Site: `https://arc.dev` (public, no login needed to read jobs; applying needs an account). Next.js pages router.
- `robots.txt` (`User-agent: *`): `Allow: /`, disallows only `/resume/builder/`, `/cookies`, `/privacy`
  (plus `Crawl-Delay: 10` for named crawlers such as AhrefsBot and ClaudeBot).
- Terms (`https://arc.dev/terms`) forbid users to "deep-link, use software, devices, scripts, robots, or other
  means to access, scrape, crawl, or spider the Platform, or repeatedly access it for monitoring purposes".
  Hence the personal-use-only warning in `SKILL.md` and the low request volume.
- No public JSON API was found: the listing's "load more" and `?search=` are not served to plain HTTP clients.

## Listing page
`GET https://arc.dev/remote-jobs[/<category>]?<params>`

| Part | Effect |
|------|--------|
| `<category>` | Skill/role slug (`ruby-on-rails`, `python`, `reactjs`, `c_plus_plus`, `c_sharp`, `data-engineer`...). Aliases 308 to the canonical slug (`rails` -> `ruby-on-rails`); an unknown slug 308s to the bare `/remote-jobs` |
| `countryCode` | ISO-2 country, server-side: worldwide jobs plus jobs open to that country (`/remote-jobs?countryCode=AR`: 43 external) |
| `jobTypes` | `fulltime`, `permanent`, `freelance` (observed to change results); `contract` accepted |
| `search` | **Ignored** (a nonsense term returns the same jobs) |
| `page` | **Not supported**: `?page=2` 308s to the page-less URL |
| `/en-ar/remote-jobs` | Locale pages 308 to `?countryCode=AR` |

The CLI uses `redirect: "manual"` and follows only category-to-category redirects, so an unknown category
is an error instead of a silent all-jobs result.

### Where the jobs are
`<script id="__NEXT_DATA__" type="application/json">` -> `props.pageProps`:

| Key | Notes |
|-----|-------|
| `arcJobs[]` | Arc-vetted jobs (up to ~30) |
| `externalJobs[]` | Aggregated jobs (up to 30) |
| `totalExternalJobCount` | External jobs in the listing overall |
| `categoryUrlString`, `categories` | Present on category pages |

Card fields: `randomKey`, `urlString`, `title`, `jobType`, `experienceLevel` (Arc) or `experienceLevels[]` (external),
`requiredCountries[]` (empty = worldwide), `postedAt` (epoch seconds), `categories[] { name, urlString }`,
`company { name, urlString }` (external; Arc cards have `company.randomKey: null`), and on Arc cards
`minAnnualSalary`, `maxAnnualSalary`, `minHourlyRate`, `maxHourlyRate`, `timeZone`, `overlapHours`.

## Detail pages
- Arc-vetted: `GET https://arc.dev/remote-jobs/details/<urlString>-<randomKey>`
- External: `GET https://arc.dev/remote-jobs/j/<urlString>-<randomKey>`

The namespaces do not cross-resolve: an external id under `/details/` is a 404, an Arc id under `/j/` 308s to
`/remote-jobs`. A bare `/details/<randomKey>` 308s to the full slug. Unknown id: 404.

`props.pageProps.job` (`page` is `/remote-jobs/details/[urlString]` or `/remote-jobs/j/[urlString]`):
- Arc: `description` (Markdown), `createdAt`, `jobType`, `experienceLevel`, salary/rate fields, `timezone`,
  `overlapHours`, `requiredCountries`, `requiredLocations`, `categories`, `optionalCategories`, `jobLink`.
  Also `matcher` (the Arc recruiter's name), `pageProps.outreachToken` and `pageProps.sourcer`: **never emitted**
  (the CLI whitelists fields).
- External: `description` (Markdown converted from the company page), `postedAt`, `contractType`, `companyName`,
  `url` (company apply link), `requiredCountries`, `experienceLevels`, `company { name, officialSiteUrl, ... }`.
- No JSON-LD JobPosting on these pages.
