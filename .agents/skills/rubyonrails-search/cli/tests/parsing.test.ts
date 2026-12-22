import { describe, expect, test } from "bun:test"
import { readFileSync } from "fs"
import { join } from "path"
import { extractId, listingPath, markdownToText, toDetail, toResult, type RorJob } from "../src/helpers.ts"
import { filterResults } from "../src/commands/search.ts"

// Saved, trimmed copy of https://jobs.rubyonrails.org/jobs.json (logos, plan data and the
// apply e-mail scrubbed; descriptions truncated).
const jobs = JSON.parse(readFileSync(join(import.meta.dir, "fixtures/jobs.json"), "utf8")) as RorJob[]
const byId = (id: number) => jobs.find((j) => j.id === id)!

describe("toResult (fixture)", () => {
  test("maps every job to the portal contract; missing values are null", () => {
    for (const r of jobs.map(toResult)) {
      for (const k of ["id", "title", "company", "location", "date", "url"]) expect(k in r).toBe(true)
      expect(r.url).toStartWith("https://jobs.rubyonrails.org/jobs/")
      expect(r.url).not.toEndWith(".json")
      expect(r.date).toMatch(/^\d{4}-\d{2}-\d{2}$/)
    }
  })

  test("remote job with salary, level and apply url", () => {
    const r = toResult(byId(44709))
    expect(r).toMatchObject({
      id: "44709",
      title: "Software Engineer (Full Stack)",
      company: "Donorbox",
      location: "Latin America",
      remote: true,
      arrangement: "remote",
      type: "Full-time",
      level: "Mid-level",
      salary: "58000",
      salary_currency: "USD",
      date: "2026-10-30",
      url: "https://jobs.rubyonrails.org/jobs/44709-software-engineer-full-stack-donorbox",
    })
    expect(r.apply_url).toStartWith("https://")
  })

  test("hybrid job is not remote and applies by e-mail", () => {
    const d = toDetail(byId(44740))
    expect(d.remote).toBe(false)
    expect(d.arrangement).toBe("hybrid")
    expect(d.apply_url).toBeNull()
    expect(d.apply_email).toBe("jobs@example.com")
  })

  test("titles are trimmed and empty salaries become null with no currency", () => {
    expect(toResult({ id: 1, title: "  Rails Dev  " }).title).toBe("Rails Dev")
    const r = toResult({ id: 2, salary: "", salary_currency: "USD", salary_period: "monthly" })
    expect(r.salary).toBeNull()
    expect(r.salary_currency).toBeNull()
    expect(r.salary_period).toBeNull()
    expect(r.company).toBeNull()
    expect(r.date).toBeNull()
  })
})

describe("markdownToText", () => {
  test("drops emphasis and headings, keeps links and paragraphs", () => {
    const out = markdownToText("## About\r\n***Location***: remote\r\n\r\n* one\r\n* two\r\n\r\n[Apply](https://x.test/a)")!
    expect(out).toContain("About\nLocation: remote")
    expect(out).toContain("- one\n- two")
    expect(out).toContain("Apply (https://x.test/a)")
    expect(out).not.toContain("*")
  })
  test("fixture descriptions come out readable", () => {
    const d = toDetail(byId(44709))
    expect(d.description).toContain("Donorbox")
    expect(d.description).not.toContain("**")
  })
  test("null for empty", () => expect(markdownToText("")).toBeNull())
})

describe("ids and urls", () => {
  test("extractId accepts number, slug id and urls (with or without .json)", () => {
    expect(extractId("44709")).toBe("44709")
    expect(extractId("44709-software-engineer-full-stack-donorbox")).toBe("44709")
    expect(extractId("https://jobs.rubyonrails.org/jobs/44709-software-engineer-full-stack-donorbox")).toBe("44709")
    expect(extractId("https://jobs.rubyonrails.org/jobs/44709-x.json")).toBe("44709")
    expect(extractId("not-an-id")).toBeNull()
    expect(extractId(" ")).toBeNull()
  })
  test("listingPath encodes server-side filters", () => {
    expect(listingPath({})).toBe("/jobs.json")
    expect(listingPath({ query: "latin america", term: 1, category: 301 })).toBe("/jobs.json?q=latin+america&term=1&category=301")
  })
})

describe("filterResults (client-side)", () => {
  const rows = jobs.map(toResult)
  test("--remote drops hybrid jobs", () => {
    const out = filterResults(rows, { remote: true })
    expect(out.map((r) => r.id).sort()).toEqual(["44709", "44835"])
  })
  test("--location is a case-insensitive substring", () => {
    expect(filterResults(rows, { remote: false, location: "latin" }).map((r) => r.id)).toEqual(["44709"])
  })
  test("--jobage keeps jobs within N days", () => {
    const now = Date.parse("2026-11-24T12:00:00Z")
    expect(filterResults(rows, { remote: false, jobage: 7 }, now).map((r) => r.id)).toEqual(["44835"])
  })
})
