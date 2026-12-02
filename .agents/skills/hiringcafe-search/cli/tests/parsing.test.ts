import { describe, expect, test } from "bun:test"
import {
  canonicalJobUrl,
  htmlToText,
  normalizeId,
  parseJobDetailFromHtml,
  parseJobDetailFromMcpMarkdown,
  parseSearchResponse,
} from "../src/helpers.ts"
import {
  buildMcpSearchArgs,
  normalizeEmploymentType,
  normalizeSeniority,
  normalizeWorkplace,
} from "../src/commands/search.ts"

describe("parseSearchResponse", () => {
  const sampleMcpResult = {
    content: [
      {
        type: "text",
        text: `## HiringCafe job results (showing 2 of 25 matches)

### [Senior Ruby on Rails Engineer](https://hiringcafe.com/job/senior-ruby-on-rails-engineer-assuresoft-south-america-128a54ilqcj0qf9a?utm_source=claude&utm_medium=llm-app&utm_campaign=mcp)
**AssureSoft**
- **Location:** South America
- **Workplace:** Remote
- **Employment type:** Full Time
- **Seniority:** Senior Level
- **Posted:** 2026-11-04
- **Job ID:** 128a54ilqcj0qf9a

5+ years Ruby on Rails experience, PostgreSQL, RESTful APIs, AWS.

---

### [Principal Ruby on Rails Engineer](https://hiringcafe.com/job/principal-ruby-on-rails-engineer-fifth-third-bank-new-jersey-united-4ev1jszxas1ryhs8?utm_source=claude&utm_medium=llm-app&utm_campaign=mcp)
**Fifth Third Bank**
- **Location:** New Jersey, United States
- **Workplace:** Remote
- **Compensation:** $96,500 – $207,500/yr
- **Employment type:** Full Time
- **Seniority:** Senior Level
- **Posted:** 2026-10-30
- **Job ID:** 4ev1jszxas1ryhs8

8+ years engineering experience; Ruby on Rails, PostgreSQL, RSpec.`,
      },
    ],
    _meta: {
      "hiringcafe.com/job-cards": {
        jobs: [
          {
            id: "128a54ilqcj0qf9a",
            title: "Senior Ruby on Rails Engineer",
            company: "AssureSoft",
            meta: ["South America · Remote", "Pay not listed", "Full Time · Senior Level"],
            url: "https://hiringcafe.com/job/senior-ruby-on-rails-engineer-assuresoft-south-america-128a54ilqcj0qf9a?utm_source=claude",
          },
          {
            id: "4ev1jszxas1ryhs8",
            title: "Principal Ruby on Rails Engineer",
            company: "Fifth Third Bank",
            meta: ["New Jersey, United States · Remote", "$96,500 – $207,500/yr", "Full Time · Senior Level"],
            url: "https://hiringcafe.com/job/principal-ruby-on-rails-engineer-fifth-third-bank-new-jersey-united-4ev1jszxas1ryhs8?utm_source=claude",
          },
        ],
        shown: 2,
        returned: 2,
        total: 25,
      },
    },
  }

  test("extracts cards with canonical URLs, dates, locations, and compensation", () => {
    const res = parseSearchResponse(sampleMcpResult)
    expect(res.total).toBe(25)
    expect(res.cards).toHaveLength(2)
    expect(res.cards[0]).toEqual({
      id: "128a54ilqcj0qf9a",
      title: "Senior Ruby on Rails Engineer",
      company: "AssureSoft",
      location: "South America (Remote)",
      date: "2026-11-04",
      url: "https://hiringcafe.com/job/senior-ruby-on-rails-engineer-assuresoft-south-america-128a54ilqcj0qf9a",
      workplace: "Remote",
      compensation: null,
      employmentType: "Full Time",
      seniority: "Senior Level",
      requirementsSummary: "5+ years Ruby on Rails experience, PostgreSQL, RESTful APIs, AWS.",
    })
    expect(res.cards[1].compensation).toBe("$96,500 – $207,500/yr")
  })

  test("a malformed chunk never breaks the remaining chunks", () => {
    const broken = {
      content: [
        {
          type: "text",
          text: `## HiringCafe job results (showing 2 of 2 matches)\n\n### Broken chunk without link\n\n---\n\n### [Valid Job](https://hiringcafe.com/job/valid-job-128a54ilqcj0qf9a)\n**Acme**\n- **Location:** Remote\n- **Posted:** 2026-11-05\n- **Job ID:** 128a54ilqcj0qf9a\n`,
        },
      ],
    }
    const res = parseSearchResponse(broken)
    expect(res.cards).toHaveLength(1)
    expect(res.cards[0].id).toBe("128a54ilqcj0qf9a")
  })
})

