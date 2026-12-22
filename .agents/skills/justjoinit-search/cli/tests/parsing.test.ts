import { describe, expect, test } from "bun:test"
import { readFileSync } from "fs"
import { join } from "path"
import {
  cleanHtml,
  decodeFlight,
  extractArray,
  extractSlug,
  originalSalaries,
  parseDetail,
  parseListing,
  publishedBucket,
  searchPath,
  slugify,
  toResult,
} from "../src/helpers.ts"
import { filterByAge } from "../src/commands/search.ts"

// Fixtures: trimmed copies of real justjoin.it pages (logos, street addresses and coordinates
// removed) plus one synthetic offer (example.com) to pin salary and multi-city handling.
const fixture = (name: string) => readFileSync(join(import.meta.dir, "fixtures", name), "utf8")

describe("parseListing (fixture)", () => {
  const listing = parseListing(fixture("listing.html"))!

  test("reassembles the offers array across RSC chunks", () => {
    expect(listing.offers.length).toBe(5)
    expect(listing.total).toBe(66)
  })

  test("maps offers to the portal contract fields", () => {
    for (const r of listing.offers.map(toResult)) {
      for (const k of ["id", "title", "company", "location", "date", "url"]) expect(k in r).toBe(true)
      expect(r.url).toBe(`https://justjoin.it/job-offer/${r.id}`)
      expect(r.date).toMatch(/^\d{4}-\d{2}-\d{2}$/)
    }
    const r = toResult(listing.offers.find((o) => o.slug.startsWith("momentum-"))!)
    expect(r).toMatchObject({
      title: "Senior Ruby on Rails Developer",
      company: "Momentum",
      location: "Wrocław",
      remote: true,
      workplace_type: "remote",
      experience: "senior",
      salary_text: "15000-20000 PLN/month (b2b)",
      date: "2026-12-07",
    })
  })

  test("date is lastPublishedAt, not the future-dated publishedAt bump", () => {
    const r = toResult(listing.offers.find((o) => o.slug.startsWith("housecall-pro-staff"))!)
    expect(r.date).toBe("2026-12-02")
    const ex = toResult(listing.offers.find((o) => o.slug.startsWith("example-co"))!)
    expect(ex.date).toBe("2026-11-20")
  })

  test("keeps only the employer's original salary currency and lists every city", () => {
    const ex = toResult(listing.offers.find((o) => o.slug.startsWith("example-co"))!)
    expect(ex.salary).toEqual([{ type: "permanent", from: 4700, to: 5900, currency: "EUR", unit: "month", gross: true }])
    expect(ex.salary_text).toBe("4700-5900 EUR/month (permanent)")
    expect(ex.locations).toEqual(["Kraków", "Wrocław"])
    expect(ex.remote).toBe(false)
    expect(ex.apply_url).toBe("https://careers.example.com/apply/123")
  })

  test("an offer without published salary has an empty list and null text", () => {
    const r = toResult(listing.offers.find((o) => o.slug.startsWith("itransition-"))!)
    expect(r.salary).toEqual([])
    expect(r.salary_text).toBeNull()
  })

  test("a page with zero matches has no offers array", () => {
    expect(parseListing(fixture("listing-empty.html"))).toBeNull()
  })
})

describe("RSC helpers", () => {
  test("decodeFlight skips non-string pushes and joins string chunks", () => {
    const html = `<script>self.__next_f.push([0])</script><script>self.__next_f.push([1,"a\\"b"])</script><script>self.__next_f.push([1,"c"])</script>`
    expect(decodeFlight(html)).toBe('a"bc')
  })
  test("extractArray is string-aware", () => {
    const text = `x:{"offers":[{"t":"a ] tricky } \\" value"},{"t":"b"}],"next":1}`
    expect(extractArray<{ t: string }>(text, "offers")!.map((o) => o.t)).toEqual(['a ] tricky } " value', "b"])
    expect(extractArray(text, "missing")).toBeNull()
  })
  test("originalSalaries drops conversions and null ranges", () => {
    expect(originalSalaries([{ from: null, to: null, currency: "PLN", currencySource: "original" }])).toEqual([])
    expect(originalSalaries([{ from: 1, to: 2, currency: "USD", currencySource: "conversion" }])).toEqual([])
  })
})

describe("parseDetail (fixture)", () => {
  const d = parseDetail(fixture("detail.html"), "momentum-senior-ruby-on-rails-developer-wroclaw-ruby-460c5d0f")!
  test("reads the JobPosting JSON-LD block", () => {
    expect(d).toMatchObject({
      title: "Senior Ruby on Rails Developer",
      company: "Momentum",
      location: "Wrocław",
      remote: true,
      employment_type: ["FULL_TIME", "CONTRACTOR"],
      applicant_location: ["Poland"],
      salary_text: "15000-20000 PLN/month",
      date: "2026-12-07",
      expires: "2026-12-31",
    })
  })
  test("description is plain text", () => {
    expect(d.description).toContain("About Momentum")
    expect(d.description).toContain("- Ruby & Rails")
    expect(d.description).not.toContain("<")
  })
  test("a page without JobPosting returns null", () => {
    expect(parseDetail("<html></html>", "x")).toBeNull()
  })
  test("cleanHtml null for empty", () => expect(cleanHtml("")).toBeNull())
})

describe("urls and ids", () => {
  test("slugify handles Polish diacritics", () => {
    expect(slugify("Wrocław")).toBe("wroclaw")
    expect(slugify("Kraków")).toBe("krakow")
    expect(slugify("Łódź")).toBe("lodz")
    expect(slugify("Bielsko-Biała")).toBe("bielsko-biala")
  })
  test("searchPath builds location/category segments and filters", () => {
    expect(searchPath({ page: 1 })).toBe("/job-offers/all-locations?sortBy=newest")
    expect(
      searchPath({ query: "ruby on rails", location: "Kraków", category: "ruby", workplace: "remote", withSalary: true, employmentType: "b2b", publishedDays: 7, page: 2 }),
    ).toBe(
      "/job-offers/krakow/ruby?keyword=ruby+on+rails&remote-work-options=remote&with-salary=yes&employment-types=b2b&published-date=7&sortBy=newest&page=2",
    )
  })
  test("publishedBucket picks the smallest server bucket that covers N days", () => {
    expect(publishedBucket(undefined)).toBeUndefined()
    expect(publishedBucket(1)).toBe(1)
    expect(publishedBucket(3)).toBe(7)
    expect(publishedBucket(14)).toBe(14)
    expect(publishedBucket(20)).toBe(30)
    expect(publishedBucket(45)).toBeUndefined()
  })
  test("extractSlug accepts slugs and offer urls", () => {
    expect(extractSlug("https://justjoin.it/job-offer/acme-ruby-dev-warszawa-ruby")).toBe("acme-ruby-dev-warszawa-ruby")
    expect(extractSlug("acme-ruby-dev-warszawa-ruby")).toBe("acme-ruby-dev-warszawa-ruby")
    expect(extractSlug("not a slug!")).toBeNull()
    expect(extractSlug("")).toBeNull()
  })
  test("filterByAge applies the exact day count", () => {
    const rows = parseListing(fixture("listing.html"))!.offers.map(toResult)
    const now = Date.parse("2026-12-10T12:00:00Z")
    const ids = filterByAge(rows, 3, now).map((r) => r.id)
    expect(ids.some((i) => i.startsWith("momentum-"))).toBe(true)
    expect(ids.some((i) => i.startsWith("example-co"))).toBe(false)
  })
})
