# Hacker News "Who is hiring?" - endpoint reference

Base: `https://hn.algolia.com/api/v1` (public Algolia HN Search API, no key; `robots.txt` on this host returns 404, i.e. no restrictions).

| Purpose | Request | Notes |
|---------|---------|-------|
| List threads | `GET /search_by_date?tags=story,author_whoishiring&hitsPerPage=9` | Posted by the `whoishiring` bot. Keep titles starting `Ask HN: Who is hiring?`; ignore "Who wants to be hired?" and "Freelancer?" |
| Thread + ads | `GET /items/<thread id>` | `children[]` = top-level comments = one ad each. Fields: `id`, `created_at`, `text` (HTML) |
| One ad | `GET /items/<comment id>` | Same shape; `text` is HTML (`<p>`, `<a href>`, entities) |
| Public URL | `https://news.ycombinator.com/item?id=<id>` | Used as the result `url` |

## Parsing anchors
- First non-empty line is `Company | Role | Location | Pay ...` by convention, not by rule. `parseHeader` splits on `|`.
- Restriction patterns are in `RESTRICTION_PATTERNS`; worldwide/LATAM markers in `INTL_RE` (helpers.ts).
- Salary regex `SALARY_RE` looks in the first 1,500 chars for `$`/`€`/`£` amounts, `K` suffix and ranges.
- Job-seeker posts sometimes appear in the hiring thread ("Location: ... Willing to relocate"); `parseAd` drops them.

## Not used
The `news.ycombinator.com` HTML pages (30 s crawl-delay in its robots.txt) and the official Firebase API.