describe("parseJobDetailFromHtml & parseJobDetailFromMcpMarkdown", () => {
  test("parses __NEXT_DATA__ job page payload", () => {
    const html = `<html><head><script id="__NEXT_DATA__" type="application/json">${JSON.stringify({
      props: {
        pageProps: {
          job: {
            requisition_id: "128a54ilqcj0qf9a",
            source: "grnhse",
            apply_url: "https://boards.greenhouse.io/assuresoft/jobs/4726725006",
            is_expired: false,
            job_information: {
              title: "Senior Ruby on Rails Engineer",
              description: "<h2>About</h2><p>Build &amp; scale Rails APIs.</p><ul><li>Ruby on Rails</li><li>PostgreSQL</li></ul>",
            },
            v5_processed_job_data: {
              company_name: "AssureSoft",
              formatted_workplace_location: "South America",
              workplace_type: "Remote",
              commitment: ["Full Time"],
              seniority_level: "Senior Level",
              role_type: "Individual Contributor",
              job_category: "Software Development",
              min_industry_and_role_yoe: 5,
              yearly_min_compensation: 72000,
              yearly_max_compensation: 96000,
              listed_compensation_currency: "USD",
              technical_tools: ["Ruby on Rails", "PostgreSQL"],
              workplace_continents: ["South America"],
              workplace_countries: ["AR"],
              is_workplace_worldwide_ok: false,
              language_requirements: ["English"],
              visa_sponsorship: false,
              estimated_publish_date: "2026-11-04T20:19:59Z",
              requirements_summary: "5+ years Rails and PostgreSQL.",
            },
          },
        },
      },
    })}</script></head></html>`

    const d = parseJobDetailFromHtml(html, "128a54ilqcj0qf9a")!
    expect(d).not.toBeNull()
    expect(d.id).toBe("128a54ilqcj0qf9a")
    expect(d.title).toBe("Senior Ruby on Rails Engineer")
    expect(d.company).toBe("AssureSoft")
    expect(d.location).toBe("South America (Remote)")
    expect(d.date).toBe("2026-11-04")
    expect(d.compensation).toBe("USD 72,000 – 96,000/yr")
    expect(d.applyUrl).toBe("https://boards.greenhouse.io/assuresoft/jobs/4726725006")
    expect(d.atsSource).toBe("grnhse")
    expect(d.technicalTools).toEqual(["Ruby on Rails", "PostgreSQL"])
    expect(d.description).toContain("Build & scale Rails APIs.")
    expect(d.description).toContain("• Ruby on Rails")
    expect(d.isActive).toBe(true)
  })

  test("parses fallback MCP get_job_details markdown", () => {
    const md = `# [Senior Ruby on Rails Engineer](https://hiringcafe.com/job/senior-ruby-on-rails-engineer-128a54ilqcj0qf9a?utm_source=claude)
**AssureSoft**

- **Location:** South America
- **Workplace:** Remote
- **Employment type:** Full Time
- **Seniority:** Senior Level
- **Role type:** Individual Contributor
- **Category:** Software Development
- **Years of experience:** 5
- **Technical tools:** Ruby on Rails, PostgreSQL
- **Posted:** 2026-11-04
- **Job ID:** 128a54ilqcj0qf9a

## Requirements summary
5+ years Ruby on Rails experience.

## Full description
Design and build Rails services.`

    const d = parseJobDetailFromMcpMarkdown(md, "128a54ilqcj0qf9a")!
    expect(d.id).toBe("128a54ilqcj0qf9a")
    expect(d.company).toBe("AssureSoft")
    expect(d.yearsExperience).toBe(5)
    expect(d.technicalTools).toEqual(["Ruby on Rails", "PostgreSQL"])
    expect(d.description).toBe("Design and build Rails services.")
  })
})

describe("helpers & flag normalization", () => {
  test("normalizeId accepts short ID, slug, and URLs", () => {
    expect(normalizeId("128a54ilqcj0qf9a")).toEqual({
      reqId: "128a54ilqcj0qf9a",
      slugOrId: "128a54ilqcj0qf9a",
    })
    expect(
      normalizeId(
        "https://hiringcafe.com/job/senior-ruby-on-rails-engineer-assuresoft-south-america-128a54ilqcj0qf9a?utm_source=claude",
      ),
    ).toEqual({
      reqId: "128a54ilqcj0qf9a",
      slugOrId: "senior-ruby-on-rails-engineer-assuresoft-south-america-128a54ilqcj0qf9a",
    })
    expect(normalizeId("https://hiring.cafe/job/128a54ilqcj0qf9a")).toEqual({
      reqId: "128a54ilqcj0qf9a",
      slugOrId: "128a54ilqcj0qf9a",
    })
    expect(normalizeId("nonsense")).toBeNull()
  })

  test("canonicalJobUrl strips query string", () => {
    expect(
      canonicalJobUrl(
        "https://hiringcafe.com/job/senior-rails-128a54ilqcj0qf9a?utm_source=claude",
        "128a54ilqcj0qf9a",
      ),
    ).toBe("https://hiringcafe.com/job/senior-rails-128a54ilqcj0qf9a")
  })

  test("normalizes search flags and builds MCP arguments", () => {
    expect(normalizeWorkplace("remote")).toBe("Remote")
    expect(normalizeEmploymentType("full-time")).toBe("Full Time")
    expect(normalizeSeniority("senior")).toBe("Senior Level")
    const args = buildMcpSearchArgs({
      query: "Ruby on Rails",
      location: "Argentina",
      workplace: "Remote",
      jobage: 14,
      minSalary: 54000,
      page: 1,
      format: "json",
    })
    expect(args).toEqual({
      search: "Ruby on Rails",
      location: "Argentina",
      workplace_types: ["Remote"],
      posted_within_days: 14,
      min_salary: 54000,
      limit: 25,
      max_per_company: 3,
    })
  })

  test("htmlToText decodes entities and preserves bullets", () => {
    expect(htmlToText("<p>Hello &amp; welcome &#233;</p><ul><li>One</li><li>Two</li></ul>")).toBe(
      "Hello & welcome é\n\n• One\n• Two",
    )
  })
})
