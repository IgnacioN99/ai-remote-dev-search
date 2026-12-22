# Just Join IT URL & page-data reference

Checked 2026-12-10. Re-verify here first if the CLI starts returning errors.

## Access
- Site: `https://justjoin.it` (public, no login needed to read offers). Next.js App Router.
- `robots.txt` (`User-agent: *`): disallows `/api/`, `/oferty-pracy/*,*` (comma-separated filter paths),
  `/profile`, `/devs`, `/admin/`, `/terms-and-privacy-policies` and asset folders. `/job-offers/...` and
  `/job-offer/...` are allowed. The CLI never calls `/api/` (the private JSON API behind infinite scroll).
- `api.justjoin.it` (the old public `/v2/user-panel/offers` API) returns 404.
- Terms: not machine-checked (the terms path is robots-disallowed). The skill is personal use, low volume.

## Search page
`GET https://justjoin.it/job-offers/<location>[/<category>]?<params>`

| Part | Values |
|------|--------|
| `<location>` | `all-locations`, `remote`, or a city slug (`warszawa`, `krakow`, `wroclaw`, `gdansk`, ... ; ASCII, Polish diacritics folded). Unknown slug: 404 |
| `<category>` | `admin ai analytics architecture c crm data devops erp game go java javascript low-code mobile net other php pm python ruby scala security support testing ux` (homepage links) |
| `keyword` | Free-text search, server-side (`keyword=rails`: 66, nonsense word: 0) |
| `remote-work-options` | `remote`, `hybrid`, `office`, `mobile` |
| `with-salary` | `yes` |
| `experience-levels` | `internship`, `junior`, `mid`, `senior`, `expert`, `team-leader-manager`, `c-level` |
| `employment-types` | `b2b`, `permanent`, `mandate-contract`, `specific-task-contract`, `internship`, `any` |
| `working-times` | `full-time`, `part-time`, `practice-internship`, `freelance`, `b2b-contract` (not exposed) |
| `published-date` | `1`, `7`, `14`, `30` only |
| `sortBy` | `published` (default), `newest`, `salary`; the CLI always sends `newest` |
| `page` | 1-indexed, 50 offers per page; past the last page: **404** (treated as empty) |

The filter names come from the page's own i18n map (`"filters":{"segments":...,"withSalary":{"label":"with-salary"...}}`).

### Where the offers are
The HTML embeds the React Server Components payload as `<script>self.__next_f.push([1,"<JSON string>"])</script>`
chunks. Decode each string literal, concatenate them, then:

- offers: the JSON array after `"offers":[` (string-aware bracket match; the payload is not one JSON document)
- total: `"count":<N>,"heading"` (the page heading's "N job offers"; counts multi-city offers once per city).
  An earlier `"count"` in the payload belongs to the map clusters, not the total.
- zero matches: no `"offers":[` at all, and `"count":0,"heading"`.

Offer fields used:

| Field | Notes |
|-------|-------|
| `slug` | Unique id; the offer page is `/job-offer/<slug>` |
| `title`, `companyName`, `city` | Plain text |
| `multilocation[]` | `{ slug, city, ... }` per city of a multi-city offer |
| `workplaceType` | `remote` / `hybrid` / `office` / `mobile` |
| `workingTime`, `experienceLevel` | e.g. `full_time`, `senior` |
| `employmentTypes[]` | `{ from, to, currency, currencySource, type, unit, gross }`; `currencySource: "original"` is the employer's figure, `"conversion"` entries are site conversions (dropped) |
| `requiredSkills[]`, `niceToHaveSkills[]` | Skill names |
| `lastPublishedAt` | Matches the offer page's `datePosted`; used as `date` |
| `publishedAt` | Promotion bump time; **can be in the future**; not used |
| `expiredAt` | Expiry |
| `applyUrl` | External apply link, `null` when applying on justjoin.it |

## Detail page
`GET https://justjoin.it/job-offer/<slug>`; unknown slug: 404.

A `<script type="application/ld+json">` block with `@type: JobPosting`:
`title`, `description` (HTML), `datePosted`, `validThrough`, `employmentType[]`, `jobLocationType`
(`TELECOMMUTE` for remote), `baseSalary { currency, value { unitText, minValue, maxValue } }`,
`hiringOrganization.name`, `jobLocation.address.addressLocality`, `applicantLocationRequirements.name`.
The CLI drops street addresses and logos.
