import { describe, expect, test } from "bun:test"
import { readFileSync } from "fs"
import { join } from "path"
import {
  categorySlug,
  isCategoryAlias,
  listingPath,
  markdownToText,
  matchesQuery,
  parseDetail,
  parseJobRef,
  parseListing,
  salaryText,
  toResult,
} from "../src/helpers.ts"
import { filterByAge } from "../src/commands/search.ts"

// Fixtures: trimmed __NEXT_DATA__ copies of real arc.dev pages (logos, recruiter data and long
// country lists removed). detail-arc.html carries a synthetic recruiter ("Example Recruiter") and
// outreach token to prove they are never emitted.
const fixture = (name: string) => readFileSync(join(import.meta.dir, "fixtures", name), "utf8")

describe("parseListing (fixture)", () => {
  const listing = parseListing(fixture("listing.html"))!
  const rows = listing.cards.map(({ card, source }) => toResult(card, source))

  test("reads Arc-vetted and external jobs", () => {
    expect(listing.cards.map((c) => c.source)).toEqual(["arc", "arc", "external", "external"])
    expect(listing.totalExternal).toBeGreaterThan(0)
    expect(listing.category).toBeNull()
  })

  test("maps to the portal contract fields", () => {
    for (const r of rows) {
      for (const k of ["id", "title", "company", "location", "date", "url"]) expect(k in r).toBe(true)
      expect(r.remote).toBe(true)
      expect(r.date).toMatch(/^\d{4}-\d{2}-\d{2}$/)
    }
  })

  test("Arc-vetted job: hidden client, hourly rate, worldwide, /details/ url", () => {
    expect(rows[0]).toMatchObject({
      id: "senior-full-stack-developer-next-js-typescript-vehicle-logistics-saas-ft-worldwide-q5lxn0gm5o",
      source: "arc",
      company: null,
      location: "Remote (worldwide)",
      countries: [],
      type: "contract",
      level: "senior",
      salary_text: "USD 25-40/hour",
      date: "2026-12-09",
      url: "https://arc.dev/remote-jobs/details/senior-full-stack-developer-next-js-typescript-vehicle-logistics-saas-ft-worldwide-q5lxn0gm5o",
    })
  })

  test("external job: company, country list, /j/ url, no salary", () => {
    expect(rows[2]).toMatchObject({
      source: "external",
      company: "EWOR",
      location: "Remote (PY)",
      countries: ["PY"],
      salary: null,
      salary_text: null,
      date: "2026-12-02",
      url: "https://arc.dev/remote-jobs/j/ewor-cybersecurity-co-founder-head-of-engineering-100-remote-m-f-d-q5amwsh8at",
    })
    expect(rows[3].location).toBe("Remote (12 countries)")
  })

  test("a category page reports its category", () => {
    const cat = parseListing(fixture("listing-category.html"))!
    expect(cat.category).toBe("ruby-on-rails")
    expect(cat.cards.length).toBe(3)
    expect(cat.cards.every((c) => c.source === "external")).toBe(true)
  })

  test("a page without __NEXT_DATA__ is not a listing", () => {
    expect(parseListing("<html></html>")).toBeNull()
  })

  test("filterByAge and matchesQuery", () => {
    const now = Date.parse("2026-12-10T12:00:00Z")
    expect(filterByAge(rows, 3, now).map((r) => r.source)).toEqual(["arc", "arc"])
    expect(rows.filter((r) => matchesQuery(r, "full-stack typescript")).length).toBe(2)
    expect(rows.filter((r) => matchesQuery(r, "cobol")).length).toBe(0)
  })
})

