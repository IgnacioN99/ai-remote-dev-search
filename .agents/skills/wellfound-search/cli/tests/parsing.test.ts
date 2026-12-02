import { describe, expect, test } from "bun:test"
import { htmlToText, normalizeId, parseJobDetail, parseListing, slugify } from "../src/helpers.ts"
import { filterByAge, listingUrl } from "../src/commands/search.ts"

const listingPage = (startups: object[], extra: Record<string, unknown> = {}) => {
  const data: Record<string, any> = {}
  const refs = startups.map((s: any, i) => {
    data[`StartupResult:${i}`] = s
    return { __ref: `StartupResult:${i}` }
  })
  for (const s of startups as any[]) for (const l of s._listings ?? []) data[l.__ref] = l.value
  const clean = (startups as any[]).map((s) => {
    const { _listings, ...rest } = s
    return { ...rest, highlightedJobListings: (_listings ?? []).map((l: any) => ({ __ref: l.__ref })) }
  })
  clean.forEach((s, i) => (data[`StartupResult:${i}`] = s))
  data.ROOT_QUERY = {
    talent: { 'seoLandingPageJobSearchResults({"page":1,"remote":true,"role":"x"})': { startups: refs, totalJobCount: 70, pageCount: 3, ...extra } },
  }
  return `<html><script id="__NEXT_DATA__" type="application/json">${JSON.stringify({ props: { pageProps: { apolloState: { data } } } })}</script></html>`
}

const listing = (id: number, over: Record<string, unknown> = {}) => ({
  __ref: `JobListingSearchResult:${id}`,
  value: {
    id: String(id),
    title: "Senior Rails Engineer",
    slug: "senior-rails-engineer",
    jobType: "full-time",
    liveStartAt: "1793000000",
    remote: true,
    acceptedRemoteLocationNames: ["Latin America"],
    locationNames: ["Austin"],
    compensation: "$70k – $80k • No equity",
    yearsExperienceMin: 5,
    ...over,
  },
})

describe("parseListing", () => {
  test("maps a listing to the portal contract fields", () => {
    const html = listingPage([{ name: "Acme", slug: "acme", companySize: "SIZE_11_50", _listings: [listing(11)] }])
    const res = parseListing(html)!
    expect(res.total).toBe(70)
    expect(res.pageCount).toBe(3)
    expect(res.cards[0]).toMatchObject({
      id: "11-senior-rails-engineer",
      title: "Senior Rails Engineer",
      company: "Acme",
      location: "Remote (Latin America)",
      url: "https://wellfound.com/jobs/11-senior-rails-engineer",
      compensation: "$70k – $80k • No equity",
      remote: true,
    })
    expect(res.cards[0].date).toBe("2026-10-26")
  })

  test("a non-remote listing reports its places", () => {
    const html = listingPage([{ name: "Acme", slug: "acme", _listings: [listing(12, { remote: false })] }])
    expect(parseListing(html)!.cards[0].location).toBe("Austin")
  })

  test("a malformed listing never breaks the rest", () => {
    const html = listingPage([{ name: "Acme", slug: "acme", _listings: [listing(13, { title: undefined }), listing(14)] }])
    expect(parseListing(html)!.cards.map((c) => c.id)).toEqual(["14-senior-rails-engineer"])
  })

  test("returns null on a page without listing data", () => {
    expect(parseListing("<html>blocked</html>")).toBeNull()
  })
})

describe("parseJobDetail", () => {
  const ld = (over: Record<string, unknown> = {}) =>
    `<script type="application/ld+json">${JSON.stringify({
      "@type": "JobPosting",
      title: "Rails Dev",
      employmentType: "FULL_TIME",
      hiringOrganization: { name: "Acme" },
      datePosted: "2026-10-01T10:00:00Z",
      description: "<p>Build &amp; ship</p><ul><li>Rails</li><li>React</li></ul>",
      jobLocationType: "TELECOMMUTE",
      applicantLocationRequirements: { "@type": "Country", name: "Argentina" },
      jobLocation: [{ address: { addressRegion: "Buenos Aires", addressCountry: "Argentina" } }],
      baseSalary: { currency: "USD", value: { minValue: 60000, maxValue: 80000, unitText: "YEAR" } },
      ...over,
    })}</script>`

  test("reads who can apply, salary and a readable description", () => {
    const d = parseJobDetail(ld(), "1-rails-dev")!
    expect(d.applicantLocations).toEqual(["Argentina"])
    expect(d.salary).toBe("USD 60000 - 80000 per year")
    expect(d.remote).toBe(true)
    expect(d.description).toBe("Build & ship\n\n• Rails\n• React")
    expect(d.isActive).toBe(true)
  })

  test("a past validThrough marks the job closed", () => {
    expect(parseJobDetail(ld({ validThrough: "2020-01-01" }), "1-x")!.isActive).toBe(false)
  })

  test("returns null without a JobPosting block", () => {
    expect(parseJobDetail("<html></html>", "1-x")).toBeNull()
  })
})

describe("helpers", () => {
  test("slugify", () => expect(slugify("Ruby on Rails")).toBe("ruby-on-rails"))

  test("normalizeId accepts id-slug, bare id and URLs", () => {
    expect(normalizeId("3138266-senior-software-engineer-ruby-on-rails")).toBe("3138266-senior-software-engineer-ruby-on-rails")
    expect(normalizeId("https://wellfound.com/jobs/3138266-senior-software-engineer?utm=1")).toBe("3138266-senior-software-engineer")
    expect(normalizeId("3138266")).toBe("3138266")
    expect(normalizeId("nonsense")).toBeNull()
  })

  test("listingUrl picks remote vs location pages and pages", () => {
    expect(listingUrl("ruby-on-rails", 1)).toBe("https://wellfound.com/role/r/ruby-on-rails")
    expect(listingUrl("ruby-on-rails", 2)).toBe("https://wellfound.com/role/r/ruby-on-rails?page=2")
    expect(listingUrl("ruby-on-rails", 1, "South America")).toBe("https://wellfound.com/role/l/ruby-on-rails/south-america")
  })

  test("filterByAge keeps recent and undated jobs", () => {
    const base = parseListing(listingPage([{ name: "A", slug: "a", _listings: [listing(1)] }]))!.cards[0]
    const now = Date.parse("2026-11-06")
    const kept = filterByAge([{ ...base, date: "2026-11-01" }, { ...base, date: "2026-09-01" }, { ...base, date: null }], 14, now)
    expect(kept.map((c) => c.date)).toEqual(["2026-11-01", null])
  })

  test("htmlToText decodes entities and keeps list structure", () => {
    expect(htmlToText("<p>A &#233; &lt;b&gt;</p><p>B</p>")).toBe("A é <b>\n\nB")
  })
})
