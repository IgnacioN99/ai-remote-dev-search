import { describe, expect, test } from "bun:test"
import { join } from "path"
import { parseJSON, runCLI } from "./helpers.js"

interface Out {
  meta: { count: number; page: number; category: string | null }
  results: { id: string; title: string; url: string; company: string | null; location: string | null; date: string | null }[]
}

// Live network calls: opt in with PORTAL_LIVE=1 (CI stays network-free, see CONTRIBUTING.md).
describe.skipIf(!process.env.PORTAL_LIVE)("live smoke test", () => {
  test("search returns results with id/title/url", async () => {
    const res = await runCLI(["search", "--category", "python", "--limit", "5"])
    expect(res.exitCode).toBe(0)
    const out = parseJSON<Out>(res)
    expect(out.meta.page).toBe(1)
    expect(out.meta.category).toBe("python")
    expect(out.results.length).toBeGreaterThanOrEqual(1)
    for (const r of out.results) {
      expect(r.id).toBeTruthy()
      expect(r.title).toBeTruthy()
      expect(r.url).toMatch(/^https:\/\/arc\.dev\/remote-jobs\/(details|j)\//)
      expect("company" in r && "location" in r && "date" in r).toBe(true)
    }
  })

  test("a query alias resolves to its category (rails -> ruby-on-rails)", async () => {
    const out = parseJSON<Out>(await runCLI(["search", "-q", "rails", "--limit", "1"]))
    expect(out.meta.category).toBe("ruby-on-rails")
  })

  test("detail resolves a search result by bare id", async () => {
    const out = parseJSON<Out>(await runCLI(["search", "--limit", "1"]))
    const res = await runCLI(["detail", out.results[0].id])
    expect(res.exitCode).toBe(0)
    expect(parseJSON<Out["results"][0]>(res).id).toBe(out.results[0].id)
  })

  test("unknown category exits 1 instead of returning all jobs", async () => {
    const res = await runCLI(["search", "--category", "definitely-not-a-category-xyz"])
    expect(res.exitCode).toBe(1)
    expect(JSON.parse(res.stderr).code).toBe("UNKNOWN_CATEGORY")
  })

  test("detail of unknown id exits 1 with NOT_FOUND on stderr", async () => {
    const res = await runCLI(["detail", "definitely-not-a-job-zzzzzzzzzz"])
    expect(res.exitCode).toBe(1)
    expect(res.stdout).toBe("")
    expect(JSON.parse(res.stderr).code).toBe("NOT_FOUND")
  })
})

// Offline end-to-end: a local server stands in for arc.dev (ARCDEV_BASE_URL), serving a listing whose
// JSON output is far larger than a 64 KiB pipe buffer. Guards against exiting before stdout is flushed.
describe("end-to-end against a local fixture server", () => {
  test("large output is not truncated when piped", async () => {
    const card = (i: number) => ({
      randomKey: `k${String(i).padStart(9, "0")}`,
      urlString: `engineer-${i}`,
      title: `Engineer ${i}`,
      jobType: "fulltime",
      requiredCountries: Array.from({ length: 60 }, (_, j) => `C${j}`),
      postedAt: 1796000000,
      categories: Array.from({ length: 20 }, (_, j) => ({ name: `Tag number ${j}`, urlString: `tag-${j}` })),
      company: { name: `Company ${i}` },
    })
    const data = { page: "/remote-jobs", props: { pageProps: { arcJobs: [], externalJobs: Array.from({ length: 60 }, (_, i) => card(i)), totalExternalJobCount: 60 } } }
    const html = `<html><script id="__NEXT_DATA__" type="application/json">${JSON.stringify(data)}</script></html>`
    const server = Bun.serve({ port: 0, fetch: () => new Response(html, { headers: { "content-type": "text/html" } }) })
    try {
      // A slow reader (like a pipe into another program) lets the 64 KiB pipe buffer fill up.
      // The base URL is passed through an explicit env: a mutated process.env is not inherited.
      const cli = join(import.meta.dir, "../src/cli.ts")
      const proc = Bun.spawn(["sh", "-c", `bun run "${cli}" search | (sleep 1; cat)`], {
        stdout: "pipe",
        stderr: "pipe",
        env: { ...process.env, ARCDEV_BASE_URL: `http://localhost:${server.port}` },
      })
      const [stdout, stderr, exitCode] = await Promise.all([new Response(proc.stdout).text(), new Response(proc.stderr).text(), proc.exited])
      const res = { stdout: stdout.trim(), stderr: stderr.trim(), exitCode }
      expect(res.stdout).toContain("engineer-59-k000000059")
      expect(res.stdout.length).toBeGreaterThan(70_000)
      expect(parseJSON<Out>(res).results.length).toBe(60)
    } finally {
      server.stop(true)
    }
  })
})

describe("argument validation", () => {
  const cases: [string[], string][] = [
    [["search", "--bogus"], "UNKNOWN_FLAG"],
    [["search", "--remote"], "UNKNOWN_FLAG"],
    [["search", "--jobage", "0"], "BAD_ARG"],
    [["search", "--page", "abc"], "BAD_ARG"],
    [["search", "--country", "ARG"], "BAD_ARG"],
    [["search", "--job-type", "gig"], "BAD_ARG"],
    [["search", "--format", "xml"], "BAD_ARG"],
    [["detail"], "NO_ID"],
    [["detail", "not an id"], "BAD_ID"],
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
