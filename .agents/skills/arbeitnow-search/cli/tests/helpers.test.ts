import { describe, expect, test } from "bun:test"
import { cleanHtml, extractSlug, numericSuffix, toResult } from "../src/helpers.js"
import { matchesQuery } from "../src/commands/search.js"

describe("cleanHtml", () => {
  test("strips tags, decodes entities, keeps paragraph breaks", () => {
    const out = cleanHtml("<p>Tom &amp; Jerry</p><ul><li>One</li><li>Two</li></ul>")!
    expect(out).toContain("Tom & Jerry")
    expect(out).toContain("- One\n")
    expect(out).not.toContain("<")
  })
  test("handles HTML-escaped markup", () => {
    const out = cleanHtml("&lt;p&gt;Hello &amp;amp; welcome&lt;/p&gt;&lt;p&gt;Second&lt;/p&gt;")!
    expect(out).not.toContain("<")
    expect(out).not.toContain("&lt;")
    expect(out).toContain("Second")
  })
  test("null for empty", () => expect(cleanHtml("")).toBeNull())
})

describe("ids", () => {
  const slug = "it-admin-stuttgart-376745"
  test("slug from url or bare slug", () => {
    expect(extractSlug(`https://www.arbeitnow.com/jobs/companies/kigen/${slug}`)).toBe(slug)
    expect(extractSlug(slug)).toBe(slug)
    expect(extractSlug("  ")).toBeNull()
  })
  test("numeric suffix", () => {
    expect(numericSuffix(slug)).toBe("376745")
    expect(numericSuffix("376745")).toBe("376745")
    expect(numericSuffix("no-number")).toBeNull()
  })
})

describe("toResult / matchesQuery", () => {
  test("never omits contract fields; missing values are null", () => {
    const r = toResult({ slug: "a-1" })
    for (const k of ["id", "title", "company", "location", "date", "url"]) expect(k in r).toBe(true)
    expect(r.company).toBeNull()
    expect(r.location).toBeNull()
    expect(r.date).toBeNull()
    expect(r.url).toContain("a-1")
  })
  test("epoch to ISO date", () => {
    expect(toResult({ slug: "a-1", created_at: 1793966400 }).date).toBe("2026-11-06")
  })
  test("all words must match", () => {
    const job = { slug: "x", title: "Python Developer", tags: ["Backend"] }
    expect(matchesQuery(job, "python backend")).toBe(true)
    expect(matchesQuery(job, "python rust")).toBe(false)
  })
})
