import { extractSlug, getHtml, parseDetail, writeError, type JobDetail } from "../helpers.js"

export interface DetailOpts {
  id: string
  format: "json" | "plain"
}

function renderPlain(job: JobDetail): string {
  return [
    job.title,
    `${job.company ?? "-"} · ${job.locations.join(", ") || "-"}${job.remote ? " (remote)" : ""}`,
    job.date ? `Posted: ${job.date}${job.expires ? ` · expires ${job.expires}` : ""}` : "",
    job.employment_type.length ? `Employment: ${job.employment_type.join(", ")}` : "",
    job.applicant_location.length ? `Applicants from: ${job.applicant_location.join(", ")}` : "",
    job.salary_text ? `Salary: ${job.salary_text}` : "",
    "",
    job.description || "(no description)",
    "",
    `URL: ${job.url}`,
    `ID: ${job.id}`,
  ]
    .filter((l, i, a) => l !== "" || (i > 0 && a[i - 1] !== ""))
    .join("\n")
}

export async function runDetail(opts: DetailOpts): Promise<number> {
  const slug = extractSlug(opts.id)
  if (!slug) {
    writeError(`Could not parse an offer slug from "${opts.id}"`, "BAD_ID")
    return 1
  }
  try {
    const html = await getHtml(`/job-offer/${slug}`)
    if (html === null) {
      writeError(`Offer "${opts.id}" not found (it may have expired or been removed)`, "NOT_FOUND")
      return 1
    }
    const detail = parseDetail(html, slug)
    if (!detail) {
      writeError(`Offer page for "${slug}" has no JobPosting data (expired offer, or the page structure changed)`, "NOT_FOUND")
      return 1
    }
    process.stdout.write((opts.format === "plain" ? renderPlain(detail) : JSON.stringify(detail, null, 2)) + "\n")
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "DETAIL_FAILED")
    return 1
  }
}
