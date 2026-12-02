import { BASE_URL, htmlFetch, normalizeId, parseJobDetail, writeError } from "../helpers.js"

export interface DetailOpts {
  id: string
  format: "json" | "plain"
}

export async function runDetail(opts: DetailOpts): Promise<number> {
  const ref = normalizeId(opts.id)
  if (!ref) {
    writeError(`Could not parse a job reference from "${opts.id}" (expected "<company>/<job-slug>" or a job URL)`, "BAD_ID")
    return 1
  }
  try {
    const html = await htmlFetch(`${BASE_URL}/company/${ref.company}/jobs/${ref.slug}/`)
    if (!html) {
      writeError("Job not found", "NOT_FOUND")
      return 1
    }
    const job = parseJobDetail(html, ref.company, ref.slug)
    if (!job) {
      writeError("Job page had no readable posting data", "PARSE_FAILED")
      return 1
    }

    if (opts.format === "plain") {
      const lines = [
        job.title,
        `${job.company || "—"} · ${job.location || "—"}`,
        "",
        job.employmentType ? `Employment: ${job.employmentType}` : "",
        job.locationType ? `Work mode: ${job.locationType}` : "",
        job.seniority ? `Seniority: ${job.seniority}` : "",
        job.salary ? `Salary: ${job.salary}` : "",
        job.techStack.length ? `Stack: ${job.techStack.join(", ")}` : "",
        job.requiredLanguages.length ? `Languages: ${job.requiredLanguages.join(", ")}` : "",
        `Status: ${job.isActive ? "ACTIVE" : "CLOSED / EXPIRED"}`,
        "",
        job.description ? `Description:\n${job.description}` : "(no description)",
        job.requirements ? `\nRequirements:\n${job.requirements}` : "",
        job.benefits ? `\nBenefits:\n${job.benefits}` : "",
        "",
        `URL: ${job.url}`,
        job.applyUrl ? `Apply: ${job.applyUrl}` : "",
      ].filter((l, i, a) => l !== "" || (i > 0 && a[i - 1] !== ""))
      process.stdout.write(lines.join("\n") + "\n")
    } else {
      process.stdout.write(JSON.stringify(job, null, 2) + "\n")
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "DETAIL_FAILED")
    return 1
  }
}
