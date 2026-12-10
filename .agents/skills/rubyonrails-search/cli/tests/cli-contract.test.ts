import { describe, expect, test } from "bun:test"
import { parseJSON, runCLI } from "./helpers.js"

interface Out {
  meta: { count: number; page: number; total: number }
  results: { id: string; title: string; url: string; company: string | null; location: string | null; date: string | null }[]
}

// Live network calls: opt in with PORTAL_LIVE=1 (CI stays network-free, see CONTRIBUTING.md).
describe.skipIf(!process.env.PORTAL_LIVE)("live smoke test", () => {
  test("search returns results with id/title/url", async () => {
    const res = await runCLI(["search", "--limit", "5"])
    expect(res.exitCode).toBe(0)
    const out = parseJSON<Out>(res)
    expect(out.meta.page).toBe(1)
    expect(out.results.length).toBeGreaterThanOrEqual(1)
    for (const r of out.results) {
      expect(r.id).toMatch(/^\d+$/)
      expect(r.title).toBeTruthy()
      expect(r.url).toContain("jobs.rubyonrails.org/jobs/")
      expect("company" in r && "location" in r && "date" in r).toBe(true)
    }
  })

  test("detail resolves a search result", async () => {
    const out = parseJSON<Out>(await runCLI(["search", "--limit", "1"]))
    const res = await runCLI(["detail", out.results[0].url])
    expect(res.exitCode).toBe(0)
    expect(parseJSON<Out["results"][0]>(res).id).toBe(out.results[0].id)
  })

  test("detail of unknown id exits 1 with NOT_FOUND on stderr", async () => {
    const res = await runCLI(["detail", "1"])
    expect(res.exitCode).toBe(1)
    expect(res.stdout).toBe("")
    expect(JSON.parse(res.stderr).code).toBe("NOT_FOUND")
  })
})

describe("argument validation", () => {
  const cases: [string[], string][] = [
    [["search", "--bogus"], "UNKNOWN_FLAG"],
    [["search", "--jobage", "0"], "BAD_ARG"],
    [["search", "--page", "abc"], "BAD_ARG"],
    [["search", "--type", "temp"], "BAD_ARG"],
    [["search", "--level", "staff"], "BAD_ARG"],
    [["search", "--format", "xml"], "BAD_ARG"],
    [["detail"], "NO_ID"],
    [["detail", "not-an-id"], "BAD_ID"],
    [["frobnicate"], "BAD_CMD"],
  ]
  for (const [args, code] of cases) {
    test(`${args.join(" ")} -> ${code}`, async () => {
      const res = await runCLI(args)
      expect(res.exitCode).toBe(1)
      expect(res.stdout).toBe("")
      expect(JSON.parse(res.stderr).code).toBe(code)
    })
  }

  test("page 2 is empty, not a repeat of page 1 (no network)", async () => {
    const res = await runCLI(["search", "--page", "2"])
    expect(res.exitCode).toBe(0)
    expect(parseJSON<Out>(res).results).toEqual([])
  })
})