describe("parseDetail (fixture)", () => {
  test("Arc-vetted job detail", () => {
    const d = parseDetail(fixture("detail-arc.html"), "arc")!
    expect(d).toMatchObject({
      id: "senior-full-stack-developer-next-js-typescript-vehicle-logistics-saas-ft-worldwide-q5lxn0gm5o",
      source: "arc",
      company: null,
      salary_text: "USD 25-40/hour",
      timezone: "Eastern Time (US & Canada)",
      overlap_hours: 4,
      apply_url: null,
      date: "2026-12-09",
    })
    expect(d.description).toContain("About the company")
    expect(d.description).toContain("- 5+ years of full-stack development")
    expect(d.description).toContain("[Remote] Apply here (https://arc.dev)")
    expect(d.description).not.toContain("####")
  })

  test("recruiter name and outreach tokens are never emitted", () => {
    const out = JSON.stringify(parseDetail(fixture("detail-arc.html"), "arc"))
    expect(out).not.toContain("Example Recruiter")
    expect(out).not.toContain("Example Sourcer")
    expect(out).not.toContain("fixture-token")
  })

  test("external job detail has company and apply url", () => {
    const d = parseDetail(fixture("detail-external.html"), "external")!
    expect(d).toMatchObject({
      id: "ewor-cybersecurity-co-founder-head-of-engineering-100-remote-m-f-d-q5amwsh8at",
      source: "external",
      company: "EWOR",
      type: "permanent",
      countries: ["PY"],
      date: "2026-12-02",
    })
    expect(d.apply_url).toStartWith("https://jobs.lever.co/")
  })

  test("a page from the other namespace is rejected", () => {
    expect(parseDetail(fixture("detail-external.html"), "arc")).toBeNull()
    expect(parseDetail(fixture("listing.html"), "arc")).toBeNull()
  })
})

describe("ids, slugs and urls", () => {
  test("parseJobRef", () => {
    expect(parseJobRef("ewor-cto-q5amyyz8ll")).toEqual({ id: "ewor-cto-q5amyyz8ll", source: null })
    expect(parseJobRef("https://arc.dev/remote-jobs/details/senior-dev-q5lxn0gm5o")).toEqual({ id: "senior-dev-q5lxn0gm5o", source: "arc" })
    expect(parseJobRef("https://arc.dev/remote-jobs/j/ewor-cto-q5amyyz8ll")).toEqual({ id: "ewor-cto-q5amyyz8ll", source: "external" })
    expect(parseJobRef("https://arc.dev/remote-jobs/python")).toBeNull()
    expect(parseJobRef("not an id")).toBeNull()
  })
  test("categorySlug", () => {
    expect(categorySlug("Ruby on Rails")).toBe("ruby-on-rails")
    expect(categorySlug("C++")).toBe("c_plus_plus")
    expect(categorySlug("C#")).toBe("c_sharp")
    expect(categorySlug("Node.js")).toBe("nodejs")
  })
  test("listingPath", () => {
    expect(listingPath(undefined)).toBe("/remote-jobs")
    expect(listingPath("python", "ar", "freelance")).toBe("/remote-jobs/python?countryCode=AR&jobTypes=freelance")
  })
  test("only category aliases are followed, never the bare listing or detail namespaces", () => {
    expect(isCategoryAlias("/remote-jobs/rails", "/remote-jobs/ruby-on-rails")).toBe(true)
    expect(isCategoryAlias("/remote-jobs/rails?countryCode=AR", "/remote-jobs/ruby-on-rails?countryCode=AR")).toBe(true)
    expect(isCategoryAlias("/remote-jobs/zzqq", "/remote-jobs")).toBe(false)
    expect(isCategoryAlias("/remote-jobs/x", "/remote-jobs/details/abc")).toBe(false)
  })
  test("salaryText", () => {
    expect(salaryText(null)).toBeNull()
    expect(salaryText({ min_annual: 90000, max_annual: 120000, min_hourly: null, max_hourly: null })).toBe("USD 90k-120k/year")
    expect(salaryText({ min_annual: null, max_annual: null, min_hourly: 40, max_hourly: 40 })).toBe("USD 40/hour")
  })
  test("markdownToText null for empty", () => expect(markdownToText("")).toBeNull())
})
