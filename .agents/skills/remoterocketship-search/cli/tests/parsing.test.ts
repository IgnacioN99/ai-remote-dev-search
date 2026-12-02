import { describe, expect, test } from "bun:test"
import { normalizeId, parseJobDetail, parseListing, slugify } from "../src/helpers.ts"
import { filterByAge, matchAllTokens, topicUrl } from "../src/commands/search.ts"

const page = (pp: object) =>
  `<html><script id="__NEXT_DATA__" type="application/json">${JSON.stringify({ props: { pageProps: pp } })}</script></html>`

const job = (over: Record<string, unknown> = {}) => ({
  id: 1,
  created_at: "2026-11-06T15:10:46.346+00:00",
  roleTitle: "Senior Rails Engineer",
  slug: "senior-rails-engineer-argentina-remote",
  location: "Argentina",
  employmentType: "contract",
  locationType: "remote",
  url: "https://boards.greenhouse.io/acme/jobs/1",
  techStack: ["Ruby", "Rails"],
  salaryRange: { salaryHumanReadableText: "$60,000 - $80,000 per year" },
  company: { slug: "acme", name: "Acme" },
  ...over,
})

describe("parseListing", () => {
  test("maps a job to the portal contract fields", () => {
    const res = parseListing(page({ initialJobOpenings: [job()], initialTotalJobCount: 7 }))!
    expect(res.total).toBe(7)
    expect(res.cards[0]).toMatchObject({
      id: "acme/senior-rails-engineer-argentina-remote",
      title: "Senior Rails Engineer",
      company: "Acme",
      location: "Argentina",
      date: "2026-11-06",
      url: "https://www.remoterocketship.com/company/acme/jobs/senior-rails-engineer-argentina-remote/",
      salary: "$60,000 - $80,000 per year",
    })
  })

  test("one malformed job never breaks the rest", () => {
    const res = parseListing(page({ initialJobOpenings: [null, { roleTitle: "No slug" }, job()] }))!
    expect(res.cards.length).toBe(1)
  })

  test("returns null when the page has no listing data", () => {
    expect(parseListing("<html>blocked</html>")).toBeNull()
  })
})

describe("parseJobDetail", () => {
  test("reads description, requirements and active status", () => {
    const d = parseJobDetail(
      page({ jobOpening: job({ roleDescription: "Build things\r\n\r\n\r\nMore", roleRequirements: "2+ years", isJunior: true, isMidLevel: true }) }),
      "acme",
      "x",
    )!
    expect(d.description).toBe("Build things\n\nMore")
    expect(d.seniority).toBe("junior/mid")
    expect(d.isActive).toBe(true)
  })

  test("a deleted or past-validUntil posting is inactive", () => {
    const gone = parseJobDetail(page({ jobOpening: job({ dateDeleted: "2026-11-01" }) }), "acme", "x")!
    const old = parseJobDetail(page({ jobOpening: job({ validUntilDate: "2020-01-01" }) }), "acme", "x")!
    expect(gone.isActive).toBe(false)
    expect(old.isActive).toBe(false)
  })
})

describe("helpers", () => {
  test("slugify follows the topic-slug convention", () => {
    expect(slugify("Ruby on Rails")).toBe("ruby-on-rails")
    expect(slugify("  Desarrollador Backend! ")).toBe("desarrollador-backend")
  })

  test("normalizeId accepts company/slug and URLs with or without country prefix", () => {
    const want = { company: "gitlab", slug: "some-job-united-states-remote" }
    expect(normalizeId("gitlab/some-job-united-states-remote")).toEqual(want)
    expect(normalizeId("https://www.remoterocketship.com/company/gitlab/jobs/some-job-united-states-remote/")).toEqual(want)
    expect(normalizeId("https://www.remoterocketship.com/us/company/gitlab/jobs/some-job-united-states-remote/")).toEqual(want)
    expect(normalizeId("nonsense")).toBeNull()
  })

  test("filterByAge keeps recent and undated jobs", () => {
    const now = Date.parse("2026-11-06")
    const mk = (date: string | null) => ({ ...parseListing(page({ initialJobOpenings: [job()] }))!.cards[0], date })
    const kept = filterByAge([mk("2026-11-01"), mk("2026-09-01"), mk(null)], 14, now)
    expect(kept.map((c) => c.date)).toEqual(["2026-11-01", null])
  })

  test("matchAllTokens requires every query word", () => {
    const cards = parseListing(page({ initialJobOpenings: [job()] }))!.cards
    expect(matchAllTokens(cards, ["rails", "ruby"]).length).toBe(1)
    expect(matchAllTokens(cards, ["rails", "kubernetes"]).length).toBe(0)
  })

  test("topicUrl encodes the location filter", () => {
    expect(topicUrl("ruby-on-rails", "Latin America")).toBe("https://www.remoterocketship.com/jobs/ruby-on-rails/?locations=Latin+America")
  })
})
