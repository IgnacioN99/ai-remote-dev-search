import { describe, expect, test } from "bun:test"
import { parseJSON, runCLI } from "./helpers.ts"

describe("flag validation", () => {
  test("unknown flag exits 1 with a JSON error on stderr", async () => {
    const r = await runCLI(["search", "-q", "ruby", "--bogus", "x"])
    expect(r.exitCode).toBe(1)
    expect(r.stdout).toBe("")
    expect(JSON.parse(r.stderr).code).toBe("UNKNOWN_FLAG")
  })

  test("missing --query exits 1", async () => {
    const r = await runCLI(["search"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("NO_QUERY")
  })

  test("non-integer --limit exits 1", async () => {
    const r = await runCLI(["search", "-q", "ruby", "--limit", "0.5"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("BAD_ARG")
  })

  test("detail without an id exits 1", async () => {
    const r = await runCLI(["detail"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("NO_ID")
  })

  test("detail with an unparseable id exits 1", async () => {
    const r = await runCLI(["detail", "nonsense"])
    expect(r.exitCode).toBe(1)
    expect(JSON.parse(r.stderr).code).toBe("BAD_ID")
  })
})

// Live network calls: opt in with PORTAL_LIVE=1 (CI stays network-free, see CONTRIBUTING.md).
describe.skipIf(!process.env.PORTAL_LIVE)("live smoke", () => {
  test("search returns results with non-null id/title/url, then detail works", async () => {
    const r = await runCLI(["search", "-q", "Ruby on Rails", "--workplace", "remote", "--limit", "3"])
    const out = parseJSON<{
      meta: { count: number; page: number; total: number }
      results: { id: string; title: string; company: string | null; location: string | null; date: string | null; url: string }[]
    }>(r)
    expect(out.results.length).toBeGreaterThanOrEqual(1)
    for (const j of out.results) {
      expect(j.id).toBeTruthy()
      expect(j.title).toBeTruthy()
      expect(j.url).toContain("hiringcafe.com/job/")
    }
    const d = await runCLI(["detail", out.results[0].id])
    const detail = parseJSON<{ id: string; title: string; description: string | null }>(d)
    expect(detail.title).toBeTruthy()
    expect(detail.description).toBeTruthy()
  })
})
