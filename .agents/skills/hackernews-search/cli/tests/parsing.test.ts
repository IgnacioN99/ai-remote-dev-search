import { describe, expect, test } from "bun:test"
import { detectRestriction, detectSalary, htmlToText, matchesQuery, parseAd, parseHeader, parseItemId } from "../src/helpers.ts"
import { filterAds, salaryFloor } from "../src/commands/search.ts"

const serp = {
  id: 1,
  created_at: "2026-11-02T16:00:00Z",
  text: 'SerpApi |  <a href="https://serpapi.com" rel="nofollow">https://serpapi.com</a>  | Fullstack Engineer | Based in Austin, TX but remote-first | Full-time | ONSITE or FULLY REMOTE | $150K - 180K a year<p>Our stack is Ruby, Rails &amp; React.',
}

describe("htmlToText", () => {
  test("decodes entities, keeps link hrefs, turns <p> into line breaks", () => {
    const t = htmlToText(serp.text)
    expect(t).toContain("https://serpapi.com")
    expect(t).toContain("Ruby, Rails & React.")
    expect(t.split("\n").length).toBe(2)
  })
})

describe("parseHeader", () => {
  test("splits company | role | location", () => {
    const h = parseHeader("BuildQ | Founding Engineer | REMOTE (PT to ET overlap preferred) | $130K - $150K | Full-time | Seed")
    expect(h.company).toBe("BuildQ")
    expect(h.title).toBe("Founding Engineer")
    expect(h.location).toContain("REMOTE")
  })
  test("empty text gives nulls", () => {
    expect(parseHeader("")).toEqual({ company: null, title: null, location: null })
  })
})

describe("restriction and salary detection", () => {
  test("flags US-only variants", () => {
    expect(detectRestriction("Chronograph | Platform Engineer | Remote (US) | $175k")).toBe("US only")
    expect(detectRestriction("Relevant | Lead | Remote (US/Canada only)")).not.toBeNull()
    expect(detectRestriction("AREO | Remote (EU)")).toBe("EU/UK only")
  })
  test("does not flag worldwide ads", () => {
    expect(detectRestriction("Acme | Engineer | Remote (worldwide)")).toBeNull()
  })
  test("extracts salary ranges, ignores tiny amounts", () => {
    expect(detectSalary("X | Eng | $150K - 180K a year")).toBe("$150K - 180K")
    expect(detectSalary("X | Eng | $175,000 - $215,000 USD")).toContain("175,000")
    expect(detectSalary("we pay $50 for referrals")).toBeNull()
    expect(detectSalary("no pay listed")).toBeNull()
  })
  test("salaryFloor normalises thousands", () => {
    expect(salaryFloor("$150K - 180K")).toBe(150000)
    expect(salaryFloor("$175,000 - $215,000")).toBe(175000)
    expect(salaryFloor(null)).toBeNull()
  })
})

describe("parseAd and filters", () => {
  test("parses a full ad", () => {
    const ad = parseAd(serp, "Ask HN: Who is hiring? (November 2026)")!
    expect(ad.company).toBe("SerpApi")
    expect(ad.date).toBe("2026-11-02")
    expect(ad.url).toBe("https://news.ycombinator.com/item?id=1")
    expect(ad.remote).toBe(true)
    expect(ad.salary).toContain("150K")
  })
  test("skips job-seeker posts and empty comments", () => {
    expect(parseAd({ id: 2, text: "Location: Dorset, UK<p>Remote: Yes<p>Willing to relocate: No" })).toBeNull()
    expect(parseAd({ id: 3, text: null })).toBeNull()
  })
  test("query needs every word as a whole word", () => {
    expect(matchesQuery("Ruby on Rails shop", "rails ruby")).toBe(true)
    expect(matchesQuery("Trails and ruby", "rails")).toBe(false)
  })
  test("open-only drops restricted ads unless they mention worldwide", () => {
    const us = parseAd({ id: 4, created_at: "2026-11-02T00:00:00Z", text: "A | Rails Engineer | Remote (US only) | $200k" })!
    const ww = parseAd({ id: 5, created_at: "2026-11-02T00:00:00Z", text: "B | Rails Engineer | Remote (US) worldwide candidates welcome | $200k" })!
    const out = filterAds([us, ww], { query: "rails", remote: true, openOnly: true })
    expect(out.map((a) => a.id)).toEqual(["5"])
  })
  test("min-salary keeps ads without a stated salary", () => {
    const low = parseAd({ id: 6, created_at: "2026-11-02T00:00:00Z", text: "A | Rails Engineer | Remote | $60k" })!
    const none = parseAd({ id: 7, created_at: "2026-11-02T00:00:00Z", text: "B | Rails Engineer | Remote" })!
    const out = filterAds([low, none], { query: "rails", remote: false, openOnly: false, minSalary: 84000 })
    expect(out.map((a) => a.id)).toEqual(["7"])
  })
})

describe("parseItemId", () => {
  test("accepts ids and item URLs", () => {
    expect(parseItemId("50342697")).toBe("50342697")
    expect(parseItemId("https://news.ycombinator.com/item?id=50342697")).toBe("50342697")
    expect(parseItemId("nonsense")).toBeNull()
  })
})
