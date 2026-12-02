import { describe, test, expect } from "bun:test"
import { runCLI, parseJSON } from "./helpers"
import { mapCard, matchesCountry, matchesRemote, parseDetailRef, htmlToText } from "../src/helpers"

function err(stderr: string): { error?: string; code?: string } {
  try {
    return JSON.parse(stderr)
  } catch {
    return {}
  }
}

describe("wttj-search offline helpers", () => {
  const raw = {
    name: "Rails &amp; React Dev",
    slug: "rails_remote",
    organization: { slug: "acme", name: "Acme" },
    office: { city: "Paris", country_code: "FR" },
    offices: [{ city: "Remote", country_code: "AR" }],
    remote: "fulltime",
  }
  test("mapCard fills the contract fields, nulls the rest", () => {
    const c = mapCard(raw)
    expect(c.id).toBe("acme/rails_remote")
    expect(c.title).toBe("Rails & React Dev")
    expect(c.url).toContain("/companies/acme/jobs/rails_remote")
    expect(c.date).toBeNull()
    expect(c.salary).toBeNull()
  })
  test("country and remote filters", () => {
    expect(matchesCountry(raw, [])).toBe(true)
    expect(matchesCountry(raw, ["AR"])).toBe(true)
    expect(matchesCountry(raw, ["US"])).toBe(false)
    expect(matchesRemote(raw, "fulltime")).toBe(true)
    expect(matchesRemote(raw, "partial")).toBe(false)
  })
  test("parseDetailRef accepts bare ids and URLs", () => {
    expect(parseDetailRef("acme/x_1")).toEqual({ org: "acme", slug: "x_1" })
    expect(parseDetailRef("https://www.welcometothejungle.com/en/companies/acme/jobs/x_1")).toEqual({ org: "acme", slug: "x_1" })
    expect(parseDetailRef("nonsense")).toBeNull()
  })
  test("htmlToText keeps paragraph breaks and decodes entities", () => {
    expect(htmlToText("<p>A &amp; B</p><p>C</p>")).toBe("A & B\nC")
  })
})

describe("wttj-search CLI validation", () => {
  test("missing --query exits 1 with NO_QUERY on stderr", async () => {
    const r = await runCLI(["search"])
    expect(r.exitCode).toBe(1)
    expect(err(r.stderr).code).toBe("NO_QUERY")
    expect(r.stdout).toBe("")
  })
  test("bogus flag exits 1 with UNKNOWN_FLAG", async () => {
    const r = await runCLI(["search", "-q", "rails", "--bogus", "x"])
    expect(r.exitCode).toBe(1)
    expect(err(r.stderr).code).toBe("UNKNOWN_FLAG")
  })
  test("fractional --jobage exits 1 with BAD_ARG", async () => {
    const r = await runCLI(["search", "-q", "rails", "--jobage", "0.5"])
    expect(err(r.stderr).code).toBe("BAD_ARG")
  })
  test("bad --country exits 1 with BAD_ARG", async () => {
    const r = await runCLI(["search", "-q", "rails", "-c", "Argentina"])
    expect(err(r.stderr).code).toBe("BAD_ARG")
  })
})

describe("wttj-search live smoke test", () => {
  test("search returns >=1 result with id/title/url", async () => {
    const r = await runCLI(["search", "-q", "ruby on rails", "--limit", "3"])
    const out = parseJSON<{ meta: { count: number }; results: { id: string; title: string; url: string }[] }>(r)
    expect(out.results.length).toBeGreaterThanOrEqual(1)
    for (const j of out.results) {
      expect(j.id).toBeTruthy()
      expect(j.title).toBeTruthy()
      expect(j.url).toContain("welcometothejungle.com")
    }
  })
})
