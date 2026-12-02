import { describe, expect, test } from "bun:test"
import { parseJSON, runCLI } from "./helpers.ts"

describe("flag validation", () => {
  test("unknown flag exits 1 with a JSON error on stderr", async () => {
    const r = await runCLI(["search", "-q", "rails", "--bogus", "x"])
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
    const r = await runCLI(["search", "-q", "rails", "--limit", "0.5"])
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
  test("search returns results with non-null id/title-or-company/url, then detail works", async () => {
    const r = await runCLI(["search", "-q", "ruby", "--limit", "3", "--months", "1"])
    const out = parseJSON<{ meta: { count: number }; results: { id: string; company: string | null; url: string; date: string | null }[] }>(r)
    expect(out.meta.count).toBeGreaterThan(0)
    for (const j of out.results) {
      expect(j.id).toBeTruthy()
      expect(j.url).toContain("news.ycombinator.com")
      expect(j).toHaveProperty("date")
    }
    const d = parseJSON<{ id: string; text: string }>(await runCLI(["detail", out.results[0].id]))
    expect(d.text.length).toBeGreaterThan(20)
  })
})
